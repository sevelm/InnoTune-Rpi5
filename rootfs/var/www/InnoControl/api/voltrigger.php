<?php
/*******************************************************************************
 *                                  INFO
 *
 * Filename :    voltrigger.php
 * Directory:    /var/www/InnoControl/api/
 * Created  :    20.04.2018
 * Edited   :    29.07.2020
 * Company  :    InnoTune elektrotechnik Severin Elmecker
 * Email    :    office@innotune.at
 * Website  :    https://innotune.at/
 * Git      :    https://github.com/sevelm/InnoTune/
 * Authors  :    Alexander Elmecker
 *
 *                              DESCRIPTION
 *
 *  This script manages the vol trigger state and start/stops the voltrigger.sh
 *  script accordingly.
 *
 *                              URL-PARAMETER
 *  mode: action to execute (trigger, stop, reset)
 *  name: name of the lms player
 *  mac : mac of the lms player
 *
 ******************************************************************************/

$mode = $_GET['mode'] ?? '';
$name = $_GET['name'] ?? '';
$mac = $_GET['mac'] ?? '';
if (!is_string($mode) || !in_array($mode, ['trigger', 'stop', 'reset'], true) ||
    !is_string($name) || !is_string($mac) ||
    ($mode === 'trigger' && !preg_match('/\A(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\z/i', $mac))) {
    http_response_code(400);
    return;
}

$player = str_replace(str_split('\\/:*?"<>|[]() \''), '_', $name);
// Keep button events off the SD card. A delayed trigger response can delay
// the corresponding stop request while the volume is still changing.
$stateName = 'voltriggerstate_' . $player . '.txt';
$path = '/run/innotune-php/' . $stateName;
$file = fopen($path, 'c+e');
if (!$file || !flock($file, LOCK_EX)) {
    http_response_code(500);
    return;
}

$previous = fgets($file);
if ($previous === false && $mode !== 'reset') {
    // Seed only the direction, never a PID left behind on a previous boot.
    $saved = @file_get_contents('/opt/innotune/settings/' . $stateName, false, null, 0, 2);
    if ($saved === "u\n" || $saved === "d\n") {
        $previous = $saved;
    }
}
$direction = trim((string)$previous);
$oldPid = trim((string)fgets($file));
$script = __DIR__ . '/voltrigger.sh';
if (ctype_digit($oldPid) && (int)$oldPid > 1) {
    $proc = '/proc/' . (int)$oldPid;
    $args = explode("\0", (string)@file_get_contents($proc . '/cmdline'));
    $program = $args[1] ?? '';
    // Older versions launched ./voltrigger.sh from the API directory.
    if ($program === './voltrigger.sh' && @readlink($proc . '/cwd') === __DIR__) {
        $program = $script;
    }
    if ($program === $script && in_array($args[3] ?? '', ['u', 'd'], true)) {
        exec('/bin/kill -TERM -- ' . (int)$oldPid . ' 2>/dev/null');
    }
}

$pid = '';
if ($mode === 'trigger') {
    $direction = $direction === 'u' ? 'd' : 'u';
    $pid = exec(escapeshellarg($script) . ' ' . escapeshellarg($mac) . ' ' .
        escapeshellarg($direction) . ' </dev/null >/dev/null 2>&1 & echo $!');
    echo $previous . $direction . $pid;
} elseif ($mode === 'reset') {
    $direction = 'd';
}
rewind($file);
ftruncate($file, 0);
fwrite($file, $direction . "\n" . $pid);
fflush($file);
flock($file, LOCK_UN);
fclose($file);
