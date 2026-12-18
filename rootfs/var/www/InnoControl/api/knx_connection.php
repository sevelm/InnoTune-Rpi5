<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function connectionError(int $status, string $message): void
{
    http_response_code($status);
    echo json_encode(['error' => $message]);
    exit;
}

if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) || empty($_SESSION['logged_in'])) {
    connectionError(403, 'Bitte melde dich erneut an.');
}

$method = $_SERVER['REQUEST_METHOD'];
$body = '';
if ($method === 'GET') {
    $action = 'knxconnection-get';
} elseif ($method === 'POST') {
    $scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
    if (($_SERVER['HTTP_X_INNOTUNE_ACTION'] ?? '') !== 'knx-connection' ||
        (isset($_SERVER['HTTP_ORIGIN']) && strcasecmp($_SERVER['HTTP_ORIGIN'], $scheme . '://' . $_SERVER['HTTP_HOST']) !== 0)) {
        connectionError(403, 'Bitte speichere die Einstellungen über die KNX-Seite.');
    }
    if (strtolower(trim(explode(';', $_SERVER['CONTENT_TYPE'] ?? '')[0])) !== 'application/json') {
        connectionError(415, 'JSON erwartet.');
    }
    $body = file_get_contents('php://input', false, null, 0, 2049);
    if ($body === false || strlen($body) > 2048 || !is_object($request = json_decode($body))) {
        connectionError(400, 'Ungültige KNX-Einstellungen.');
    }
    $action = 'knxconnection-save';
    if (property_exists($request, 'action')) {
        if (count(get_object_vars($request)) !== 1 || !in_array($request->action, ['start', 'stop'], true)) {
            connectionError(400, 'Ungültige KNX-Aktion.');
        }
        // The bridge disconnects inherited pipes before starting the background listeners.
        $run = $request->action === 'start' ? '1' : '0';
        exec('/usr/bin/sudo -n /var/www/sudoscript.sh runknx ' . $run, $unused, $result);
        if ($result !== 0) {
            connectionError(503, $run === '1' ? 'KNX konnte nicht gestartet werden. Bitte prüfe die Schnittstelle und das KNX-Protokoll.'
                : 'KNX konnte nicht gestoppt werden.');
        }
        $action = 'knxconnection-get';
        $body = '';
    }
} else {
    header('Allow: GET, POST');
    connectionError(405, 'Unbekannte Anforderung.');
}

$proc = proc_open(['/usr/bin/sudo', '-n', '/var/www/sudoscript.sh', $action],
    [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['file', '/dev/null', 'a']], $pipes);
if (!is_resource($proc)) {
    connectionError(503, 'Der KNX-Dienst für Einstellungen ist nicht erreichbar.');
}
fwrite($pipes[0], $body);
fclose($pipes[0]);
$data = json_decode(stream_get_contents($pipes[1]), true);
fclose($pipes[1]);
$code = proc_close($proc);
if ($code !== 0 || !isset($data['settings'], $data['interfaces'], $data['running'])) {
    connectionError($code === 2 ? 400 : 503, $data['error'] ?? 'Die KNX-Einstellungen sind nicht verfügbar.');
}
echo json_encode($data);
