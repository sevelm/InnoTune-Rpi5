<p class="mdl-cell--12-col" style="margin:0; padding:0" ng-init="getKnxVersion()">{{knxversion}}</p>
<p class="mdl-cell--12-col" ng-init="checkKnx()" ng-show="knxinstalled === false">KNXD ist nicht installiert.</p>
<section class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--12-col" style="min-height:0"
    ng-controller="KnxBusMonitorController">
    <div class="mdl-card__title" style="flex-wrap:wrap; gap:0.75rem">
        <h2 class="mdl-card__title-text">KNX-Busmonitor</h2>
        <button type="button" ng-if="monitor.state !== 'live' && monitor.state !== 'starting'"
            class="mdl-button mdl-js-button mdl-button--colored" ng-click="startBusMonitor()">Busmonitor starten</button>
        <button type="button" ng-if="monitor.state === 'live' || monitor.state === 'starting'"
            class="mdl-button mdl-js-button mdl-button--colored" ng-click="stopBusMonitor()">Busmonitor stoppen</button>
        <span role="status" ng-switch="monitor.state">
            <span ng-switch-when="starting">Verbindung wird aufgebaut …</span>
            <span ng-switch-when="live">Live</span>
            <span ng-switch-when="stopped">Gestoppt</span>
        </span>
    </div>
    <div ng-if="monitor.error" class="mdl-card__supporting-text" role="alert" ng-bind="monitor.error"></div>
    <div ng-if="monitor.state === 'live' || monitor.rows.length" class="mdl-card__supporting-text mdl-grid">
        <md-input-container class="mdl-cell mdl-cell--4-col">
            <label>Absender filtern</label>
            <input ng-model="monitor.source" placeholder="z. B. 2.1.3">
        </md-input-container>
        <md-input-container class="mdl-cell mdl-cell--4-col">
            <label>Gruppenadresse filtern</label>
            <input ng-model="monitor.destination" placeholder="z. B. 2/1/31">
        </md-input-container>
        <div class="mdl-cell mdl-cell--12-col" style="overflow:auto; max-height:24rem">
            <table class="mdl-data-table" style="width:100%">
                <caption style="text-align:left">Letzte 120 Gruppentelegramme · neueste zuerst</caption>
                <thead><tr>
                    <th scope="col">Uhrzeit</th><th scope="col">Absender</th><th scope="col">Gruppenadresse</th>
                    <th scope="col">Vorgang</th><th scope="col">Rohwert (Hex)</th><th scope="col">Bedeutung</th>
                </tr></thead>
                <tbody>
                    <tr ng-repeat="row in monitor.rows | filter:matchesKnxAddress as visibleRows track by row.id">
                        <td>{{row.time | date:'HH:mm:ss.sss'}}</td><td>{{row.source}}</td><td>{{row.destination}}</td>
                        <td>{{row.operation}}</td><td>{{row.raw || '–'}}</td><td>{{row.meaning || '–'}}</td>
                    </tr>
                    <tr ng-if="!visibleRows.length"><td colspan="6" style="text-align:left">
                        {{monitor.rows.length ? 'Kein Telegramm passt zum Filter.' : 'Noch kein Gruppentelegramm empfangen.'}}
                    </td></tr>
                </tbody>
            </table>
        </div>
    </div>
</section>
<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--6-col" ng-init="getKnxSettings()">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">KNX-Verbindung</h2>
    </div>
    <div class="mdl-card__supporting-text mdl-grid">
        <ng-form name="knxConnectionForm" class="mdl-cell mdl-cell--12-col mdl-grid" style="padding:0">
            <fieldset ng-disabled="!knxForm.loaded || knxForm.busy" class="mdl-cell mdl-cell--12-col mdl-grid" style="padding:0; border:0">
                <md-input-container class="md-block mdl-cell mdl-cell--6-col">
                    <label>Verbindungsart</label>
                    <md-select ng-model="knx.type" required ng-disabled="!knxForm.loaded || knxForm.busy" ng-change="editKnxConnection()">
                        <md-option value="1">KNX-USB</md-option>
                        <md-option value="2">KNX/IP-Routing</md-option>
                        <md-option value="3">KNX/IP-Tunneling</md-option>
                    </md-select>
                </md-input-container>
                <md-input-container class="md-block mdl-cell mdl-cell--6-col">
                    <label>Physikalische KNX-Adresse des InnoServers</label>
                    <input name="address" ng-model="knx.address" required ng-pattern="knxAddressPattern"
                        ng-change="editKnxConnection()" placeholder="1.1.200">
                    <span ng-if="knxConnectionForm.address.$error.pattern">Format 0–15.0–15.0–255, zum Beispiel 1.1.200.</span>
                </md-input-container>
                <md-input-container ng-if="knx.type === '2'" class="md-block mdl-cell mdl-cell--8-col">
                    <label>Multicast-Adresse</label>
                    <input name="multicast" ng-model="knx.multicast" required ng-change="editKnxConnection()" placeholder="224.0.23.12">
                </md-input-container>
                <md-input-container ng-if="knx.type === '3'" class="md-block mdl-cell mdl-cell--8-col">
                    <label>IPv4-Adresse des KNX-Gateways</label>
                    <input name="gateway" ng-model="knx.gateway" required ng-change="editKnxConnection()" placeholder="192.168.1.20">
                </md-input-container>
                <md-input-container ng-if="knx.type === '2' || knx.type === '3'" class="md-block mdl-cell mdl-cell--4-col">
                    <label>UDP-Port</label>
                    <input name="port" ng-model="knx.port" type="number" min="1" max="65535" step="1" required ng-change="editKnxConnection()">
                </md-input-container>
                <md-input-container ng-if="knx.type === '2'" class="md-block mdl-cell mdl-cell--12-col">
                    <label>Netzwerkschnittstelle</label>
                    <md-select ng-model="knx.interface" ng-disabled="knxForm.busy" ng-change="editKnxConnection()">
                        <md-option value="">Automatisch</md-option>
                        <md-option ng-repeat="name in knxForm.interfaces" ng-value="name">{{name}}</md-option>
                    </md-select>
                </md-input-container>
                <md-checkbox ng-if="knx.type === '3'" ng-model="knx.nat" ng-disabled="knxForm.busy" ng-change="editKnxConnection()"
                    class="mdl-cell mdl-cell--12-col">NAT-Modus verwenden</md-checkbox>
            </fieldset>
        </ng-form>
        <div class="mdl-cell mdl-cell--12-col" ng-if="knxForm.loaded && knx.type !== '1'">
            <button type="button" class="mdl-button mdl-button--colored mdl-js-button" ng-click="findKnxGateways()"
                ng-disabled="knxDiscovery.busy || knxForm.busy">KNX/IP-Geräte suchen</button>
            <p ng-if="knxDiscovery.busy" role="status">Suche im lokalen Netzwerk …</p>
            <p ng-if="knxDiscovery.error" role="alert">{{knxDiscovery.error}}</p>
            <p ng-if="knxDiscovery.searched && !knxDiscovery.devices.length">Kein Gerät hat geantwortet. Du kannst die Adresse von Hand eintragen.</p>
            <ul ng-if="knxDiscovery.devices.length">
                <li ng-repeat="device in knxDiscovery.devices">
                    <strong>{{device.name}}</strong> · {{device.ip}}
                    <span ng-if="device.routing"> · Routing</span><span ng-if="device.tunneling"> · Tunneling</span>
                    <button type="button" ng-if="knxGatewayFits(device)" ng-disabled="knxForm.busy" ng-click="pickKnxGateway(device)"
                        class="mdl-button mdl-button--colored">Übernehmen</button>
                </li>
            </ul>
        </div>
        <div class="mdl-cell mdl-cell--12-col" ng-if="knxForm.loaded && knx.type === '1'" ng-init="refreshKnxUsb()">
            <h6>KNX-USB-Schnittstellen</h6>
            <p ng-if="knxUsb.busy" role="status">Bitte warten …</p>
            <p ng-if="knxUsb.error" role="alert" ng-bind="knxUsb.error"></p>
            <div ng-if="knxUsb.loaded" aria-live="polite">
                <p ng-if="!knxUsb.devices.length">Keine KNX-USB-Schnittstelle erkannt.</p>
                <p ng-repeat="device in knxUsb.devices track by device.port">
                    <strong>{{device.name}}</strong> ({{device.vendor}}:{{device.product}})<br>
                    <span ng-if="device.known && device.allowed">Für den KNX-Dienst freigegeben.</span>
                    <span ng-if="device.known && !device.allowed">Modell bekannt. Dem KNX-Dienst fehlen die Zugriffsrechte.</span>
                    <span ng-if="!device.known">Neue Schnittstelle erkannt.</span>
                    <button type="button" ng-if="!device.known || !device.allowed" ng-click="grantKnxUsb(device, $event)"
                        class="mdl-button mdl-button--colored mdl-js-button">Für KNX freigeben</button>
                </p>
                <details>
                    <summary>Freigegebene USB-Modelle ({{knxUsb.models.length}})</summary>
                    <ul>
                        <li ng-repeat="model in knxUsb.models">{{model.name}} ({{model.vendor}}:{{model.product}})</li>
                    </ul>
                </details>
            </div>
            <button type="button" ng-click="refreshKnxUsb()" ng-disabled="knxUsb.busy"
                class="mdl-button mdl-button--colored mdl-js-button">Geräteliste aktualisieren</button>
        </div>

        <div class="mdl-cell mdl-cell--12-col">
            <h6>Verbindungsstatus</h6>
            <p ng-if="knxForm.loaded">KNX bei Systemstart · {{knxForm.running ? 'Ein' : 'Aus'}}</p>
            <p ng-if="knxDiag.error" role="alert">{{knxDiag.error}}</p>
            <div ng-if="knxDiag.data" aria-live="polite">
                <p>KNX-Dienst · {{knxServiceStates[knxDiag.data.service] || 'Status unbekannt'}}
                    <span ng-if="knxModes[knxDiag.data.activeMode]"> · {{knxModes[knxDiag.data.activeMode]}}</span></p>
                <p ng-if="knxDiag.data.activeMode === 'tunnel'" ng-switch="knxDiag.data.tunnel">
                    <span ng-switch-when="established">Tunnelaufbau vom Gateway bestätigt.</span>
                    <span ng-switch-when="connected">Tunnel verbunden.</span>
                    <span ng-switch-when="disconnected">Tunnel getrennt.</span>
                    <span ng-switch-default>Tunnelstatus unbekannt.</span>
                </p>
                <p ng-if="knxDiag.data.lastTelegram">Letztes Gruppentelegramm · {{knxDiag.data.lastTelegram * 1000 | date:'dd.MM.yyyy HH:mm:ss'}}</p>
                <p ng-if="!knxDiag.data.lastTelegram">Für diesen Dienststart wurde noch kein Gruppentelegramm beobachtet.</p>
            </div>
            <details>
                <summary>Listener und Rückmeldedienst</summary>
                <p ng-if="!knxprocess.loaded">Prozessstatus unbekannt.</p>
                <p ng-if="knxprocess.loaded">Listener · {{knxprocess.listener == 1 ? 'Läuft' : (knxprocess.listener > 1 ? 'Mehrfach gestartet' : 'Gestoppt')}}</p>
                <p ng-switch="knxDiag.data.feedback">Rückmeldedienst ·
                    <span ng-switch-when="subscribed">Mit Lyrion verbunden</span>
                    <span ng-switch-when="connecting">Wartet auf Lyrion</span>
                    <span ng-switch-when="stopped">Gestoppt</span>
                    <span ng-switch-when="failed">Fehlgeschlagen</span>
                    <span ng-switch-default>Status unbekannt</span>
                </p>
            </details>
            <button type="button" class="mdl-button mdl-js-button mdl-button--colored" ng-click="refreshKnxStatus()"
                ng-disabled="knxDiag.busy || knxForm.busy">Status aktualisieren</button>
        </div>
        <div ng-if="knxForm.helpOpen" id="knxConnectionHelp" class="mdl-cell mdl-cell--12-col">
            <h6>Hilfe zur KNX-Verbindung</h6>
            <p><strong>KNX-USB</strong> verwenden, wenn die Schnittstelle direkt am InnoServer steckt. Ein neues erkanntes Modell kannst du in der Geräteliste für KNX freigeben.</p>
            <p><strong>KNX/IP-Routing</strong> verwenden, wenn ein KNX/IP-Router die Telegramme im LAN per Multicast verteilt. Trage die in ETS eingestellte Multicast-Adresse ein. Üblich sind 224.0.23.12 und UDP-Port 3671. Bei mehreren Netzwerkanschlüssen kannst du das LAN des Routers auswählen.</p>
            <p><strong>KNX/IP-Tunneling</strong> verbindet den InnoServer direkt mit einer KNX/IP-Schnittstelle. Trage deren IPv4-Adresse und UDP-Port ein. Das Gateway benötigt einen freien Tunnelplatz. Aktiviere NAT nur, wenn zwischen Server und Gateway eine Adressübersetzung stattfindet. Für ein Gateway mit aktiviertem KNX IP Secure wird ein für klassisches Tunneling freigegebener Zugang benötigt.</p>
            <p><strong>Physikalische KNX-Adresse</strong> ist die für den InnoServer vorgesehene Geräteadresse aus deinem ETS-Projekt. Beim Tunneling vergibt das Gateway die Tunneladresse.</p>
            <p><strong>Einrichten und prüfen.</strong> Mit „KNX/IP-Geräte suchen“ findest du Geräte im lokalen Netzwerk. „Übernehmen“ trägt die gefundenen Daten ins Formular ein. Mit „Speichern“ sicherst du die Einstellungen, mit „Start“ startest oder verbindest du KNX neu. „Status aktualisieren“ zeigt den letzten beobachteten Busverkehr. Ein ruhiger Bus kann auch bei funktionierender Verbindung ohne Zeitangabe bleiben.</p>
        </div>
        <p ng-if="knxForm.error" class="mdl-cell mdl-cell--12-col" role="alert">{{knxForm.error}}
            <button type="button" ng-if="!knxForm.loaded" ng-click="getKnxSettings()" ng-disabled="knxForm.busy"
                class="mdl-button mdl-js-button mdl-button--colored">Erneut laden</button></p>
        <p ng-if="knxForm.message" class="mdl-cell mdl-cell--12-col" role="status">{{knxForm.message}}</p>
    </div>
    <div class="mdl-card__actions mdl-card--border">
        <button ng-style="knxForm.changed && {'color':'indianred'}" ng-click="saveKnxSettings(knxConnectionForm.$valid)"
            ng-disabled="!knxForm.loaded || !knxForm.changed || knxForm.busy || knxConnectionForm.$invalid" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Speichern
        </button>
        <button ng-click="restartKnx()" ng-disabled="knxForm.busy || !knxForm.loaded || knxForm.changed" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Start
        </button>
        <button ng-click="stopKnx()" ng-disabled="knxForm.busy || !knxForm.loaded" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Stop
        </button>
    </div>
    <div class="mdl-card__menu">
        <button type="button" aria-label="Hilfe zur KNX-Verbindung" ng-attr-aria-expanded="{{!!knxForm.helpOpen}}"
            aria-controls="knxConnectionHelp" ng-click="knxForm.helpOpen = !knxForm.helpOpen"
            class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
            <i class="material-icons" aria-hidden="true">info</i>
            <md-tooltip md-direction="bottom">Hilfe zur KNX-Verbindung</md-tooltip>
        </button>
    </div>
</div>

<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--6-col">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">Befehl hinzufügen</h2>
    </div>
    <div class="mdl-card__supporting-text mdl-grid">
        <h6 class="mdl-cell mdl-cell--3-col">Gruppen-Adresse:<br>(z.B.: 1/6/6)</h6>
        <ng-form name="knxGroupForm" class="md-block mdl-cell mdl-cell--9-col">
            <md-input-container class="md-block mdl-cell mdl-cell--12-col">
                <input aria-label="name" name="name" ng-model="knxcmd.group" ng-required=""
                    ng-pattern="knxGroupPattern" ng-change="knxcmd.changed=true">
            </md-input-container>
            <span ng-show="knxGroupForm.name.$error.pattern" style="color:indianred">ungültige Gruppen-Adresse!</span>
        </ng-form>

        <h6 class="mdl-cell mdl-cell--3-col">Modus:</h6>
        <md-select placeholder="{{knxcmd.type}}" ng-model="knxcmd.type" ng-change="knxcmd.changed=true"
            class="md-block mdl-cell mdl-cell--9-col md-no-underline" style="color: #545454">
            <md-option value="0" ng-selected="true">Ein/Aus</md-option>
            <md-option value="1">Wert</md-option>
            <md-option value="2">Dimmer</md-option>
        </md-select>

        <h6 class="mdl-cell mdl-cell--3-col" ng-if="knxcmd.type == 2">Dimmer-Typ:</h6>
        <md-select ng-if="knxcmd.type == 2" placeholder="{{knxcmd.dimmertype}}"
            ng-model="knxcmd.dimmertype" ng-change="knxcmd.changed=true"
            class="md-block mdl-cell mdl-cell--9-col md-no-underline" style="color: #545454">
            <md-option value="1">Radio Ein/Weiter/Aus</md-option>
            <md-option value="2">Lautstärke lauter/leiser</md-option>
        </md-select>

        <h6 class="mdl-cell mdl-cell--3-col" ng-if="knxcmd.type == 0">Befehl Ein:</h6>
        <h6 class="mdl-cell mdl-cell--3-col" ng-if="knxcmd.type == 1">Befehl:</h6>
        <h6 class="mdl-cell mdl-cell--3-col" ng-if="knxcmd.type == 2">Mac-Adresse (Zone):</h6>
        <md-input-container class="md-block mdl-cell mdl-cell--9-col">
            <textarea aria-label="name" name="name" ng-model="knxcmd.cmd"
                ng-change="knxcmd.changed=true"></textarea>
        </md-input-container>

        <h6 class="mdl-cell mdl-cell--12-col" ng-if="knxcmd.type == 1">
            Verwenden Sie bitte &lt;v&gt; als Platzhalter für den Wert.
        </h6>

        <md-checkbox ng-model="knxcmd.next" class="mdl-cell mdl-cell--12-col"
            ng-if="knxcmd.type == 0" ng-change="knxcmd.changed=true">
            Erneutes Einschalten zum Umschalten des Senders verwenden?
        </md-checkbox>

        <h6 class="mdl-cell mdl-cell--3-col" ng-if="knxcmd.type == 0">Befehl Aus:</h6>
        <md-input-container class="md-block mdl-cell mdl-cell--9-col" ng-if="knxcmd.type == 0">
            <textarea aria-label="name" name="name" ng-model="knxcmd.cmdoff"
                ng-change="knxcmd.changed=true"></textarea>
        </md-input-container>
    </div>
    <div class="mdl-card__actions mdl-card--border">
        <button ng-style="knxcmd.changed && {'color':'indianred'}" ng-click="saveKnxCmd()" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Speichern
        </button>
        <button ng-click="resetKnxCmd()" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Abbrechen
        </button>
    </div>
</div>

<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">Befehlweiterleitung</h2>
    </div>
    <div class="mdl-card__supporting-text mdl-grid">
        <div class="mdl-cell mdl-cell--12-col">
            Achtung!<br>
            Wenn die Gruppenadresse einer bestehenden Befehlsweiterleitung geändert wird, bleibt der alte Eintrag vorhanden.<br>
            Dieser Eintrag sollte danach manuell gelöscht werden.
        </div>
        <div class="mdl-cell mdl-cell--2-col">
            <b>Gruppe</b>
        </div>
        <div class="mdl-cell mdl-cell--1-col">
            <b>Typ</b>
        </div>
        <div class="mdl-cell mdl-cell--7-col">
            <b>Befehl bzw. Mac-Adresse (für KNX-Dimmer)</b>
        </div>
        <div class="mdl-cell mdl-cell--2-col"></div>
        <div ng-repeat="savedcmd in knxcmds"
            class="mdl-cell mdl-cell--12-col mdl-grid"
            style="padding: 0; margin: 0">
            <div class="mdl-cell mdl-cell--2-col">{{savedcmd.group}}</div>
            <div class="mdl-cell mdl-cell--1-col">
                <span ng-if="savedcmd.type == 0">
                    Ein/Aus
                </span>
                <span ng-if="savedcmd.type == 1">
                    Wert
                </span>
                <span ng-if="savedcmd.type == 2">
                    Dimmer<br>
                    <span ng-if="savedcmd.dimmertype == 1">
                        Ein/Aus
                    </span>
                    <span ng-if="savedcmd.dimmertype == 2">
                        Lautstärke
                    </span>
                </span>
            </div>
            <div class="mdl-cell mdl-cell--7-col" ng-if="savedcmd.type == 0">
                {{savedcmd.cmd}}<br>
                {{savedcmd.cmdoff}}
            </div>
            <div class="mdl-cell mdl-cell--7-col" ng-if="savedcmd.type == 1">{{savedcmd.cmd}}</div>
            <div class="mdl-cell mdl-cell--7-col" ng-if="savedcmd.type == 2">
                {{savedcmd.cmd}}
            </div>
            <div class="mdl-cell mdl-cell--1-col">
                <button ng-click="editKnxCmd(savedcmd)"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:#000">
                    <i class="material-icons">edit</i>
                </button>
            </div>
            <div class="mdl-cell mdl-cell--1-col">
                <button ng-click="deleteKnxCmd(savedcmd)"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:indianred">
                    <i class="material-icons">delete</i>
                </button>
            </div>
        </div>
    </div>
    <div class="mdl-card__actions mdl-card--border">
        <button ng-click="deleteKnxEmptyAddr()" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Alle Befehle mit leerer Gruppe löschen
        </button>
    </div>
</div>

<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">Rückmeldungen</h2>
    </div>
    <div class="mdl-card__supporting-text mdl-grid">
        <div class="mdl-cell mdl-cell--12-col">
            Hier können Sie die Gruppenadressen eintragen, welche bei einer Veränderung des Status/der
            Lautstärke einer Zone, die eine Rückmeldung erhalten sollen.
        </div>

        <div class="mdl-cell mdl-cell--3-col">
            <b>Name</b>
        </div>
        <div class="mdl-cell mdl-cell--3-col">
            <b>Mac</b>
        </div>
        <div class="mdl-cell mdl-cell--2-col">
            <b>Gruppe Status</b>
        </div>
        <div class="mdl-cell mdl-cell--2-col">
            <b>Gruppe Lautstärke</b>
        </div>
        <div class="mdl-cell mdl-cell--4-col">
        </div>

        <div ng-repeat="dev in devices"
            class="mdl-cell mdl-cell--12-col mdl-grid"
            style="padding: 0; margin: 0">
            <div ng-if="dev.betrieb=='normalbetrieb'"
                class="mdl-cell mdl-cell--12-col mdl-grid"
                style="padding: 0; margin: 0">
                <div class="mdl-cell mdl-cell--3-col">
                    {{dev.name}}
                </div>
                <div class="mdl-cell mdl-cell--3-col">
                    {{dev.mac}}
                </div>
                <div class="mdl-cell mdl-cell--2-col">
                    <md-input-container class="md-block mdl-cell mdl-cell--12-col"
                    style="padding: 0; margin: 0">
                        <input aria-label="status" name="status" ng-model="dev.knx.gpstatus">
                    </md-input-container>
                </div>
                <div class="mdl-cell mdl-cell--2-col">
                    <md-input-container class="md-block mdl-cell mdl-cell--12-col"
                    style="padding: 0; margin: 0">
                        <input aria-label="volume" name="volume" ng-model="dev.knx.gpvolume">
                    </md-input-container>
                </div>
                <div class="mdl-cell mdl-cell--1-col">
                    <button ng-click="saveKnxCallback(dev.mac, dev.knx.gpstatus, dev.knx.gpvolume)"
                        class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                        style="color:#000">
                        <i class="material-icons">save</i>
                    </button>
                </div>
                <div class="mdl-cell mdl-cell--1-col">
                    <button ng-click="clearKnxCallback(dev.mac); dev.knx.gpstatus=''; dev.knx.gpvolume='';"
                        class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                        style="color:#000">
                        <i class="material-icons">clear</i>
                    </button>
                </div>
            </div>
            <div ng-if="dev.betrieb=='geteilterbetrieb'"
                class="mdl-cell mdl-cell--12-col mdl-grid"
                style="padding: 0; margin: 0">
                <div class="mdl-cell mdl-cell--12-col mdl-grid"
                    style="padding: 0; margin: 0">
                    <div class="mdl-cell mdl-cell--3-col">
                        {{dev.nameL}}
                    </div>
                    <div class="mdl-cell mdl-cell--3-col">
                        {{dev.macL}}
                    </div>
                    <div class="mdl-cell mdl-cell--2-col">
                        <md-input-container class="md-block mdl-cell mdl-cell--12-col"
                        style="padding: 0; margin: 0">
                            <input aria-label="status" name="status" ng-model="dev.knx.gpstatusL">
                        </md-input-container>
                    </div>
                    <div class="mdl-cell mdl-cell--2-col">
                        <md-input-container class="md-block mdl-cell mdl-cell--12-col"
                        style="padding: 0; margin: 0">
                            <input aria-label="volume" name="volume" ng-model="dev.knx.gpvolumeL">
                        </md-input-container>
                    </div>
                    <div class="mdl-cell mdl-cell--1-col">
                        <button ng-click="saveKnxCallback(dev.macL, dev.knx.gpstatusL, dev.knx.gpvolumeL)"
                            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                            style="color:#000">
                            <i class="material-icons">save</i>
                        </button>
                    </div>
                    <div class="mdl-cell mdl-cell--1-col">
                        <button ng-click="clearKnxCallback(dev.macL); dev.knx.gpstatusL=''; dev.knx.gpvolumeL='';"
                            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                            style="color:#000">
                            <i class="material-icons">clear</i>
                        </button>
                    </div>
                </div>

                <div class="mdl-cell mdl-cell--12-col mdl-grid"
                    style="padding: 0; margin: 0">
                    <div class="mdl-cell mdl-cell--3-col">
                        {{dev.nameR}}
                    </div>
                    <div class="mdl-cell mdl-cell--3-col">
                        {{dev.macR}}
                    </div>
                    <div class="mdl-cell mdl-cell--2-col">
                        <md-input-container class="md-block mdl-cell mdl-cell--12-col"
                        style="padding: 0; margin: 0">
                            <input aria-label="status" name="status" ng-model="dev.knx.gpstatusR">
                        </md-input-container>
                    </div>
                    <div class="mdl-cell mdl-cell--2-col">
                        <md-input-container class="md-block mdl-cell mdl-cell--12-col"
                        style="padding: 0; margin: 0">
                            <input aria-label="volume" name="volume" ng-model="dev.knx.gpvolumeR">
                        </md-input-container>
                    </div>
                    <div class="mdl-cell mdl-cell--1-col">
                        <button ng-click="saveKnxCallback(dev.macR, dev.knx.gpstatusR, dev.knx.gpvolumeR)"
                            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                            style="color:#000">
                            <i class="material-icons">save</i>
                        </button>
                    </div>
                    <div class="mdl-cell mdl-cell--1-col">
                        <button ng-click="clearKnxCallback(dev.macR); dev.knx.gpstatusR=''; dev.knx.gpvolumeR='';"
                            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                            style="color:#000">
                            <i class="material-icons">clear</i>
                        </button>
                    </div>
                </div>
            </div>
            <div ng-if="dev.betrieb=='deaktiviert'" class="mdl-cell mdl-cell--12-col">
                InnoAmp {{dev.id}} ist deaktiviert.<br>
                Der Amp muss konfiguriert werden, damit dieser hier verwendet werden kann.
            </div>
        </div>
    </div>
</div>

<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--12-col" ng-init="getKnxRadios()">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">Radiosender für Dimmer</h2>
    </div>
    <div class="mdl-card__supporting-text mdl-grid">
        <div class="mdl-cell mdl-cell--12-col">
            Hier können Sie die Liste der Radiosender bearbeiten, die für den KNX-Dimmer verwendet werden.<br>
            Alle Dimmer verwenden diese Liste, also ist es nicht möglich für einzelne Dimmer andere Sender zu benutzen.
        </div>
        <div class="mdl-cell mdl-cell--2-col">
            <b>Name</b>
        </div>
        <div class="mdl-cell mdl-cell--8-col">
            <b>URL</b>
        </div>
        <div class="mdl-cell mdl-cell--2-col"></div>

        <div ng-repeat="radio in knxradios"
            class="mdl-cell mdl-cell--12-col mdl-grid"
            style="padding: 0; margin: 0">
            <div class="mdl-cell mdl-cell--2-col" ng-if="radio.edit == 0">
                {{radio.name}}
            </div>
            <div class="mdl-cell mdl-cell--2-col" ng-if="radio.edit == 1">
                <md-input-container class="md-block mdl-cell mdl-cell--12-col">
                    <input aria-label="name" name="name" ng-model="radio.editname">
                </md-input-container>
            </div>
            <div class="mdl-cell mdl-cell--8-col" ng-if="radio.edit == 0">
                {{radio.url}}
            </div>
            <div class="mdl-cell mdl-cell--8-col" ng-if="radio.edit == 1">
                <md-input-container class="md-block mdl-cell mdl-cell--12-col">
                    <input aria-label="url" name="url" ng-model="radio.editurl">
                </md-input-container>
            </div>
            <div class="mdl-cell mdl-cell--1-col" ng-if="radio.edit == 0">
                <button ng-click="radio.editname = radio.name; radio.editurl = radio.url;radio.edit = 1"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:#000">
                    <i class="material-icons">edit</i>
                </button>
            </div>
            <div class="mdl-cell mdl-cell--1-col" ng-if="radio.edit == 1">
                <button ng-click="saveKnxRadio(radio)"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:#000">
                    <i class="material-icons">save</i>
                </button>
            </div>
            <div class="mdl-cell mdl-cell--1-col" ng-if="radio.edit == 0">
                <button ng-click="deleteKnxRadio(radio)"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:indianred">
                    <i class="material-icons">delete</i>
                </button>
            </div>
            <div class="mdl-cell mdl-cell--1-col" ng-if="radio.edit == 1">
                <button ng-click="radio.edit = 0"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:#000">
                    <i class="material-icons">cancel</i>
                </button>
            </div>
        </div>
        <div class="mdl-cell mdl-cell--12-col">
            <b>Neuen Radiosender hinzufügen:</b>
        </div>
        <div class="mdl-cell mdl-cell--12-col mdl-grid"
            style="padding: 0; margin: 0">
            <div class="mdl-cell mdl-cell--2-col">
                <md-input-container class="md-block mdl-cell mdl-cell--12-col">
                    <input aria-label="name" name="name" ng-model="radioAdd.name">
                </md-input-container>
            </div>
            <div class="mdl-cell mdl-cell--8-col">
                <md-input-container class="md-block mdl-cell mdl-cell--12-col">
                    <input aria-label="url" name="url" ng-model="radioAdd.url">
                </md-input-container>
            </div>
            <div class="mdl-cell mdl-cell--1-col">
                <button ng-click="addKnxRadio()"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:#000">
                    <i class="material-icons">save</i>
                </button>
            </div>
            <div class="mdl-cell mdl-cell--1-col">
                <button ng-click="radioAdd.name = ''; radioAdd.url = ''"
                    class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                    style="color:#000">
                    <i class="material-icons">cancel</i>
                </button>
            </div>
        </div>
    </div>
    <div class="mdl-card__actions mdl-card--border">
        <button ng-click="resetKnxRadios()" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Sender zurücksetzen
        </button>
    </div>
</div>
