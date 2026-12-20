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

$snapshot = '/run/innotune/watchdog.json';
$raw = @file_get_contents($snapshot, false, null, 0, 262144);
$data = json_decode($raw === false ? '' : $raw, true);
$uptime = explode(' ', trim((string)@file_get_contents('/proc/uptime')))[0];
$bootKnown = is_numeric($uptime) && (float)$uptime >= 0;
// The first scheduled check runs 90 seconds after boot. Always show real results immediately.
if ($bootKnown && (float)$uptime < 120 && $raw === false && !file_exists($snapshot)) {
    echo '{"starting":true}';
    exit;
}
$age = (int)$uptime - (int)($data['uptime'] ?? 0);
if (!$bootKnown || $age < 0 || $age > 150 || empty($data['checks']) || !isset($data['time'], $data['uptime'])) {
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
