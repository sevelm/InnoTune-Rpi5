#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                                set_vol.sh                                  ##
##                                                                            ##
## Directory:   /var/www/                                                     ##
## Created  :   29.03.2019                                                    ##
## Edited   :   27.07.2020                                                    ##
## Company  :   InnoTune elektrotechnik Severin Elmecker                      ##
## Email    :   office@innotune.at                                            ##
## Website  :   https://innotune.at/                                          ##
## Git      :   https://github.com/sevelm/InnoTune/                           ##
## Authors  :   Alexander Elmecker                                            ##
##                                                                            ##
################################################################################
##                                                                            ##
##                                Description                                 ##
##                                                                            ##
## This script sets the volume of a soft vol control of a specific card.      ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 card number                                                             ##
## $2 control name                                                            ##
## $3 volume percentage                                                       ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

export LC_ALL=C
[[ $1 =~ ^(0[1-9]|10)$ && $3 =~ ^(0?[0-9]{1,2}([.][0-9]+)?|100([.]0+)?)$ ]] || exit 1
card="sndc$1"
number=$((10#$1))
players=("$2")
selected=
case "$2" in
    MuteIfMPD|MuteIfAirplay|MuteIfLineIn) persist=0 ;;
    mpd|squeeze|airplay|LineIn) persist=1 ;;
    LineInli|LineInre) persist=1; selected=${2:6}; players=(LineIn) ;;
    mute) [[ $3 == 0 ]] || exit 1
          players=(mpd squeeze airplay LineIn)
          persist=1 ;;
    *) exit 1 ;;
esac

# Only user adjustments share the ALSA state file. Startup mute controls
# stay transient and never wait for the settings lock.
if ((persist)); then
    exec 9>/run/innotune-volume.lock || exit 1
    flock -w 2 9 || exit 1
fi

# Use one card for the entire operation, including both split channels.
before=$(amixer -c "$card" scontents 2>/dev/null) || {
    # With named USB cards a numeric index may belong to another InnoAmp.
    if compgen -G '/proc/asound/sndc??' >/dev/null; then exit 1; fi
    card=$number
    before=$(amixer -c "$card" scontents) || exit 1
}
if ((persist)); then
    mode=$(head -n1 "/opt/innotune/settings/settings_player/dev$1.txt") || exit 1
    case "$mode" in
        1) [[ -z $selected ]] || exit 1; sides=('') ;;
        2) sides=(li re); [[ -z $selected ]] || sides=("$selected") ;;
        *) exit 1 ;;
    esac
    # A new USB card may have no softvol control until its first PCM open.
    # Open only the missing configured PCMs, without feeding audio to them.
    missing=()
    for player in "${players[@]}"; do
        for side in "${sides[@]}"; do
            [[ $before == *"Simple mixer control '$player${side}_$1',"* ]] && continue
            case "$player" in
                mpd|squeeze) missing+=("$player${side}_$1") ;;
                *) missing+=("$player${side}$1") ;;
            esac
        done
    done
    if ((${#missing[@]})); then
        /usr/bin/python3 -I - "${missing[@]}" <<'PY' || exit 1
import ctypes, sys
alsa = ctypes.CDLL('libasound.so.2')
for name in sys.argv[1:]:
    pcm = ctypes.c_void_p()
    if alsa.snd_pcm_open(ctypes.byref(pcm), name.encode(), 0, 1) == 0:
        alsa.snd_pcm_close(pcm)
PY
        before=$(amixer -c "$card" scontents) || exit 1
    fi
else
    sides=('' li re)
fi
applied=0
failed=0
for player in "${players[@]}"; do
    for side in "${sides[@]}"; do
        control="${player}${side}_$1"
        if [[ $before != *"Simple mixer control '$control',"* ]]; then
            ((persist)) && failed=1
            continue
        fi
        if amixer -q -c "$card" set "$control" "$3%"; then
            applied=1
        else
            failed=1
        fi
    done
done
((applied)) || exit 1
((persist)) || exit "$failed"
after=$(amixer -c "$card" scontents) || exit 1
[[ $before != "$after" ]] || exit "$failed"
alsactl store || exit 1

# Keep the legacy four-line snapshot for older clients on actual changes only.
levels=$(/var/www/show_vol_equal.sh "$1" all) || exit 1
if [[ $levels =~ ^[0-9]+(\;[0-9]+){3}$ ]]; then
    file="/opt/innotune/settings/status_vol_equal/dev$1.txt"
    tmp=$(mktemp "$file.XXXXXX") || exit 1
    trap 'rm -f -- "$tmp"' EXIT
    printf '%s\n\n' "${levels//;/$'\n'}" > "$tmp" &&
        chmod 644 "$tmp" && mv -fT -- "$tmp" "$file" || exit 1
fi
exit "$failed"
