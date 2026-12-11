<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">Download Loxone Vorlagen</h2>
    </div>
    <div class="mdl-card__supporting-text">
        <div class="mdl-grid">
            <h5 class="mdl-cell mdl-cell--5-col">Loxone Musterprojekt Downloaden</h5>
            <a style="border-radius: 0;" href="http://www.innotune.at/download" target="_blank"
               class="mdl-button mdl-button--primary mdl-button--icon mdl-js-button mdl-js-ripple-effect mdl-cell mdl-cell--2-col">Download</a>
        </div>
        <div class="mdl-grid">
            <h5 class="mdl-cell mdl-cell--5-col">Virtuelle Ausgänge</h5>
            <a style="border-radius: 0;" href="http://www.innotune.at/download" target="_blank"
               class="mdl-button mdl-button--primary mdl-button--icon mdl-js-button mdl-js-ripple-effect mdl-cell mdl-cell--2-col">Download</a>
        </div>
        <div class="mdl-grid">
            <h5 class="mdl-cell mdl-cell--5-col">InnoTune-Loxone Integrator</h5>
            <a style="border-radius: 0;" href="http://www.innotune.at/download" target="_blank"
               class="mdl-button mdl-button--primary mdl-button--icon mdl-js-button mdl-js-ripple-effect mdl-cell mdl-cell--2-col">Download</a>
        </div>
    </div>
</div>
<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--6-col">
    <?php include __DIR__ . '/pi_update_card.php'; ?>
</div>

<div class="mdl-cell mdl-cell--6-col" style="margin: 0">
  <div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
      <div class="mdl-card__title">
          <h2 class="mdl-card__title-text">Sicherung exportieren</h2>
      </div>
      <div class="mdl-card__supporting-text">
          <h5>Einstellungen und MPD-Playlists auf dem PC sichern</h5>
          <br>
      </div>
      <div class="mdl-card__actions mdl-card--border">
          <a href="/scripts/download.php?file=settings"
             class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
              Sichern
          </a>
      </div>
      <div class="mdl-card__menu">
          <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
              <i class="material-icons">info</i>
              <md-tooltip md-direction="bottom">
                  Die Sicherung enthält die MPD-Playlists mit ihren Namen, Titellisten,<br>
                  Hintergrund- und Zonenlautstärken sowie den verwendeten lokalen Audiodateien.<br><br>
                  Des Weiteren benötigen Sie das Backup für den Loxone-Integrator.
              </md-tooltip>
          </button>
      </div>
  </div>
  <div ng-init="isfileuploaded()" class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col">
      <div class="mdl-card__title">
          <h2 class="mdl-card__title-text">Sicherung importieren</h2>
      </div>
      <div class="mdl-card__supporting-text">
          <h5>InnoTune-Sicherung wiederherstellen</h5>
          Die Sicherung ersetzt die Einstellungen, auch für das Netzwerk. Bei neuen Sicherungen ersetzt sie zusätzlich die gespeicherten MPD-Playlists.
          Quellen- und Ansagelautstärken sowie Equalizer behalten die Werte des Zielgeräts.<br><br>
          Datei <b>settings.zip</b> auswählen (maximal 128 MiB).
          <br/>
          <br>
          <div class="mdl-card__actions mdl-card--border">
              <form enctype="multipart/form-data" action="scripts/upload.php?settings_upload" method="POST">
                  <label class="mdl-button">
                      <input name="userfile" id="settings-file" type="file" accept=".zip,application/zip" required ng-click="settingsupload=1"/>
                      Settings importieren
                  </label>
                  <span class="settings-filename"></span>
                  <div class="restore-ports" hidden>
                      <p>Wähle zu jedem angezeigten USB-Anschluss die frühere Zone. „Später zuordnen“ verschiebt die gesamte Wiederherstellung.</p>
                      <div class="restore-choices"></div>
                  </div>
                  <button id="settings_upload" type="submit" name="settings_upload" value="Wiederherstellen"
                          class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">Wiederherstellen
                  </button>
                  <span class="restore-defer" hidden>
                      <button type="button" class="mdl-button mdl-js-button">Später zuordnen</button>
                  </span>
                  <p id="restore-status" role="status" aria-live="polite"></p>

              </form>
          </div>
      </div>
      <div class="mdl-card__menu">
          <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
              <i class="material-icons">info</i>
              <md-tooltip md-direction="bottom">
                  Hier können Sie ein gespeichertes Backup wieder in den Server einspielen.<br>
                  Danach muss die Audio-Konfiguration neu erzeugt und ein Reboot durchgeführt werden.
              </md-tooltip>
          </button>
      </div>
  </div>
</div>

<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--6-col">
    <div class="mdl-card__title">
        <h2 class="mdl-card__title-text">Log</h2>
    </div>
    <div class="mdl-card__supporting-text">
      <div class="mdl-grid">
          <div class="mdl-cell mdl-cell--12-col">
              <h5 style="margin-top: 0">Letzten Einträge:</h5>
              <p>
                <?php
                    $out = array();
                    exec("tail -5 /var/www/checkprocesses.log", $out);
                    foreach($out as $line) {
                      echo "$line<br>";
                    }
                ?>
              </p>
          </div>
      </div>
    </div>
    <div class="mdl-card__menu">
        <button class="mdl-button mdl-button--icon mdl-js-button mdl-js-ripple-effect">
            <i class="material-icons">info</i>
            <md-tooltip md-direction="bottom">
                Hier sehen Sie die Logs des Servers.<br>
                Weitere Infos finden Sie auch unter "Meldungen".
            </md-tooltip>
        </button>
    </div>
    <div class="mdl-card__actions mdl-card--border">
        <a href="/api/helper.php?logfile"
           class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Sichern
        </a>
        <a href="/log/"
           class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect">
            Weitere Logs
        </a>
        <button ng-click="resetLogs($event)"
                class="mdl-button mdl-button--colored mdl-js-button mdl-js-ripple-effect"
                style="color: rgb(255, 54, 47);">
            Logs löschen
        </button>
    </div>
</div>

<script type="application/javascript">
    Array.prototype.forEach.call(document.querySelectorAll('form[action*="?settings_upload"]'), function (form) {
        var picker = form.elements.userfile;
        var button = form.querySelector('button[type="submit"]');
        var status = form.querySelector('[role="status"]');
        var mapping = form.querySelector('.restore-ports');
        var choices = form.querySelector('.restore-choices');
        var defer = form.querySelector('.restore-defer');
        var plan = null;
        var busy = false;
        function clearPlan() {
            plan = null;
            choices.textContent = '';
            mapping.hidden = true;
            defer.hidden = true;
            button.textContent = 'Wiederherstellen';
        }
        function selectedZones() {
            var selected = {};
            var used = [];
            var fields = choices.querySelectorAll('select');
            for (var i = 0; i < fields.length; i++) {
                var zone = fields[i].value;
                if (!zone || used.indexOf(zone) !== -1) return null;
                selected[fields[i].name] = zone;
                used.push(zone);
            }
            return selected;
        }
        function showPlan(result) {
            clearPlan();
            plan = result;
            result.ports.forEach(function (port) {
                var row = document.createElement('p');
                var label = document.createElement('label');
                label.textContent = port.label + ' ';
                var field = document.createElement('select');
                field.name = port.id;
                field.add(new Option('Zone auswählen', ''));
                port.zones.forEach(function (id) {
                    var room = result.zones[id];
                    field.add(new Option('Zone ' + id + (room ? ' · ' + room : ''), id));
                });
                label.appendChild(field);
                row.appendChild(label);
                choices.appendChild(row);
            });
            mapping.hidden = result.ports.length === 0;
            defer.hidden = false;
            if (result.canApply === false) {
                button.textContent = 'Wiederherstellung erneut versuchen';
                button.disabled = false;
                status.textContent = 'Die USB-Zuordnung ist noch nicht möglich. Prüfe die angeschlossenen Amps und versuche die Wiederherstellung erneut.';
                return;
            }
            button.textContent = result.ports.length ? 'Zuordnung übernehmen und wiederherstellen' : 'Wiederherstellung bestätigen';
            button.disabled = !selectedZones();
            status.textContent = result.stale ? 'Die USB-Belegung hat sich geändert. Bitte die Zuordnung erneut prüfen.' :
                'USB-Zuordnung erforderlich. Die Wiederherstellung wartet auf deine Auswahl.';
        }
        choices.onchange = function () {
            var selected = selectedZones();
            button.disabled = !selected;
            status.textContent = selected ? 'Die Zuordnung ist bereit zur Bestätigung.' :
                'Bitte für jeden Anschluss eine unterschiedliche Zone auswählen.';
        };
        defer.querySelector('button').onclick = function () {
            if (busy) return;
            picker.onchange();
            status.textContent = 'Die gesamte Wiederherstellung wurde zurückgestellt. Du kannst dieselbe Sicherung später erneut auswählen.';
        };
        picker.onchange = function () {
            clearPlan();
            var file = picker.files[0];
            form.querySelector('.settings-filename').textContent = file ? file.name : '';
            button.disabled = !file || file.name !== 'settings.zip' || file.size > 128 * 1024 * 1024;
            status.textContent = file && button.disabled ? 'Bitte eine settings.zip bis 128 MiB auswählen.' : '';
        };
        form.onsubmit = function (event) {
            event.preventDefault();
            if (button.disabled || busy) return;
            var file = picker.files[0];
            var request = new XMLHttpRequest();
            request.open('POST', form.action);
            request.setRequestHeader('Content-Type', 'application/zip');
            request.setRequestHeader('Accept', 'application/json');
            if (plan && plan.canApply !== false) {
                var selected = selectedZones();
                if (!selected) return;
                request.setRequestHeader('X-InnoTune-Mapping', JSON.stringify({token: plan.token, choices: selected}));
            }
            busy = true;
            button.disabled = true;
            picker.disabled = true;
            defer.querySelector('button').disabled = true;
            Array.prototype.forEach.call(choices.querySelectorAll('select'), function (field) { field.disabled = true; });
            status.textContent = 'Sicherung wird übertragen und wiederhergestellt …';
            function unlock() {
                busy = false;
                picker.disabled = false;
                defer.querySelector('button').disabled = false;
                Array.prototype.forEach.call(choices.querySelectorAll('select'), function (field) { field.disabled = false; });
            }
            request.onload = function () {
                unlock();
                var result;
                try { result = JSON.parse(request.responseText); } catch (ignore) {}
                if (request.status === 200 && result && result.state === 'needs_mapping') {
                    showPlan(result);
                    return;
                }
                if (request.status === 200 && result && result.message) clearPlan();
                else button.disabled = false;
                status.textContent = result && result.message ? result.message : 'Unerwartete Antwort des Servers. Bitte Anmeldung und Sicherung prüfen.';
            };
            request.onerror = function () {
                unlock();
                status.textContent = 'Verbindung unterbrochen. Bitte den Stand auf dem Server prüfen.';
                button.disabled = false;
            };
            request.send(file);
        };
        picker.onchange();
    });
</script>
