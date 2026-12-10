<div class="mdl-card__title">
    <h2 class="mdl-card__title-text">InnoTune-Update</h2>
</div>
<div class="mdl-card__supporting-text">
    <p>Installierte Version: <?= htmlspecialchars(trim((string) file_get_contents('/var/www/version.txt')), ENT_QUOTES, 'UTF-8') ?></p>
    <div aria-live="polite">
        <p ng-if="piUpdate.state === 'checking'">InnoTune und InnoPlayMobile werden geprüft …</p>
        <p ng-if="piUpdate.server" ng-switch="piUpdate.server.state"><b>InnoTune:</b>
            <span ng-switch-when="none">Kein neueres Release veröffentlicht.</span>
            <span ng-switch-when="current">Aktuell.</span>
            <span ng-switch-when="available">Version {{piUpdate.server.latest}} ist verfügbar.</span>
            <span ng-switch-when="unavailable">Für Version {{piUpdate.server.latest}} fehlt ein installierbares Paket.</span>
            <span ng-switch-when="error">Versionsprüfung fehlgeschlagen.</span>
        </p>
        <p ng-if="piUpdate.mobile" ng-switch="piUpdate.mobile.state"><b>InnoPlayMobile:</b>
            <span ng-switch-when="current">Aktuell ({{piUpdate.mobile.installed | limitTo:7}}).</span>
            <span ng-switch-when="available">Update auf {{piUpdate.mobile.latest | limitTo:7}} verfügbar.</span>
            <span ng-switch-when="error">Versionsprüfung fehlgeschlagen.</span>
        </p>
        <p ng-if="piUpdate.state === 'applying'">Update wird installiert …</p>
        <p ng-if="piUpdate.parts.server">InnoTune: {{piUpdate.parts.server === 'error' ? 'Installation fehlgeschlagen. Bitte erneut prüfen.' : 'Aktuell.'}}</p>
        <p ng-if="piUpdate.parts.mobile">InnoPlayMobile: {{piUpdate.parts.mobile === 'error' ? 'Installation fehlgeschlagen. Bitte erneut prüfen.' : 'Aktuell.'}}</p>
        <p ng-if="piUpdate.state === 'expired'">Bitte erneut anmelden und auf Updates prüfen.</p>
        <p ng-if="piUpdate.state === 'busy'">Es läuft bereits ein Update. Bitte anschließend erneut prüfen.</p>
        <p ng-if="piUpdate.state === 'error' && !piUpdate.server">Update-Status konnte nicht ermittelt werden. Bitte erneut prüfen.</p>
    </div>
</div>
<div class="mdl-card__actions mdl-card--border">
    <button ng-click="checkPiUpdate()" ng-disabled="piUpdate.state === 'checking' || piUpdate.state === 'applying'"
            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">Auf Updates prüfen</button>
    <button ng-if="piUpdate.state === 'available' && piUpdate.token" ng-click="installPiUpdate($event)"
            class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">Update installieren</button>
</div>
