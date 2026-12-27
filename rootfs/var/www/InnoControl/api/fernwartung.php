<?php
declare(strict_types=1);
header('Content-Type: text/html; charset=utf-8');
header('Cache-Control: no-store');
header('Referrer-Policy: no-referrer');
$nonce = base64_encode(random_bytes(18));
header("Content-Security-Policy: default-src 'none'; form-action 'self'; style-src 'unsafe-inline'; script-src 'nonce-$nonce'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'");
header('X-Frame-Options: DENY');
header('X-Content-Type-Options: nosniff');

function denySupport(int $code, string $text): void {
    http_response_code($code);
    exit($text);
}
const LABEL_FILE = '/etc/innotune-support/label.txt';

function supportError(string $reason): string {
    [$code, $step, $hint] = match ($reason) {
        'invalid' => ['FW01', 'Eingabe', 'Gerätekennung und Zustimmung prüfen.'],
        'label' => ['FW02', 'Gerätekennung vergeben', 'Bitte eine andere Kennung wählen.'],
        'board' => ['FW03', 'Gerätezuordnung abgelehnt', 'Der Support muss die Zuordnung zum Raspberry prüfen.'],
        'expired' => ['FW04', 'Anfrage abgelaufen', 'Bitte erneut auf Verbinden klicken.'],
        'consent' => ['FW05', 'Neue Freigabe erforderlich', 'Vollzugriff bestätigen und erneut verbinden.'],
        'operator' => ['FW06', 'Supportschlüssel unbekannt', 'Verbindung gestoppt. Bitte den Support kontaktieren.'],
        'dns' => ['FW10', 'Servername nicht auflösbar', 'Internetverbindung und DNS am Router prüfen.'],
        'tls' => ['FW11', 'Zertifikat nicht bestätigt', 'Datum und Uhrzeit des Geräts prüfen. Falls korrekt, den Support informieren.'],
        'timeout' => ['FW12', 'Zeitüberschreitung bei der Anmeldung', 'Internet und ausgehende HTTPS-Verbindungen über Port 443 prüfen.'],
        'network' => ['FW13', 'Verbindung zur Anmeldung fehlgeschlagen', 'Netzwerk und Internetzugang prüfen.'],
        'relay' => ['FW14', 'Fernwartungsserver vorübergehend nicht verfügbar', 'Bitte später erneut versuchen.'],
        'answer' => ['FW15', 'Unerwartete Antwort bei der Anmeldung', 'Der Support muss den Anmeldedienst prüfen.'],
        'missing_tool' => ['FW20', 'Systemprogramm fehlt', 'Der Support muss den Softwarestand prüfen.'],
        'keys' => ['FW21', 'Geräteschlüssel nicht verfügbar', 'Der Support muss die Schlüsseldateien prüfen.'],
        'account' => ['FW22', 'Supportkonto nicht eingerichtet', 'Der Support muss das lokale Konto prüfen.'],
        'conflict' => ['FW23', 'Abweichende Einrichtung vorhanden', 'Bitte den Support kontaktieren. Vorhandene Dateien bleiben erhalten.'],
        'systemd' => ['FW24', 'Dienst konnte nicht geschaltet werden', 'Status aktualisieren und die Meldung dem Support schicken.'],
        'local_ssh' => ['FW25', 'Lokaler SSH-Dienst startet nicht', 'Der Support muss die lokale Konfiguration und Port 22118 prüfen.'],
        'ssh_timeout' => ['FW30', 'SSH-Server nicht erreichbar', 'Ausgehende TCP-Verbindungen über Port 22 prüfen. Keine Portweiterleitung einrichten.'],
        'ssh_auth' => ['FW31', 'SSH-Anmeldung abgelehnt', 'Der Support muss die hinterlegte Freigabe und den Geräteschlüssel prüfen.'],
        'hostkey' => ['FW32', 'Serveridentität nicht bestätigt', 'Verbindung gestoppt. Bitte den Support informieren.'],
        'forward' => ['FW33', 'Tunnel auf dem Vermittler abgelehnt', 'Der Support muss die Portzuordnung am Server prüfen.'],
        'ssh_closed' => ['FW34', 'SSH-Verbindung unterbrochen', 'Bei wiederholten Abbrüchen Internet und Router prüfen.'],
        'tunnel' => ['FW35', 'Tunnel noch nicht verbunden', 'Bei anhaltendem Fehler diese Meldung dem Support schicken.'],
        'state' => ['FW36', 'Dienststatus nicht verfügbar', 'Status aktualisieren. Bei anhaltendem Fehler den Support informieren.'],
        default => ['FW29', 'Einrichtung fehlgeschlagen', 'Bitte die Meldung an den Support weitergeben.'],
    };
    return $code . ' · ' . $step . "\n" . $hint;
}

function supportResult(string $reason): void {
    if (session_start()) {
        if ($reason === '') unset($_SESSION['support_problem']);
        else {
            $_SESSION['support_problem'] = [$reason, time()];
            if (is_string($_POST['label'] ?? null)) $_SESSION['support_attempt'] = $_POST['label'];
        }
        if ($reason === '') unset($_SESSION['support_attempt']);
        session_write_close();
    }
    header('Location: fernwartung.php', true, 303);
    exit;
}

function diagnosticText(string $reason, int $when, string $state): string {
    if ($reason === '') return '';
    $version = trim((string)@file_get_contents('/var/www/version.txt', false, null, 0, 60));
    if (!preg_match('/\AV\.[0-9.]+-[0-9]+\z/', $version)) $version = 'Version unbekannt';
    return supportError($reason) . "\n" . $state . ' · ' . $version . "\n" . date('d.m.Y H:i:s T', $when);
}
$method = $_SERVER['REQUEST_METHOD'];
$statusOnly = $method === 'GET' && ($_GET['status'] ?? '') === '1';
if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => $statusOnly]) ||
    ($_SESSION['logged_in'] ?? false) !== true || ($_SESSION['username'] ?? '') !== 'admin') {
    denySupport(403, 'Bitte zuerst als Administrator bei InnoControl anmelden.');
}
if ($method === 'POST') {
    if (!isset($_SESSION['support_csrf']) || !is_string($_POST['token'] ?? null) ||
        !hash_equals($_SESSION['support_csrf'], $_POST['token']) ||
        !in_array($_SERVER['HTTP_SEC_FETCH_SITE'] ?? 'same-origin', ['same-origin', 'none'], true)) {
        denySupport(403, 'Abgelaufene Anfrage. Bitte Seite neu laden.');
    }
    unset($_SESSION['support_csrf']);
    $action = $_POST['action'] ?? '';
    session_write_close();
    if (!in_array($action, ['enable', 'rename', 'disable'], true) ||
        ($action === 'enable' && ($_POST['consent'] ?? '') !== 'admin-v1')) {
        denySupport(400, 'Bestätigung für Vollzugriff fehlt. Bitte Seite neu laden.');
    }
    $label = is_string($_POST['label'] ?? null) ? trim($_POST['label'], ' ') : '';
    if ($action !== 'disable' && !preg_match('/\A[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß ._-]{0,47}\z/u', $label)) {
        denySupport(400, 'Bitte eine Gerätekennung mit 1 bis 48 Zeichen eingeben.');
    }
    $child = proc_open(['/usr/bin/sudo', '-n', '/var/www/sudoscript.sh', 'fernwartung', $action],
        [['pipe','r'], ['pipe','w'], ['file','/dev/null','a']], $pipes);
    if (!is_resource($child)) supportResult('setup');
    if ($action !== 'disable') {
        fwrite($pipes[0], json_encode(['label' => $label, 'consent' => $action === 'enable' ? 'admin-v1' : null]));
    }
    fclose($pipes[0]);
    $reason = trim((string)stream_get_contents($pipes[1], 100));
    fclose($pipes[1]);
    $result = proc_close($child);
    openlog('innotune-fernwartung', LOG_PID, LOG_AUTH);
    syslog(LOG_NOTICE, 'InnoControl admin ' . $action . ' exit=' . $result);
    closelog();
    supportResult($result === 0 ? '' : ($reason ?: 'setup'));
}
if ($method !== 'GET') {
    header('Allow: GET, POST');
    denySupport(405, 'Methode nicht erlaubt.');
}
if (!$statusOnly) {
    $token = $_SESSION['support_csrf'] ??= bin2hex(random_bytes(32));
    session_write_close();
}
exec('/usr/bin/systemctl show -p LoadState -p UnitFileState -p ActiveState -p SubState innotune-fernwartung.service', $lines, $ret);
$enabled = $ret === 0 && in_array('UnitFileState=enabled', $lines, true);
$running = $enabled && in_array('ActiveState=active', $lines, true) && in_array('SubState=running', $lines, true);
$pending = !$enabled && is_file('/etc/innotune-support/pending');
$adminAccess = is_file('/etc/innotune-support/admin.pub');
$missing = in_array('LoadState=not-found', $lines, true) ||
           !is_file('/etc/systemd/system/innotune-fernwartung.service') && !$enabled && !$lines;
$off = !$pending && ($missing || ($ret === 0 && in_array('UnitFileState=disabled', $lines, true) &&
       (in_array('ActiveState=inactive', $lines, true) || in_array('ActiveState=failed', $lines, true))));
$status = match (true) {
    $pending => 'Wartet auf Freigabe',
    $off => 'Aus',
    $running => $adminAccess ? 'Verbunden · Vollzugriff' : 'Verbunden · Eingeschränkt',
    $enabled && in_array('SubState=auto-restart', $lines, true) => 'Tunnel getrennt · Neuer Versuch folgt …',
    $enabled && in_array('ActiveState=activating', $lines, true) => 'Verbindung wird aufgebaut …',
    $enabled => 'Freigegeben · Tunnel nicht verbunden',
    default => 'Status derzeit nicht verfügbar',
};
$reason = '';
$when = time();
$problem = $_SESSION['support_problem'] ?? null;
$problemPath = $pending ? '/run/innotune-support-problem' : '/etc/innotune-support/error';
if (is_array($problem) && $when - $problem[1] < 300) {
    [$reason, $when] = $problem;
} elseif (($pending || $off) && is_file($problemPath)) {
    $reason = trim((string)@file_get_contents($problemPath, false, null, 0, 32));
    $when = (int)@filemtime($problemPath) ?: time();
} elseif ($enabled && !$running && (!in_array('ActiveState=activating', $lines, true)
           || in_array('SubState=auto-restart', $lines, true))) {
    $reason = trim((string)exec('/usr/bin/sudo -n /var/www/sudoscript.sh fernwartung diagnose 2>/dev/null')) ?: 'tunnel';
} elseif (!$pending && !$off && !$enabled) {
    $reason = 'state';
}
$details = diagnosticText($reason, $when, $status);
if ($statusOnly) {
    header('Content-Type: application/json; charset=utf-8');
    exit(json_encode(['status' => $status, 'connected' => $running, 'off' => $off, 'pending' => $pending, 'details' => $details]));
}
$label = trim((string)@file_get_contents(LABEL_FILE));
if ($off && $reason !== '' && isset($_SESSION['support_attempt'])) $label = $_SESSION['support_attempt'];
?>
<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Fernwartung · InnoControl</title>
<style>
body{background:#f5f5f5;color:#263238;font:16px/1.5 system-ui,sans-serif;margin:0}
main{max-width:36rem;margin:4vh auto;padding:1.5rem;background:white;border-top:4px solid #008574;box-shadow:0 2px 6px #0002}
h1{font-size:1.65rem;font-weight:500}a{color:#006e81}strong{background:#edf4f5;display:block;padding:.8rem}
label{display:flex;gap:.6rem;align-items:flex-start}
input[type=checkbox]{width:1.2rem;height:1.2rem;flex-shrink:0}
input[type=text]{box-sizing:border-box;width:100%;margin:.3rem 0;padding:.6rem;font:inherit;border:1px solid #879aa1;border-radius:4px}
label[for=label]{font-weight:600}
details,small{display:block;margin:1rem 0;color:#58656b;font-size:.9rem}
summary{cursor:pointer;color:#006e81}
dl{margin:.5rem 0 1rem}dt{font-size:.9rem;color:#58656b}
dd{margin:0 0 .6rem;font-weight:600;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
button[value=rename]{background:#e4f2f0;color:#005249;margin:0 .6rem .5rem 0}
form{margin-top:1.4rem}
button{font:inherit;border:0;border-radius:.2rem;color:white;padding:.7rem 1rem;margin:1.3rem 0;background:#007466;cursor:pointer}
button[value=disable]{background:#b22626}
#diagnose{margin-top:1rem;padding:1rem;border-left:4px solid #b87312;background:#fff6e6;color:#633500}
#diagnose h2{margin:0;font-size:1.04rem}#diagnose pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:.5rem 0}
#diagnose button{margin:.4rem 0 0;background:transparent;color:inherit;padding:.45rem .7rem;border:1px solid currentColor}
</style></head>
<body><main>
<a href="../index.php#/gpio">‹ Handbetrieb</a>
<h1>Fernwartung</h1>
<strong id="status" role="status"><?= $status ?></strong>
<section id="diagnose" <?= $details === '' ? 'hidden' : '' ?> aria-live="polite">
<h2>Hinweis zur Fernwartung</h2>
<pre id="details"><?= htmlspecialchars($details, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></pre>
<button type="button" id="copy">Diagnose kopieren</button>
<span id="copied" role="status"></span>
</section>
<?php if ($pending): ?>
<p>Du kannst die Seite sofort schließen.</p>
<b>Dem Support mitteilen</b>
<dl>
<dt>Gerätekennung</dt><dd><?= htmlspecialchars($label, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></dd>
<?php $code = trim((string)@file_get_contents('/etc/innotune-support/code.txt')); ?>
<dt>Prüfnummer</dt><dd><?= preg_match('/\A[0-9]{8}\z/', $code) ? substr($code, 0, 4) . ' ' . substr($code, 4) : 'Bitte Status aktualisieren' ?></dd>
</dl>
<?php endif; ?>
<form method="post">
<input type="hidden" name="token" value="<?= htmlspecialchars($token, ENT_QUOTES, 'UTF-8') ?>">
<?php if ($off || $enabled): ?>
<label for="label">Gerätekennung</label>
<input type="text" name="label" id="label" required maxlength="48" autocomplete="off" spellcheck="false"
       pattern="[A-Za-z0-9ÄÖÜäöüß][A-Za-z0-9ÄÖÜäöüß ._\-]{0,47}"
       value="<?= htmlspecialchars($label, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">
<details>
<summary>Zugriff und Daten</summary>
<p>Mit Vollzugriff kann der Support alle Dateien lesen und ändern, Software installieren und das Gerät neu starten.</p>
<p>Der InnoCharge-Server erhält die Kennung, einen Prüfwert der Hardwarekennung und öffentliche Schlüssel. Die Kennung bleibt auch offline sichtbar.</p>
</details>
<?php endif; ?>
<?php if ($off): ?>
<label><input type="checkbox" name="consent" value="admin-v1" required>Ich erlaube dem InnoTune-Support Vollzugriff bis zum Trennen, auch nach einem Neustart.</label>
<button name="action" value="enable">Verbinden</button>
<?php else: ?>
<?php if ($enabled && $adminAccess): ?>
<small>„Trennen“ beendet den Zugriff sofort.</small>
<button name="action" value="rename">Kennung speichern</button>
<?php elseif ($enabled): ?>
<small>Für Vollzugriff trennen und erneut verbinden.</small>
<?php endif; ?>
<button name="action" value="disable" formnovalidate><?= $pending ? 'Anfrage zurückziehen' : 'Trennen' ?></button>
<?php endif; ?>
</form>
<noscript>Nach dem Verbinden bitte den Status aktualisieren.</noscript>
<a href="fernwartung.php">Status aktualisieren</a>
</main>
<script nonce="<?= $nonce ?>">
const statusLine = document.getElementById('status');
const details = document.getElementById('details');
const diagnosis = document.getElementById('diagnose');
const copied = document.getElementById('copied');
document.getElementById('copy').addEventListener('click', async () => {
    let ok = false;
    try {
        if (window.isSecureContext && navigator.clipboard) {
            await navigator.clipboard.writeText(details.textContent);
            ok = true;
        } else {
            const range = document.createRange();
            range.selectNodeContents(details);
            window.getSelection().removeAllRanges();
            window.getSelection().addRange(range);
            ok = document.execCommand('copy');
        }
    } catch {}
    copied.textContent = ok ? 'Kopiert' : 'Bitte den Text manuell kopieren.';
});
let submitting = false;
document.querySelector('form').addEventListener('submit', event => {
    if (submitting) return event.preventDefault();
    submitting = true;
    const action = event.submitter?.value;
    if (action === 'enable') statusLine.textContent = 'Verbindung wird aufgebaut …';
    if (action === 'disable') statusLine.textContent = 'Verbindung wird getrennt …';
});
window.addEventListener('pageshow', event => {
    if (event.persisted) location.reload();
});
<?php if (!$off): ?>
// Nur den Status nachladen. Eine gerade bearbeitete Kennung bleibt erhalten.
let timer;
let checking = false;
function schedule(delay) {
    clearTimeout(timer);
    if (!document.hidden && !submitting) timer = setTimeout(checkStatus, delay);
}
async function checkStatus() {
    if (checking || document.hidden || submitting) return;
    checking = true;
    const request = new AbortController();
    const timeout = setTimeout(() => request.abort(), 5000);
    try {
        const response = await fetch('fernwartung.php?status=1', {cache: 'no-store', signal: request.signal});
        if (submitting) return;
        if (response.status === 403) {
            statusLine.textContent = 'Bitte erneut bei InnoControl anmelden.';
            return;
        }
        if (!response.ok) throw new Error();
        const result = await response.json();
        if (submitting) return;
        if (result.off || result.pending !== <?= $pending ? 'true' : 'false' ?>) return location.replace('fernwartung.php');
        if (statusLine.textContent !== result.status) statusLine.textContent = result.status;
        const selection = window.getSelection();
        if (details.textContent !== result.details && (!result.details || !selection || !selection.containsNode(details, true))) {
            details.textContent = result.details;
            copied.textContent = '';
        }
        diagnosis.hidden = !result.details;
        schedule(result.connected ? 15000 : result.details ? 6000 : 2000);
    } catch {
        if (!submitting) statusLine.textContent = 'Status nicht erreichbar · Neuer Versuch folgt …';
        schedule(5000);
    } finally {
        clearTimeout(timeout);
        checking = false;
    }
}
document.addEventListener('visibilitychange', () => schedule(0));
schedule(<?= $running ? 15000 : 1000 ?>);
<?php endif; ?>
</script>
</body></html>
