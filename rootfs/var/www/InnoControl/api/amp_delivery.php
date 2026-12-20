<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

function deliveryError(int $status, string $message): void
{
    http_response_code($status);
    echo json_encode(['ok' => false, 'error' => $message]);
    exit;
}

if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) ||
    empty($_SESSION['logged_in'])) {
    deliveryError(403, 'Bitte melde dich erneut an.');
}
if ($_SERVER['REQUEST_METHOD'] !== 'POST') {
    header('Allow: POST');
    deliveryError(405, 'POST erforderlich.');
}
if (strtolower(trim(explode(';', $_SERVER['CONTENT_TYPE'] ?? '')[0])) !== 'application/json') {
    deliveryError(415, 'JSON erwartet.');
}
if (json_decode(file_get_contents('php://input'), true) !== ['confirm' => true]) {
    deliveryError(400, 'Bestätigung fehlt.');
}

exec('/usr/bin/sudo -n /var/www/sudoscript.sh amp_delivery', $output, $code);
if ($code !== 0) {
    deliveryError(500, 'InnoAmps konnten nicht vorbereitet werden. Bitte vor dem Erstellen des Images die Zonen und USB-Zuordnungen prüfen.');
}
echo json_encode(['ok' => true]);
