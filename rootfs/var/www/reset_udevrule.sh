#!/bin/bash
set -euo pipefail

settings=/opt/innotune/settings
exec 9>/run/lock/innotune-usb-reset.lock
flock -x 9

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

rm -f -- "$settings/mapping.txt" "$settings/mapping_current.txt" \
    "$settings/80-usb-audio-id.rules" "$settings/90-usb-audio-log-remove.rules" \
    /etc/udev/rules.d/80-usb-audio-id.rules /etc/udev/rules.d/90-usb-audio-log-remove.rules \
    /etc/asound.conf
