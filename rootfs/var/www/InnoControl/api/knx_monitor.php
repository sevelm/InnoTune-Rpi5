<?php
header('Cache-Control: no-store, no-transform');
header('Vary: Origin, Sec-Fetch-Site, Accept');

function monitorError(int $status, string $message): void
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode(['error' => $message]);
    exit;
}

if ($_SERVER['REQUEST_METHOD'] !== 'GET') {
    header('Allow: GET');
    monitorError(405, 'Unbekannte Anforderung.');
}
$scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
$site = $_SERVER['HTTP_SEC_FETCH_SITE'] ?? '';
if (($site !== '' && $site !== 'same-origin') ||
    (isset($_SERVER['HTTP_ORIGIN']) && strcasecmp($_SERVER['HTTP_ORIGIN'], $scheme . '://' . $_SERVER['HTTP_HOST']) !== 0)) {
    monitorError(403, 'Bitte starte den Busmonitor auf der KNX-Seite.');
}
if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) || empty($_SESSION['logged_in'])) {
    monitorError(403, 'Bitte melde dich erneut an.');
}
if (stripos($_SERVER['HTTP_ACCEPT'] ?? '', 'text/event-stream') === false) {
    monitorError(406, 'Bitte starte den Busmonitor auf der KNX-Seite.');
}

header('Content-Type: text/event-stream; charset=utf-8');
header('X-Accel-Buffering: no');
ini_set('zlib.output_compression', '0');
while (ob_get_level() > 0) {
    ob_end_clean();
}
set_time_limit(0);
ignore_user_abort(true);
$process = proc_open(['/usr/bin/python3', '-I', '/usr/local/lib/innotune/knx-monitor.py'], [
    0 => ['file', '/dev/null', 'r'],
    1 => ['pipe', 'w'],
    2 => ['file', '/dev/null', 'a']
], $pipes);
if (!is_resource($process)) {
    echo 'data: ', json_encode(['type' => 'error', 'message' => 'Der KNX-Busmonitor konnte nicht starten.']), "\n\n";
    flush();
    exit;
}

try {
    // The collector emits one JSON line per event plus heartbeats on an idle bus.
    // Flushing those heartbeats also detects a closed browser connection.
    stream_set_timeout($pipes[1], 10);
    while (!connection_aborted()) {
        $line = fgets($pipes[1], 8192);
        $event = ($line !== false) ? json_decode($line, true) : null;
        if (!isset($event['type'])) {
            $event = ['type' => 'error', 'message' => 'Der KNX-Busmonitor wurde unterbrochen.'];
        }
        echo 'data: ', json_encode($event, JSON_INVALID_UTF8_SUBSTITUTE), "\n\n";
        flush();
        if ($event['type'] === 'error') {
            break;
        }
    }
} finally {
    fclose($pipes[1]);
    proc_terminate($process);
    proc_close($process);
}
