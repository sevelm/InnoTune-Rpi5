/*******************************************************************************
 *                                  INFO
 *
 * Filename :    controller.js
 * Directory:    /var/www/InnoControl/scripts/
 * Created  :    24.07.2017 (initial git commit)
 * Edited   :    29.07.2020
 * Company  :    InnoTune elektrotechnik Severin Elmecker
 * Email    :    office@innotune.at
 * Website  :    https://innotune.at/
 * Git      :    https://github.com/sevelm/InnoTune/
 * Authors  :    Alexander Elmecker
 *               Julian Hoerbst
 *
 *                              DESCRIPTION
 *
 *  This script contains the angular controller and is the main js script for
 *  the InnoControl webinterface.
 *  This contains all data variables and functions.
 *
 ******************************************************************************/

var ctrl = app.controller("InnoController", function ($scope, $http, $mdDialog, $mdToast, $interval, $location) {
    var octet = '(?:25[0-5]|2[0-4][0-9]|1[0-9]{2}|[1-9]?[0-9])';
    $scope.ipPattern = new RegExp('^(?:' + octet + '\\.){3}' + octet + '$');
    $scope.macPattern = /^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$/;
    $scope.mntDir = /^[a-zA-Z0-9_-]*$/;
    $scope.urlPattern = /^[^\\]*$/;
    $scope.passwordPattern = /^[a-zA-Z0-9!"§%\/()=ß?'*]*$/;
    $scope.admin = "admin";
    $scope.internetLost = false;
    $scope.network = {};
    $scope.connectionTest = {};
    $scope.settings = {
        password: ''
    };
    $scope.rssvoice = {};
    $scope.rssvoice.languages = ["de-de","en-us","fr-fr","it-it","pl-pl"];
    $scope.rssvoice.vol_dev = [];
    $scope.playlists = [];
    $scope.playlists.vol_dev = [];
    $scope.devices = [];
    $scope.deviceOnlineCount = 0;
    $scope.devicestmp = [];
    $scope.uploadfile = undefined;
    $scope.sysinfo = {};
    $scope.networkmount = {};
    $scope.netfs = [];
    $scope.netdirs = ["net0","net1","net2","net3","net4"];
    $scope.LineInSelection = [];
    $scope.resetcb = {
        usb: false,
        network: false,
        playlists: false
    };
    $scope.shairinstances = 0;
    $scope.editMacs = false;
    $scope.ituneslib = {};
    $scope.lmsstate = "ok";
    $scope.invalidEqZones = [];
    $scope.eqResets = {};
    var eqStatusRequest = 0;
    var eqReadVersion = {};
    $scope.collapseLL = false;

    $scope.knxcmds = [];
    $scope.knxradios = [];
    $scope.knxprocess = {
        knxd: 0,
        listener: 0,
        callback: 0
    }
    $scope.radioAdd = {
        name: '',
        url: ''
    };
    $scope.knxcmd = {
        group: '',
        type: 0,
        cmd: '',
        cmdoff: '',
        dimmertype: 1,
        changed: false,
        next: false
    };
    $scope.knx = {};
    $scope.knxForm = {loaded: false, busy: false, changed: false, interfaces: []};
    $scope.knxDiscovery = {busy: false, searched: false, devices: []};
    $scope.knxDiag = {busy: false, data: null};
    $scope.knxModes = {usb: 'USB', routing: 'KNX/IP-Routing', tunnel: 'KNX/IP-Tunneling'};
    $scope.knxServiceStates = {active: 'Läuft', inactive: 'Gestoppt', failed: 'Fehler',
        activating: 'Startet', deactivating: 'Stoppt', reloading: 'Lädt neu'};
    $scope.knxUsb = {devices: [], models: [], busy: false, loaded: false, error: ''};
    $scope.knxinstalled = false;
    $scope.knxversion = "";
    $scope.knxAddressPattern = /^(?:[0-9]|1[0-5])\.(?:[0-9]|1[0-5])\.(?:[0-9]|[1-9][0-9]|1[0-9]{2}|2[0-4][0-9]|25[0-5])$/;
    $scope.knxGroupPattern = /^(?:[0-9]{1,3}\/){2}[0-9]{1,3}$/;
    $scope.updatestatus = '';

    $scope.systemCoding = -2;
    $scope.systemType = 'Konnte nicht ausgelesen werden.';
    $scope.fanOptions = {
        typeValue: -1,
        type: '',
        stateValue: -1,
        state: '',
        manualOperation: 0,
        newStateValue: -1
    };
    $scope.tempSensor = {
        online: 0,
        temperature: -1,
        humidity: -1
    }
    $scope.mount_info = "";
    $scope.fdisk_info = "";
    $scope.mount_dropdown = [];
    $scope.mount_dropdown_selection = {};

    $scope.unmountDrive = function() {
        if ($scope.mount_dropdown_selection.path !== undefined &&
            $scope.mount_dropdown_selection.path !== null &&
            $scope.mount_dropdown_selection.path !== "") {
                $http.get('api/helper.php?umount_drive&path=' +
                    $scope.mount_dropdown_selection.path)
                    .success(function () {
                        $scope.getMountInfo();
                    });
            }
    };

    $scope.getMountDropDown = function() {
        $scope.mount_dropdown = [];
        $scope.mount_dropdown_selection = {};
        $http.get('api/helper.php?get_mount_list_dropdown')
            .success(function (csv) {
                if (csv !== null && csv !== undefined) {
                    var lines = csv.split('\n');
                    lines.forEach(function (element) {
                        if (element.includes(";")) {
                            var data = element.split(";");
                            if (data[1] !== "[EFI]") {
                                $scope.mount_dropdown.push(
                                    {
                                        path: data[0],
                                        name: data[1]
                                    });
                            }
                        }
                    });
                }
            });
    }

    $scope.getMountInfo = function() {
        $http.get('api/helper.php?get_mount_list')
            .success(function (data) {
                if (data !== null && data !== undefined) {
                    $scope.mount_info = data;
                }
            });
        $http.get('api/helper.php?get_fdisk_list')
            .success(function (data) {
                if (data !== null && data !== undefined) {
                    $scope.fdisk_info = data;
                }
            });
        $scope.getMountDropDown();
    }

    $scope.checkInternetConnection = function() {
        $http.get('api/helper.php?ping')
            .success(function (data) {
                if (data !== '') {
                    $scope.internetLost = data != '0';
                } else {
                    $scope.internetLost = true;
                }
            })
    };

    $scope.readSystemStates = function() {
        $http.get('api/helper.php?readSystemCoding')
              .success(function (data) {
                  if (data !== '') {
                      $scope.systemCoding = parseInt(data);
                      if ($scope.systemCoding === 0) {
                          $scope.systemType = 'InnoServer';
                      } else if ($scope.systemCoding === 1) {
                          $scope.systemType = 'InnoRack V1';
                      } else if ($scope.systemCoding >= 2) {
                          $scope.systemType = 'InnoRack V2';
                      }
                  } else {
                      $scope.systemCoding = -2;
                      $scope.systemType = 'Konnte nicht ausgelesen werden.';
                  }
                  $scope.readFanOptions();
                  $scope.readTemperatureSensor();
              });
    };

    $scope.readTemperatureSensor = function() {
        $http.get('api/helper.php?getSensorData')
              .success(function (csv) {
                  if (csv !== '') {
                      var data = csv.split(';');
                      if (data.length == 3) {
                          $scope.tempSensor.online = parseInt(data[0]);
                          $scope.tempSensor.temperature = parseInt(data[1]);
                          $scope.tempSensor.humidity = parseInt(data[2]);
                      } else {
                          $scope.tempSensor = {
                              online: 0,
                              temperature: -1,
                              humidity: -1
                          }
                      }
                  } else {
                      $scope.tempSensor = {
                          online: 0,
                          temperature: -1,
                          humidity: -1
                      }
                  }
              });
    }

    function applyFanOptions(csv) {
        var data = csv.split(';');
        if (data.length !== 3) {
            return;
        }
        var options = $scope.fanOptions;
        options.manualOperation = Number(data[0]);
        options.typeValue = Number(data[1]);
        options.stateValue = Number(data[2]);
        options.newStateValue = options.stateValue;
        options.type = options.typeValue === 0 ? 'Relais' : 'PWM';
        options.state = options.typeValue === 0
            ? (options.stateValue ? 'Lüfter eingeschaltet' : 'Lüfter ausgeschaltet')
            : 'Lüfter läuft auf ' + (options.stateValue * 10) + ' %';
    }

    $scope.readFanOptions = function() {
        if ($scope.fanPending) {
            return;
        }
        $http.get('api/helper.php?readFanOptions', { cache: false })
            .success(function (csv) {
                if (!$scope.fanPending) {
                    applyFanOptions(csv);
                }
            });
    };

    function updateFan(query, value, apply) {
        if ($scope.fanPending) {
            return;
        }
        $scope.fanPending = true;
        $scope.fanFeedback = '';
        $http.get('api/helper.php?' + query + value + '&_=' + Date.now(), { cache: false })
            .success(function (data) {
                $scope.fanPending = false;
                apply(data);
            })
            .error(function () {
                $scope.fanPending = false;
                $scope.fanFeedback = 'Der Lüfterdienst hat die Änderung nicht bestätigt.';
                $scope.readFanOptions();
            });
    }

    $scope.setFanOperation = function() {
        updateFan('setFanOperation&op=', $scope.fanOptions.manualOperation, applyFanOptions);
    };

    $scope.setFanState = function() {
        updateFan('setFanState&state=', $scope.fanOptions.newStateValue, applyFanOptions);
    };

    $scope.getAllMuteStates = function() {
        for (var i = 0; i < $scope.devices.length; i++) {
            var device = $scope.devices[i];
            if (device.betrieb != 'deaktiviert'
                    && device.betrieb != 'nichtverbunden') {
                $scope.getMuteState(device);
            }
        }
    };

    $scope.getMuteState = function(device) {
        console.log('get mute');
        $http.get('api/helper.php?getMuteState&id=' + $scope.formatId(device.id))
              .success(function (csv) {
                  var data = csv.split(';');
                  for (var i = 0; i < $scope.devices.length; i++) {
                      if ($scope.devices[i].id == device.id) {
                          $scope.devices[i].manualOperation = parseInt(data[0]);
                          $scope.devices[i].isMuted = parseInt(data[1]);
                      }
                  }
              });
    };

    $scope.setMuteOperation = function(device) {
        console.log('mute operation');
        $http.get('api/helper.php?setMuteOperation&id=' + $scope.formatId(device.id)
                    + '&op=' + device.manualOperation)
              .success(function () {
              });
    };

    $scope.setMuteState = function(device) {
        console.log('mute state');
        $http.get('api/helper.php?setMuteState&id=' + $scope.formatId(device.id)
                    + '&state=' + device.isMuted)
              .success(function () {
              });
    };

    $scope.getKnxCallbacks = function() {
        $http.get('api/helper.php?getKnxCallbacks')
            .success(function (csv) {
                var lines = csv.split('\n');
                lines.forEach(function (element) {
                    if (element.includes("|")) {
                        var data = element.split("|");
                        for(var i = 0; i < $scope.devices.length; i++) {
                            if ($scope.devices[i].betrieb == 'normalbetrieb') {
                                if (data[0] == $scope.devices[i].mac) {
                                    $scope.devices[i].knx.gpstatus = data[1];
                                    $scope.devices[i].knx.gpvolume = data[2];
                                }
                            } else if ($scope.devices[i].betrieb == 'geteilterbetrieb') {
                                if (data[0] == $scope.devices[i].macL) {
                                    $scope.devices[i].knx.gpstatusL = data[1];
                                    $scope.devices[i].knx.gpvolumeL = data[2];
                                } else if (data[0] == $scope.devices[i].macR) {
                                    $scope.devices[i].knx.gpstatusR = data[1];
                                    $scope.devices[i].knx.gpvolumeR = data[2];
                                }
                            }
                        }
                    }
                });
            });
    };

    $scope.saveKnxCallback = function(mac, status, volume) {
        $http.get('api/helper.php?saveKnxCallback&mac=' + mac +
                    '&status=' + status + '&volume=' + volume)
            .success(function () {
                $scope.getKnxCallbacks();
            });
    };

    $scope.clearKnxCallback = function(mac) {
        $http.get('api/helper.php?clearKnxCallback&mac=' + mac)
            .success(function () {
                $scope.getKnxCallbacks();
            });
    };

    function knxSettingsReceived(data) {
        if (!data || !data.settings || ['1', '2', '3'].indexOf(data.settings.type) < 0 ||
                !Array.isArray(data.interfaces)) return false;
        $scope.knx = data.settings;
        $scope.knxForm.interfaces = data.interfaces;
        $scope.knxForm.running = data.running;
        $scope.knxForm.loaded = true;
        $scope.knxForm.changed = false;
        return true;
    }

    $scope.editKnxConnection = function () {
        $scope.knxForm.changed = true;
        $scope.knxForm.message = '';
        $scope.knxForm.error = '';
    };

    $scope.saveKnxSettings = function(valid) {
        var state = $scope.knxForm, draft = $scope.knx;
        if (!valid || !state.loaded || state.busy || !state.changed) return;
        var settings = {type: draft.type, address: draft.address};
        if (draft.type !== '1') settings.port = draft.port;
        if (draft.type === '2') {
            settings.multicast = draft.multicast;
            settings.interface = draft.interface;
        } else if (draft.type === '3') {
            settings.gateway = draft.gateway;
            settings.nat = draft.nat;
        }
        state.busy = true;
        state.error = '';
        state.message = '';
        $http.post('api/knx_connection.php', settings, {headers: {'X-InnoTune-Action': 'knx-connection'}})
            .then(function (response) {
                if (knxSettingsReceived(response.data)) {
                    state.message = 'Gespeichert. Mit „Start“ wird die gespeicherte Verbindung verwendet.';
                } else {
                    state.error = 'Die gespeicherte Verbindung konnte nicht bestätigt werden.';
                }
            }, function (response) {
                state.error = response.data && response.data.error || 'Speichern fehlgeschlagen.';
            }).finally(function () { state.busy = false; });
    };

    $scope.saveKnxCmd = function() {
        if ($scope.knxcmd.group !== undefined && $scope.knxcmd.group !== null &&
            $scope.knxcmd.group !== '') {
            if ($scope.knxcmd.type === '1' || $scope.knxcmd.type === '2') {
                $scope.knxcmd.cmdoff = '';
            }
            var ampId = '';
            var geteilt = '';
            $scope.devices.forEach(function(device) {
                if (device.mac !== undefined) {
                    if ($scope.knxcmd.cmd.includes(device.mac)) {
                        ampId = device.id;
                        geteilt = 0;
                        console.log(ampId + ', ' + geteilt);
                    }
                } else if (device.macL !== undefined) {
                    if ($scope.knxcmd.cmd.includes(device.macL)) {
                        ampId = device.id;
                        geteilt = 1;
                        console.log(ampId + ', ' + geteilt);
                    } else if ($scope.knxcmd.cmd.includes(device.macR)) {
                        ampId = device.id;
                        geteilt = 2;
                        console.log(ampId + ', ' + geteilt);
                    }
                }
            });
            $http.get('api/helper.php?setknxcmd&group=' + $scope.knxcmd.group +
                        '&type=' + $scope.knxcmd.type +
                        '&cmd=' + encodeURIComponent($scope.knxcmd.cmd) +
                        '&cmdoff=' + encodeURIComponent($scope.knxcmd.cmdoff) +
                        '&dimmertype=' + $scope.knxcmd.dimmertype +
                        '&amp=' + ampId +
                        '&geteilt=' + geteilt +
                        '&next=' + $scope.knxcmd.next)
                  .success(function () {
                      $scope.knxcmd = {
                          group: '',
                          type: 0,
                          cmd: '',
                          cmdoff: '',
                          dimmertype: 1,
                          changed: false,
                          next: false
                      };
                      $scope.getKnxCmds();
                  });
        }
    };

    $scope.resetKnxCmd = function() {
        $scope.knxcmd = {
            group: '',
            type: 0,
            cmd: '',
            cmdoff: '',
            dimmertype: 1,
            changed: false,
            next: false
        };
    };

    $scope.editKnxCmd = function(cmd) {
        $scope.knxcmd = {
            group: cmd.group,
            type: cmd.type,
            cmd: cmd.cmd,
            cmdoff: cmd.cmdoff,
            dimmertype: cmd.dimmertype,
            changed: false,
            next: cmd.next
        };
    };

    $scope.deleteKnxCmd = function(cmd) {
        $http.get('api/helper.php?deleteknxcmd&group=' + cmd.group)
              .success(function () {
                $scope.getKnxCmds();
              });
    };

    $scope.deleteKnxEmptyAddr = function () {
        $http.get('api/helper.php?deleteknxemptyaddr')
              .success(function () {
                $scope.getKnxCmds();
              });
    };

    $scope.getKnxSettings = function() {
        var state = $scope.knxForm;
        if (state.busy) return;
        state.busy = true;
        state.loaded = false;
        state.error = '';
        state.message = '';
        $scope.knxDiscovery = {busy: false, searched: false, devices: []};
        $http.get('api/knx_connection.php').then(function (response) {
            if (!knxSettingsReceived(response.data)) state.error = 'Ungültige KNX-Verbindungseinstellungen.';
        }, function (response) {
            state.error = response.data && response.data.error || 'KNX-Einstellungen konnten nicht geladen werden.';
        }).finally(function () { state.busy = false; });
        $scope.getKnxCmds();
        $scope.refreshKnxStatus();
    };

    $scope.refreshKnxStatus = function () {
        var status = $scope.knxDiag;
        if (status.busy) return;
        status.busy = true;
        status.error = '';
        $scope.getKnxProcess();
        $http.get('api/knx_status.php').then(function (response) {
            if (response.data && typeof response.data.service === 'string') {
                status.data = response.data;
            } else {
                status.data = null;
                status.error = 'Der KNX-Verbindungsstatus ist nicht verfügbar.';
            }
        }, function () {
            status.data = null;
            status.error = 'Der KNX-Verbindungsstatus ist nicht verfügbar.';
        }).finally(function () { status.busy = false; });
    };

    $scope.findKnxGateways = function () {
        var search = $scope.knxDiscovery;
        if (search.busy || $scope.knx.type === '1') return;
        search.busy = true;
        search.searched = false;
        search.devices = [];
        search.error = '';
        $http.post('api/knx_discover.php', {}, {headers: {'X-InnoTune-Action': 'knx-discover'}})
            .then(function (response) {
                if (response.data && Array.isArray(response.data.devices)) {
                    search.devices = response.data.devices;
                    search.searched = true;
                } else {
                    search.error = 'Die KNX/IP-Suche konnte nicht abgeschlossen werden.';
                }
            }, function (response) {
                search.error = response.data && response.data.error || 'Die KNX/IP-Suche ist fehlgeschlagen.';
            }).finally(function () { search.busy = false; });
    };

    $scope.knxGatewayFits = function (device) {
        return ($scope.knx.type === '2' && device.routing && !!device.multicast) ||
            ($scope.knx.type === '3' && device.tunneling && !!device.ip);
    };

    $scope.pickKnxGateway = function (device) {
        if (!$scope.knxGatewayFits(device) || $scope.knxForm.busy) return;
        if ($scope.knx.type === '2') {
            $scope.knx.multicast = device.multicast;
        } else {
            $scope.knx.gateway = device.ip;
            $scope.knx.port = device.port || 3671;
        }
        $scope.editKnxConnection();
    };

    function loadKnxUsb(request, fallback) {
        var state = $scope.knxUsb;
        state.busy = true;
        state.error = '';
        state.loaded = false;
        request.then(function (response) {
            var data = response.data;
            if (!data || !Array.isArray(data.devices) || !Array.isArray(data.models)) {
                state.error = fallback;
                return;
            }
            state.devices = data.devices;
            state.models = data.models;
            state.loaded = true;
        }, function (response) {
            state.error = response.data && response.data.error || fallback;
        }).finally(function () {
            state.busy = false;
        });
    }

    $scope.refreshKnxUsb = function () {
        if (!$scope.knxUsb.busy) {
            loadKnxUsb($http.get('api/knx_usb.php'), 'Die KNX-USB-Geräteliste konnte nicht geladen werden.');
        }
    };

    $scope.grantKnxUsb = function (device, event) {
        var confirm = $mdDialog.confirm()
            .title('USB-Modell für KNX freigeben?')
            .textContent(device.name + ' (' + device.vendor + ':' + device.product +
                ') dauerhaft für den KNX-Dienst freigeben.')
            .targetEvent(event)
            .ok('Freigeben')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            if ($scope.knxUsb.busy) return;
            var request = $http.post('api/knx_usb.php', {vendor: device.vendor, product: device.product},
                {headers: {'X-InnoTune-Action': 'knx-usb'}});
            loadKnxUsb(request, 'Die USB-Freigabe konnte nicht bestätigt werden. Bitte aktualisiere die Geräteliste.');
        });
    };

    $scope.getKnxCmds = function() {
        $http.get('api/helper.php?getknxcmds')
              .success(function (csv) {
                  var lines = csv.split('\n');
                  $scope.knxcmds = [];
                  lines.forEach(function (element) {
                    if (element.includes("|")) {
                      var data = element.split("|");
                      if (data[1] !== '2') {
                          var next = false;
                          if (data.length >= 5) {
                              next = data[4] == 'true';
                          }
                          $scope.knxcmds.push({
                              group: data[0],
                              type: data[1],
                              cmd: data[2],
                              cmdoff: data[3],
                              dimmertype: 1,
                              next: next
                            });
                      } else {
                          $scope.knxcmds.push({
                              group: data[0],
                              type: data[1],
                              cmd: data[3],
                              cmdoff: '',
                              dimmertype: data[2],
                              next: false
                            });
                      }
                    }
                  });
              });
    };

    function runKnx(start) {
        var state = $scope.knxForm;
        if (state.busy || !state.loaded || (start && state.changed)) return;
        state.busy = true;
        state.error = '';
        state.message = '';
        $http.post('api/knx_connection.php', {action: start ? 'start' : 'stop'},
            {headers: {'X-InnoTune-Action': 'knx-connection'}}).then(function (response) {
            if (response.data && typeof response.data.running === 'boolean') {
                state.running = response.data.running;
            } else {
                state.error = 'Die Ausführung des KNX-Schaltbefehls konnte nicht bestätigt werden.';
            }
        }, function (response) {
            state.error = response.data && response.data.error ||
                'KNX-Schaltbefehl fehlgeschlagen. Bitte den Verbindungsstatus prüfen.';
        }).finally(function () {
            state.busy = false;
            $scope.refreshKnxStatus();
        });
    }

    $scope.restartKnx = function () { runKnx(true); };
    $scope.stopKnx = function () { runKnx(false); };

    $scope.checkKnx = function() {
        $http.get('api/helper.php?checkknx')
              .success(function (data) {
                  console.log(data);
                  if (data == "1") {
                      $scope.knxinstalled = true;
                  } else {
                      $scope.knxinstalled = false;
                  }
              });
    };

    $scope.getKnxProcess = function() {
        $scope.knxprocess.loaded = false;
        $http.get('api/helper.php?getknxprocess')
              .success(function (data) {
                  if (typeof data !== 'string' || !/^\s*\d+\s*;\s*\d+\s*;\s*\d+\s*$/.test(data)) return;
                  var array = data.trim().split(";").map(Number);
                  $scope.knxprocess.loaded = true;
                  $scope.knxprocess.knxd = array[0];
                  $scope.knxprocess.listener = array[1];
                  $scope.knxprocess.callback = array[2];
              });
    };

    $scope.getKnxVersion = function() {
        $http.get('api/helper.php?knxversion')
              .success(function (data) {
                  $scope.knxversion = data;
              });
    };

    $scope.getKnxRadios = function() {
        $http.get('api/helper.php?getknxradios')
              .success(function (csv) {
                  var lines = csv.split('\n');
                  $scope.knxradios = [];
                  lines.forEach(function (element) {
                    if (element.includes("|")) {
                      var data = element.split("|");
                      $scope.knxradios.push({
                          id: data[1],
                          name: data[2],
                          url: data[3],
                          edit: 0,
                          editname: data[2],
                          editurl: data[3]
                        });
                    }
                  });
              });
    };

    $scope.deleteKnxRadio = function(radio) {
        $http.get('api/helper.php?deleteknxradio&id=' + radio.id)
              .success(function () {
                  $scope.getKnxRadios();
              });
    };

    $scope.saveKnxRadio = function(radio) {
        radio.name = radio.editname;
        radio.url = radio.editurl;
        radio.edit = 0;
        $http.get('api/helper.php?saveknxradio' +
                '&id=' + radio.id +
                '&name=' + encodeURIComponent(radio.name) +
                '&url=' + encodeURIComponent(radio.url))
            .success(function () {

            });
    };

    $scope.addKnxRadio = function() {
        $http.get('api/helper.php?addknxradio' +
                '&name=' + encodeURIComponent($scope.radioAdd.name) +
                '&url=' + encodeURIComponent($scope.radioAdd.url))
            .success(function () {
                $scope.radioAdd.name = '';
                $scope.radioAdd.url = '';
                $scope.getKnxRadios();
            });
    };

    $scope.resetKnxRadios = function() {
        $http.get('api/helper.php?resetknxradios')
            .success(function () {
                $scope.getKnxRadios();
            });
    };

    $scope.setCollapseLL = function() {
      $scope.collapseLL = !$scope.collapseLL;
    }

    $scope.checkLmsStatus = function() {
      $http.get('api/helper.php?check_lms')
          .success(function (data) {
              $scope.lmsstate = data;
          });
    };

    $scope.checkEqStatus = function () {
        var request = ++eqStatusRequest;
        $http.get('api/equalizer.php').then(function (response) {
            if (request !== eqStatusRequest) return;
            if (response.data && Array.isArray(response.data.invalid)) {
                $scope.invalidEqZones = response.data.invalid;
                $scope.eqStatusUnavailable = false;
            } else {
                $scope.eqStatusUnavailable = true;
            }
        }, function () {
            if (request === eqStatusRequest) $scope.eqStatusUnavailable = true;
        });
    };

    $scope.eqProfileInvalid = function (id) {
        return $scope.invalidEqZones.indexOf(String($scope.formatId(id))) !== -1;
    };

    $scope.eqZoneLabel = function (zone) {
        var label = 'InnoAmp ' + zone;
        for (var i = 0; i < $scope.devices.length; i++) {
            var device = $scope.devices[i];
            if (device.id !== Number(zone)) continue;
            var name = device.betrieb === 'geteilterbetrieb' ?
                [device.nameL, device.nameR].filter(Boolean).join(' / ') : device.name;
            if (name && name !== label) return label + ' (' + name + ')';
        }
        return label;
    };

    $scope.formatId = function (id) {
        if (id != 10) {
            id = '0' + id;
        }
        return id;
    };

    $scope.showLmsSwitch = function () {
        $http.get('api/helper.php?lms')
            .success(function (data) {
                if (data == "1") {
                    $scope.lmsCB = 1;
                } else {
                    $scope.lmsCB = 0;
                }
            });
    };

    $scope.changedLmsSwitch = function () {
        $scope.lmsCB = $scope.lmsCB == 1 ? 0 : 1;

        $http.get('api/helper.php?lms_save&value=' + $scope.lmsCB);
    };

    $scope.stop_lms = function () {
        document.getElementById("loadingsymbol2").style.display = "block";
        $http.get('api/helper.php?stop_lms');
        setTimeout(function() {
            location.reload();
        }, 5000);
    };

    $scope.start_lms = function () {
        document.getElementById("loadingsymbol2").style.display = "block";
        $http.get('api/helper.php?start_lms');
        setTimeout(function() {
            location.reload();
        }, 5000);
    };


    $scope.getLineInStatus = function () {
        for (let i = 0; i < $scope.devices.length; i++) {
            $http.get('api/helper.php?lineinstatus&dev=' + $scope.formatId($scope.devices[i].id))
                .success(function (data) {
                    if ($scope.devices[i] !== undefined) {
                        if(data.indexOf(";") >=0){
                            $scope.devices[i].lineinStatusre = data.substr(0,data.indexOf(";"));
                            $scope.devices[i].lineinStatusli = data.substr(data.indexOf(";")+1);
                        } else {
                            $scope.devices[i].lineinStatus = data;
                        }
                    }
                });
        }

    };
    $scope.checkLineInStatus = function (lineinStatus) {
        if (parseInt(lineinStatus) == parseInt($scope.formatId($scope.selectedDevice.id))) {
            console.log("Play von: " + parseInt($scope.formatId($scope.selectedDevice.id)) + ", Play auf: " + lineinStatus);
            return true;
        } else {
            return false;
        }
    };

    $scope.playlinein = function (idIN) {
        $scope.sortDevices();
        idIN = $scope.formatId(idIN);
        var idOUT = "";
        for (var i = 0; i < $scope.LineInSelection.length; i++) {
            if ($scope.LineInSelection[i].toString().indexOf("li") >= 0 || $scope.LineInSelection[i].toString().indexOf("re") >= 0) {
                var idOUT = $scope.formatId($scope.LineInSelection[i].toString().match(/\d+/)[0]);
                var lire = $scope.LineInSelection[i].toString().slice(-2);
                $http.get('api/helper.php?setlinein&card_in=' + idIN + '&card_out=' + idOUT + '&mode='+lire);
            } else {
                idOUT = $scope.formatId($scope.LineInSelection[i]);
                $http.get('api/helper.php?setlinein&card_in=' + idIN + '&card_out=' + idOUT);
            }
        }
        $interval($scope.getLineInStatus, 200, 1);
    };

    $scope.toggleSelection = function toggleSelection(id) {
        $scope.sortDevices();
        var idx = $scope.LineInSelection.indexOf(id);
        var isChecked = document.getElementById("checkbox" + id).checked;
        // Is currently selected
        if (isChecked !== undefined) {
            if (isChecked) {
                if (idx == -1) {
                    $scope.LineInSelection.push(id);
                }
            } else {
                if (idx > -1) {
                    $scope.LineInSelection.splice(idx, 1);
                }
            }
        } else {
            if (idx > -1) {
                $scope.LineInSelection.splice(idx, 1);
            }
            // Is newly selected
            else {
                $scope.LineInSelection.push(id);
            }
        }
    };

    $scope.stoplinein = function () {
        $scope.sortDevices();
        for (var i = 0; i < $scope.LineInSelection.length; i++) {
            var output = String($scope.LineInSelection[i]).replace(/^([1-9])(?=li$|re$|$)/, '0$1');
            $http.get('api/helper.php?setlinein&card_out=' + output);
        }
        $interval($scope.getLineInStatus, 200, 2);
    };

    $scope.muteAmp = function (id) {
        $scope.devices[id - 1].vol.linein = 0;
        $scope.devices[id - 1].vol.mpd = 0;
        $scope.devices[id - 1].vol.squeezebox = 0;
        $scope.devices[id - 1].vol.airplay = 0;

        $http.get('api/helper.php?vol_mute&dev=' + $scope.formatId($scope.selectedDevice.id));
    };

    $scope.invalidSubnet = function () {
        var subnet = $scope.network.subnet;
        if (!subnet || !$scope.ipPattern.test(subnet)) return false;
        var mask = subnet.split('.').reduce(function (n, byte) { return (n << 8) | Number(byte); }, 0);
        return (mask | (mask - 1)) !== -1;
    };

    $scope.duplicateDns = function () {
        var net = $scope.network;
        return !!net.dns1 && net.dns1 === net.dns2;
    };

    $scope.canSaveNetwork = function (form) {
        var net = $scope.network;
        if (!net.ready || net.saving || net.test == -1 || $scope.connectionTest.busy ||
            (net.wlan === '1' && !net.ssid)) return false;
        return net.dhcp === 'dhcp' || (form && form.$valid && !$scope.invalidSubnet() && !$scope.duplicateDns());
    };

    // Section USB-Mount
    $scope.onChangeUsbMount = function () {
        $scope.usbmount = $scope.usbmount == 1 ? 0 : 1;

        if ($scope.usbmount == 1) {
            $http.get('subpages/settings.php?start_usbmount');
        } else {
            $http.get('subpages/settings.php?stop_usbmount');
        }
    };

    $scope.showUSBSwitch = function () {
        $http.get('api/helper.php?get_usbmount')
            .success(function (data) {
                if (data == 1) {
                    $scope.usbmount = 1;
                } else {
                    $scope.usbmount = 0;
                }
            });
    };

    $scope.testWlan = function () {
        $scope.network.test = "-1";
        $scope.network.ipwlan = "";
        $http.post('api/helper.php?testwlan', {
            ssid: $scope.network.ssid || '',
            psk: $scope.network.psk || ''
        }).success(function (data) {
            $scope.network.test = data.success ? 1 : 0;
            $scope.network.ipwlan = data.success ? data.ip : '';
        }).error(function () {
            $scope.network.test = 0;
        });
    };

    $scope.setNetworkSettings = function (form) {
        if (!$scope.canSaveNetwork(form)) return;
        //noinspection JSUnresolvedFunction,JSValidateTypes
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Nach dem Speichern startet der Server neu und ist kurzzeitig nicht erreichbar.')
            .ariaLabel('Netzwerkeinstellungen speichern und Server neu starten')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            if (!$scope.canSaveNetwork(form)) return;
            $scope.network.saving = true;
            var values = {};
            angular.forEach(['dhcp', 'ip', 'subnet', 'gate', 'dns1', 'dns2', 'wlan', 'ssid', 'psk'], function (key) {
                var value = $scope.network[key];
                values[key] = value == null ? '' : String(value);
            });
            $http.post('api/helper.php?setnet', values)
                .success(function () {
                    location.href = "scripts/reboot.php?ip=" + encodeURIComponent(values.ip) + "&dhcp=" + encodeURIComponent(values.dhcp);
                }).error(function () {
                    $scope.network.saving = false;
                    $mdToast.show($mdToast.simple().textContent('Netzwerkeinstellungen konnten nicht übernommen werden.'));
                });

        }, function () {

        });
    };

    /**
     * Selects the device to show on the second card.
     * @param {number} id Sets the clicked device to the selecteddevice.
     */
    $scope.selectDevice = function (id) {
        if (id == null) {
            $scope.selectedDevice = null;
        } else {
            if ($location.path() === '/volumemixer') {
                $scope.getVolHttp(id);
            }
            //Equalizer
            if (!$scope.eqProfileInvalid(id)) {
                var readVersion = eqReadVersion[id];
                $http.get('api/helper.php?eq&dev=' + $scope.formatId(id)).success(function (data) {
                    if (readVersion !== eqReadVersion[id] || !/^\d{1,3};\d{1,3};\d{1,3}$/.test(data)) return;
                    var arr = data.split(";");
                    for (var i = 0; i < $scope.devices.length; i++) {
                        if ($scope.devices[i].id == id) {
                            $scope.devices[i].eq.low = Math.round(parseInt(arr[0]) / 10);
                            $scope.devices[i].eq.mid = Math.round(parseInt(arr[1]) / 10);
                            $scope.devices[i].eq.high = Math.round(parseInt(arr[2]) / 10);
                        }
                    }
                });
            }
            if ($location.path() === '/linein') {
                $scope.getLineInStatus();
            }

            for (var i = 0; i < $scope.devices.length; i++) {
                if ($scope.devices[i].id == id) {
                    $scope.selectedDevice = $scope.devices[i];
                }
            }
            $scope.selectDeviceDefaultValues();
        }
    };

    $scope.restoreDefault = function() {
      $scope.editMacs = false;
      var id = $scope.formatId($scope.selectedDevice.id);
      if ($scope.selectedDevice.betrieb == 'normalbetrieb') {
        $scope.selectedDevice.name = "InnoAmp " + id;
        $scope.selectedDevice.nameL = "";
        $scope.selectedDevice.nameR = "";
        $scope.selectedDevice.mac = "00:00:00:00:00:" + id;
        $scope.selectedDevice.macL = "";
        $scope.selectedDevice.macR = "";
      } else if ($scope.selectedDevice.betrieb == 'geteilterbetrieb') {
        $scope.selectedDevice.name = "";
        $scope.selectedDevice.nameL = "InnoAmp " + id + " Links";
        $scope.selectedDevice.nameR = "InnoAmp " + id + " Rechts";
        $scope.selectedDevice.mac = "";
        $scope.selectedDevice.macL = "00:00:00:00:01:" + id;
        $scope.selectedDevice.macR = "00:00:00:00:02:" + id;
      } else {
        $scope.selectedDevice.name = "";
        $scope.selectedDevice.nameL = "";
        $scope.selectedDevice.nameR = "";
        $scope.selectedDevice.mac = "";
        $scope.selectedDevice.macL = "";
        $scope.selectedDevice.macR = "";
      }
      $scope.selectedDevice.changed = true;
    };

    $scope.selectDeviceDefaultValues = function() {
      $scope.editMacs = false;
      if ($scope.selectedDevice != null) {
        var id = $scope.formatId($scope.selectedDevice.id);
        if ($scope.selectedDevice.betrieb == 'normalbetrieb') {
            if(!$scope.selectedDevice.name) {
              $scope.selectedDevice.name = "InnoAmp " + id;
              $scope.selectedDevice.changed = true;
            }
            if (!$scope.selectedDevice.mac) {
              $scope.selectedDevice.mac = "00:00:00:00:00:" + id;
              $scope.selectedDevice.changed = true;
            } else {
              if ($scope.selectedDevice.mac !== "00:00:00:00:00:" + id) {
                $scope.editMacs = true;
              }
            }
        } else if ($scope.selectedDevice.betrieb == 'geteilterbetrieb') {
            if(!$scope.selectedDevice.nameL) {
              $scope.selectedDevice.nameL = "InnoAmp " + id + " Links";
              $scope.selectedDevice.changed = true;
            }
            if(!$scope.selectedDevice.nameR) {
              $scope.selectedDevice.nameR = "InnoAmp " + id + " Rechts";
              $scope.selectedDevice.changed = true;
            }
            if (!$scope.selectedDevice.macL) {
              $scope.selectedDevice.macL = "00:00:00:00:01:" + id;
              $scope.selectedDevice.changed = true;
            } else {
              if ($scope.selectedDevice.macL !== "00:00:00:00:01:" + id) {
                $scope.editMacs = true;
              }
            }
            if (!$scope.selectedDevice.macR) {
              $scope.selectedDevice.macR = "00:00:00:00:02:" + id;
              $scope.selectedDevice.changed = true;
            } else {
              if ($scope.selectedDevice.macR !== "00:00:00:00:02:" + id) {
                $scope.editMacs = true;
              }
            }
        }
      }
    };

    $scope.getVolHttp = function (id) {
        $http.get('api/helper.php?vol&dev=' + $scope.formatId(id))
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0) {
                    for (var i = 0; i < $scope.devices.length; i++) {
                        if ($scope.devices[i].id == id) {
                            $scope.devices[i].vol.mpd = parseInt(arr[0]) / 10;
                            $scope.devices[i].vol.squeezebox = parseInt(arr[1]) / 10;
                            $scope.devices[i].vol.airplay = parseInt(arr[2]) / 10;
                            $scope.devices[i].vol.linein = parseInt(arr[3]) / 10;
                        }
                    }
                }
            });
    }

    $scope.changeLineInVol = function (device) {
        var id = $scope.formatId(device.id);
        var value = device.vol.linein * 10;
        $http.get('api/helper.php?vol_set&dev=' + id + '&player=LineIn&value=' + value);
    };
    /**
     * Changes the Volume in the devices variable and sends it to the server.
     * @param {string} player chooses the player to change volume.
     */
    $scope.changeVol = function (player) {
        var value = 0;
        var id = $scope.formatId($scope.selectedDevice.id);

        switch (player) {
            case 'mpd':
                value = $scope.selectedDevice.vol.mpd * 10;
                break;
            case 'squeeze':
                value = $scope.selectedDevice.vol.squeezebox * 10;
                break;
            case 'airplay':
                value = $scope.selectedDevice.vol.airplay * 10;
                break;
            case 'LineIn':
                value = $scope.selectedDevice.vol.linein * 10;
                break;
        }
        $http.get('api/helper.php?vol_set&dev=' + id + '&player=' + player + '&value=' + value);
    };

    $scope.changeEq = function (freq) {
        var value = 0;
        var id = $scope.formatId($scope.selectedDevice.id);

        switch (freq) {
            case 'low':
                value = $scope.selectedDevice.eq.low * 10;
                break;
            case 'mid':
                value = $scope.selectedDevice.eq.mid * 10;
                break;
            case 'high':
                value = $scope.selectedDevice.eq.high * 10;
                break;
        }
        $http.get('api/helper.php?eq_set&dev=' + id + '&freq=' + freq + '&value=' + value);
    }

    $scope.resetEqSettings = function () {
        var device = $scope.selectedDevice;
        if (!device || ($scope.eqResets[device.id] && $scope.eqResets[device.id].pending)) return;
        var zone = String($scope.formatId(device.id));
        var feedback = $scope.eqResets[device.id] = {pending: true};
        eqReadVersion[device.id] = (eqReadVersion[device.id] || 0) + 1;
        var failure = 'Der Equalizer für Zone ' + zone + ' konnte nicht zurückgesetzt werden.';
        $http.post('api/equalizer.php', {zone: zone}).then(function (response) {
            if (!response.data || response.data.ok !== true) {
                feedback.message = failure;
                return;
            }
            eqReadVersion[device.id]++;
            device.eq = {low: 7, mid: 7, high: 7};
            feedback.message = 'Der Equalizer für Zone ' + zone + ' wurde zurückgesetzt.';
        }, function (response) {
            feedback.message = (response.data && response.data.error) || failure;
        }).finally(function () {
            feedback.pending = false;
            $scope.checkEqStatus();
        });
    };

    /**
     * Shows the Reboot Toast an REBOOT Button
     */
    $scope.showToast = function () {
        var toast = $mdToast.simple()
            .textContent('Der Server muss neugestartet werden!')
            .action('Reboot')
            .highlightAction(false);
        $mdToast.show(toast).then(function (response) {
            if (response == 'ok') {
                $http.get('api/helper.php?audio_configuration')
                    .success(function (data) {
                        location.href = "scripts/reboot.php";
                    });
            }
        });
    };

    /**
     * Controlls the Reboot dialog.
     * @param {event} event.
     */
    $scope.rebootDialog = function (event) {
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Der Server wird neugestartet.')
            .ariaLabel('Der Server ist nicht erreichbar!')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            location.href = "scripts/reboot.php";
        }, function () {

        });
    };

    $scope.resetLogs = function (event) {
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Alle Logs werden gelöscht!')
            .ariaLabel('Der Server ist die Zeit nicht erreichbar!')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            $http.get('api/helper.php?reset_logs')
                .success(function (data) {
                    location.href = "index.php#/docs";
                });
        }, function () {

        });
    };

    $scope.prepareInnoAmps = function (event) {
        if ($scope.ampResetPending) return;
        var confirm = $mdDialog.confirm()
            .title('InnoAmps für die Auslieferung vorbereiten?')
            .textContent('Alle USB-Zuordnungen und die Audiokonfiguration werden gelöscht. ' +
                'Zone 01 wird auf Normalbetrieb gestellt, die Zonen 02 bis 10 werden deaktiviert. ' +
                'Der Server bleibt eingeschaltet und startet nicht neu.')
            .targetEvent(event)
            .ok('InnoAmps zurücksetzen')
            .cancel('Abbrechen');
        $scope.ampResetPending = true;
        $mdDialog.show(confirm).then(function () {
            $scope.ampResetMessage = 'InnoAmps werden vorbereitet …';
            var failure = 'Auslieferungszustand nicht bestätigt. Bitte vor dem Erstellen des Images die Zuordnungen prüfen.';
            return $http.post('api/amp_delivery.php', {confirm: true}).then(function (response) {
                if (!response.data || response.data.ok !== true) {
                    $scope.ampResetMessage = failure;
                    return;
                }
                // A fresh device scan would immediately rewrite the temporary USB mapping.
                $scope.selectedDevice = null;
                $scope.devices.forEach(function (device) {
                    device.betrieb = device.id === 1 ? 'normalbetrieb' : 'deaktiviert';
                });
                $scope.ampResetMessage = 'USB-Zuordnungen gelöscht. Zone 01 ist im Normalbetrieb, ' +
                    'Zonen 02 bis 10 sind deaktiviert. Für das Image jetzt den Server sauber herunterfahren. ' +
                    'Die Audiokonfiguration erst auf der Zielanlage erzeugen.';
            }, function (response) {
                $scope.ampResetMessage = (response.data && response.data.error) || failure;
            });
        }, angular.noop).finally(function () {
            $scope.ampResetPending = false;
        });
    };

    $scope.resetMapping = function (event) {
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('USB-Zuordnungen und Audiokonfiguration werden gelöscht. Zonen ohne angeschlossene Karte werden deaktiviert. Der Server startet neu.')
            .ariaLabel('Der Server ist die Zeit nicht erreichbar!')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            $http.get('api/helper.php?reset_usb_mapping')
                .success(function (data) {
                    location.href = "scripts/reboot.php";
                });
        }, function () {

        });
    };

    $scope.genAudioConf = function (event) {
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Der Server wird neugestartet.')
            .ariaLabel('Der Server ist die Zeit nicht erreichbar!')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            document.getElementById("loadingsymbol").style.display = "block";
            $http.get('api/helper.php?audio_configuration')
                .success(function (data) {
                    location.href = "scripts/reboot.php";
                });
        }, function () {

        });
    };


    $scope.genPlayerConf = function (event) {
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Sind Sie sicher? Media Server & (Sh)Airplay wird neu gestartet, dies kann mehrere Minuten dauern!.')
            .ariaLabel('Der LMS ist kurz nicht erreichbar!')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            document.getElementById("loadingsymbol").style.display = "block";
            $http.get('api/helper.php?player_configuration')
                .success(function (data) {
                    document.getElementById("loadingsymbol").style.display = "none";
                    $scope.playerConfChanged = 0;
                    var toast = $mdToast.simple()
                        .textContent("Erfolgreich Player Konfiguration erzeugt!")
                        .highlightAction(true);
                    $mdToast.show(toast).then();
                })
        });
    };

    $scope.getNetworkSettings = function () {
        var net = $scope.network = {ready: false, wifilist: []};
        function failed() {
            net.failed = true;
        }
        $http.get('api/helper.php?shnet&format=json')
            .success(function (data) {
                if (!data || !['dhcp', 'ip', 'subnet', 'gate', 'dns1', 'dns2', 'wlan', 'ssid', 'psk'].every(
                    function (key) { return typeof data[key] === 'string'; })) return failed();
                angular.extend(net, data);
                net.wlanfailed = data.wfailed;
                if (data.ssid) net.wifilist = [data.ssid];
                net.ready = true;
            }).error(failed);
    };

    // Opening the network settings alone must not trigger a wireless scan.
    $scope.loadWifiList = function () {
        var net = $scope.network;
        return $http.get('api/helper.php?wifi&format=json').then(function (response) {
            var names = response.data;
            if (!angular.isArray(names)) return;
            net.wifilist = net.ssid ? [net.ssid].concat(names.filter(function (name) {
                return name !== net.ssid;
            })) : names;
        }, function () {
            $scope.makeToast('WLAN-Suche fehlgeschlagen.');
        });
    };

    function testRow(label, data) {
        var messages = {
            no_gateway: 'Kein IPv4-Gateway gefunden',
            timeout: 'Zeitüberschreitung',
            error: 'Messung nicht verfügbar',
            failed: 'Name nicht aufgelöst'
        };
        var text = messages[data.state];
        if (typeof data.sent === 'number') {
            text = data.received + '/' + data.sent + ' Antworten · ' + data.loss + ' % Verlust';
            if (typeof data.avg === 'number') text += ' · Ø ' + String(data.avg).replace('.', ',') + '\u00a0ms';
        } else if (data.state === 'ok') {
            text = 'Name aufgelöst · ' + data.ms + ' ms';
        }
        return {label: label, target: data.target || '', ok: data.state === 'ok',
            text: text || messages.error};
    }

    $scope.testConnection = function () {
        if ($scope.connectionTest.busy || $scope.network.saving || $scope.network.test == -1) return;
        var test = $scope.connectionTest = {busy: true};
        $http.post('api/network_test.php', {}, {
            headers: {'X-InnoTune-Action': 'network-test'}, timeout: 12000
        }).then(function (response) {
            var data = response.data;
            if (!data || !data.router || !data.internet || !data.dns || !data.checked) {
                test.error = 'Kein Ergebnis erhalten. Bitte erneut testen.';
                return;
            }
            test.checked = data.checked + (data.interface ? ' · ' + data.interface : '');
            test.rows = [testRow('Router', data.router), testRow('Internet', data.internet), testRow('DNS', data.dns)];
            if (data.router.state === 'no_gateway') {
                test.hint = 'Aktive Verbindung und Gateway prüfen.';
            } else if (data.router.state !== 'ok' || data.internet.state !== 'ok') {
                test.hint = 'Test wiederholen. Router und Internetziele können Ping-Antworten begrenzen.';
            } else if (data.dns.state !== 'ok') {
                test.hint = 'DNS-Einstellungen prüfen und den Test wiederholen.';
            }
        }, function (response) {
            test.error = (response.data && response.data.error) ||
                'Verbindung zu InnoControl unterbrochen. Bitte erneut testen.';
        }).finally(function () { test.busy = false; });
    };

    $scope.copyConnectionTest = function () {
        var test = $scope.connectionTest;
        var output = ['InnoTune · Verbindungstest · ' + test.checked];
        test.rows.forEach(function (row) {
            output.push(row.label + (row.target ? ' (' + row.target + ')' : '') + ' · ' + row.text);
        });
        var field = document.createElement('textarea');
        field.readOnly = true;
        field.value = output.join('\n');
        field.style.cssText = 'position:fixed;left:-9999px;top:0';
        var active = document.activeElement;
        document.body.appendChild(field);
        try {
            field.select();
            test.copied = document.execCommand('copy');
        } catch (e) {
            test.copied = false;
        } finally {
            field.remove();
            if (active) active.focus();
        }
    };

    $scope.getWebinterfaceSettings = function () {
        $http.get('api/helper.php?web_settings')
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0) {
                    $scope.settings.password = arr[0];
                    $scope.settings.port = parseInt(arr[1]);
                }
            });
    };
    $scope.setWebinterfaceSettings = function () {
        var errorState = 0;
        if ($scope.settings.password === undefined || $scope.settings.password.trim().length === 0) {
            errorState = 1;
        }
        if ($scope.settings.port === undefined || $scope.settings.port < 80 || $scope.settings.port > 65535) {
            errorState = errorState + 2;
        }


        if (errorState === 0) {
            $http.get('api/helper.php?web_settings_set&password=' + $scope.settings.password.trim() + '&port=' + $scope.settings.port);
            $http.post('index.php')
                .success(function () {
                    location.href = "/login.php";
                });
        } else if (errorState === 1) {
            console.log('Passwort kann nicht gesetzt werden');
            var confirm = $mdDialog.confirm()
                .title('Neues Passwort ungültig!')
                .textContent('Das neue Passwort enthält Zeichen die nicht gültig sind. Bitte geben Sie ein anderes ein.')
                .targetEvent()
                .ok('Verstanden')
            $mdDialog.show(confirm);
        } else if (errorState === 2) {
            console.log('Port kann nicht gesetzt werden');
            var confirm = $mdDialog.confirm()
                .title('Neuer Port ungültig!')
                .textContent('Der Port muss zwischen 80 und 65535 liegen!')
                .targetEvent()
                .ok('Verstanden')
            $mdDialog.show(confirm);
        } else if (errorState === 3) {
            console.log('Passwort und Port können nicht gesetzt werden');
            var confirm = $mdDialog.confirm()
                .title('Neues Passwort ungültig!')
                .textContent('Der Port muss zwischen 80 und 65535 liegen und das neue Passwort enthält Zeichen die nicht gültig sind. Bitte geben Sie ein anderes ein.')
                .targetEvent()
                .ok('Verstanden')
            $mdDialog.show(confirm);
        }
    };

    $scope.selectPlaylist = function (id) {
        if (id != null) {
            $scope.selectedPlaylist = $scope.playlists[id];
            $scope.getPlaylist(id);
        } else {
            $scope.selectedPlaylist = null;
        }
    };

    $scope.getPlaylists = function () {
        $scope.playlists = [];

        $http.get('api/helper.php?playlists')
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0) {
                    for (var i = 0; i < arr.length - 1; i++) {
                        $scope.playlists.push({id: i, name: arr[i], vol_dev: []});
                    }
                }
            });
    };

    $scope.getPlaylist = function (id) {
        $http.get('api/helper.php?getplaylist&ID=' + id)
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0) {
                    $scope.playlists[id].vol_background = parseInt(arr[0]);
                    $scope.playlists[id].vol_dev = [];
                    for (var i = 1; i < 11; i++) {
                        if (arr[i].indexOf("/") != -1) {
                            var tmparr = arr[i].split("/");
                            $scope.playlists[id].vol_dev.push({
                                id: i - 1,
                                volumeL: parseInt(tmparr[0]),
                                volumeR: parseInt(tmparr[1])
                            })
                        } else {
                            $scope.playlists[id].vol_dev.push({id: i - 1, volume: parseInt(arr[i])})
                        }
                    }
                }

                $scope.devices.sort(function (a, b) {
                    return a.id > b.id;
                });
            });
    };

    $scope.deletePlaylist = function (id) {
        $http.get('api/helper.php?deleteplaylist&ID=' + (id + 1));
        $scope.playlists.splice(id, 1);
    };

    $scope.sortDevicesList = function () {
        $scope.devices.sort(function (a, b) {
            if (a.id > b.id) {
              return 1;
            }
            if (a.id < b.id) {
              return -1;
            }
            return 0;
        });
    };

    $scope.savePlaylist = function (id) {
        $scope.selectedPlaylist.volchanged = false;
        var volStr = "";
        for (var i = 0; i < 10; i++) {
            if ($scope.devices[i] != null && $scope.devices[i].betrieb == "geteilterbetrieb") {
                volStr += ("&VOL_DEV" + $scope.formatId(i + 1) + "=" + $scope.playlists[id].vol_dev[i].volumeL + "/" + $scope.playlists[id].vol_dev[i].volumeR);
            } else if ($scope.devices[i] != null && $scope.devices[i].betrieb == "deaktiviert") {
                volStr += ("&VOL_DEV" + $scope.formatId(i + 1) + "=0");
            } else {
                volStr += ("&VOL_DEV" + $scope.formatId(i + 1) + "=" + $scope.playlists[id].vol_dev[i].volume);
            }

        }

        $http.get('api/helper.php?saveplaylist' +
            '&ID=' + (id + 1) +
            '&VOL_BACKGROUND=' + $scope.playlists[id].vol_background + volStr)
            .success(function () {
                $scope.makeToast("Erfolgreich gespeichert!");
                //location.reload();
            });
    };

    $scope.savePlaylistName = function (id) {
        $scope.playlists[id].changed = false;
        if ($scope.playlists[id].vol_background == undefined) {
            $http.get('api/helper.php?saveplaylist' +
                '&ID=' + (id + 1) +
                '&NAME=' + $scope.playlists[id].name +
                '&VOL_BACKGROUND=-1')
                .success(function (data) {
                    location.reload();
                });
        } else {
            $http.get('api/helper.php?saveplaylist' +
                '&ID=' + (id + 1) +
                '&NAME=' + $scope.playlists[id].name)
                .success(function (data) {
                    location.reload();
                });
        }
    };

    $scope.playPlaylist = function (id) {
        $http.get('api/helper.php?playlistplay' +
            '&ID=' + (id));
    };
    $scope.stopPlaylist = function (id) {
        $http.get('api/helper.php?playliststop' +
            '&ID=' + (id));
    };


    $scope.addPlaylist = function () {
        if ($scope.playlists[$scope.playlists.length - 1] == undefined) {
            $scope.playlists.push({id: 0, name: ""});
        } else {
            $scope.playlists.push({id: ($scope.playlists[$scope.playlists.length - 1].id + 1), name: ""});
        }
    };

    $scope.setAudioConfiguration = function () {
        var id = $scope.formatId($scope.selectedDevice.id);
        var mode;

        if ($scope.selectedDevice.betrieb == 'normalbetrieb') {
            mode = "1";
        } else if ($scope.selectedDevice.betrieb == 'geteilterbetrieb') {
            mode = "2";
        } else if ($scope.selectedDevice.betrieb == 'deaktiviert') {
            mode = "0";
        }

        $http.get('api/helper.php?set_audio_configuration&dev=' + id + '&mode=' + mode)
            .success(function () {
                $scope.audioConfChanged = 1;
                $scope.showToast();
            });
    };

    $scope.setAudioConfigurationDeactivated = function () {
        var id = $scope.formatId($scope.selectedDevice.id);
        $scope.selectedDevice = null;

        $http.get('api/helper.php?set_audio_configuration&dev=' + id + '&mode=' + 0)
            .success(function () {
                $scope.audioConfChanged = 1;
                $scope.showToast();
            });

        $scope.getDevices();
    };

    $scope.setLinkConfiguration = function () {
        var id = $scope.formatId($scope.selectedDevice.id);
        var linkedid = 10 + parseInt($scope.formatId($scope.selectedDevice.linktoDevice));


        $http.get('api/helper.php?set_audio_configuration&dev=' + id + '&mode=' + linkedid)
            .success(function () {
                $scope.audioConfChanged = 1;
                $scope.showToast();
            });

        $scope.getDevices();
    };

    $scope.checkAirplay = function (airplayString) {
        if (airplayString == 0 || airplayString == undefined) {
            return "";
        } else if (airplayString == 1) {
            return "AP" + $scope.formatId($scope.selectedDevice.id);
        }
    };
    $scope.checkSpotify = function (spotifyString) {
        if (spotifyString == 0 || spotifyString == undefined) {
            return "";
        } else if (spotifyString == 1) {
            return "SP" + $scope.formatId($scope.selectedDevice.id);
        }
    };

    $scope.saveDevice = function () {
        $scope.selectedDevice.changed = false;
        var id = $scope.formatId($scope.selectedDevice.id);

        if ($scope.selectedDevice.betrieb == 'normalbetrieb') {
            $http.get('api/helper.php?device_set&dev=' + id +
                '&NAME_NORMAL=' + $scope.selectedDevice.name +
                '&MAC_NORMAL=' + $scope.selectedDevice.mac +
                '&AP_NORMAL=' + $scope.checkAirplay($scope.selectedDevice.airplay) +
                '&SP_NORMAL=' + $scope.checkSpotify($scope.selectedDevice.spotify) +
                '&oac=' + $scope.selectedDevice.oac +
                '&stm=' + $scope.selectedDevice.stm);
            $scope.playerConfChanged = 1;

        } else if ($scope.selectedDevice.betrieb == 'geteilterbetrieb') {
            $http.get('api/helper.php?device_set&dev=' + id +
                '&NAMEli_GETEILT=' + $scope.selectedDevice.nameL +
                '&NAMEre_GETEILT=' + $scope.selectedDevice.nameR +
                '&MACli_GETEILT=' + $scope.selectedDevice.macL +
                '&MACre_GETEILT=' + $scope.selectedDevice.macR +
                '&APli_GETEILT=' + $scope.checkAirplay($scope.selectedDevice.airplayL) +
                '&APre_GETEILT=' + $scope.checkAirplay($scope.selectedDevice.airplayR) +
                '&SPli_GETEILT=' + $scope.checkSpotify($scope.selectedDevice.spotifyL) +
                '&SPre_GETEILT=' + $scope.checkSpotify($scope.selectedDevice.spotifyR) +
                '&oac=' + $scope.selectedDevice.oac +
                '&stm=0');
            $scope.playerConfChanged = 1;
        }

    };

    $scope.getDevices = function () {
        $http.get('api/helper.php?activedevices')
            .success(function (data) {
                var arr = data.split(";");
                $http.get('api/helper.php?mappeddevices')
                    .success(function (mapdata) {
                        var mapped = mapdata.split(";");
                        $scope.devicestmp = [];
                        for (var i = 0; i < arr.length; i++) {
                            (function (e) {
                                const tmp_id = (i + 1);
                                var offline = arr[i] != 1;
                                $http.get('api/helper.php?getdevice&dev=' + $scope.formatId(tmp_id))
                                    .success(function (data) {
                                        var dev = data.split(";");
                                        if ((offline && dev[0] != 0) || (!offline)) {
                                            if (dev[0] == 1) {
                                                $betrieb = "normalbetrieb";
                                                $airplayString = 0;
                                                if (dev[7].startsWith("AP")) {
                                                    $airplayString = 1;
                                                } else {
                                                    $airplayString = 0;
                                                }

                                                $spotifyString = 0;
                                                if (dev[10].startsWith("SP")) {
                                                    $spotifyString = 1;
                                                } else {
                                                    $spotifyString = 0;
                                                }

                                                $scope.devicestmp.push({
                                                    id: tmp_id,
                                                    offline: offline,
                                                    betrieb: $betrieb,
                                                    name: dev[1],
                                                    mac: dev[4],
                                                    airplay: $airplayString,
                                                    spotify: $spotifyString,
                                                    vol: {},
                                                    eq: {},
                                                    path: dev[14],
                                                    oac: parseInt(dev[15]),
                                                    stm: parseInt(dev[13]),
                                                    display: null,
                                                    manualOperation: 0,
                                                    isMuted: 0,
                                                    knx: {
                                                        gpstatus: null,
                                                        gpvolume: null
                                                    }
                                                });
                                            } else if (dev[0] == 2) {
                                                $betrieb = "geteilterbetrieb";

                                                $airplayStringL = 0;
                                                if (dev[8].startsWith("AP")) {
                                                    $airplayStringL = 1;
                                                } else {
                                                    $airplayStringL = 0;
                                                }

                                                $airplayStringR = 0;
                                                if (dev[9].startsWith("AP")) {
                                                    $airplayStringR = 1;
                                                } else {
                                                    $airplayStringR = 0;
                                                }

                                                $spotifyStringL = 0;
                                                if (dev[11].startsWith("SP")) {
                                                    $spotifyStringL = 1;
                                                } else {
                                                    $spotifyStringL = 0;
                                                }

                                                $spotifyStringR = 0;
                                                if (dev[12].startsWith("SP")) {
                                                    $spotifyStringR = 1;
                                                } else {
                                                    $spotifyStringR = 0;
                                                }

                                                $scope.devicestmp.push({
                                                    id: tmp_id,
                                                    offline: offline,
                                                    betrieb: $betrieb,
                                                    nameL: dev[2],
                                                    nameR: dev[3],
                                                    macL: dev[5],
                                                    macR: dev[6],
                                                    airplayL: $airplayStringL,
                                                    airplayR: $airplayStringR,
                                                    spotifyL: $spotifyStringL,
                                                    spotifyR: $spotifyStringR,
                                                    vol: {},
                                                    eq: {},
                                                    path: dev[14],
                                                    oac: parseInt(dev[15]),
                                                    stm: parseInt(dev[13]),
                                                    display: null,
                                                    manualOperation: 0,
                                                    isMuted: 0,
                                                    knx: {
                                                        gpstatusL: null,
                                                        gpvolumeL: null,
                                                        gpstatusR: null,
                                                        gpvolumeR: null
                                                    }
                                                });
                                            } else if (parseInt(dev[0]) > 10 && parseInt(dev[0]) <= 20) {
                                                $betrieb = "gekoppelt";
                                                $scope.devicestmp.push({
                                                    id: tmp_id,
                                                    offline: offline,
                                                    betrieb: $betrieb,
                                                    linktoDevice: parseInt(dev[0]) - 10,
                                                    vol: {},
                                                    eq: {},
                                                    display: null,
                                                    manualOperation: 0,
                                                    isMuted: 0,
                                                    knx: {
                                                        gpstatus: null,
                                                        gpvolume: null
                                                    }
                                                });
                                            } else {
                                                $betrieb = "deaktiviert";
                                                $scope.devicestmp.push({
                                                    id: tmp_id,
                                                    offline: offline,
                                                    betrieb: $betrieb,
                                                    vol: {},
                                                    eq: {},
                                                    path: dev[14],
                                                    oac: 1,
                                                    stm: 0,
                                                    display: null,
                                                    manualOperation: 0,
                                                    isMuted: 0,
                                                    knx: {
                                                        gpstatus: null,
                                                        gpvolume: null
                                                    }
                                                });
                                            }

                                            $scope.devicestmp.sort(function (a, b) {
                                                return a.id > b.id;
                                            });

                                            if ($scope.devicestmp !== $scope.devices) {
                                                $scope.devices = $scope.devicestmp;
                                            }
                                            // Only Line-In shows all active source levels at once.
                                            if ($location.path() === '/linein' && !offline &&
                                                    (dev[0] == 1 || dev[0] == 2)) {
                                                $scope.getVolHttp(tmp_id);
                                            }
                                        }
                                    });
                            })(i);
                        }

                    setTimeout(function afterXSeconds() {
                        console.log('waited 100 ms');
                        $scope.sortDevices();
                        $scope.createDeviceTree();
                        $scope.getDeviceOnlineCount();
                        $scope.getAllMuteStates();
                        $scope.getKnxCallbacks();
                    }, 100);
                    });
            });

        $http.get('api/helper.php?getchangedconf')
            .success(function (data) {
                var arr = data.split(";");
                $scope.audioConfChanged = arr[0] == 1;

                $scope.playerConfChanged = arr[1] == 1;

            });

    };

    $scope.getDeviceOnlineCount = function() {
        var count = 0;
        for (var i = 0; i < $scope.devices.length; i++) {
            if (!$scope.devices[i].offline) {
                count++;
            }
        }
        $scope.deviceOnlineCount = count;
    };

    $scope.sortDevices = function() {
        if ($scope.devices !== undefined) {
            $scope.devices.sort(function(a, b) {
                return a.id - b.id;
            });
        }
    };

    $scope.createDeviceTree = function () {
        var devicetree = {p1: null, p2: null, p3: null, p4: null};
        $scope.devices.filter(function (elem, index, self) {
            return self[index].id == self.indexOf(elem).id;
        });
        for (var i = 0; i < $scope.devices.length; i++) {
            var fullpath = $scope.devices[i].path;
            var shortpath = fullpath.substring(fullpath.lastIndexOf("/1-1.") + 5, fullpath.length).slice(0, -6);
            var ports = shortpath.split('.');
            var leaf = null;
            for (var y = 0; y < ports.length; y++) {
                switch (ports[y]) {
                    case "1":
                        if (leaf == null) {
                            if (devicetree.p1 == null) {
                                $scope.devices[i].display = "InnoServer, Port: 1";
                                devicetree.p1 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = devicetree.p1;
                            }
                        }
                        break;
                    case "2":
                        if (leaf == null) {
                            if (devicetree.p2 == null) {
                                $scope.devices[i].display = "InnoServer, Port: 2";
                                devicetree.p2 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = devicetree.p2;
                            }
                        } else {
                            if (leaf.p2 == null) {
                                $scope.devices[i].display = "InnoAmp " + $scope.formatId(leaf.dev.id) + ", Port: 2";
                                leaf.p2 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = leaf.p2;
                            }
                        }
                        break;
                    case "3":
                        if (leaf == null) {
                            if (devicetree.p3 == null) {
                                $scope.devices[i].display = "InnoServer, Port: 3";
                                devicetree.p3 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = devicetree.p3;
                            }
                        } else {
                            if (leaf.p3 == null) {
                                $scope.devices[i].display = "InnoAmp " + $scope.formatId(leaf.dev.id) + ", Port: 3";
                                leaf.p3 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = leaf.p3;
                            }
                        }
                        break;
                    case "4":
                        if (leaf == null) {
                            if (devicetree.p4 == null) {
                                $scope.devices[i].display = "InnoServer, Port: 4";
                                devicetree.p4 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = devicetree.p4;
                            }
                        } else {
                            if (leaf.p4 == null) {
                                $scope.devices[i].display = "InnoAmp " + $scope.formatId(leaf.dev.id) + ", Port: 4";
                                leaf.p4 = {dev: $scope.devices[i], p2: null, p3: null, p4: null};
                            } else {
                                leaf = leaf.p4;
                            }
                        }
                        break;
                }
            }
        }
    };

    $scope.getVoiceRssKey = function () {
        $http.get('api/helper.php?getvoicersskey')
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0 && arr[0] != "none") {
                    $scope.rssvoice.key = arr[0];
                }
            });
    };

    $scope.saveRssVoiceKey = function (key) {
        if (key == "none") {
            $http.get('api/helper.php?setvoicersskey&value=none');
            $scope.rssvoice = {};
            $scope.getVoiceRssKey();
        } else {
            $http.get('api/helper.php?setvoicersskey&value=' + $scope.rssvoice.tmpkey);
            $scope.rssvoice.key = $scope.rssvoice.tmpkey;
        }
    };

    $scope.getShairplayInstance = function () {
      $http.get('api/helper.php?getshairplayinstance')
        .success(function (data) {
          $scope.shairinstances = data;
        });
    };

    $scope.getSysInfo = function () {
        $http.get('api/helper.php?getsysinfo')
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0 && arr[0] != "none") {
                    $scope.sysinfo.cpu = arr[0];
                    $scope.sysinfo.ram = arr[1];
                    if (!arr[2].indexOf(":") != -1) {
                        $scope.sysinfo.uptime = arr[2] + " min";
                    } else if (arr[2].length > 3 && arr[2].length < 6) {
                        $scope.sysinfo.uptime = arr[2] + " h";
                    } else if (arr[2].charAt(0) == "1") {
                        $scope.sysinfo.uptime = arr[2] + " Tag";
                    } else {
                        $scope.sysinfo.uptime = arr[2] + " Tage";
                    }

                    $scope.sysinfo.disksize = arr[3];
                    $scope.sysinfo.diskspace = arr[4];
                    $scope.sysinfo.diskpercent = arr[5];
                    $scope.sysinfo.cputemp = arr[6];
                }
            });
    };

    $scope.formatSizeUnits = function (kilobytes) {
        if (kilobytes >= 1048576) {
            kilobytes = (kilobytes / 1048576).toFixed(2) + ' GB';
        }
        else if (kilobytes >= 1024) {
            kilobytes = (kilobytes / 1024).toFixed(2) + ' MB';
        }
        else if (kilobytes > 1) {
            kilobytes = kilobytes + ' KB';
        }
        else if (kilobytes == 1) {
            kilobytes = kilobytes + ' KB';
        }
        else {
            kilobytes = '0 byte';
        }
        return kilobytes;
    };

    $scope.isfileuploaded = function () {
        if ($location.search().result != undefined) {
            var toast = $mdToast.simple()
                .textContent('Upload ' + $location.search().result + '!')
                .highlightAction(true);
            $mdToast.show(toast).then();
        }
    };

    $scope.getVoiceoutputVol = function () {
        $http.get('api/helper.php?getvoiceoutputvol')
            .success(function (data) {
                var arr = data.split(";");
                if (data != 0) {
                    $scope.rssvoice.vol_background = parseInt(arr[0]);

                    $scope.rssvoice.vol_dev = [];

                    for (var i = 0; i < $scope.devices.length; i++) {
                        if (arr[i + 1].indexOf("/") != -1) {
                            var tmparr = arr[i + 1].split("/");
                            $scope.rssvoice.vol_dev.push({
                                id: i,
                                volumeL: parseInt(tmparr[0]),
                                volumeR: parseInt(tmparr[1])
                            })
                        } else {
                            $scope.rssvoice.vol_dev.push({id: i, volume: parseInt(arr[i + 1])})
                        }
                    }
                }
            });
        $scope.devices.sort(function (a, b) {
            return a.id > b.id;
        });
    };

    $scope.saveVoiceoutputVol = function () {
        var volStr = "";
        for (var i = 0; i < $scope.rssvoice.vol_dev.length; i++) {
            if ($scope.devices[i].betrieb == "normalbetrieb") {
                volStr += ("&VOL_DEV" + $scope.formatId(i + 1) + "=" + $scope.rssvoice.vol_dev[i].volume);
            } else if ($scope.devices[i].betrieb == "geteilterbetrieb") {
                volStr += ("&VOL_DEV" + $scope.formatId(i + 1) + "=" + $scope.rssvoice.vol_dev[i].volumeL + "/" + $scope.rssvoice.vol_dev[i].volumeR);
            } else if ($scope.devices[i].betrieb == "deaktiviert") {
                volStr += ("&VOL_DEV" + $scope.formatId(i + 1) + "=0");
            }
        }

        $http.get('api/helper.php?setvoiceoutputvol' +
            '&VOL_BACKGROUND=' + $scope.rssvoice.vol_background + volStr)
            .success(function (data) {
                $scope.makeToast("Erfolgreich gespeichert!");
                //location.reload();
            });
    };

    $scope.makeToast = function (text) {
        var toast = $mdToast.simple()
            .textContent(text)
            .highlightAction(true);
        $mdToast.show(toast).then();
    };

    $scope.checkPiUpdate = function () {
        if ($scope.piUpdate && ['checking', 'applying', 'reloading'].indexOf($scope.piUpdate.state) >= 0) return;
        $scope.piUpdate = {state: 'checking'};
        $http.get('api/pi_update.php').then(function (response) {
            var result = response.data;
            $scope.piUpdate = result && result.server && result.mobile ? result : {state: 'error'};
        }, function () {
            $scope.piUpdate = {state: 'error'};
        });
    };

    function watchPiUpdateProgress(installing, headers) {
        var phases = {
            prepare: 'Update wird vorbereitet …',
            download: 'Dateien werden heruntergeladen …',
            verify: 'Dateien werden geprüft …',
            install: 'Dateien werden installiert …'
        };
        var components = {server: 'InnoTune', mobile: 'InnoPlayMobile'};
        var pending = false;
        var timer = $interval(function () {
            if (pending) return;
            pending = true;
            $http.get('api/pi_update.php?progress=1', {headers: headers, timeout: 5000})
                .then(function (response) {
                    var progress = response.data;
                    if ($scope.piUpdate !== installing || !progress || progress.state !== 'applying' ||
                        !phases[progress.phase] || !components[progress.part]) return;
                    installing.message = components[progress.part] + ' – ' + phases[progress.phase];
                    installing.progress = progress;
                }, angular.noop)
                .finally(function () { pending = false; });
        }, 600);
        function stop() {
            $interval.cancel(timer);
            removeListener();
        }
        var removeListener = $scope.$on('$destroy', stop);
        return stop;
    }

    $scope.installPiUpdate = function (event) {
        var offer = $scope.piUpdate;
        if (!offer || !offer.token || offer.state !== 'available') return;
        var names = [];
        if (offer.server.state === 'available') names.push('InnoTune ' + offer.server.latest);
        if (offer.mobile.state === 'available') names.push('InnoPlayMobile ' + offer.mobile.latest.slice(0, 7));
        var confirm = $mdDialog.confirm().title('Update installieren?')
            .textContent(names.join(' und ') + ' jetzt auf diesem Server installieren?')
            .targetEvent(event).ok('Installieren').cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            if ($scope.piUpdate !== offer) return;
            var installing = {state: 'applying', message: 'Update wird gestartet …'};
            $scope.piUpdate = installing;
            var headers = {'X-InnoTune-Update': offer.token};
            var stopProgress = watchPiUpdateProgress(installing, headers);
            $http.post('api/pi_update.php', {}, {headers: headers})
                .then(function (response) {
                    var result = response.data;
                    if (result && result.parts && result.state === 'done') {
                        var total = names.length * 4;
                        $scope.piUpdate = {state: 'reloading', message: 'Update abgeschlossen. Seite wird neu geladen …',
                            progress: {completed: total, total: total}};
                        $interval(function () { window.location.reload(); }, 600, 1);
                    } else {
                        $scope.piUpdate = result && result.parts ? result : {state: 'error'};
                    }
                }, function (response) {
                    $scope.piUpdate = {state: response.status === 403 ? 'expired' :
                        (response.status === 409 ? 'busy' : 'error')};
                }).finally(stopProgress);
        });
    };

    $scope.deleteGeneratedTTS = function () {
        document.getElementById("loadingsymbol").style.display = "block";
        $http.get('api/helper.php?deleteGeneratedTTS').success(function () {
            document.getElementById("loadingsymbol").style.display = "none";
        });
    };

    $scope.getUpdateRunning = function() {
        $http.get('api/helper.php?updaterunning').success(function (data) {
            if (data === "\n" || data === "0\n") {
                document.getElementById("loadingsymbol").style.display = "none";
            } else {
                document.getElementById("loadingsymbol").style.display = "block";
                $http.get('api/helper.php?updatestatus').success(function (status) {
                    $scope.updatestatus = status;
                });
            }
        });
    };

    $scope.saveNetworkMount = function () {
        document.getElementById("loadingsymbol").style.display = "block";
        if ($scope.options == undefined) {
            $scope.options = "";
        }
        $http.get('api/helper.php?savenetworkmount' +
            '&path=' + $scope.networkmount.path +
            '&mountpoint=' + $scope.networkmount.mountpoint +
            '&type=' + $scope.networkmount.type +
            '&options=' + $scope.networkmount.options)
            .success(function (data) {
                console.log(data);
                if (data.includes("error")) {
                  document.getElementById("loadingsymbol").style.display = "none";
                  var error = $mdDialog.confirm()
                      .title('Fehler!')
                      .textContent('Bei der Einbindung des Netzwerkspeichers ist ein Fehler aufgetreten!' +
                        ' Vergewissern Sie sich ob Ihre Daten korrekt sind. Error: ' + data)
                      .ariaLabel('Fehler')
                      .targetEvent()
                      .ok('OK');
                  $mdDialog.show(error);
                } else {
                  location.reload();
                }
            });
    };

    $scope.getNetworkMount = function () {
        $http.get('api/helper.php?netfs')
            .success(function (data) {
                $scope.netfs = data.split('\n');
                $scope.netfs.splice(-1,1);
                for (var i = 0; i < $scope.netfs.length; i++) {
                  $scope.netfs[i] = $scope.netfs[i].trim();
                }
            });
        $http.get('api/helper.php?get_netmount')
            .success(function (data) {
                $scope.networkmount.list = [];
                var rawtext = data.split('\n');
                for (var i = 0; i < rawtext.length - 1; i++) {
                    if (rawtext[i] != "") {
                        var rawline = rawtext[i].split(';');
                        $scope.networkmount.list.push({
                            dir: rawline[0],
                            net: rawline[1],
                            fs: rawline[2],
                            fstab: rawline[3]
                        });
                    }
                }
            });
    };

    $scope.removeNetworkMount = function (entry) {
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Der Netzwerkspeicher wird entfernt.')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            $http.get('api/helper.php?removenetworkmount' +
                '&path=' + entry.net +
                '&mountpoint=' + entry.dir +
                '&type=' + entry.fs +
                '&fstab=' + entry.fstab)
                .success(function () {
                    location.reload();
                });
        }, function () {

        });
    };

    $scope.saveItunes = function() {
      document.getElementById("loadingsymbol").style.display = "block";
      $http.get('api/helper.php?saveitunesmount' +
                '&path=' + $scope.ituneslib.path +
                '&user=' + $scope.ituneslib.user +
                '&pass=' + $scope.ituneslib.password)
                .success(function (data) {
                    document.getElementById("loadingsymbol").style.display = "none";
                    if(data.includes("error")) {
                      var error = $mdDialog.confirm()
                          .title('Fehler!')
                          .textContent('Bei der Einbindung von iTunes ist ein Fehler aufgetreten!' +
                            ' Vergewissern Sie sich ob Ihre Daten korrekt sind. Error: ' + data)
                          .ariaLabel('Fehler')
                          .targetEvent()
                          .ok('OK');
                      $mdDialog.show(error);
                    }
                });
    };

    $scope.refreshItunes = function() {
      document.getElementById("loadingsymbol").style.display = "block";
      $http.get('api/helper.php?refreshitunes')
          .success(function(data) {
            document.getElementById("loadingsymbol").style.display = "none";
          });
    };

    $scope.deleteItunes = function() {
      document.getElementById("loadingsymbol").style.display = "block";
      $http.get('api/helper.php?removeitunesmount')
          .success(function(data) {
            document.getElementById("loadingsymbol").style.display = "none";
          });
    };


    $scope.reset = function () {
        //noinspection JSUnresolvedFunction,JSValidateTypes
        var confirm = $mdDialog.confirm()
            .title('Bist du sicher?')
            .textContent('Die Konfiguration wird zurückgesetzt.')
            .ariaLabel('Der Server ist die Zeit nicht erreichbar!')
            .targetEvent()
            .ok('Ok')
            .cancel('Abbrechen');
        $mdDialog.show(confirm).then(function () {
            var resetstr = "";


            if ($scope.resetcb.network == true) {
                resetstr += "&network";
            }
            if ($scope.resetcb.usb == true) {
                resetstr += "&usb";
            }
            if ($scope.resetcb.playlists == true) {
                resetstr += "&playlists"
            }
            $http.get('api/helper.php?reset' + resetstr)
                .success(function (data) {

                    if (data.indexOf("network") != -1) {
                        location.href = "scripts/reboot.php?dhcp=dhcp";
                    } else {
                        location.href = "scripts/reboot.php";
                    }
                });

        }, function () {

        });
    };

    //Interval für System Info
    $scope.getShairplayInstance();
    $scope.getUpdateRunning();
    $scope.readSystemStates();
    $scope.checkInternetConnection();
    $scope.checkEqStatus();
    // 4 sec
    $interval($scope.getSysInfo, 4000);
    // 5 sec
    $interval($scope.readSystemStates, 5000);
    // 10 sec
    $interval($scope.getUpdateRunning, 10000);
    // 10 sec
    $interval($scope.getShairplayInstance, 10000);
    // 30 sec
    $interval($scope.checkLmsStatus, 30000);
    // 60 sec
    $interval($scope.checkInternetConnection, 60000);
    $interval($scope.checkEqStatus, 60000);
    $scope.getDevices();
});

app.controller('SpeechPreviewController', function ($scope, $http, $window) {
    var preview = $scope.preview = {text: '', url: '', busy: false, message: '', failed: false};

    $scope.updateSpeechLink = function () {
        var text = (preview.text || '').trim();
        var lang = $scope.rssvoice.selectedLanguage || '';
        // tts.php also decodes legacy percent escapes after PHP reads the query.
        var encoded = encodeURIComponent(text.replace(/%(?=[0-9a-f]{2})/gi, '%25'));
        preview.url = text ? $window.location.origin + '/api/tts.php?text=' + encoded +
            '&lang=' + encodeURIComponent(lang) : '';
        preview.message = '';
        preview.failed = false;
    };

    $scope.playSpeech = function () {
        if (!preview.url || preview.busy) return;
        var url = preview.url;
        preview.busy = true;
        preview.failed = false;
        preview.message = '';

        function finish(response) {
            preview.busy = false;
            if (url !== preview.url) return;
            var message = typeof response.data === 'string' ? response.data.trim() : '';
            if (response.status === 200 && message === 'Sprachausgabe beendet.') {
                preview.message = message;
                return;
            }
            preview.failed = true;
            var plain = response.headers('Content-Type') || '';
            preview.message = (response.status === 400 || response.status === 503) &&
                /^text\/plain/i.test(plain) && message && message.length < 200
                ? message : 'Wiedergabe fehlgeschlagen. Bitte erneut versuchen.';
        }

        $http.get(url, {cache: false}).then(finish, finish);
    };

    $scope.copySpeechLink = function () {
        if (!preview.url) return;
        var doc = $window.document;
        // The dashboard also runs over plain HTTP on the local network.
        var field = doc.createElement('textarea');
        field.readOnly = true;
        field.value = preview.url;
        field.style.cssText = 'position:fixed;left:-9999px;top:0';
        var active = doc.activeElement;
        doc.body.appendChild(field);
        var copied = false;
        try {
            field.select();
            copied = doc.execCommand('copy');
        } finally {
            field.remove();
            if (active) active.focus();
            $scope.makeToast(copied ? 'Link kopiert.' : 'Bitte den Link manuell kopieren.');
        }
    };
});

app.controller('KnxBusMonitorController', function ($scope, $window) {
    var monitor = $scope.monitor = {state: 'idle', rows: [], source: '', destination: '', error: ''};
    var stream = null;
    var releaseScope;
    var nextId = 0;
    var operations = {Write: 'Schreiben', Read: 'Lesen', Response: 'Antwort'};

    $scope.matchesKnxAddress = function (row) {
        return (!monitor.source || row.source === monitor.source.trim()) &&
            (!monitor.destination || row.destination === monitor.destination.trim());
    };

    function stop() {
        if (stream) {
            stream.onmessage = null;
            stream.onerror = null;
            stream.close();
            stream = null;
            $window.removeEventListener('pagehide', leavePage);
            releaseScope();
        }
        monitor.state = 'stopped';
    }

    function leavePage() {
        stop();
        $scope.$applyAsync();
    }

    $scope.stopBusMonitor = stop;
    $scope.startBusMonitor = function () {
        if (stream) return;
        monitor.error = '';
        if (!$window.EventSource) {
            monitor.error = 'Dieser Browser unterstützt den Live-Busmonitor nicht.';
            return;
        }
        var current = new $window.EventSource('api/knx_monitor.php');
        stream = current;
        monitor.rows = [];
        monitor.state = 'starting';
        releaseScope = $scope.$on('$destroy', stop);
        $window.addEventListener('pagehide', leavePage);

        function fail(message) {
            if (stream !== current) return;
            stop();
            monitor.error = message;
            $scope.$applyAsync();
        }

        current.onmessage = function (event) {
            if (stream !== current) return;
            var data;
            try {
                data = JSON.parse(event.data);
            } catch (e) {
                fail('Der Busmonitor hat eine ungültige Antwort empfangen.');
                return;
            }
            if (!data || data.type === 'heartbeat') return;
            if (data.type === 'error') {
                fail(data.message || 'Die KNX-Telegramme konnten nicht gelesen werden.');
                return;
            }
            if (data.type === 'telegram') {
                data.id = ++nextId;
                data.operation = operations[data.operation] || data.operation;
                monitor.rows.unshift(data);
                if (monitor.rows.length > 120) monitor.rows.pop();
            } else if (data.type !== 'ready') {
                return;
            }
            monitor.state = 'live';
            $scope.$applyAsync();
        };
        current.onerror = function () {
            fail('Die Verbindung zum Busmonitor wurde unterbrochen. Bitte starte ihn erneut.');
        };
    };
});

if (!String.prototype.startsWith) {
    String.prototype.startsWith = function (searchString, position) {
        position = position || 0;
        return this.indexOf(searchString, position) === position;
    };
}

//polyfill string includes
if (!String.prototype.includes) {
  String.prototype.includes = function(search, start) {
    'use strict';
    if (typeof start !== 'number') {
      start = 0;
    }

    if (start + search.length > this.length) {
      return false;
    } else {
      return this.indexOf(search, start) !== -1;
    }
  };
}

if (!Array.from) {
  Array.from = (function () {
    var toStr = Object.prototype.toString;
    var isCallable = function (fn) {
      return typeof fn === 'function' || toStr.call(fn) === '[object Function]';
    };
    var toInteger = function (value) {
      var number = Number(value);
      if (isNaN(number)) { return 0; }
      if (number === 0 || !isFinite(number)) { return number; }
      return (number > 0 ? 1 : -1) * Math.floor(Math.abs(number));
    };
    var maxSafeInteger = Math.pow(2, 53) - 1;
    var toLength = function (value) {
      var len = toInteger(value);
      return Math.min(Math.max(len, 0), maxSafeInteger);
    };

    // The length property of the from method is 1.
    return function from(arrayLike/*, mapFn, thisArg */) {
      // 1. Let C be the this value.
      var C = this;

      // 2. Let items be ToObject(arrayLike).
      var items = Object(arrayLike);

      // 3. ReturnIfAbrupt(items).
      if (arrayLike == null) {
        throw new TypeError("Array.from requires an array-like object - not null or undefined");
      }

      // 4. If mapfn is undefined, then let mapping be false.
      var mapFn = arguments.length > 1 ? arguments[1] : void undefined;
      var T;
      if (typeof mapFn !== 'undefined') {
        // 5. else
        // 5. a If IsCallable(mapfn) is false, throw a TypeError exception.
        if (!isCallable(mapFn)) {
          throw new TypeError('Array.from: when provided, the second argument must be a function');
        }

        // 5. b. If thisArg was supplied, let T be thisArg; else let T be undefined.
        if (arguments.length > 2) {
          T = arguments[2];
        }
      }

      // 10. Let lenValue be Get(items, "length").
      // 11. Let len be ToLength(lenValue).
      var len = toLength(items.length);

      // 13. If IsConstructor(C) is true, then
      // 13. a. Let A be the result of calling the [[Construct]] internal method of C with an argument list containing the single item len.
      // 14. a. Else, Let A be ArrayCreate(len).
      var A = isCallable(C) ? Object(new C(len)) : new Array(len);

      // 16. Let k be 0.
      var k = 0;
      // 17. Repeat, while k < len… (also steps a - h)
      var kValue;
      while (k < len) {
        kValue = items[k];
        if (mapFn) {
          A[k] = typeof T === 'undefined' ? mapFn(kValue, k) : mapFn.call(T, kValue, k);
        } else {
          A[k] = kValue;
        }
        k += 1;
      }
      // 18. Let putStatus be Put(A, "length", len, true).
      A.length = len;
      // 20. Return A.
      return A;
    };
  }());
}
