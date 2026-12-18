#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                              sudoscript.sh                                 ##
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
## This script is specially for executing scripts with sudo permission from   ##
## the php/web context. This acts like a interface between php and bash.      ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 action                                                                  ##                                                                  ##
## $2-$X optional params, depending on action                                 ##                                                               ##
##                                                                            ##
##                                 References                                 ##
## Mostly excecuted by php files like the helper.php                          ##
## /var/www/set_player.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

case "$1" in
     store_settings) exec /usr/bin/python3 -I /var/www/innotune_backup.py export;;
     restore_settings) exec /usr/bin/python3 -I /var/www/innotune_backup.py restore "${@:2}";;
     updaterunning) casound=$(ps ax | grep "create_asound.sh" | grep -v grep | wc -l)
                    rmpa=$(ps ax | grep "sudoscript.sh removepa" | grep -v grep | wc -l)
                    echo "$((casound + rmpa))";;
     set_linein) /var/www/set_linein.sh "$2" "$3" "$4" "$5";;
     setplayer) /etc/init.d/setplayer restart;;
     shnet) exec /var/www/show_network.sh "$2";;
     setwlan) /var/www/setwlan.sh "$2" "$3" "$4";;
     setnet) exec /var/www/set_network.sh "$2";;
     testwlan) /var/www/testwlan.sh "$2" "$3";;
     listwifi) exec /var/www/listwifis.sh "${2-}";;
     wlanform_test) exec /var/www/testwlan.sh --stdin-json;;
     wlanform_save) exec /var/www/setwlan.sh --stdin-json;;
     create_asound) /var/www/create_asound.sh;;
     show_vol_equal) /var/www/show_vol_equal.sh "$2" "$3" ;;
     showsoundcard) /var/www/show_soundcard.sh "$2";;
     resetudev) exec /var/www/reset_udevrule.sh;;
     set_vol) /var/www/set_vol.sh "$2" "$3" "$4";;
     show_eq) /var/www/show_eq_settings.sh "$2";;
     reset_eq) exec /usr/bin/python3 -I /usr/local/lib/innotune/equalizer.py reset "${2-}";;
     set_eq) /var/www/set_eq_settings.sh "$2" "$3" "$4";;
     mpdvolplay) killall mpdvolplay
                 /var/www/src/mpdvolplay "$2";;
     mpdstop) mpc stop
              mpc repeat off;;
     mpdrepeat) mpc repeat on;;
     reboot) reboot;;
     reset_lms) touch /run/innotune-lms-stopped || exit 1
                update-rc.d logitechmediaserver remove
                /etc/init.d/logitechmediaserver stop
                kill $(ps cax | grep squeezeboxserve | awk '{print $1}')
                rm /opt/server.prefs
                rm /var/lib/squeezeboxserver/prefs/server.prefs;;
     stop_lms) touch /run/innotune-lms-stopped || exit 1
               update-rc.d logitechmediaserver remove
               /etc/init.d/logitechmediaserver stop
               kill $(ps cax | grep squeezeboxserve | awk '{print $1}')
               echo "saving server.prefs"
               cp /var/lib/squeezeboxserver/prefs/server.prefs /opt/server.prefs
               sync;;
     start_lms) rm -f /run/innotune-lms-stopped
                /etc/init.d/logitechmediaserver start;;
     start_sendudp) /etc/init.d/sendUDP start & update-rc.d sendUDP defaults;;
     stop_sendudp) /etc/init.d/sendUDP stop & update-rc.d sendUDP remove;;
     password) echo admin:"$(cat /opt/innotune/settings/web_settings.txt | head -n1  | tail -n1)">/opt/innotune/settings/password.txt
               sed -i 's/server.port =.*$/server.port = '$(cat /opt/innotune/settings/web_settings.txt | head -n2  | tail -n1)'/' /etc/lighttpd/lighttpd.conf
               /etc/init.d/lighttpd restart && /usr/bin/python3 /usr/local/lib/innotune/mobile_compat.py --sync-web-port;;
     sendmail) /var/www/sendmail.sh "$2" "$3" > /var/www/return_values/sendmail.txt;;
     ttsvolplay) exec /var/www/src/ttsvolplay "${@:2}";;
     tts_master) exec /var/www/src/ttsvolplay --master "$2";;
     usbmount) sudo sed -i 's/^\(ENABLED\).*/\1'="$2"'/'  /etc/usbmount/usbmount.conf;;
     get_fdisk_list) sudo fdisk --list | grep /dev/;;
     umount_drive) sudo umount "$2";;
     networkmount) echo $(/var/www/mountnetwork.sh "$2" "$3" "$4" "$5" "$6");;
     removenetworkmount) /var/www/unmountnetwork.sh "$2" "$3" "$4" "$5";;
     itunesmount) sudo /var/www/itunesmnt.sh "$2" "$3" "$4";;
     itunesrefresh) sudo /var/www/itunesrefresh.sh;;
     itunesunmount) sudo /var/www/itunesumnt.sh;;
     checkpa) out=$(ps cax | grep pulseaudio | wc -l)
              out2=$(dpkg-query -W -f='${Status}\n' pulseaudio | cut -d ' ' -f 3)
              echo "$out;$out2";;
     logports) killall tcpdump
               sudo /var/www/logports.sh "$2" &> /dev/null;;
     checklogports) out=$(sudo ps cax | grep tcpdump | wc -l)
                    echo "$out";;
     removepa) sudo apt-get -y purge pulseaudio;;
     addradio) sudo /var/www/radiohistory.sh "$2" "$3";;
     reset) OUTPUT=$(/var/www/reset.sh "$2")
            echo "$OUTPUT";;
     knxconnection-get) exec /usr/bin/python3 -I /var/www/innotune_knx.py get;;
     knxconnection-save) exec /usr/bin/python3 -I /var/www/innotune_knx.py save;;
     getknx) settings=$(cut -d ';' -f 1,2 /opt/innotune/settings/knx.txt)
             running=$(cat /opt/innotune/settings/knxrun.txt)
             current=$(ps cax | grep knx | wc -l)
             interfaces=$(lsusb -v | grep -E '\<(Bus|iProduct)' 2>/dev/null | grep KNX | wc -l)
             echo "$settings;$running;$current;$interfaces";;
     runknx) case "${2-}" in
                 0|1) exec /var/www/knxrun.sh "$2" </dev/null >/dev/null 2>&1;;
                 *) exit 2;;
             esac;;
     setknx) exec /usr/bin/python3 -I /var/www/innotune_knx.py legacy "$3" "$2";;
     setknxcmd) exec /var/www/knxeditcmd.sh "1" "$2" "$3";;
     deleteknxemptyaddr) exec /var/www/knxeditcmd.sh clean;;
     deleteknxcmd) exec /var/www/knxeditcmd.sh "0" "$2";;
     deleteknxradio) exec /var/www/knxeditradio.sh "0" "$2";;
     saveknxradio) exec /var/www/knxeditradio.sh "1" "$2" "$3";;
     addknxradio) exec /var/www/knxeditradio.sh "2" "$2";;
     resetknxradios) exec /var/www/knxeditradio.sh reset;;
     saveKnxCallback) sed -i "/$2/d" /opt/innotune/settings/knxcallbacks
                      echo "$2|$3|$4" >> /opt/innotune/settings/knxcallbacks;;
     clearKnxCallback) sed -i "/$2/d" /opt/innotune/settings/knxcallbacks;;
     deleteGeneratedTTS) sudo rm -r /media/Soundfiles/tts/*
                         sudo mpc update;;
     fanoperation|fanstate) exec /usr/bin/python3 /usr/local/lib/innotune/rack.py "$1" "${2-}";;
     muteoperation) options=$(cat "/opt/innotune/settings/gpio/mute/state$2")
                    IFS=';' read -ra data <<< "$options"
                    printf "$3;${data[1]}" > "/opt/innotune/settings/gpio/mute/state$2"
                    /var/www/mutereg.sh "$2";;
     mutestate) options=$(cat "/opt/innotune/settings/gpio/mute/state$2")
                IFS=';' read -ra data <<< "$options"
                printf "${data[0]};$3" > "/opt/innotune/settings/gpio/mute/state$2"
                /var/www/mutereg.sh "$2";;
    lmswa)
      exec 9>/run/innotune-playlist-monitor.lock || exit 1
      flock -x 9 || exit 1
      settings=/opt/innotune/settings/lmswa.txt
      unit=innotune-playlist-monitor.service
      saved=$(head -n1 "$settings" 2>/dev/null)
      case "$2" in
          0|1) state=$2 ;;
          sync) state=0; [[ $saved == 1 ]] && state=1 ;;
          *) exit 2 ;;
      esac

      if [[ $state == 1 ]]; then
          if ! systemctl is-active --quiet "$unit"; then
              # Retire a parser started by the previous netcat pipeline.
              killall lmslistener.sh 2>/dev/null || true
              # A stopped transient unit can still be loaded until systemd collects it.
              if [[ $(systemctl show "$unit" -p LoadState --value) != loaded ]] || ! systemctl start "$unit"; then
                  systemd-run --quiet --collect --unit="$unit" --service-type=notify \
                      --property=Restart=on-failure --property=RestartSec=2 --property=TimeoutStopSec=3 \
                      --property=StandardOutput=null /usr/bin/python3 -I /var/www/innotune_knx_events.py \
                      --playlist-monitor || exit 1
              fi
          fi
      else
          if [[ $(systemctl show "$unit" -p LoadState --value) == loaded ]]; then
              systemctl stop "$unit" || exit 1
          fi
          killall lmslistener.sh 2>/dev/null || true
      fi
      if [[ $2 != sync && $saved != "$state" ]]; then
          printf '%s' "$state" > "$settings" || exit 1
      fi
    ;;
    knxjournal_latest) journalctl -uknxd -n 15;;
    knxjournal_since) journalctl -uknxd --since="$2";;
    journal_size) journalctl --disk-usage;;
    journal_vacuum)
                echo "before: "
                journalctl --disk-usage
                journalctl --vacuum-size="$2"
                echo "after: "
                journalctl --disk-usage;;
    journal_boots) journalctl --list-boots;;
    *) echo "ERROR: invalid parameter: $1 (for $0)"; exit 1 ;;
esac

exit 0
