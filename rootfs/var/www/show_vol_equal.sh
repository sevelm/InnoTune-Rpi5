#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                           show_vol_equal.sh                                ##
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
## This script shows the current volumes of the softvol controls of the given ##
## card number.                                                               ##
##                                                                            ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 card number                                                             ##
## $1 output                                                                  ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

# Read all four softvol controls in one ALSA snapshot. Never store on a read.
export LC_ALL=C
[[ $1 =~ ^(0[1-9]|10)$ ]] || exit 1
settings=/opt/innotune/settings
mode=$(head -n1 "$settings/settings_player/dev$1.txt")
case "$mode" in
    1) suffix="_$1" ;;
    2) suffix="li_$1" ;;
    *) echo ';;;'; exit 0 ;;
esac

# Older cards may only be accessible by their numeric index.
snapshot=$(amixer -c "sndc$1" scontents 2>/dev/null) ||
    snapshot=$(amixer -c "$((10#$1))" scontents 2>/dev/null) || exit 1

# Preserve the original Front Right / last Front channel convention.
declare -A level
while IFS= read -r line; do
    if [[ $line == "Simple mixer control "* ]]; then
        name=${line#*\'}
        name=${name%%\'*}
    elif [[ $line =~ ^[[:space:]]+Front.*\[([0-9]+)%\] ]]; then
        case "$name" in
            "mpd$suffix"|"squeeze$suffix"|"airplay$suffix"|"LineIn$suffix")
                level[$name]=${BASH_REMATCH[1]} ;;
        esac
    fi
done <<< "$snapshot"

case "$2" in
    all) echo "${level[mpd$suffix]};${level[squeeze$suffix]};${level[airplay$suffix]};${level[LineIn$suffix]}" ;;
    mpd|squeeze|airplay) echo "${level[$2$suffix]}" ;;
    linein) echo "${level[LineIn$suffix]}" ;;
    *) exit 1 ;;
esac
