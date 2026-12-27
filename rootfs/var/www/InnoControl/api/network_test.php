<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function testError(int $status, string $message): void
{
    http_response_code($status);
    exit(json_encode(['error' => $message]));
}

if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Allow: POST');
    testError(405, 'Bitte den Test in InnoControl starten.');
}
$scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
if (($_SERVER['HTTP_X_INNOTUNE_ACTION'] ?? '') !== 'network-test' ||
    (isset($_SERVER['HTTP_ORIGIN']) && strcasecmp($_SERVER['HTTP_ORIGIN'], $scheme . '://' . $_SERVER['HTTP_HOST']) !== 0) ||
    !isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) || empty($_SESSION['logged_in'])) {
    testError(403, 'Bitte in InnoControl anmelden und den Test erneut starten.');
}

// Keep one test per server. No writable lock file, shell, sudo or user-supplied target.
$lock = fopen(__FILE__, 'r');
if (!$lock || !flock($lock, LOCK_EX | LOCK_NB)) {
    testError(409, 'Ein Verbindungstest läuft bereits. Bitte kurz warten.');
}
$proc = proc_open(['/usr/bin/python3', '-I', '-B', '/var/www/network_check.py'],
    [0 => ['file', '/dev/null', 'r'], 1 => ['pipe', 'w'], 2 => ['file', '/dev/null', 'a']], $pipes);
if (!is_resource($proc)) {
    testError(503, 'Der Verbindungstest konnte nicht starten.');
}
$data = json_decode(stream_get_contents($pipes[1], 4096), true);
fclose($pipes[1]);
if (proc_close($proc) !== 0 || !isset($data['router'], $data['internet'], $data['dns'], $data['checked'])) {
    testError(503, 'Der Verbindungstest lieferte kein Ergebnis.');
}
echo json_encode($data);
