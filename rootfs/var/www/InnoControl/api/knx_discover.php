<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) || empty($_SESSION['logged_in'])) {
    http_response_code(403);
    echo json_encode(['error' => 'Bitte melde dich erneut an.']);
    exit;
}
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    http_response_code(405);
    header('Allow: POST');
    echo json_encode(['error' => 'Bitte starte die Suche im KNX-Webinterface.']);
    exit;
}
$scheme = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off') ? 'https' : 'http';
if (($_SERVER['HTTP_X_INNOTUNE_ACTION'] ?? '') !== 'knx-discover' ||
    (isset($_SERVER['HTTP_ORIGIN']) && strcasecmp($_SERVER['HTTP_ORIGIN'], $scheme . '://' . $_SERVER['HTTP_HOST']) !== 0)) {
    http_response_code(403);
    echo json_encode(['error' => 'Bitte starte die Suche im KNX-Webinterface.']);
    exit;
}
exec('/usr/bin/python3 -I /usr/local/lib/innotune/knx-discover.py', $output, $code);
$data = json_decode(implode("\n", $output), true);
if ($code !== 0 || !is_array($data['devices'] ?? null)) {
    http_response_code(503);
    echo json_encode(['error' => $data['error'] ?? 'Die KNX/IP-Suche ist fehlgeschlagen.']);
    exit;
}
echo json_encode(['devices' => $data['devices']]);
