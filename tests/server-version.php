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
    if (piCheckMobile($installed, $ref)['state'] !== $expected) throw new LogicException('Mobile-Prüfung');
}
try {
    piCheckMobile($sha, [404, null]);
    throw new LogicException('Fehlende Mobile-Referenz übersehen');
} catch (RuntimeException $expected) {}
echo "Server- und Mobile-Prüfungen erfolgreich\n";
