<div class="mdl-card__title">
    <h2 class="mdl-card__title-text">InnoTune-Update</h2>
</div>
<div class="mdl-card__supporting-text">
    <p>Installierte Version: <?= htmlspecialchars(trim((string) file_get_contents('/var/www/version.txt')), ENT_QUOTES, 'UTF-8') ?></p>
    <div aria-live="polite" ng-switch="piUpdate.state">
        <p ng-switch-when="checking">Version wird geprüft …</p>
        <p ng-switch-when="none">Kein Update verfügbar.</p>
        <p ng-switch-when="current">Kein neueres Update verfügbar.</p>
        <div ng-switch-when="available">
            <p>Version {{piUpdate.latest}} ist verfügbar.</p>
            <a ng-href="{{piUpdate.release_url}}" target="_blank" rel="noopener noreferrer">{{piUpdate.release_url}}</a>
        </div>
        <p ng-switch-when="error">Die Versionsprüfung ist fehlgeschlagen. Bitte später erneut versuchen.</p>
    </div>
</div>
<div class="mdl-card__actions mdl-card--border">
    <button ng-click="checkPiUpdate()" ng-disabled="piUpdate.state === 'checking'"
            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">Auf Updates prüfen</button>
</div>
