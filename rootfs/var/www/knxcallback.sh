#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                             knxcallback.sh                                 ##
##                                                                            ##
## Directory:   /var/www/                                                     ##
## Created  :   09.07.2019                                                    ##
## Edited   :   29.07.2020                                                    ##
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
## This script listens on the lms cmd interface and filters data about zone   ##
## playback and volume adjustments and checks them against a list of knx      ##
## group addresses that are interested in this information and sends it to    ##
## them via the knxd interface.                                               ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
## /var/www/knxrun.sh                                                         ##
##                                                                            ##
################################################################################
################################################################################

callbacks=/opt/innotune/settings/knxcallbacks
export LC_ALL=C

# Each subscription has its own cache. Use the actual destination as the key:
# several players, or both feedback types, can share one group address.
declare -A last_message last_sent
next_error_log=0

valid_group_address() {
    if [[ $1 =~ ^([0-9]{1,2})/([0-7])/([0-9]{1,3})$ ]]; then
        (( 10#${BASH_REMATCH[1]} <= 31 && 10#${BASH_REMATCH[3]} <= 255 ))
    elif [[ $1 =~ ^([0-9]{1,2})/([0-9]{1,4})$ ]]; then
        (( 10#${BASH_REMATCH[1]} <= 31 && 10#${BASH_REMATCH[2]} <= 2047 ))
    else
        return 1
    fi
}

while IFS= read -r line; do
    read -r encoded command arg1 arg2 arg3 remainder <<< "${line%$'\r'}"
    mac=${encoded,,}
    mac=${mac//%3a/:}
    [[ $mac =~ ^([0-9a-f]{2}:){5}[0-9a-f]{2}$ ]] || continue

    operation=
    payload=()
    case "$command" in
        play) operation=on ;;
        stop) operation=off ;;
        pause|playlist)
            if [[ $command == playlist ]]; then
                case "$arg1" in
                    open) operation=on ;;
                    stop) operation=off ;;
                    pause) arg1=$arg2 ;;
                    *) continue ;;
                esac
            fi
            if [[ -z $operation ]]; then
                case "$arg1" in
                    1) operation=off ;;
                    0) operation=on ;;
                    *) continue ;; # A toggle alone does not say which state resulted.
                esac
            fi
            ;;
        mixer|prefset)
            if [[ $command == mixer && $arg1 == volume ]]; then
                percent=$arg2
            elif [[ $command == prefset && $arg1 == server && $arg2 == volume ]]; then
                percent=$arg3
            else
                continue
            fi
            # Relative mixer commands (+/-), queries and invalid replies aren't levels.
            [[ $percent =~ ^([0-9]{1,3})(\.([0-9]+))?$ ]] || continue
            whole=${BASH_REMATCH[1]}
            fraction=${BASH_REMATCH[3]}
            (( 10#$whole <= 100 )) || continue
            if (( 10#$whole == 100 )) && [[ $fraction == *[1-9]* ]]; then
                continue
            fi
            fraction=${fraction:0:6}000000
            scaled=$(( (10#$whole * 1000000 + 10#${fraction:0:6}) * 255 / 100000000 ))
            printf -v hex '%02x' "$scaled"
            operation=write
            payload=("$hex")
            ;;
        *) continue ;;
    esac

    [[ -r $callbacks ]] || continue
    group=
    while IFS='|' read -r player status_group volume_group || [[ -n $player ]]; do
        [[ ${player,,} == "$mac" ]] || continue
        if [[ $operation == write ]]; then
            group=$volume_group
        else
            group=$status_group
        fi
        break
    done < "$callbacks"
    group=${group%$'\r'}
    valid_group_address "$group" || continue

    # Lyrion can announce one change through both mixer and prefset, and through
    # play and playlist. Later repeats may deliberately resynchronise the bus.
    message="$mac $operation ${payload[*]}"
    if [[ ${last_message[$group]} == "$message" ]] && (( SECONDS - last_sent[$group] < 2 )); then
        continue
    fi
    if timeout -k 1 3 knxtool "$operation" local: "$group" "${payload[@]}" </dev/null >/dev/null 2>&1; then
        last_message[$group]=$message
        last_sent[$group]=$SECONDS
    elif (( SECONDS >= next_error_log )); then
        printf 'KNX feedback failed for player %s, group %s (%s)\n' "$mac" "$group" "$operation" >&2
        next_error_log=$(( SECONDS + 60 ))
    fi
done
