#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                              knxeditcmd.sh                                 ##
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
## This script deletes, edits or adds new knx commands to the list of cmds.   ##
##                                                                            ##
##                                 Parameter                                  ##
## $1 action (0 = delete, 1 = add/edit)                                       ##
## $2 old entry                                                               ##
## $3 new entry                                                               ##
##                                                                            ##
##                                 References                                 ##
## /var/www/sudoscript.sh                                                     ##
##                                                                            ##
################################################################################
################################################################################

exec /usr/bin/python3 -I /var/www/innotune_knx.py commands "$@"
