<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');
if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) || empty($_SESSION['logged_in'])) {
    http_response_code(403);
    echo '{"error":"login_required"}';
    exit;
}
if ($_SERVER['REQUEST_METHOD'] !== 'GET') {
    header('Allow: GET');
    http_response_code(405);
    echo '{"error":"method"}';
    exit;
}

$raw = @file_get_contents('/run/innotune/watchdog.json', false, null, 0, 262144);
$data = json_decode($raw === false ? '' : $raw, true);
$uptime = @file_get_contents('/proc/uptime');
$age = (int)$uptime - (int)($data['uptime'] ?? 0);
if ($uptime === false || $age < 0 || $age > 150 || empty($data['checks']) || !isset($data['time'])) {
    http_response_code(503);
    echo '{"error":"stale"}';
    exit;
}
echo json_encode([
    'time' => $data['time'],
    'checks' => array_values($data['checks']),
    'history' => $data['history'] ?? [],
    'lmsStopped' => is_file('/run/innotune-lms-stopped'),
    'lmsDetail' => $data['checks']['lms']['detail'] ?? 'Keine aktuelle Prüfung verfügbar'
], JSON_UNESCAPED_UNICODE);
