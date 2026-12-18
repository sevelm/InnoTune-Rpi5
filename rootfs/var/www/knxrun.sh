#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                                knxrun.sh                                   ##
##                                                                            ##
## Directory:   /var/www/                                                     ##
## Created  :   20.02.2019                                                    ##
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
## This script starts or stops all related knx processes.                     ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 state (1 = start, 0 = stop)                                             ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
## /var/www/set_player.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

settings=/opt/innotune/settings/knxrun.txt
feedback_unit=innotune-knx-feedback.service

# Boot, InnoControl and a manual restart can request KNX concurrently.
# Background children must never inherit this lock.
exec 9>/run/innotune-knx-run.lock || exit 1
flock -x 9 || exit 1

start_feedback() {
    systemctl is-active --quiet "$feedback_unit" && return 0
    # A stopped transient unit can still be loaded until systemd collects it.
    if [[ $(systemctl show "$feedback_unit" -p LoadState --value) == loaded ]]; then
        systemctl start "$feedback_unit" && return 0
    fi
    systemd-run --quiet --collect --unit="$feedback_unit" --service-type=notify \
        --property=Restart=on-failure --property=RestartSec=2 --property=TimeoutStopSec=3 \
        --property=PartOf=knxd.service --property=After=knxd.service \
        /usr/bin/python3 -I /var/www/innotune_knx_events.py
}

if [[ "$1" == feedback-start ]]; then
    [[ $(cat "$settings") == 1 ]] && systemctl is-active --quiet knxd.service && start_feedback
    exit $?
fi

var="$1"
# if state param doesn't exist, invert current state and use this as input
if [ "$#" -eq 0 ]; then
    run=$(cat "$settings")
    if [[ "$run" == 1 ]]; then
        var="0"
    else
        var="1"
    fi
fi

case "$var" in
    1)
        /usr/bin/python3 -I /var/www/innotune_knx.py sync || exit 1
        ;;
    0) ;;
    *) exit 2 ;;
esac

# A transient unit is absent when KNX has never been used or was stopped.
if [[ $(systemctl show "$feedback_unit" -p LoadState --value) == loaded ]]; then
    systemctl stop "$feedback_unit" || exit 1
fi
killall knxlistener.sh 2>/dev/null || true
# Also terminate the old, unmanaged parser on the first regular KNX restart.
killall knxcallback.sh 2>/dev/null || true

if [[ "$var" == 1 ]]; then
    systemctl restart knxd.service || exit 1
    start_feedback || exit 1
    knxtool groupsocketlisten local: 9>&- | /var/www/knxlistener.sh 9>&- >/dev/null 2>&1 &
else
    systemctl stop knxd.service knxd.socket knxd-net.socket || exit 1
fi
echo "$var" > "$settings"
