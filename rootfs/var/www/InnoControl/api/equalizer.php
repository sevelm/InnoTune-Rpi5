<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function eqError(int $status, string $message): void
{
    http_response_code($status);
    echo json_encode(['ok' => false, 'error' => $message]);
    exit;
}

if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) ||
    empty($_SESSION['logged_in'])) {
    eqError(403, 'Bitte melde dich erneut an.');
}

$method = $_SERVER['REQUEST_METHOD'];
if ($method === 'GET') {
    $result = exec('/usr/bin/python3 -I /usr/local/lib/innotune/equalizer.py status', $output, $code);
    $status = json_decode($result, true);
    if ($code !== 0 || !is_array($status['invalid'] ?? null)) {
        eqError(503, 'Die Equalizer-Profile konnten nicht geprüft werden.');
    }
    echo json_encode(['invalid' => $status['invalid']]);
    exit;
}

if ($method !== 'POST') {
    header('Allow: GET, POST');
    eqError(405, 'Unbekannte Anforderung.');
}
if (strtolower(trim(explode(';', $_SERVER['CONTENT_TYPE'] ?? '')[0])) !== 'application/json') {
    eqError(415, 'JSON erwartet.');
}
$request = json_decode(file_get_contents('php://input'), true);
$zone = $request['zone'] ?? null;
if (!is_string($zone) || !preg_match('/\A(?:0[1-9]|10)\z/', $zone)) {
    eqError(400, 'Ungültige Zone.');
}

$result = exec('/usr/bin/sudo -n /var/www/sudoscript.sh reset_eq ' . escapeshellarg($zone), $output, $code);
$reset = json_decode($result, true);
if ($code !== 0 || ($reset['ok'] ?? false) !== true) {
    eqError(500, 'Der Equalizer für Zone ' . $zone . ' konnte nicht zurückgesetzt werden.');
}
echo json_encode(['ok' => true]);
