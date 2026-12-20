const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../rootfs/var/www/InnoControl/scripts/watchdog.js'), 'utf8');

test('Meldungen keeps LMS status, log and EQ alerts without obsolete controls or requests', () => {
    const read = name => fs.readFileSync(path.join(__dirname, '../rootfs/var/www/InnoControl', name), 'utf8');
    const page = read('subpages/updatesummary.php');
    const controller = read('scripts/controller.js');
    const api = read('api/helper.php');
    assert.equal(page.match(/<div\b/g).length, page.match(/<\/div>/g).length);
    for (const marker of ['watchdog.lmsDetail', 'watchdog.lmsStopped', 'invalidEqZones', 'helper.php?lmslog']) {
        assert.ok(page.includes(marker), marker);
    }
    for (const action of ['start_lms', 'stop_lms', 'lms_save', 'check_lms']) {
        assert.ok(controller.includes('helper.php?' + action), action);
        assert.ok(api.includes("$_GET['" + action + "']"), action);
    }
    assert.doesNotMatch(page + controller + api, /reset_?lms|lmswa|logports|pulseaudio|tcp-dump|workaround-log/i);
});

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
    ok({data: {starting: true}});
    assert.equal(scope.watchdogAlert, false);
    assert.equal(scope.watchdog.level, 'starting');
    assert.match(scope.watchdog.text, /erste Prüfung ausstehend/);
    refresh();
    fail();
    assert.equal(scope.watchdogAlert, true);
    refresh();
    ok({data: {starting: true}});
    assert.equal(scope.watchdogAlert, false);
    refresh();
    ok({data: {checks: [{level: 'warn'}]}});
    assert.equal(scope.watchdogAlert, true);
    assert.equal(scope.watchdog.level, 'warn');
    refresh();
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
