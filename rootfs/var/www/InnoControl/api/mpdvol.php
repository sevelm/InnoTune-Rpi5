<?php
/*******************************************************************************
 *                                  INFO
 *
 * Filename :    mpdvol.php
 * Directory:    /var/www/InnoControl/api/
 * Created  :    28.05.2017
 * Edited   :    29.07.2020
 * Company  :    InnoTune elektrotechnik Severin Elmecker
 * Email    :    office@innotune.at
 * Website  :    https://innotune.at/
 * Git      :    https://github.com/sevelm/InnoTune/
 * Authors  :    Alexander Elmecker
 *
 *                              DESCRIPTION
 *
 *  This script either sets the current mpd playback to repeat, stops it or
 *  sets new volumes for all outputs and plays the new playlist id over mpd.
 *
 *                              URL-PARAMETER
 *  id      : mpd playlist id
 *  title   : mpd playlist title
 *  vb      : background volume
 *  vx      : amp or left channel volume (x = 01-10)
 *  lrx     : indicator for splitted channels
 *  vrx     : volume right channel (x = 01-10)
 *  play    : mpd play
 *  stop    : mpd stop
 *  repeat  : mpd repeat current playlist until stopped
 *  debug   : shows infos, warnings and errors
 *
 ******************************************************************************/

const MPD_PRESETS = '/opt/innotune/settings/mpdvolplay.txt';
const MPD_SUDO = 'sudo -n /var/www/sudoscript.sh ';

function mpdLevel(string $key): ?int {
    if (!isset($_GET[$key])) return null;
    $value = $_GET[$key];
    if (!is_string($value) || !is_numeric($value) || (float)$value < 0 || (float)$value > 100) {
        throw new InvalidArgumentException("$key muss zwischen 0 und 100 liegen.");
    }
    return (int)$value;
}

// Write through the existing file descriptor. The settings directory is sticky
// and www-data can write the preset file but cannot replace its root-owned inode.
function writePresets($fp, string $text): bool {
    if (!rewind($fp) || fwrite($fp, $text) !== strlen($text) || !fflush($fp)) return false;
    if (!ftruncate($fp, strlen($text)) || !fsync($fp)) return false;
    return rewind($fp) && stream_get_contents($fp) === $text;
}

function mpdPreset(int $id): array {
    if (is_link(MPD_PRESETS) || !is_file(MPD_PRESETS)) {
        throw new RuntimeException('Playlistdatei nicht verfügbar.');
    }
    $fp = @fopen(MPD_PRESETS, 'r+b');
    if (!$fp) throw new RuntimeException('Playlistdatei kann nicht geöffnet werden.');
    try {
        if (!flock($fp, LOCK_EX)) throw new RuntimeException('Playlistdatei kann nicht gesperrt werden.');
        $original = stream_get_contents($fp);
        if ($original === false) throw new RuntimeException('Playlistdatei kann nicht gelesen werden.');
        $lines = explode("\n", $original);
        $base = 12 * ($id - 1);
        $count = count($lines) - (end($lines) === '' ? 1 : 0);
        if ($base + 12 > $count) throw new InvalidArgumentException('Playlist-ID nicht eingerichtet.');

        $updates = [];
        if (isset($_GET['title'])) {
            $title = $_GET['title'];
            if (!is_string($title) || strpbrk($title, "\r\n\0") !== false || strlen($title) > 1021) {
                throw new InvalidArgumentException('Ungültiger Playlisttitel.');
            }
            if (trim($title) !== '') $updates[$base] = trim($title);
        }
        $info = ["Playlist-ID $id"];
        $background = mpdLevel('vb');
        if ($background !== null) {
            $updates[$base + 1] = (string)$background;
            $info[] = "Hintergrundlautstärke $background%";
        }
        for ($amp = 1; $amp <= 10; $amp++) {
            $zone = sprintf('%02d', $amp);
            $index = $base + 1 + $amp;
            $left = mpdLevel("v$zone");
            if (isset($_GET["lr$zone"])) {
                $right = mpdLevel("vr$zone");
                if ($left === null && $right === null) continue;
                $old = explode('/', trim($lines[$index]), 2);
                // A single stored number applies equally to both channels.
                $left ??= (int)$old[0];
                $right ??= (int)($old[1] ?? $old[0]);
                $updates[$index] = "$left/$right";
            } elseif ($left !== null) {
                $updates[$index] = (string)$left;
            } else {
                continue;
            }
            $info[] = "Zone $zone " . $updates[$index] . '%';
        }
        foreach ($updates as $index => $value) {
            $lines[$index] = $value . (str_ends_with($lines[$index], "\r") ? "\r" : '');
        }
        $changed = implode("\n", $lines);
        if ($changed !== $original && !writePresets($fp, $changed)) {
            if (!writePresets($fp, $original)) error_log('mpdvol: Wiederherstellung der Playlistdatei fehlgeschlagen');
            throw new RuntimeException('Playlist konnte nicht gespeichert werden. Wiedergabe abgebrochen.');
        }
        return $info;
    } finally {
        fclose($fp); // Never hold the settings lock during playback.
    }
}

function mpdCommand(string $action): void {
    exec(MPD_SUDO . $action, $output, $code);
    if ($code !== 0) throw new RuntimeException('Zentralplayer-Befehl fehlgeschlagen.');
}

header('Cache-Control: no-store');
header('Content-Type: text/plain; charset=utf-8');
$start = microtime(true);
$info = [];
try {
    if (isset($_GET['stop'])) {
        mpdCommand('mpdstop');
        $info[] = 'mpd stop';
    }
    if (isset($_GET['repeat'])) {
        mpdCommand('mpdrepeat');
        $info[] = 'mpd repeat';
    }
    if (isset($_GET['id'])) {
        $raw = $_GET['id'];
        if (!is_string($raw) || !ctype_digit(trim($raw)) || (int)$raw < 1 || (int)$raw > 1000) {
            throw new InvalidArgumentException('Ungültige Playlist-ID.');
        }
        $id = (int)$raw;
        $info = array_merge($info, mpdPreset($id));
        if (isset($_GET['play'])) {
            mpdCommand('mpdvolplay ' . $id);
            $info[] = 'mpd play';
        }
    }
    if (isset($_GET['debug'])) {
        echo implode("\n", $info) . "\n" . round(microtime(true) - $start, 3) . " s\n";
    }
} catch (InvalidArgumentException $e) {
    http_response_code(400);
    echo $e->getMessage();
} catch (RuntimeException $e) {
    http_response_code(503);
    echo $e->getMessage();
}
