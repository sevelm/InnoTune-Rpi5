<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function usbError(int $status, string $message): void
{
    http_response_code($status);
    echo json_encode(['error' => $message]);
    exit;
}

if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) ||
    empty($_SESSION['logged_in'])) {
    usbError(403, 'Bitte melde dich erneut an.');
}

$method = $_SERVER['REQUEST_METHOD'];
$command = '/usr/bin/sudo -n /usr/local/lib/innotune/knx-usb.py ';
if ($method === 'GET') {
    $command .= 'list';
} elseif ($method === 'POST') {
    $scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
    $origin = $scheme . '://' . $_SERVER['HTTP_HOST'];
    if (($_SERVER['HTTP_X_INNOTUNE_ACTION'] ?? '') !== 'knx-usb' ||
        (isset($_SERVER['HTTP_ORIGIN']) && strcasecmp($_SERVER['HTTP_ORIGIN'], $origin) !== 0)) {
        usbError(403, 'Bitte erteile die Freigabe über das KNX-Webinterface.');
    }
    if (strtolower(trim(explode(';', $_SERVER['CONTENT_TYPE'] ?? '')[0])) !== 'application/json') {
        usbError(415, 'JSON erwartet.');
    }
    $body = file_get_contents('php://input', false, null, 0, 257);
    if ($body === false || strlen($body) > 256) {
        usbError(400, 'Ungültige Geräteauswahl.');
    }
    $request = json_decode($body, true);
    $vendor = $request['vendor'] ?? null;
    $product = $request['product'] ?? null;
    if (!is_string($vendor) || !is_string($product) ||
        !preg_match('/\A[0-9a-f]{4}\z/', $vendor) || !preg_match('/\A[0-9a-f]{4}\z/', $product)) {
        usbError(400, 'Ungültige USB-Kennung.');
    }
    $command .= 'grant ' . escapeshellarg($vendor) . ' ' . escapeshellarg($product);
} else {
    header('Allow: GET, POST');
    usbError(405, 'Unbekannte Anforderung.');
}

exec($command, $output, $code);
$data = json_decode(implode("\n", $output), true);
if ($code !== 0 || !is_array($data['devices'] ?? null) || !is_array($data['models'] ?? null)) {
    $fallback = $method === 'GET'
        ? 'Die KNX-USB-Geräteliste konnte nicht geladen werden.'
        : 'Die USB-Freigabe konnte nicht bestätigt werden. Bitte aktualisiere die Geräteliste.';
    usbError(503, is_string($data['error'] ?? null) ? $data['error'] : $fallback);
}
echo json_encode(['devices' => $data['devices'], 'models' => $data['models']]);
