<div class="mdl-cell--top mdl-cell mdl-cell--6-col">
  <?php include __DIR__ . '/watchdog.php'; ?>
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

  <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
      <h2 class="mdl-card__title-text">Logitech Media Server</h2>
    </div>
    <div class="mdl-card__supporting-text">
      <h5>Status</h5>
      <span ng-if="watchdog.lmsStopped">Manuell gestoppt</span>
      <span ng-if="!watchdog.lmsStopped">{{watchdog.lmsDetail || 'Status wird geprüft …'}}</span>
    </div>
    <div class="mdl-card__menu">
        <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
            <i class="material-icons">info</i>
            <md-tooltip md-direction="bottom">
                Zeigt den Status des Logitech Media Servers.
            </md-tooltip>
        </button>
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
