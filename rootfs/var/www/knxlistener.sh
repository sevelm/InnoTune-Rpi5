#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                             knxlistener.sh                                 ##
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
## This script listens on the knxd interface and checks incoming knx group    ##
## addresses against a address list to filter requests meant for dispatching  ##
## audio commands.                                                            ##
## If a request was received the incoming data will be prepared and sent to   ##
## the lms cmd interface.                                                     ##
##                                                                            ##
##                                 References                                 ##
## /var/www/knxrun.sh                                                         ##
##                                                                            ##
################################################################################
################################################################################

# function listens for sigterm event to log script termination
function sigterm_listener()
{
    sd=$(date)
    echo "[$sd] knxlistener terminated" >> /var/log/knxlistener
    exit
}

# function listens for sigint event to log script execution stopped
function sigint_listener()
{
    sd=$(date)
    echo "[$sd] knxlistener exited" >> /var/log/knxlistener
    exit
}

# add traps for signals
trap sigterm_listener TERM
trap sigint_listener INT

settings=/opt/innotune/settings
declare -A ramp_pids

lms_request() (
    # LMS may answer playlist play asynchronously. Keep the connection until its reply.
    local reply
    exec 3<>/dev/tcp/127.0.0.1/9090 || return 1
    printf '%s\n' "$1" >&3 || return 1
    IFS= read -r -t 5 reply <&3 || return 1
    printf '%s\n' "${reply%$'\r'}"
)

stop_ramp() {
    local mac=$1 pid
    [[ -n $mac ]] || return
    pid=${ramp_pids[$mac]-}
    if [[ -n $pid ]]; then
        # The listener owns this job. An old PID file from another boot is never needed.
        if jobs -pr | grep -Fxq -- "$pid"; then
            kill "$pid" 2>/dev/null
            wait "$pid" 2>/dev/null
        fi
        unset 'ramp_pids[$mac]'
    fi
}

stop_all_ramps() {
    local mac
    for mac in "${!ramp_pids[@]}"; do stop_ramp "$mac"; done
}
trap stop_all_ramps EXIT

start_ramp() {
    local mac=$1 direction=$2
    [[ -n $mac && ( $direction == u || $direction == d ) ]] || return
    stop_ramp "$mac"
    /var/www/InnoControl/api/voltrigger.sh "$mac" "$direction" </dev/null >/dev/null 2>&1 &
    ramp_pids[$mac]=$!
}

dim_volume() {
    local mac=$1 value=$2 code divisions step
    (( value <= 15 )) || return
    code=$((value & 7))
    case $code in
        0) stop_ramp "$mac" ;; # DPT 3.007 defines both 00 and 08 as stop.
        1)
            if (( value & 8 )); then start_ramp "$mac" u; else start_ramp "$mac" d; fi
            ;;
        *)
            # A partial step is a fraction of the full volume range, rounded to a whole percent.
            stop_ramp "$mac"
            divisions=$((1 << (code - 1)))
            step=$(((100 + divisions / 2) / divisions))
            if (( value & 8 )); then step="+$step"; else step="-$step"; fi
            lms_request "$mac mixer volume $step" >/dev/null
            ;;
    esac
}

play_radio() {
    local mac=$1 amp=$2 channel=$3 announce_on_start=$4
    local reply player command mode vol state legacy_state current=1 first= next= found= id name url station_url
    local -A urls names
    [[ $amp =~ ^[0-9]{1,2}$ && $channel =~ ^[012]$ ]] || return 1
    printf -v amp '%02d' "$((10#$amp))"
    case $channel in
        0) vol=30 ;;
        1) vol=30/0 ;;
        2) vol=0/30 ;;
    esac

    reply=$(lms_request "$mac mode ?") || return 1
    read -r player command mode _ <<< "$reply"
    player=${player,,}
    [[ ${player//%3a/:} == "${mac,,}" && $command == mode ]] || return 1
    mode=${mode%$'\r'}
    case $mode in play|pause|stop) ;; *) return 1 ;; esac

    state="$settings/knxcurrentradio$amp$channel.txt"
    legacy_state="$settings/knxcurrentradio$amp.txt"
    if [[ -s $state ]]; then
        current=$(<"$state")
    elif [[ -s $legacy_state ]]; then
        current=$(<"$legacy_state")
    fi

    # Pick from the actual list, including backups with gaps or a removed current station.
    while IFS='|' read -r _ id name url || [[ -n $url ]]; do
        url=${url%$'\r'}
        [[ $id =~ ^[0-9]+$ && -n $url ]] || continue
        urls[$id]=$url
        names[$id]=$name
        [[ -n $first ]] || first=$id
        if [[ -n $found && -z $next ]]; then next=$id; fi
        if [[ $id == "$current" ]]; then found=1; fi
    done < "$settings/knxradios.txt"
    [[ -n $first ]] || return 1
    if [[ $mode == play ]]; then
        current=${next:-$first}
    elif [[ -z $found ]]; then
        current=$first
    fi

    # The LMS CLI decodes each argument once. Preserve percent escapes already in a stream URL.
    station_url=${urls[$current]//%/%25}
    station_url=${station_url// /%20}
    reply=$(lms_request "$mac playlist play $station_url") || return 1
    local action argument
    read -r player command action argument <<< "$reply"
    player=${player,,}
    [[ ${player//%3a/:} == "${mac,,}" && $command == playlist && $action == play && -n $argument ]] || return 1
    printf '%s\n' "$current" > "$state" || return 1
    if [[ $mode == play || $announce_on_start == 1 ]]; then
        curl --get --data-urlencode "text=${names[$current]}" \
            --data "speed=-3&vol_$amp=$vol&vol_all=0&vol_back=0&noqueue" \
            'http://localhost/api/tts.php' </dev/null >/dev/null 2>&1 &
    fi
}

dispatch_command() {
    local command=$1 switch=$2 mac direction
    case $command in
        00:00:00:*) lms_request "$command" >/dev/null ;;
        voltrigger\ *)
            read -r _ mac direction <<< "$command"
            if [[ $switch == 1 ]]; then start_ramp "$mac" "$direction"; else stop_ramp "$mac"; fi
            ;;
        '') ;;
        *) curl -- "$command" </dev/null >/dev/null 2>&1 & ;;
    esac
}

echo "-----------------------------------" >> /var/log/knxlistener
sd=$(date)
echo "[$sd] started knxlistener" >> /var/log/knxlistener
# Status for this knxd session only. /run is RAM-backed on the Pi.
knx_invocation=$(systemctl show knxd.service -p InvocationID --value)
last_telegram_second=
telegram_marker=/run/innotune-knx-last-telegram
if [[ $knx_invocation =~ ^[0-9a-f]{32}$ ]]; then
    install -m 0644 /dev/null "$telegram_marker"
fi
group_frame='^(Read|Write|Response|Unknown APDU) from [0-9]+\.[0-9]+\.[0-9]+ to [0-9]+/[0-9]+/[0-9]+(:|$)'
while IFS= read -r line; do
    line=${line%$'\r'}
    telegram_second=$EPOCHSECONDS
    if [[ $knx_invocation =~ ^[0-9a-f]{32}$ && $line =~ $group_frame && $last_telegram_second != "$telegram_second" ]]; then
        printf '%s %s\n' "$knx_invocation" "$telegram_second" > "$telegram_marker"
        last_telegram_second=$telegram_second
    fi

    read -r operation _ source _ address hex second_byte extra <<< "$line"
    [[ $operation == Write && $address =~ ^[0-9]+/[0-9]+/[0-9]+:$ && $hex =~ ^[[:xdigit:]]{2}$ ]] || continue
    addr=${address%:}
    query=$(grep -m1 "^$addr|" "$settings/knxcmd.txt") || continue
    IFS='|' read -ra data <<< "${query%$'\r'}"
    printf '[%s] received: %s\n' "$(date)" "$line" >> /var/log/knxlistener

    case ${data[1]} in
        0)
            [[ -z $second_byte && ( $hex == 00 || $hex == 01 ) ]] || continue
            if [[ $hex == 01 && ${data[4]} == true && ${data[2]} == 00:00:00:* ]]; then
                play_radio "${data[2]%% *}" "${data[5]}" "${data[6]}" 1
            elif [[ $hex == 01 ]]; then
                dispatch_command "${data[2]}" 1
            else
                dispatch_command "${data[3]}" 0
            fi
            ;;
        1)
            [[ -z $extra && ( -z $second_byte || $second_byte =~ ^[[:xdigit:]]{2}$ ) ]] || continue
            value=$(/var/www/knxhexconverter.sh "$hex$second_byte") || continue
            cmd=${data[2]/<v>/$value}
            dispatch_command "$cmd" 1
            ;;
        2)
            [[ -z $second_byte ]] || continue
            case ${data[2]} in
                1)
                    if [[ $hex == 01 ]]; then
                        play_radio "${data[3]}" "${data[4]}" "${data[5]}" 0
                    elif [[ $hex == 00 ]]; then
                        lms_request "${data[3]} power 0" >/dev/null
                    fi
                    ;;
                2) dim_volume "${data[3]}" "$((16#$hex))" ;;
            esac
            ;;
    esac
    if [[ $? != 0 ]]; then
        printf '[%s] dispatch failed for %s\n' "$(date)" "$addr" >> /var/log/knxlistener
    fi
done

sd=$(date)
echo "[$sd] knxlistener exited" >> /var/log/knxlistener
