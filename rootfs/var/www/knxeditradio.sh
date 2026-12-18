#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                             knxeditradio.sh                                ##
##                                                                            ##
## Directory:   /var/www/                                                     ##
## Created  :   19.04.2019                                                    ##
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
## This script adds, updates or deletes radio entries from the knx radio list ##
## file.                                                                      ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 action (0 = delete, 1 = edit, 2 = add)                                  ##
## $2 old line number ($1 = 0 or 1), new entry ($1 = 2)                       ##
## $3 updated entry ($1 = 1)                                                  ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

exec /usr/bin/python3 -I /var/www/innotune_knx.py radios "$@"
