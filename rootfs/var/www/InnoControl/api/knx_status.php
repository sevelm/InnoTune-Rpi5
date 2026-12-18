<?php
header('Content-Type: application/json; charset=utf-8');
header('Cache-Control: no-store');

if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) || empty($_SESSION['logged_in'])) {
    http_response_code(403);
    echo json_encode(['error' => 'Bitte melde dich erneut an.']);
    exit;
}
if ($_SERVER['REQUEST_METHOD'] !== 'GET') {
    header('Allow: GET');
    http_response_code(405);
    echo json_encode(['error' => 'Unbekannte Anforderung.']);
    exit;
}

$status = ['service' => 'unknown', 'activeMode' => null, 'tunnel' => 'unknown', 'lastTelegram' => null,
    'feedback' => 'unknown'];
exec('/usr/bin/systemctl show innotune-knx-feedback.service -p ActiveState -p StatusText', $feedback, $result);
if ($result === 0 || in_array('ActiveState=inactive', $feedback, true)) {
    if (in_array('ActiveState=active', $feedback, true) && in_array('StatusText=subscribed', $feedback, true)) {
        $status['feedback'] = 'subscribed';
    } elseif (in_array('ActiveState=activating', $feedback, true) || in_array('ActiveState=active', $feedback, true)) {
        $status['feedback'] = 'connecting';
    } elseif (in_array('ActiveState=failed', $feedback, true)) {
        $status['feedback'] = 'failed';
    } elseif (in_array('ActiveState=inactive', $feedback, true)) {
        $status['feedback'] = 'stopped';
    }
}
exec('/usr/bin/systemctl show knxd.service -p ActiveState -p Type -p MainPID -p InvocationID -p LoadState', $output, $code);
$unit = [];
foreach ($output as $line) {
    $parts = explode('=', $line, 2);
    if (count($parts) === 2) {
        $unit[$parts[0]] = $parts[1];
    }
}
if ($code === 0 && ($unit['LoadState'] ?? '') === 'loaded') {
    $status['service'] = $unit['ActiveState'] ?? 'unknown';
    $pid = $unit['MainPID'] ?? '';
    if (ctype_digit($pid) && (int)$pid > 0) {
        // Read the active command, as a saved configuration may still be awaiting Start.
        $raw = @file_get_contents('/proc/' . $pid . '/cmdline', false, null, 0, 8192);
        $args = $raw === false ? [] : explode("\0", $raw);
        $driverIndex = array_search('-b', $args, true);
        if ($driverIndex !== false && basename($args[0]) === 'knxd') {
            $driver = explode(':', $args[$driverIndex + 1] ?? '', 2)[0];
            $status['activeMode'] = ['usb' => 'usb', 'ip' => 'routing', 'ipt' => 'tunnel', 'iptn' => 'tunnel'][$driver] ?? null;
        }
    }
    if ($status['service'] === 'active') {
        $id = $unit['InvocationID'] ?? '';
        $record = @file_get_contents('/run/innotune-knx-last-telegram', false, null, 0, 64);
        if ($record !== false && preg_match('/\A([0-9a-f]{32}) ([0-9]{1,12})\n?\z/', $record, $match) &&
            $match[1] === $id && (int)$match[2] <= time()) {
            $status['lastTelegram'] = (int)$match[2];
        }
        // With the ordinary tunnel backend, knxd emits READY after a successful
        // connection response. This confirms establishment, not a new heartbeat.
        if ($status['activeMode'] === 'tunnel' && ($unit['Type'] ?? '') === 'notify' &&
            strpos($raw, 'may-fail') === false) {
            $status['tunnel'] = 'established';
        }
    } elseif (in_array($status['service'], ['inactive', 'failed'], true)) {
        $status['tunnel'] = 'disconnected';
    }
}
echo json_encode($status);
