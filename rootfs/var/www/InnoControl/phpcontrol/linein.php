<?php
// Shared by /api/helper.php?setlinein and both legacy phpcontrol paths.
header('Cache-Control: no-store');
header('Content-Type: text/plain; charset=utf-8');

function lineInFail(int $code, string $reason): void {
    http_response_code($code);
    exit($reason);
}

function lineInCommand(string $action): void {
    exec('sudo -n /var/www/sudoscript.sh ' . $action, $output, $result);
    if ($result !== 0) lineInFail(503, 'Line-In-Befehl fehlgeschlagen.');
}

foreach (['card_out', 'card_in', 'mode', 'volume'] as $key) {
    if (isset($_GET[$key]) && !is_string($_GET[$key])) lineInFail(400, 'Ungültiger Parameter.');
}
$in = $_GET['card_in'] ?? '';
$volume = $_GET['volume'] ?? '';
if (!preg_match('/\A(0?[1-9]|10)(li|re)?\z/', $_GET['card_out'] ?? '', $parts) ||
    ($in !== '' && !preg_match('/\A(?:0?[1-9]|10)\z/', $in))) {
    lineInFail(400, 'Ungültige Kartennummer.');
}
$out = sprintf('%02d', $parts[1]);
$side = $_GET['mode'] ?? '';
if ($side === '') $side = $parts[2] ?? '';
if (!in_array($side, ['', 'li', 're'], true) || (isset($parts[2]) && $side !== $parts[2])) {
    lineInFail(400, 'Ungültiger Kanal.');
}
if ($volume !== '' && (!preg_match('/\A[0-9]{1,3}(?:\.[0-9]+)?\z/', $volume) || $volume > 100)) {
    lineInFail(400, 'Lautstärke muss zwischen 0 und 100 liegen.');
}
if ($volume === '' && isset($_GET['volume'])) lineInFail(400, 'Lautstärke fehlt.');
if ($in === '' && $volume === '') {
    // Must still be able to stop a disconnected card.
    lineInCommand("set_linein $out$side");
    return;
}
$cfg = @file("/opt/innotune/settings/settings_player/dev$out.txt");
$mode = trim($cfg[0] ?? '');
if (!in_array($mode, ['1', '2'], true) || !is_dir("/proc/asound/sndc$out")) {
    lineInFail(503, 'Ausgang nicht verfügbar.');
}
if ($side !== '' && $mode !== '2') lineInFail(400, 'Ausgang ist nicht geteilt.');
if ($in !== '') {
    $in = sprintf('%02d', $in);
    if (!is_dir("/proc/asound/sndc$in")) lineInFail(503, 'Eingang nicht verfügbar.');
}
// A combined request sets the level first. Zero is a valid volume.
if ($volume !== '') lineInCommand("set_vol $out LineIn$side $volume");
if ($in !== '') lineInCommand("set_linein $out $in $mode $side");
