<?php
// InnoTune Loxone intercom, originally by Alexander Elmecker.
// Every poll, including refreshCnt requests,
// needs a complete image.
const LYRION_IMAGE_SERVER = 'http://127.0.0.1:9000';

function lyrionImageRequest(string $path, ?array $command = null): string
{
    $request = curl_init(LYRION_IMAGE_SERVER . $path);
    curl_setopt_array($request, [
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT_MS => 500,
        CURLOPT_TIMEOUT_MS => 4000,
        CURLOPT_FAILONERROR => true,
    ]);
    if ($command === null) {
        // Lyrion may redirect the current radio cover to its image provider.
        curl_setopt_array($request, [
            CURLOPT_FOLLOWLOCATION => true,
            CURLOPT_MAXREDIRS => 3,
            CURLOPT_REDIR_PROTOCOLS => CURLPROTO_HTTP | CURLPROTO_HTTPS,
        ]);
    } else {
        curl_setopt($request, CURLOPT_HTTPHEADER, ['Content-Type: application/json']);
        curl_setopt($request, CURLOPT_POSTFIELDS, json_encode($command));
    }
    $body = curl_exec($request);
    return is_string($body) && curl_getinfo($request, CURLINFO_HTTP_CODE) === 200 ? $body : '';
}

function sendIntercomPlaceholder(): void
{
    readfile(__DIR__ . '/../images/loxart.jpeg');
    exit;
}

header('Content-Type: image/jpeg');
header('Cache-Control: no-cache');
$player = $_GET['player'] ?? '';
if (!is_string($player) || !preg_match('/\A(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\z/i', $player)) {
    sendIntercomPlaceholder();
}

$response = lyrionImageRequest('/jsonrpc.js', [
    'id' => 1,
    'method' => 'slim.request',
    'params' => [$player, ['status', '-', '1', 'tags:a']],
]);
$status = json_decode($response, true)['result'] ?? [];
if ((int) ($status['player_connected'] ?? 0) !== 1) {
    sendIntercomPlaceholder();
}

$bytes = lyrionImageRequest('/music/current/cover.jpg?player=' . rawurlencode($player));
$size = $bytes === '' ? false : @getimagesizefromstring($bytes);
if (!$size || !in_array($size[2], [IMAGETYPE_JPEG, IMAGETYPE_PNG], true)
    || $size[0] * $size[1] > 16000000) {
    sendIntercomPlaceholder();
}
$cover = @imagecreatefromstring($bytes);
$image = imagecreatefromjpeg(__DIR__ . '/../images/loxbackground.jpeg');
if (!$cover || !$image) {
    sendIntercomPlaceholder();
}

// Keep the cover's aspect ratio within the original 400 × 400 artwork area.
$scale = 400 / max($size[0], $size[1]);
$width = max(1, (int) round($size[0] * $scale));
$height = max(1, (int) round($size[1] * $scale));
$x = 100 + intdiv(400 - $width, 2);
$y = 50 + intdiv(400 - $height, 2);
imagecopyresampled($image, $cover, $x, $y, 0, 0, $width, $height, $size[0], $size[1]);

$track = $status['playlist_loop'][0] ?? [];
$labels = [
    500 => $track['title'] ?? ($status['current_title'] ?? ''),
    540 => $track['artist'] ?? '',
    580 => ($status['mode'] ?? '') === 'play' ? 'Wird abgespielt' : 'Pausiert',
];
$white = imagecolorallocate($image, 255, 255, 255);
$font = __DIR__ . '/font.ttf';
foreach ($labels as $baseline => $label) {
    if (!is_string($label) || $label === '' || $label === '?') {
        continue;
    }
    $box = imagettfbbox(20, 0, $font, $label);
    if ($box !== false) {
        $left = max(0, intdiv(imagesx($image) - ($box[2] - $box[0]), 2));
        imagettftext($image, 20, 0, $left, $baseline, $white, $font, $label);
    }
}
imagejpeg($image);
