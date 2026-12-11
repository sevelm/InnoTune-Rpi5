<?php
const INNOTUNE_REPO_API = 'https://api.github.com/repos/sevelm/InnoTune-Rpi5';
const INNOTUNE_VERSION_HISTORY = '/commits?sha=main&path=version.txt&per_page=1';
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
    if ($ok === false || $status !== 200) {
        throw new RuntimeException('GitHub-Abfrage fehlgeschlagen');
    }
    return [$status, json_decode($body, false, 32, JSON_THROW_ON_ERROR)];
}

function piVersionKey(string $value): array {
    if (!preg_match('/^V\.([0-9]{4})\.([0-9]{2})\.([0-9]{2})-([0-9]{1,9})$/D', $value, $m) ||
        !checkdate((int)$m[2], (int)$m[3], (int)$m[1])) {
        throw new RuntimeException('Unbekanntes Versionsformat');
    }
    return [(int)$m[1], (int)$m[2], (int)$m[3], (int)$m[4]];
}

function piCheckServer(string $installed, callable $fetch): array {
    $local = piVersionKey($installed);
    // The version-file commit freezes the code offered to this device.
    [$status, $history] = $fetch(INNOTUNE_VERSION_HISTORY);
    $commit = $history[0]->sha ?? null;
    if ($status !== 200 || !is_string($commit) || !preg_match('/^[0-9a-f]{40}$/D', $commit)) {
        throw new RuntimeException('Versionsstand nicht gefunden');
    }
    [$status, $file] = $fetch('/contents/version.txt?ref=' . $commit);
    if ($status !== 200 || ($file->type ?? '') !== 'file' || ($file->path ?? '') !== 'version.txt' ||
        ($file->encoding ?? '') !== 'base64' || !is_string($file->content ?? null) || strlen($file->content) > 160) {
        throw new RuntimeException('Versionsdatei nicht gefunden');
    }
    $contents = base64_decode($file->content, true);
    if ($contents === false) throw new RuntimeException('Versionsdatei unlesbar');
    $latest = preg_replace('/\r?\n\z/', '', $contents);
    return [
        'state' => piVersionKey($latest) > $local ? 'available' : 'current',
        'installed' => $installed,
        'latest' => $latest,
        'commit' => $commit,
    ];
}

function piCheckMobile(string $installed, array $response, $layout = 1): array {
    [$status, $ref] = $response;
    $latest = $ref->object->sha ?? null;
    if (!in_array($layout, [1, 2, 3], true) ||
        $status !== 200 || ($ref->ref ?? '') !== 'refs/heads/master' || ($ref->object->type ?? '') !== 'commit' ||
        !preg_match('/^[0-9a-f]{40}$/D', $installed) || !is_string($latest) || !preg_match('/^[0-9a-f]{40}$/D', $latest)) {
        throw new RuntimeException('Mobile-Stand ist unbekannt');
    }
    return ['state' => $latest === $installed && $layout === 3 ? 'current' : 'available',
            'installed' => $installed, 'latest' => $latest, 'refreshLayout' => $latest === $installed && $layout < 3];
}

function piUpdateStatus(): array {
    try {
        $version = preg_replace('/\r?\n\z/', '', (string) @file_get_contents('/var/www/version.txt'));
        $server = piCheckServer($version, static fn ($suffix) => piGithub(INNOTUNE_REPO_API . $suffix));
    } catch (Throwable $e) {
        $server = ['state' => 'error'];
    }
    try {
        $record = json_decode((string) @file_get_contents('/var/lib/innotune/mobile-update/installed.json'), true, 8, JSON_THROW_ON_ERROR);
        $mobile = piCheckMobile($record['commit'], piGithub(MOBILE_BRANCH_API), $record['layout'] ?? 1);
    } catch (Throwable $e) {
        $mobile = ['state' => 'error'];
    }
    $states = [$server['state'], $mobile['state']];
    $state = in_array('available', $states, true) ? 'available'
        : (in_array('error', $states, true) ? 'error' : 'current');
    return ['state' => $state, 'server' => $server, 'mobile' => $mobile];
}

function piReadUpdateProgress(): array {
    if (!isset($_COOKIE[session_name()]) || !session_start(['read_and_close' => true]) ||
        ($_SESSION['logged_in'] ?? false) !== true) {
        http_response_code(403);
        return ['state' => 'expired'];
    }
    $progress = $_SESSION['pi_update_progress'] ?? null;
    if (!$progress || !hash_equals($progress['token'], $_SERVER['HTTP_X_INNOTUNE_UPDATE'] ?? '')) {
        return ['state' => 'idle'];
    }
    unset($progress['token']);
    return $progress;
}

function piRunUpdate(string $part, string $target, callable $progress): string {
    $cmd = $part === 'mobile' ? ['/usr/local/lib/innotune/update-mobile.py', 'apply']
                               : ['/usr/local/lib/innotune/update-server.py'];
    $pipes = [];
    $process = proc_open(array_merge(['/usr/bin/sudo', '-n'], $cmd),
        [['pipe', 'r'], ['pipe', 'w'], ['pipe', 'w']], $pipes);
    if (!is_resource($process)) return 'error';
    fwrite($pipes[0], $target . "\n");
    fclose($pipes[0]);
    // The helpers reserve stdout for their small, final JSON result.
    while (($line = fgets($pipes[2])) !== false) {
        if (preg_match('/^INNOTUNE_PHASE (download|verify|install)\n$/D', $line, $match)) {
            $progress($match[1]);
        }
    }
    fclose($pipes[2]);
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
        if (isset($_GET['progress'])) return piReadUpdateProgress();
        $result = piUpdateStatus();
        if (isset($_COOKIE[session_name()])) {
            session_start();
            if (($_SESSION['logged_in'] ?? false) === true) {
                $targets = [];
                if ($result['mobile']['state'] === 'available') $targets['mobile'] = $result['mobile']['latest'];
                if ($result['server']['state'] === 'available') {
                    $targets['server'] = json_encode([
                        'commit' => $result['server']['commit'], 'version' => $result['server']['latest']
                    ], JSON_THROW_ON_ERROR);
                }
                if ($targets) {
                    $token = bin2hex(random_bytes(32));
                    $_SESSION['pi_txt_update_offer'] = ['token' => $token, 'targets' => $targets, 'expires' => time() + 900];
                    $result['token'] = $token;
                } else {
                    unset($_SESSION['pi_txt_update_offer']);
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
    $offer = $_SESSION['pi_txt_update_offer'] ?? null;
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
    unset($_SESSION['pi_txt_update_offer']);
    session_write_close();
    $parts = [];
    $phases = ['prepare' => 0, 'download' => 1, 'verify' => 2, 'install' => 3];
    $total = count($offer['targets']) * count($phases);
    foreach ($offer['targets'] as $part => $target) {
        $offset = count($parts) * count($phases);
        $progress = static function (string $phase) use ($offer, $part, $offset, $total, $phases): void {
            if (!session_start()) return;
            if (($_SESSION['logged_in'] ?? false) === true) {
                $_SESSION['pi_update_progress'] = [
                    'token' => $offer['token'], 'state' => 'applying', 'part' => $part,
                    'phase' => $phase, 'completed' => $offset + $phases[$phase], 'total' => $total,
                ];
            }
            session_write_close();
        };
        $progress('prepare');
        $parts[$part] = piRunUpdate($part, $target, $progress);
    }
    if (session_start()) {
        unset($_SESSION['pi_update_progress']);
        session_write_close();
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
