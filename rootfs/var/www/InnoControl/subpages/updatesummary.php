<div class="mdl-cell--top mdl-cell mdl-cell--6-col">
  <div ng-if="invalidEqZones.length || eqStatusUnavailable"
       class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
      <h2 class="mdl-card__title-text">Equalizer</h2>
    </div>
    <div class="mdl-card__supporting-text">
      <p ng-if="eqStatusUnavailable">Der aktuelle Zustand der Equalizer konnte nicht geprüft werden.</p>
      <div ng-if="invalidEqZones.length">
        <p>Für folgende Geräte ist das Equalizer-Profil unlesbar. Die Audiowiedergabe kann ausfallen.</p>
        <ul><li ng-repeat="zone in invalidEqZones track by zone">{{eqZoneLabel(zone)}}</li></ul>
        <p>Unter <a href="#volumemixer">Lautstärke</a> das jeweilige Gerät wählen und im Bereich <b>Equalizer</b> auf <b>Zurücksetzen</b> klicken.</p>
      </div>
    </div>
  </div>

  <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell--top mdl-cell mdl-cell--12-col">
    <?php include __DIR__ . '/pi_update_card.php'; ?>
  </div>

  <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col"
    ng-init="getLmsWaState()">
    <div class="mdl-card__title">
      <h2 class="mdl-card__title-text">Logitech Media Server</h2>
    </div>
    <div class="mdl-card__supporting-text">
      <div ng-if="lmsstate == 'ok'">
        <h5>Status</h5>
      </div>
      <div ng-if="lmsstate != 'ok'">
        <h5 style="color:#ff362f">Status</h5>
      </div>
      <?php
      $host = 'localhost';
      if ($socket = @ fsockopen($host, 9000, $errno, $errstr, 30)) {
        echo "online";
      } else {
        echo 'offline';
      }
      ?>
      <h5>Workaround Random Play</h5>
      <md-switch ng-change="switchLmsWaState()" ng-model="lmswastate" ng-true-value="true" ng-false-value="false"
                 aria-label="Switch 1">

      </md-switch>
    </div>
    <div class="mdl-card__actions mdl-card--border">
      <button ng-click='resetLms()' class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect" >
          Reset LMS
      </button>
      <a class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
         href="/log/lmswa.log">
          Workaround-Log
      </a>
      <button class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
            ng-click="resetWaLog()">
          Reset Workaround-Log
      </button>
    </div>
    <div class="mdl-card__menu">
        <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
            <i class="material-icons">info</i>
            <md-tooltip md-direction="bottom">
                Zeigt den Status des Logitech Media Servers.<br>
                Hier kann der Server zurückgesetzt werden.
            </md-tooltip>
        </button>
    </div>
  </div>

  <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
      <h2 class="mdl-card__title-text">Pulseaudio</h2>
    </div>
    <div class="mdl-card__supporting-text" ng-init="getPa()">
      Ein laufender Pulseaudioprozess kann zu Komplikationen mit der Audiowiedergabe führen.<br><br>
      Installiert: {{pastatus.installed}}<br>
      Läuft: {{pastatus.running}}
    </div>
    <div class="mdl-card__actions mdl-card--border">
      <button ng-click='removePa()' class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
          Pulseaudio deinstallieren
      </button>
    </div>
  </div>

  <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
      <h2 class="mdl-card__title-text">TCP-Dump</h2>
    </div>
    <div class="mdl-card__supporting-text">
      TCP-Dump zeichnet die Pakete die zum Server gesenden werden auf.<br>
      Damit kann besser analysiert werden welche Netzwerkkomponente Befehle zum Server sendet.<br><br>
      Läuft: <span ng-if="logportsRunning == true">Ja</span>
      <span ng-if="logportsRunning == false">Nein</span>
    </div>
    <div class="mdl-card__actions mdl-card--border">
      <button ng-click='setLogPorts()'
              class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
          <span ng-if="logports == true">Stop</span>
          <span ng-if="logports == false">Start</span>
      </button>
      <a href="/log/logports.tar.gz" class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
          Download
      </a>
    </div>
  </div>
</div>

<div class="mdl-cell mdl-cell--6-col">
<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
  <div class="mdl-card__title">
    <h2 class="mdl-card__title-text">LMS-Log</h2>
  </div>
  <div class="mdl-card__supporting-text">
    <div ng-if="collapseLL == false">
      <?php echo str_replace("\n", "<br>", shell_exec("head -5 /var/log/squeezeboxserver/server.log")); ?>
    </div>
    <div ng-if="collapseLL != false">
      <?php echo str_replace("\n", "<br>", shell_exec("cat /var/log/squeezeboxserver/server.log")); ?>
    </div>
  </div>
  <div class="mdl-card__actions mdl-card--border">
    <a class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
       href="/api/helper.php?lmslog">
        Speichern
    </a>
    <button class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
            ng-click="setCollapseLL()" ng-if="collapseLL == false">
      Mehr Anzeigen
    </button>
    <button class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
            ng-click="setCollapseLL()" ng-if="collapseLL == true">
      Weniger Anzeigen
    </button>
  </div>
</div>
</div>
