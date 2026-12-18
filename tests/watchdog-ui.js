const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../rootfs/var/www/InnoControl/scripts/watchdog.js'), 'utf8');

test('alerts, expiry, recovery and neutral disabled checks', () => {
    const scope = {};
    let refresh, ok, fail;
    const http = {get(url, options) {
        assert.equal(url, 'api/watchdog.php');
        assert.equal(options.cache, false);
        return {then(a, b) {ok = a; fail = b;}};
    }};
    const app = {run(a) {a.at(-1)(scope, http, (fn, delay) => {
        refresh = fn;
        assert.equal(delay, 30000);
    });}};
    vm.runInNewContext(source, {app});
    ok({data: {checks: [{level: 'off'}, {level: 'ok'}]}});
    assert.equal(scope.watchdogAlert, false);
    refresh();
    ok({data: {checks: [{level: 'warn'}, {level: 'error'}, {level: 'warn'}]}});
    assert.equal(scope.watchdogAlert, true);
    assert.equal(scope.watchdog.level, 'error');
    assert.equal(scope.watchdog.issues.length, 3);
    fail();
    assert.equal(scope.watchdogAlert, true);
    assert.match(scope.watchdog.text, /Keine aktuelle/);
    ok({data: {checks: [{level: 'ok'}]}});
    assert.equal(scope.watchdogAlert, false);
});
