<?php
if (isset($_GET['start_usbmount'])) {
    exec("sudo /var/www/sudoscript.sh usbmount 1");
}
if (isset($_GET['stop_usbmount'])) {
    exec("sudo /var/www/sudoscript.sh usbmount 0");
}
?>
<style xmlns="http://www.w3.org/1999/html">
    .settingsN {
        height: 15px;
    }

    .settingsW {
        height: 15px;
    }
    .settingsNF[readonly] { color: gray; }
    .net-check { border-top: 1px solid #e4e4e4; border-bottom: 1px solid #e4e4e4; padding: 10px 0; margin: 8px 0; }
    .net-check .mdl-button { color: #006d80; margin-left: -8px; }
    .net-check .mdl-button[disabled] { color: #666; }
    .net-check small { color: #52616a; font-size: 13px; overflow-wrap: anywhere; }
    .net-check .net-row { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
                          gap: 3px 12px; padding: 9px 0; border-top: 1px solid #eee; }
    .net-check .net-row strong { margin-right: 5px; }
    .net-check .net-result { color: #15714d; font-size: 14px; font-weight: 500; }
    .net-check .net-notice, .net-invalid { color: #ad361a; }
    .net-check p { margin: 3px 0 8px; line-height: 1.45; }
</style>

<div class="mdl-grid">
    <!-- Linke Spalte 50%-->
    <div class="mdl-cell mdl-cell--6-col">
        <!-- Netzwerk Einstellungen -->
        <div ng-init="getNetworkSettings()"
             class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col mdl-cell--top">
            <div class="mdl-card__title">
                <h2 class="mdl-card__title-text">Netzwerk</h2>
            </div>
            <div class="mdl-card__supporting-text">
                <p ng-if="!network.ready && !network.failed" role="status">Netzwerkeinstellungen werden geladen …</p>
                <div ng-if="network.failed" role="alert">
                    Netzwerkeinstellungen konnten nicht geladen werden.
                    <button type="button" class="mdl-button mdl-js-button" ng-click="getNetworkSettings()">Erneut laden</button>
                </div>
                <ng-form name="networkForm" ng-show="network.ready">
                    <div class="mdl-grid">

                        <p class="mdl-cell mdl-cell--5-col">
                            IP-Adresse automatisch (DHCP)</p>
                        <md-switch class="mdl-cell mdl-cell--1-col" ng-true-value="'dhcp'"
                                   ng-false-value="''" ng-model="network.dhcp"
                                   aria-label="DHCP verwenden">
                        </md-switch>
                        <div class="mdl-layout-spacer"></div>
                    </div>
                    <div class="mdl-grid">
                        <p class="mdl-cell">IP-Adresse</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input name="ip" ng-model="network.ip" ng-pattern="ipPattern" class="settingsNF" value=""
                                   ng-readonly="network.dhcp === 'dhcp'" ng-required="network.dhcp !== 'dhcp'" aria-label="ip">
                        </md-input-container>
                    </div>
                    <span ng-show="!network.dhcp && networkForm.ip.$invalid" class="net-invalid">Gültige IPv4-Adresse eingeben.</span>


                    <div class="mdl-grid">
                        <p class="mdl-cell ">Gateway</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input class="settingsNF" name="gate" ng-pattern="ipPattern" ng-model="network.gate"
                                   ng-readonly="network.dhcp === 'dhcp'" aria-label="gate">
                        </md-input-container>
                    </div>
                    <span ng-show="!network.dhcp && networkForm.gate.$invalid" class="net-invalid">Gateway-Adresse prüfen.</span>

                    <div class="mdl-grid">
                        <p class="mdl-cell ">Subnetzmaske</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input class="settingsNF" name="subnetmask" ng-pattern="ipPattern" ng-model="network.subnet"
                                   ng-readonly="network.dhcp === 'dhcp'" ng-required="network.dhcp !== 'dhcp'" aria-label="subnet">
                        </md-input-container>
                    </div>
                    <span ng-show="!network.dhcp && (networkForm.subnetmask.$invalid || invalidSubnet())"
                          class="net-invalid">Gültige Subnetzmaske eingeben.</span>

                    <div class="mdl-grid">
                        <p class="mdl-cell ">DNS1-Adresse</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input class="settingsNF" name="dns1" ng-pattern="ipPattern" ng-model="network.dns1"
                                   ng-readonly="network.dhcp === 'dhcp'" aria-label="dns1">
                        </md-input-container>
                    </div>
                    <span ng-show="!network.dhcp && networkForm.dns1.$invalid" class="net-invalid">DNS1-Adresse prüfen.</span>

                    <div class="mdl-grid">
                        <p class="mdl-cell ">DNS2-Adresse</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input class="settingsNF" name="dns2" ng-pattern="ipPattern" ng-model="network.dns2"
                                   ng-readonly="network.dhcp === 'dhcp'" aria-label="dns2">
                        </md-input-container>
                    </div>
                    <span ng-show="!network.dhcp && networkForm.dns2.$invalid" class="net-invalid">DNS2-Adresse prüfen.</span>
                    <span ng-show="!network.dhcp && duplicateDns()" class="net-invalid">DNS2 leer lassen oder eine andere Adresse wählen.</span>

                    <div class="mdl-grid">
                        <p class="mdl-cell">MAC-Adresse</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input id="mac" style="color:gray" ng-model="network.mac" readonly aria-label="mac">
                        </md-input-container>
                    </div>
                </ng-form>
                <section class="net-check" aria-label="Verbindungstest">
                    <button type="button" ng-click="testConnection()"
                            ng-disabled="connectionTest.busy || network.saving || network.test == -1"
                            class="mdl-button mdl-js-button mdl-js-ripple-effect">Verbindung testen</button>
                    <small ng-if="!connectionTest.busy && !connectionTest.rows">Ping vom Server · ca. 5 Sekunden</small>
                    <div role="status" aria-live="polite">
                        <p ng-if="connectionTest.busy">Router, Internet und DNS werden geprüft …</p>
                        <p ng-if="connectionTest.error" class="net-notice">{{connectionTest.error}}</p>
                        <div ng-if="connectionTest.rows">
                            <p><small>{{connectionTest.checked}}</small></p>
                            <div class="net-row" ng-repeat="row in connectionTest.rows">
                                <span><strong>{{row.label}}</strong> <small>{{row.target}}</small></span>
                                <span class="net-result" ng-class="{'net-notice': !row.ok}">{{row.text}}</span>
                            </div>
                            <p ng-if="connectionTest.hint">{{connectionTest.hint}}</p>
                            <button type="button" ng-click="copyConnectionTest()" class="mdl-button mdl-js-button">Ergebnis kopieren</button>
                            <small ng-if="connectionTest.copied">Kopiert</small>
                            <small ng-if="connectionTest.copied === false">Bitte die Werte manuell kopieren.</small>
                        </div>
                    </div>
                </section>
                <div ng-show="network.ready">
                    <div class="mdl-card__title">
                        <h2 class="mdl-card__title-text">WLAN-Einstellungen</h2>
                    </div>
                    <div class="mdl-grid">
                      <h6 ng-if="network.wlanfailed == 'true'">
                        Wlan-Verbindung fehlgeschlagen, bitte vergewissern Sie sich ob die eingegebenen Daten korrekt sind!
                      </h6>
                    </div>
                    <div class="mdl-grid">
                        <p class="mdl-cell mdl-cell--5-col">
                            WLAN verwenden</p>
                        <md-switch class="mdl-cell mdl-cell--1-col" ng-true-value="'1'"
                                   ng-false-value="'0'" ng-model="network.wlan"
                                   aria-label="WLAN verwenden">
                        </md-switch>
                        <div class="mdl-layout-spacer"></div>
                    </div>
                    <div class="mdl-grid">
                        <p class="mdl-cell">MAC-Adresse</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input id="wlanmac" style="color:gray" ng-model="network.macwlan" readonly aria-label="macwlan">
                        </md-input-container>
                    </div>
                    <div class="mdl-grid">
                        <p class="mdl-cell">Test-IP</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input id="wlanip" style="color:gray" ng-model="network.ipwlan" readonly aria-label="ipwlan">
                        </md-input-container>
                    </div>
                    <div class="mdl-grid">
                        <p class="mdl-cell">SSID</p>
                        <md-select placeholder="{{network.ssid}}" aria-label="WLAN auswählen" ng-model="network.ssid"
                                   md-on-open="loadWifiList()"
                                   class="mdl-cell md-no-underline" style="color: #545454">
                            <md-option ng-repeat="wifiname in network.wifilist track by wifiname" ng-value="wifiname">{{wifiname}}</md-option>
                        </md-select>
                    </div>
                    <div class="mdl-grid">
                        <p class="mdl-cell">Passwort</p>
                        <md-input-container class="md-block mdl-cell settingsN">
                            <input ng-model="network.psk" type="text" aria-label="wlanpassword">
                        </md-input-container>
                    </div>
                    <div class="mdl-grid">
                      <h6 ng-if="network.test == 1">
                        Wlan-Test erfolgreich. Wlan kann verwendet werden.
                      </h6>
                      <h6 ng-if="network.test == 0">
                        Wlan-Test fehlgeschlagen
                      </h6>
                      <div class="mdl-grid" style="margin: 0" ng-if="network.test == -1">
                          <md-progress-circular class="mdl-cell mdl-cell--2-col"
                            md-mode="indeterminate" md-diameter="30"></md-progress-circular>
                          <h6 class="mdl-cell mdl-cell--10-col">
                            Test läuft... (Dauer ca. 1 Minute)
                          </h6>
                          </div>
                    </div>
                    <div class="mdl-grid" ng-if="network.wlan == '1'">
                        Bei bestehender Wlan-Verbindung sollte kein Wlan-Test durchgeführt werden. Dies kann
                        zu Komplikationen führen, sodass der Server nur mehr über die Backup-Adresse erreichbar ist.
                    </div>
                    <span ng-show="network.wlan === '1' && !network.ssid" class="net-invalid">WLAN auswählen.</span>
                </div>
            </div>
            <div class="mdl-card__actions mdl-card--border">
                <button ng-click="setNetworkSettings(networkForm)" ng-disabled="!canSaveNetwork(networkForm)"
                        class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
                    Speichern
                </button>
                  <button ng-click="testWlan()" ng-disabled="!network.ready || network.saving || connectionTest.busy || network.test == -1 || network.wlan == '1'"
                          class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
                      Wlan-Test
                  </button>
            </div>
            <div class="mdl-card__menu">
                <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
                    <i class="material-icons">info</i>
                    <md-tooltip md-direction="bottom">
                        der Server unterstützt DHCP und statische IP-Adressen.<br>
                        Wenn der Server von einer Loxone oder anderem Netzwerkgerät aus angesprochen wird,<br>
                        sollte eine statische IP verwendet werden.<br>
                    </md-tooltip>
                </button>
            </div>
        </div>

        <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--top mdl-cell--12-col">
            <div class="mdl-card__title">
                <h2 class="mdl-card__title-text">Ifconfig</h2>
            </div>
            <div class="mdl-card__supporting-text">
                <?php echo str_replace("\n", "<br>", shell_exec("ifconfig")); ?>
            </div>
            <div class="mdl-card__menu">
                <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
                    <i class="material-icons">info</i>
                    <md-tooltip md-direction="bottom">
                        Zeigt die Netwerk-Interfaces des Servers.
                    </md-tooltip>
                </button>
            </div>
        </div>
    </div>
    <!-- Rechte Spalte 50% -->
    <!-- Webinterface Einstellungen-->
    <div class="mdl-grid mdl-cell--6-col" style="height: 0">
        <div ng-init="getWebinterfaceSettings()"
                 class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--top mdl-cell--12-col">
                <div class="mdl-card__title">
                    <h2 class="mdl-card__title-text">Webinterface</h2>
                </div>
                <div class="mdl-card__supporting-text">
                    <ng-form name="webForm">
                        <div class="mdl-grid">
                            <p class="mdl-cell ">Benutzername</p>
                            <md-input-container class="md-block mdl-cell settingsW">
                                <input style="color:gray" ng-model="admin" readonly aria-label="username">
                            </md-input-container>
                        </div>

                        <div class="mdl-grid">
                            <p class="mdl-cell ">Passwort</p>
                            <md-input-container class="md-block mdl-cell settingsW">
                                <input name="password" required ng-model="settings.password" type="text" aria-label="password"
                                    ng-pattern="webForm.password.$dirty && passwordPattern" aria-controls="password-help" aria-describedby="password-help">
                            </md-input-container>
                            <div>
                              <i class="material-icons">info</i>
                              <md-tooltip md-direction="bottom" style="font-size: 1em">
                                Erlaubte Zeichen: a-z A-Z ß 0-9 ! &quot; § % / ( ) = ? * ' (Keine Leerzeichen!)
                              </md-tooltip>
                            </div>
                        </div>
                        <div class="mdl-grid">
                            <span ng-show="webForm.password.$dirty && webForm.password.$invalid" style="color:red">Passwort ungültig!</span>
                        </div>
                        <div class="mdl-grid">
                            <p class="mdl-cell ">Port Webinterface</p>
                            <md-input-container class="md-block mdl-cell settingsW">
                                <input name="port" required ng-model="settings.port" type="number" aria-label="port">
                            </md-input-container>
                            <div>
                              <i class="material-icons">info</i>
                              <md-tooltip md-direction="bottom" style="font-size: 1em">
                                Erlaubte Portnummern: 80 bis 65535
                              </md-tooltip>
                            </div>
                        </div>
                    </ng-form>
                </div>
                <div class="mdl-card__actions mdl-card--border">
                    <button ng-click="setWebinterfaceSettings()"
                            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
                        Speichern
                    </button>
                </div>
                <div class="mdl-card__menu">
                    <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
                        <i class="material-icons">info</i>
                        <md-tooltip md-direction="bottom">
                            Hier können Sie den Login des Webinterface ändern.
                        </md-tooltip>
                    </button>
                </div>
            </div>
        <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--top mdl-cell--12-col">
                <div class="mdl-card__title">
                    <h2 class="mdl-card__title-text">Werkseinstellungen</h2>
                </div>
                <div class="mdl-card__supporting-text">
                    <center>
                        <h5>Auf Werkseinstellungen zurücksetzen</h5>
                    </center>
                    <br>
                    <b>Bereiche zum Zurücksetzen wählen:</b>

                    <br>
                    <div class="mdl-grid">
                        <label class="mdl-cell mdl-cell--5-col">Usb-Geräte</label>
                        <md-switch class="mdl-cell" ng-model="resetcb.usb" aria-label="Switch 1">
                        </md-switch>
                        <div class="mdl-layout-spacer"></div>
                    </div>
                    <div class="mdl-grid">
                        <label class="mdl-cell mdl-cell--5-col">Netzwerk</label>
                        <md-switch class="mdl-cell" ng-model="resetcb.network" aria-label="Switch 1">
                        </md-switch>
                        <div class="mdl-layout-spacer"></div>
                    </div>
                    <div class="mdl-grid">
                        <label class="mdl-cell mdl-cell--5-col">Playlists</label>
                        <md-switch class="mdl-cell" ng-model="resetcb.playlists" aria-label="Switch 1">
                        </md-switch>
                        <div class="mdl-layout-spacer"></div>
                    </div>
                </div>
                <div class="mdl-card__actions mdl-card--border">
                    <button ng-click="reset()" ng-disabled="resetcb.network==false && resetcb.usb==false && resetcb.playlists==false" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
                        Zurücksetzen
                    </button>
                </div>
                <div class="mdl-card__menu">
                    <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
                        <i class="material-icons">info</i>
                        <md-tooltip md-direction="bottom">
                            Hier können einzelne Komponenten des Servers auf Werkseinstellungen zurückgesetzt werden.
                        </md-tooltip>
                    </button>
                </div>
            </div>
    </div>
</div>
