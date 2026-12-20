#!/bin/bash
set -euo pipefail

settings=/opt/innotune/settings
exec 9>>/run/lock/innotune-usb-reset.lock
flock -x 9

assignments=(
    "$settings/mapping.txt" "$settings/mapping_current.txt"
    "$settings/80-usb-audio-id.rules" "$settings/90-usb-audio-log-remove.rules"
    /etc/udev/rules.d/80-usb-audio-id.rules /etc/udev/rules.d/90-usb-audio-log-remove.rules
    /etc/asound.conf
)

if [[ $# == 1 && $1 == --delivery ]]; then
    # The source rack may be fully populated. Do not scan it or reuse its ports.
    exec 8>>/run/innotune-players.lock
    flock -n 8 || exit 1
    exec 7>>/run/lock/innotune-settings-backup.lock
    flock -n 7 || exit 1
    profiles=("$settings"/settings_player/dev{01..10}.txt)
    [[ $(realpath -e "$settings/settings_player") == "$settings/settings_player" ]] || exit 1
    assignments+=("$settings/usb_dev.txt")
    for path in "${profiles[@]}" "${assignments[@]}"; do
        [[ ! -L $path && ( ! -e $path || -f $path ) ]] || exit 1
    done

    # Prepare all ten files before changing any of them. Keep the originals
    # until both the profile changes and the removal of the mappings succeed.
    stage=$(mktemp -d "$settings/.amp-delivery.XXXXXXXX")
    originals=()
    finish() {
        local status=$? i
        trap - EXIT HUP INT TERM
        if ((status != 0)); then
            for i in "${!originals[@]}"; do
                if [[ -f $stage/old$i ]]; then
                    mv -fT -- "$stage/old$i" "${originals[i]}" || exit 1
                fi
            done
        fi
        rm -f -- "$stage"/{old,new}[0-9]*
        rmdir -- "$stage"
        # Report success only after the image preparation has reached disk.
        if ((status == 0)); then sync -f "$settings" /etc/udev/rules.d; fi
        exit "$status"
    }
    trap finish EXIT
    trap 'exit 1' HUP INT TERM
    for i in "${!profiles[@]}"; do
        path=${profiles[i]}
        [[ -f $path && $(head -n1 "$path") =~ ^[0-9]+[[:space:]]*$ ]] || exit 1
        mode=0
        if ((i == 0)); then mode=1; fi
        sed "1s/.*/$mode/" "$path" > "$stage/new$i"
        chown --reference="$path" "$stage/new$i"
        chmod --reference="$path" "$stage/new$i"
    done
    for i in "${!profiles[@]}"; do
        path=${profiles[i]}
        cmp -s -- "$path" "$stage/new$i" && continue
        cp -p -- "$path" "$stage/old${#originals[@]}"
        originals+=("$path")
        mv -fT -- "$stage/new$i" "$path"
    done
    for path in "${assignments[@]}"; do
        [[ -e $path ]] || continue
        index=${#originals[@]}
        originals+=("$path")
        mv -T -- "$path" "$stage/old$index"
    done
    exit 0
fi
[[ $# == 0 ]] || exit 1

# Read all ten flags from one scan, before removing the port assignments.
# An empty field is an unoccupied zone. A failed scan is not an empty rack.
if [[ -d /sys/class/sound ]] && flags=$(/var/www/show_soundcard.sh 0) &&
        [[ $flags =~ ^(1?\;){9}1?$ ]]; then
    IFS=';' read -r -a occupied <<< "$flags;end"
    cd -P -- "$settings/settings_player"
    [[ $PWD == "$settings/settings_player" ]]
    for ((i=0; i<10; i++)); do
        [[ -z ${occupied[i]} ]] || continue
        printf -v profile 'dev%02d.txt' "$((i+1))"
        [[ ! -L $profile ]] || exit 1
        [[ -f $profile ]] || continue
        mode=''
        IFS= read -r mode < "$profile" || :
        if [[ ${mode%$'\r'} =~ ^[1-9][0-9]*$ ]]; then
            sed -i -E '1s/^[0-9]+/0/' -- "$profile"
        fi
    done
else
    echo 'USB-Belegung nicht eindeutig. Zonenmodi werden beibehalten.' >&2
fi

rm -f -- "${assignments[@]}"
