<?php
const INNOTUNE_RELEASE_API = 'https://api.github.com/repos/sevelm/InnoTune-Rpi5/releases';
const INNOTUNE_RELEASE_PAGE = 'https://github.com/sevelm/InnoTune-Rpi5/releases/tag/';
const MOBILE_BRANCH_API = 'https://api.github.com/repos/sevelm/InnoPlayMobile/git/ref/heads/master';

function piGithub(string $url): array {
    $curl = curl_init($url);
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
    $state = 'current';
    if (version_compare($latest, $installed, '>')) {
        $name = "innotune-rpi5_{$latest}_arm64.deb";
        $assets = array_filter($release->assets ?? [], static function ($asset) use ($name) {
            return ($asset->name ?? null) === $name;
        });
        $asset = count($assets) === 1 ? reset($assets) : null;
        $ready = ($asset->state ?? '') === 'uploaded' && is_int($asset->size ?? null) &&
            $asset->size > 0 && $asset->size <= 64 * 1024 * 1024 &&
            preg_match('/^sha256:[a-f0-9]{64}$/D', $asset->digest ?? '');
        $state = $ready ? 'available' : 'unavailable';
    }
    return [
        'state' => $state,
        'installed' => $installed,
        'latest' => $latest,
        'release_url' => INNOTUNE_RELEASE_PAGE . rawurlencode($release->tag_name),
    ];
}

function piCheckMobile(string $installed, array $response): array {
    [$status, $ref] = $response;
    $latest = $ref->object->sha ?? null;
    if ($status !== 200 || ($ref->ref ?? '') !== 'refs/heads/master' || ($ref->object->type ?? '') !== 'commit' ||
        !preg_match('/^[0-9a-f]{40}$/D', $installed) || !is_string($latest) || !preg_match('/^[0-9a-f]{40}$/D', $latest)) {
        throw new RuntimeException('Mobile-Stand ist unbekannt');
    }
    return ['state' => $latest === $installed ? 'current' : 'available', 'installed' => $installed, 'latest' => $latest];
}

function piUpdateStatus(): array {
    try {
        $version = trim((string) @file_get_contents('/var/www/version.txt'));
        $server = piCheckRelease($version, static fn ($suffix) => piGithub(INNOTUNE_RELEASE_API . $suffix));
    } catch (Throwable $e) {
        $server = ['state' => 'error'];
    }
    try {
        $record = json_decode((string) @file_get_contents('/var/lib/innotune/mobile-update/installed.json'), true, 8, JSON_THROW_ON_ERROR);
        $mobile = piCheckMobile($record['commit'], piGithub(MOBILE_BRANCH_API));
    } catch (Throwable $e) {
        $mobile = ['state' => 'error'];
    }
    $states = [$server['state'], $mobile['state']];
    $state = in_array('available', $states, true) ? 'available'
        : (in_array('error', $states, true) ? 'error' : ($server['state'] === 'none' ? 'none' : $server['state']));
    return ['state' => $state, 'server' => $server, 'mobile' => $mobile];
}

function piRunUpdate(string $part, string $target): string {
    $cmd = $part === 'mobile' ? ['/usr/local/lib/innotune/update-mobile.py', 'apply']
                               : ['/usr/local/lib/innotune/update-server.py'];
    $pipes = [];
    $process = proc_open(array_merge(['/usr/bin/sudo', '-n'], $cmd),
        [['pipe', 'r'], ['pipe', 'w'], ['file', '/dev/null', 'a']], $pipes);
    if (!is_resource($process)) return 'error';
    fwrite($pipes[0], $target . "\n");
    fclose($pipes[0]);
    $output = stream_get_contents($pipes[1]);
    fclose($pipes[1]);
    $code = proc_close($process);
    $result = json_decode($output, true);
    if ($code !== 0 || !in_array($result['state'] ?? '', ['updated', 'current'], true)) return 'error';
    return $result['state'];
}

function piUpdateRequest(): array {
    $method = $_SERVER['REQUEST_METHOD'];
    if ($method === 'GET') {
        $result = piUpdateStatus();
        if (isset($_COOKIE[session_name()])) {
            session_start();
            if (($_SESSION['logged_in'] ?? false) === true) {
                $targets = [];
                foreach (['mobile', 'server'] as $part) {
                    if ($result[$part]['state'] === 'available') $targets[$part] = $result[$part]['latest'];
                }
                if ($targets) {
                    $token = bin2hex(random_bytes(32));
                    $_SESSION['pi_update_offer'] = ['token' => $token, 'targets' => $targets, 'expires' => time() + 900];
                    $result['token'] = $token;
                } else {
                    unset($_SESSION['pi_update_offer']);
                }
            }
            session_write_close();
        }
        return $result;
    }
    if ($method !== 'POST') {
        header('Allow: GET, POST');
        http_response_code(405);
        return ['state' => 'error'];
    }
    session_start();
    $offer = $_SESSION['pi_update_offer'] ?? null;
    if (($_SESSION['logged_in'] ?? false) !== true || !$offer || $offer['expires'] < time() ||
        !hash_equals($offer['token'], $_SERVER['HTTP_X_INNOTUNE_UPDATE'] ?? '')) {
        session_write_close();
        http_response_code(403);
        return ['state' => 'expired'];
    }
    $lock = fopen('/run/innotune-php/update.lock', 'c');
    if (!$lock || !flock($lock, LOCK_EX | LOCK_NB)) {
        session_write_close();
        http_response_code(409);
        return ['state' => 'busy'];
    }
    unset($_SESSION['pi_update_offer']);
    session_write_close();
    $parts = [];
    foreach ($offer['targets'] as $part => $target) {
        $parts[$part] = piRunUpdate($part, $target);
    }
    return ['state' => in_array('error', $parts, true) ? 'incomplete' : 'done', 'parts' => $parts];
}

if (realpath($_SERVER['SCRIPT_FILENAME'] ?? '') === __FILE__) {
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    try {
        echo json_encode(piUpdateRequest(), JSON_THROW_ON_ERROR);
    } catch (Throwable $e) {
        http_response_code(503);
        echo '{"state":"error"}';
    }
}
