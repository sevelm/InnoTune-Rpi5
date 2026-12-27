<?php
// Translate the original Loxone parameters, retaining the old non-empty flags.
$params = [];
foreach (['playlist_id' => 'id', 'playlist_title' => 'title', 'vol_sqair' => 'vb',
          'play' => 'play', 'stop' => 'stop', 'repeat' => 'repeat'] as $old => $key) {
    if (isset($_GET[$old]) && $_GET[$old] !== '') $params[$key] = $_GET[$old];
}
for ($i = 1; $i <= 10; ++$i) {
    $zone = sprintf('%02d', $i);
    $level = $_GET["vol_play$zone"] ?? '';
    if ($level === '') continue;
    if (is_string($level) && str_contains($level, '/')) {
        [$level, $params["vr$zone"]] = explode('/', $level, 2);
        $params["lr$zone"] = '1';
    }
    $params["v$zone"] = $level;
}
$_GET = $params;
require __DIR__ . '/../api/mpdvol.php';
