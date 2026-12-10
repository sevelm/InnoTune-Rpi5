<?php
require __DIR__ . '/../rootfs/var/www/InnoControl/api/pi_update.php';

function expectState(string $state, array $replies, string $installed = '0.1.0'): void {
    try {
        $result = piCheckRelease($installed, static function ($path) use ($replies) {
            if (!array_key_exists($path, $replies)) {
                throw new LogicException('Unerwartete Anfrage: ' . $path);
            }
            return $replies[$path];
        });
        $actual = $result['state'];
    } catch (RuntimeException $error) {
        $actual = 'error';
    }
    if ($actual !== $state) {
        throw new LogicException("Erwartet $state, erhalten $actual");
    }
}

$release = static fn ($tag, $assets = []) => ['/latest' => [200, (object) [
    'tag_name' => $tag, 'draft' => false, 'prerelease' => false, 'assets' => $assets,
]]];
expectState('none', ['/latest' => [404, null], '?per_page=1' => [200, []]]);
expectState('error', ['/latest' => [404, null], '?per_page=1' => [404, null]]);
expectState('error', ['/latest' => [403, null]]);
expectState('error', ['/latest' => [200, (object) ['tag_name' => 'v0.2.0']]]);
expectState('error', $release('v0.2.0-rc.1'));
expectState('error', $release('1.0.0'), 'unbekannt');
$asset = (object) ['name' => 'innotune-rpi5_0.10.0_arm64.deb', 'state' => 'uploaded',
                   'size' => 1000, 'digest' => 'sha256:' . str_repeat('f', 64)];
expectState('unavailable', $release('v0.10.0'), '0.9.9');
expectState('available', $release('v0.10.0', [$asset]), '0.9.9');
expectState('unavailable', $release('v0.10.0', [$asset, $asset]), '0.9.9');
expectState('current', $release('0.1.0'));
expectState('current', $release('v0.0.9'));
$sha = str_repeat('e', 40);
$ref = [200, (object)['ref' => 'refs/heads/master', 'object' => (object)['type' => 'commit', 'sha' => $sha]]];
foreach ([$sha => 'current', str_repeat('f', 40) => 'available'] as $local => $expect) {
    if (piCheckMobile($local, $ref)['state'] !== $expect) throw new LogicException('Mobile-Prüfung');
}
try {
    piCheckMobile($sha, [404, null]);
    throw new LogicException('Fehlende Mobile-Referenz übersehen');
} catch (RuntimeException $expected) {}
echo "Server- und Mobile-Prüfungen erfolgreich\n";
