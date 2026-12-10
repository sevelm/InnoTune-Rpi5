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

$release = static fn ($tag) => ['/latest' => [200, (object) [
    'tag_name' => $tag, 'draft' => false, 'prerelease' => false,
]]];
expectState('none', ['/latest' => [404, null], '?per_page=1' => [200, []]]);
expectState('error', ['/latest' => [404, null], '?per_page=1' => [404, null]]);
expectState('error', ['/latest' => [403, null]]);
expectState('error', ['/latest' => [200, (object) ['tag_name' => 'v0.2.0']]]);
expectState('error', $release('v0.2.0-rc.1'));
expectState('error', $release('1.0.0'), 'unbekannt');
expectState('available', $release('v0.10.0'), '0.9.9');
expectState('current', $release('0.1.0'));
expectState('current', $release('v0.0.9'));
echo "9 Release-Prüfungen erfolgreich\n";
