<?php
// InnoTune Sprachausgabe · Severin und Alexander Elmecker, Julian Hoerbst
// Keep the public Loxone parameters and existing on-disk speech names.
declare(strict_types=1);

const TTS_SETTINGS = '/opt/innotune/settings/voiceoutput/';
const TTS_CACHE = '/media/Soundfiles/tts/';
const TTS_RAM = '/run/innotune-php/';
const TTS_SUDO = 'sudo -n /var/www/sudoscript.sh ';
const TTS_ENDPOINT = 'https://api.voicerss.org/';

function param(string $key): string {
    $value = $_GET[$key] ?? '';
    if (!is_string($value) || str_contains($value, "\0")) {
        throw new InvalidArgumentException('Ungültiger Parameter.');
    }
    return $value;
}

// Serialize normal calls before a slow download can let a later message pass.
// The kernel releases the lock even if a PHP worker exits.
function ttsLock(string $name) {
    $fp = @fopen(TTS_RAM . 'tts-' . $name . '.lock', 'ce');
    if (!$fp || !flock($fp, LOCK_EX)) {
        throw new RuntimeException('Sprachausgabe kann nicht gesperrt werden.');
    }
    return $fp;
}

function speech(): array {
    $text = rawurldecode(param('text'));
    if (param('time') !== '') {
        // Keep the exact old whitespace for the prerecorded clock announcements.
        $minute = (int) date('i');
        $text = 'Es ist' . date('H') . match ($minute) {
            0 => 'Uhr.', 1 => 'Uhr und eine Minute.', default => "Uhr und{$minute}Minuten."
        };
    }
    $lang = trim(param('lang')) ?: 'de-de';
    $speed = trim(param('speed'));
    if ($speed === '') $speed = '0';
    if (trim($text) === '' || strlen($text) > 16384 || str_contains($text, "\0") ||
        !preg_match('/^[a-z]{2,3}(?:[-_][a-z]{2,4}){0,2}$/iD', $lang) ||
        !preg_match('/^-?(?:10|[0-9])$/D', $speed)) {
        throw new InvalidArgumentException('Text, Sprache oder Geschwindigkeit ungültig.');
    }
    // Old URLs with a positive rate played at normal speed.
    $speed = min(0, (int) $speed);
    $name = strtoupper($lang) . strtr($text, [
        ' '=>'_', 'ä'=>'ae', 'ö'=>'oe', 'ü'=>'ue', 'Ä'=>'Ae', 'Ö'=>'Oe', 'Ü'=>'Ue', 'ß'=>'ss'
    ]) . $speed;
    if (strlen($name) > 245 || preg_match('~[/\x00-\x1f\x7f]~', $name) || !preg_match('//u', $name)) {
        $name = 'tts-' . hash('sha256', "$lang\0$speed\0$text");
    }
    return [$name, ['hl'=>$lang, 'src'=>$text, 'r'=>$speed, 'f'=>'44khz_16bit_stereo', 'c'=>'mp3']];
}

// A few historical .mp3 files contain PCM/WAVE. Accept both formats, never
// interpret a server error page or playlist as an input to a network decoder.
function validAudio(string $path, bool $tolerant = false): bool {
    if (is_link($path) || !is_file($path) || filesize($path) < 100) return false;
    $head = @file_get_contents($path, false, null, 0, 12);
    if (!$head || strlen($head) !== 12) return false;
    if (str_starts_with($head, 'RIFF') && substr($head, 8) === 'WAVE') {
        $format = 'wav';
        $length = unpack('V', substr($head, 4, 4))[1];
        if ($length !== 0xffffffff && $length + 8 > filesize($path)) return false;
    } elseif (str_starts_with($head, 'ID3') || ($head[0] === "\xff" && (ord($head[1]) & 224) === 224)) {
        $format = 'mp3';
    } else {
        return false;
    }
    // Validate once per file revision in RAM. Decoder/timeout failures must
    // never cause an existing recording to be overwritten.
    $s = stat($path);
    $stamp = TTS_RAM . 'tts-ok-' . hash('sha256', $path);
    $id = implode('-', [$s['ino'], $s['size'], $s['mtime'], $s['ctime']]);
    if (@file_get_contents($stamp) === $id) return true;
    $strict = $tolerant ? '' : '-xerror';
    exec("timeout -k 1 8 ffmpeg -nostdin -v error $strict -protocol_whitelist file -f $format -i "
        . escapeshellarg($path) . ' -map 0:a:0 -f null - 2>&1', $out, $rc);
    if (in_array($rc, [124, 125, 126, 127, 137], true)) throw new RuntimeException('Audio-Prüfung nicht verfügbar.');
    if ($rc !== 0) return false;
    if (!$tolerant) @file_put_contents($stamp, $id);
    return true;
}

function downloadSpeech(array $params): string {
    $key = trim((string) @file_get_contents(TTS_SETTINGS . 'voicersskey.txt'));
    if ($key === '') throw new RuntimeException('VoiceRSS-Schlüssel fehlt.');
    $ch = curl_init(TTS_ENDPOINT);
    curl_setopt_array($ch, [
        CURLOPT_POST => true,
        CURLOPT_POSTFIELDS => http_build_query(['key'=>$key] + $params),
        CURLOPT_RETURNTRANSFER => true,
        CURLOPT_CONNECTTIMEOUT => 3, CURLOPT_TIMEOUT => 12,
        CURLOPT_MAXFILESIZE => 16 * 1024 * 1024, CURLOPT_FAILONERROR => true,
    ]);
    $audio = curl_exec($ch);
    if (!is_string($audio) || curl_getinfo($ch, CURLINFO_RESPONSE_CODE) !== 200 || strlen($audio) < 100) {
        throw new RuntimeException('VoiceRSS konnte die Ansage nicht erstellen.');
    }
    return $audio;
}

function prepareSpeech(string $name, array $params): bool {
    // Urgent requests can arrive in parallel. Recheck the file under the lock.
    $lock = ttsLock('cache-' . (crc32($name) % 32));
    $file = TTS_CACHE . $name . '.mp3';
    if (is_link($file)) throw new RuntimeException('Ungültiger Dateipfad.');
    if (validAudio($file)) {
        if (!(fileperms($file) & 0004) && !@chmod($file, 0644)) {
            throw new RuntimeException('Die Aufnahme ist für MPD nicht lesbar.');
        }
        return false;
    }
    // Keep a playable older recording if a repair fails. Rate-limit retries
    // without keeping an invalid server response or writing errors to the SD.
    $retry = TTS_RAM . 'tts-retry-' . hash('sha256', $file);
    if (@filemtime($retry) > time() - 300 && validAudio($file, true)) return false;
    try {
        $audio = downloadSpeech($params);
        return saveSpeech($file, $audio);
    } catch (RuntimeException $error) {
        if (!validAudio($file, true)) throw $error;
        @touch($retry);
        return false;
    }
}

function saveSpeech(string $file, string $audio): bool {
    $tmp = tempnam(TTS_CACHE, '.speech-');
    if (!$tmp || dirname($tmp) !== rtrim(TTS_CACHE, '/')) {
        if ($tmp) @unlink($tmp);
        throw new RuntimeException('Kein Speicher für Sprachausgabe.');
    }
    try {
        if (file_put_contents($tmp, $audio) !== strlen($audio) || !validAudio($tmp) ||
            !chmod($tmp, 0644) || !rename($tmp, $file)) {
            throw new RuntimeException('Die neue Aufnahme ist ungültig oder konnte nicht gespeichert werden.');
        }
    } finally {
        if (is_file($tmp)) @unlink($tmp);
        @unlink(TTS_RAM . 'tts-ok-' . hash('sha256', $tmp));
    }
    return true;
}

// Read Lyrion over its local CLI. No shell interpolation of MACs or text.
function squeezeVolume(string $zone, string $mac, bool $boost): int {
    if ($mac === '') $mac = '00:00:00:00:00:' . $zone;
    if (!preg_match('/^(?:[0-9a-f]{2}:){5}[0-9a-f]{2}$/iD', $mac)) {
        throw new InvalidArgumentException('Ungültige Player-Adresse.');
    }
    exec(TTS_SUDO . 'tts_master ' . $zone, $out, $rc);
    if ($rc === 3) return 0; // inactive card
    if ($rc || !ctype_digit($out[0] ?? '')) throw new RuntimeException('Mixer nicht verfügbar.');
    $socket = @stream_socket_client('tcp://127.0.0.1:9090', $errno, $err, 1);
    if (!$socket) throw new RuntimeException('Lyrion nicht erreichbar.');
    stream_set_timeout($socket, 1);
    fwrite($socket, "$mac mixer volume ?\n");
    $reply = rawurldecode((string) fgets($socket, 256));
    fclose($socket);
    // Unknown or disconnected players echo the question mark. Leave them
    // silent without suppressing the announcement in other rooms.
    if (str_ends_with(trim($reply), ' mixer volume ?')) return 0;
    if (!preg_match('/ mixer volume (-?[0-9]+(?:\.[0-9]+)?)\s*$/D', $reply, $matches)) {
        throw new RuntimeException('Lyrion-Lautstärke nicht verfügbar.');
    }
    $volume = (int) $matches[1];
    if ($boost && $volume > 0 && $volume <= 90) $volume += 10;
    return min(80, max(0, (int) ceil((int) $out[0] * $volume / 60)));
}

function overrides(): array {
    $values = [];
    $all = trim(param('vol_all'));
    for ($i = 0; $i <= 10; ++$i) {
        $zone = sprintf('%02d', $i);
        $value = trim(param($i ? "vol_$zone" : 'vol_back'));
        if ($i && $value === '') $value = $all;
        if ($value === '') continue;
        $parts = explode('/', $value);
        if (count($parts) > ($i ? 2 : 1)) throw new InvalidArgumentException('Ungültige Zonenlautstärke.');
        $squeeze = null;
        foreach ($parts as $index => $part) {
            if ($i && $part === 'squeeze') {
                $squeeze ??= squeezeVolume($zone, trim(param("mac_$zone")), count($parts) > 1 || $i === 10);
                $parts[$index] = (string) $squeeze;
            } elseif (!preg_match('/^[0-9]{1,3}$/D', $part) || (int) $part > 100) {
                throw new InvalidArgumentException('Lautstärke muss zwischen 0 und 100 liegen.');
            }
        }
        $values[$i] = implode('/', $parts);
    }
    return $values;
}

// Preserve the historical last-used values, but pass a private snapshot to
// each player so a subsequent urgent request cannot change its zone mix.
function volumeSnapshot(array $changes): string {
    $lock = ttsLock('volumes');
    $path = TTS_SETTINGS . 'voiceoutputvol.txt';
    $rows = @file($path, FILE_IGNORE_NEW_LINES);
    if (!$rows) throw new RuntimeException('Lautstärkeeinstellungen fehlen.');
    $volumes = [];
    $dirty = false;
    for ($i = 0; $i <= 10; ++$i) {
        $value = trim($rows[$i] ?? '');
        if (isset($changes[$i]) && $value !== $changes[$i]) {
            $value = $changes[$i];
            $rows[$i] = $value;
            $dirty = true;
        }
        // Old images may contain "NaN" or blank lines for unused zones.
        $pair = explode('/', $value, 2);
        foreach ($pair as &$level) {
            $level = ctype_digit($level) ? min(100, (int) $level) : 0;
        }
        unset($level);
        $volumes[] = $i ? implode('/', $pair) : $pair[0];
    }
    if ($dirty) {
        $tmp = tempnam(TTS_SETTINGS, '.vol-');
        if (!$tmp) throw new RuntimeException('Speicherfehler.');
        try {
            $data = implode("\n", array_replace(array_fill(0, 11, ''), $rows)) . "\n";
            if (file_put_contents($tmp, $data) !== strlen($data) || !chmod($tmp, 0664) || !rename($tmp, $path)) {
                throw new RuntimeException('Speichern der Lautstärke fehlgeschlagen.');
            }
        } finally {
            if (is_file($tmp)) @unlink($tmp);
        }
    }
    return implode(',', $volumes);
}

function announce(): void {
    [$name, $params] = speech();
    $urgent = isset($_GET['noqueue']);
    $queue = ttsLock($urgent ? 'urgent' : 'normal');
    $changes = overrides();
    $new = prepareSpeech($name, $params);
    $snapshot = volumeSnapshot($changes);
    $cmd = TTS_SUDO . 'ttsvolplay ' . escapeshellarg($name) . ' ' . escapeshellarg($snapshot)
        . ($urgent ? ' urgent' : ' normal') . ($new ? ' update' : ' cached');
    if ($urgent) {
        exec($cmd . ' </dev/null >/dev/null 2>&1 &', $out, $rc);
    } else {
        exec($cmd . ' 2>&1', $out, $rc);
    }
    if ($rc !== 0) throw new RuntimeException('TTS-Wiedergabe fehlgeschlagen.');
    echo $urgent ? 'Sprachausgabe angefordert.' : 'Sprachausgabe beendet.';
}

header('Content-Type: text/plain; charset=UTF-8');
header('Cache-Control: no-store');
try {
    announce();
} catch (InvalidArgumentException $e) {
    http_response_code(400);
    echo $e->getMessage();
} catch (RuntimeException $e) {
    http_response_code(503);
    echo $e->getMessage();
}
