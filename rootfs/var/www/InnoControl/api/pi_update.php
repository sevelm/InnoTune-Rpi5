<?php
// Read-only update check for the InnoTune Raspberry Pi 5.
const INNOTUNE_RELEASE_API = 'https://api.github.com/repos/sevelm/InnoTune-Rpi5/releases';
const INNOTUNE_RELEASE_PAGE = 'https://github.com/sevelm/InnoTune-Rpi5/releases/tag/';

function piGithubReleases(string $suffix): array {
    $curl = curl_init(INNOTUNE_RELEASE_API . $suffix);
    $body = '';
    curl_setopt_array($curl, [
        CURLOPT_USERAGENT => 'InnoTune-Rpi5-Updatecheck',
        CURLOPT_HTTPHEADER => ['Accept: application/vnd.github+json', 'X-GitHub-Api-Version: 2022-11-28'],
        CURLOPT_CONNECTTIMEOUT => 3,
        CURLOPT_TIMEOUT => 7,
        CURLOPT_WRITEFUNCTION => static function ($handle, string $part) use (&$body): int {
            if (strlen($body) + strlen($part) > 1024 * 1024) {
                return 0;
            }
            $body .= $part;
            return strlen($part);
        },
    ]);
    $ok = curl_exec($curl);
    $status = curl_getinfo($curl, CURLINFO_RESPONSE_CODE);
    if ($ok === false || !in_array($status, [200, 404], true)) {
        throw new RuntimeException('GitHub-Abfrage fehlgeschlagen');
    }
    return [$status, json_decode($body, false, 32, JSON_THROW_ON_ERROR)];
}

function piReleaseVersion(string $value): string {
    if (!preg_match('/^v?((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))$/D', $value, $match)) {
        throw new RuntimeException('Unbekanntes Versionsformat');
    }
    return $match[1];
}

function piCheckRelease(string $installed, callable $fetch): array {
    $installed = piReleaseVersion($installed);
    [$status, $release] = $fetch('/latest');
    if ($status === 404) {
        // GitHub also returns 404 for a missing or private repository.
        [$listStatus, $list] = $fetch('?per_page=1');
        if ($listStatus !== 200 || !is_array($list)) {
            throw new RuntimeException('Release-Liste nicht erreichbar');
        }
        return ['state' => 'none', 'installed' => $installed];
    }
    if ($status !== 200 || !is_object($release) || ($release->draft ?? null) !== false ||
        ($release->prerelease ?? null) !== false || !is_string($release->tag_name ?? null)) {
        throw new RuntimeException('Ungültige Release-Daten');
    }
    $latest = piReleaseVersion($release->tag_name);
    return [
        'state' => version_compare($latest, $installed, '>') ? 'available' : 'current',
        'installed' => $installed,
        'latest' => $latest,
        'release_url' => INNOTUNE_RELEASE_PAGE . rawurlencode($release->tag_name),
    ];
}

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    try {
        $version = trim((string) @file_get_contents('/var/www/version.txt'));
        echo json_encode(piCheckRelease($version, 'piGithubReleases'), JSON_THROW_ON_ERROR);
    } catch (Throwable $e) {
        http_response_code(503);
        echo '{"state":"error"}';
    }
}
