#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                               voltrigger.sh                                ##
##                                                                            ##
## Directory:   /var/www/InnoControl/api/                                     ##
## Created  :   20.04.2018                                                    ##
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
## This script increases or decreases the volume of a lms player until it     ##
## reaches the max/min volume or the process is killed.                       ##
##                                                                            ##
##                                                                            ##
##                                Parameter                                   ##
## $1 mac address of lms player                                               ##
## $1 command (u = volume up, d = volume down)                                ##
##                                                                            ##
##                                References                                  ##
## /var/www/InnoControl/api/voltrigger.php                                    ##
##                                                                            ##
################################################################################
################################################################################

player=$1
direction=$2
[[ $player =~ ^([[:xdigit:]]{2}:){5}[[:xdigit:]]{2}$ ]] || exit 2
[[ $direction == u || $direction == d ]] || exit 2

volume() {
    local reply address command control value extra
    reply=$(printf '%s mixer volume %s\nexit\n' "$player" "$1" | nc -w 2 127.0.0.1 9090) || return 1
    read -r address command control value extra <<< "$reply"
    address=${address,,}
    [[ ${address//%3a/:} == "${player,,}" && $command == mixer && $control == volume && -z $extra ]] || return 1
    [[ $value =~ ^([0-9]{1,3})(\.[0-9]+)?$ ]] || return 1
    local level=$((10#${BASH_REMATCH[1]}))
    (( level <= 100 )) || return 1
    printf '%d\n' "$level"
}

current=$(volume '?') || exit 1
count=1
while :; do
    if [[ $direction == u ]]; then
        (( current < 100 )) || break
        target=$((current + 3))
        (( target <= 100 )) || target=100
    else
        (( current > 0 )) || break
        target=$((current - 3 * (1 + count / 4)))
        (( target >= 0 )) || target=0
    fi
    applied=$(volume "$target") || exit 1
    if [[ $direction == u ]]; then
        (( applied > current )) || break
    else
        (( applied < current )) || break
    fi
    current=$applied
    ((count++))
    sleep .33
done
