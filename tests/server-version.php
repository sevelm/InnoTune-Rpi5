<?php
require __DIR__ . '/../rootfs/var/www/InnoControl/api/pi_update.php';

$sha = str_repeat('e', 40);
$history = [200, [(object)['sha' => $sha]]];
$file = static fn ($value) => [200, (object)[
    'type' => 'file', 'path' => 'version.txt', 'encoding' => 'base64', 'content' => base64_encode($value)
]];

function expectServer(string $state, string $installed, array $history, array $file, string $commit): void {
    $responses = [
        INNOTUNE_VERSION_HISTORY => $history,
        '/contents/version.txt?ref=' . $commit => $file,
    ];
    try {
        $result = piCheckServer($installed, static function ($path) use ($responses) {
            if (!isset($responses[$path])) throw new LogicException('Ungeprüfter Git-Stand');
            return $responses[$path];
        });
        if ($result['commit'] !== $commit || $result['installed'] !== $installed) {
            throw new LogicException('Unerwarteter Versionsstand');
        }
        $actual = $result['state'];
    } catch (RuntimeException $error) {
        $actual = 'error';
    }
    if ($actual !== $state) throw new LogicException("Erwartet $state, erhalten $actual");
}

$local = 'V.2026.12.10-009';
foreach ([
    ["V.2026.12.10-10\r\n", 'available'], ["V.2026.12.10-9\n", 'current'],
    ['V.2026.12.22-1', 'available'], ['V.2026.12.09-999', 'current'],
    ['V.2027.01.01-1', 'available'], ['V.2028.02.29-1', 'available'],
    ['V.2026.02.29-1', 'error'], ['V.2026.11.31-1', 'error'], ['V.0000.01.01-1', 'error'],
    ['V.2026.22.12-1', 'error'], ['0.2.0', 'error'], ['V.2026.12.10-1x', 'error'], ["V.2026.12.10-10\n\n", 'error'],
] as [$version, $state]) {
    expectServer($state, $local, $history, $file($version), $sha);
}
expectServer('available', 'V.2026.11.30-009', $history, $file('V.2026.12.01-001'), $sha);
expectServer('current', 'V.2026.12.01-001', $history, $file('V.2026.11.30-009'), $sha);
expectServer('available', 'V.2026.12.31-999', $history, $file('V.2027.01.01-001'), $sha);
expectServer('current', 'V.2027.01.01-1', $history, $file('V.2027.01.01-001'), $sha);
expectServer('error', $local, [404, []], $file($local), $sha);
expectServer('error', $local, $history, [404, null], $sha);
expectServer('error', $local, $history, [200, (object)['type' => 'dir']], $sha);
expectServer('error', '0.1.0', $history, $file($local), $sha);

$ref = [200, (object)['ref' => 'refs/heads/master', 'object' => (object)['type' => 'commit', 'sha' => $sha]]];
foreach ([$sha => 'current', str_repeat('f', 40) => 'available'] as $installed => $expected) {
    if (piCheckMobile($installed, $ref, 3)['state'] !== $expected) throw new LogicException('Mobile-Prüfung');
}
foreach ([1, 2] as $previousLayout) {
    $mobile = piCheckMobile($sha, $ref, $previousLayout);
    if ($mobile['state'] !== 'available' || !$mobile['refreshLayout']) throw new LogicException('Mobile-Layoutaktualisierung fehlt');
}
try {
    piCheckMobile($sha, $ref, 4);
    throw new LogicException('Unbekanntes Mobile-Layout akzeptiert');
} catch (RuntimeException $expected) {}
try {
    piCheckMobile($sha, [404, null]);
    throw new LogicException('Fehlende Mobile-Referenz übersehen');
} catch (RuntimeException $expected) {}

// Exercise the inexpensive polling route against a private, disposable session.
$_SERVER['REQUEST_METHOD'] = 'GET';
$_GET['progress'] = '1';
if (piUpdateRequest() !== ['state' => 'expired']) throw new LogicException('Anmeldung erforderlich');
session_save_path(sys_get_temp_dir());
session_start();
$_COOKIE[session_name()] = session_id();
$offer = ['token' => bin2hex(random_bytes(32))];
$sample = ['state' => 'applying', 'part' => 'server', 'phase' => 'verify', 'completed' => 2, 'total' => 4];
$_SESSION['logged_in'] = true;
$_SESSION['pi_txt_update_offer'] = $offer;
session_write_close();
try {
    $_SERVER['HTTP_X_INNOTUNE_UPDATE'] = $offer['token'];
    if (piUpdateRequest() !== ['state' => 'idle']) throw new LogicException('Vor der Installation');
    session_start();
    $_SESSION['pi_update_progress'] = ['token' => $offer['token']] + $sample;
    session_write_close();
    $_SERVER['HTTP_X_INNOTUNE_UPDATE'] = 'unrelated';
    if (piUpdateRequest() !== ['state' => 'idle']) throw new LogicException('Fremder Fortschritt');
    $_SERVER['HTTP_X_INNOTUNE_UPDATE'] = $offer['token'];
    if (piUpdateRequest() !== $sample) throw new LogicException('Falscher Fortschritt');
    if ($_SESSION['pi_txt_update_offer'] !== $offer) throw new LogicException('Angebot beim Abfragen verändert');
    if (session_status() === PHP_SESSION_ACTIVE) throw new LogicException('Abfrage blockiert Installation');
} finally {
    session_start();
    session_destroy();
}
echo "Server- und Mobile-Prüfungen erfolgreich\n";
