#!/bin/bash

################################################################################
################################################################################
##                                                                            ##
##                              ping_check.sh                                 ##
##                                                                            ##
## Directory:   /var/www/                                                     ##
## Created  :   17.03.2020                                                    ##
## Edited   :   28.07.2020                                                    ##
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
## This script checks if the board can ping 8.8.8.8 (google server) with a    ##
## short deadline to avoid occupying a PHP worker during outages.              ##
## 0 = success                                                                ##
## 1 = failure                                                                ##
##                                                                            ##
##                                 References                                 ##
##                                                                            ##
################################################################################
################################################################################

timeout 4 ping -n -q -c4 -i 0.5 -W1 8.8.8.8 &>/dev/null ; echo $?
