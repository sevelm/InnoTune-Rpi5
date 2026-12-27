#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                              set_linein.sh                                 ##
##                                                                            ##
## Directory:   /var/www/                                                     ##
## Created  :   24.08.2017 (date of initial git commit)                       ##
## Edited   :   27.07.2020                                                    ##
## Company  :   InnoTune elektrotechnik Severin Elmecker                      ##
## Email    :   office@innotune.at                                            ##
## Website  :   https://innotune.at/                                          ##
## Git      :   https://github.com/sevelm/InnoTune/                           ##
## Authors  :   Severin Elmecker                                              ##
##              Alexander Elmecker                                            ##
##              Julian Hoerbst                                                ##
##                                                                            ##
################################################################################
##                                                                            ##
##                                Description                                 ##
##                                                                            ##
## This script handles the line-in process starting and stopping.             ##
## Stops a activ process when, a new process for the same output will be      ##
## spawned.                                                                   ##
## For stopping the card in parameter must be given but is not used.          ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 card out                                                                ##
## $2 card in                                                                 ##
## $3 zone                                                                    ##
## $4 mode                                                                    ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

# Serialize UI and watchdog changes. Background audio must not hold the lock.
if [[ ${INNOTUNE_LINEIN_LOCK:-} != 1 ]]; then
    exec flock --close /run/innotune-linein.lock env INNOTUNE_LINEIN_LOCK=1 "$0" "$@"
fi
unset INNOTUNE_LINEIN_LOCK

card_out=$1
card_in=$2
modus=$4
if [[ $card_out =~ ^(0[1-9]|10)(li|re)$ ]]; then
    modus=${BASH_REMATCH[2]}
    card_out=${BASH_REMATCH[1]}
fi
[[ $card_out =~ ^(0[1-9]|10)$ && $modus =~ ^(li|re)?$ && $card_in =~ ^(0[1-9]|10)?$ ]] || exit 2
status=/opt/innotune/settings/status_line-in
mode=$(head -n1 "/opt/innotune/settings/settings_player/dev$card_out.txt") || exit 1
if [[ $5 == watchdog ]]; then
    # Ignore a stale restart request if somebody changed or stopped Line-In.
    mapfile -t current < "$status/line-in$modus$card_out.txt" || exit 1
    [[ ${current[0]} == "$6" && ${current[1]} == "$7" && ${current[2]} == "$card_in" && $mode == "$3" ]] || exit 0
fi
if [[ -n $card_in ]]; then
    [[ -d /proc/asound/sndc$card_out && -d /proc/asound/sndc$card_in && $mode == "$3" ]] || exit 1
    [[ $mode == 2 || ( $mode == 1 && -z $modus ) ]] || exit 2
fi
routes=("$modus")
if [[ $mode == 2 && -z $modus ]]; then routes=(li re); fi

# Older paired starts kept both PIDs in one file. Split that record under
# the existing lock so that changing a single side keeps the other playing.
pair="$status/line-in$card_out.txt"
if [[ $mode == 2 && -s $pair ]]; then
    mapfile -t old < "$pair"
    if [[ ${old[0]} =~ ^[1-9][0-9]+$ && ${old[1]} =~ ^[1-9][0-9]+$ ]]; then
        printf '%s\n0\n%s\n' "${old[0]}" "${old[2]}" > "$status/line-inli$card_out.txt" || exit 1
        printf '%s\n0\n%s\n' "${old[1]}" "${old[2]}" > "$status/line-inre$card_out.txt" || exit 1
        printf '0\n0\n\n' > "$pair" || exit 1
    fi
fi
stop_route() {
    local file="$status/line-in$1$card_out.txt" pid
    local -a args
    if [[ -s $file ]]; then
        read -r pid < "$file"
        if [[ $pid =~ ^[1-9][0-9]+$ && $pid != 1 && $(readlink "/proc/$pid/exe") == /usr/bin/aplay ]]; then
            mapfile -d '' -t args < "/proc/$pid/cmdline" || return 1
            if [[ ${args[3]} == -D && ${args[4]} == "LineIn$1$card_out" ]]; then
                kill -TERM -- "$pid" 2>/dev/null || true
            fi
        fi
    fi
    printf '0\n0\n\n' > "$file" || return 1
    if [[ -d /proc/asound/sndc$card_out ]]; then
        amixer -q -c "sndc$card_out" set "MuteIfLineIn${1}_$card_out" 100%
    fi
}
for side in "${routes[@]}"; do stop_route "$side" || exit 1; done
[[ -n $card_in ]] || exit 0

start_route() {
    local side=$1 pid
    amixer -q -c "sndc$card_out" set "MuteIfLineIn${side}_$card_out" 1% || return 1
    # Detach all streams from PHP. Otherwise a long playback can keep the
    # HTTP response open. Retain the WAV header and the watchdog's -D device.
    arecord -f S16_LE -c2 -r44100 -d 0 -D "plug:dsnoop$card_in" </dev/null 2>/dev/null |
        aplay -B 1 -D "LineIn$side$card_out" >/dev/null 2>&1 &
    pid=$!
    printf '%s\n0\n%s\n' "$pid" "$card_in" > "$status/line-in$side$card_out.txt" || {
        kill -TERM "$pid" 2>/dev/null
        return 1
    }
    started+=("$pid")
}
started=()
rc=0
for side in "${routes[@]}"; do start_route "$side" || rc=1; done
sleep 0.1
for pid in "${started[@]}"; do kill -0 "$pid" 2>/dev/null || rc=1; done
if ((rc)); then
    for side in "${routes[@]}"; do stop_route "$side"; done
fi
exit "$rc"
