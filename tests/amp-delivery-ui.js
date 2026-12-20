const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const controller = fs.readFileSync(path.join(__dirname, '../rootfs/var/www/InnoControl/scripts/controller.js'), 'utf8');

function openPage(accept, success) {
    const calls = [];
    const scope = {};
    const dialog = {show() { return accept ? Promise.resolve() : Promise.reject(); }};
    for (const key of ['confirm', 'title', 'textContent', 'targetEvent', 'ok', 'cancel']) {
        dialog[key] = () => dialog;
    }
    const http = {
        get(url) {
            calls.push(url);
            return {success() { return this; }, error() { return this; }, then() {}};
        },
        post(url, data) {
            calls.push([url, data.confirm]);
            return success ? Promise.resolve({data: {ok: true}}) : Promise.reject({data: {error: 'Fehler'}});
        }
    };
    const app = {controller(name, init) {
        if (name === 'InnoController') init(scope, http, dialog, {}, () => {}, {});
    }};
    vm.runInNewContext(controller, {app, angular: {noop() {}}});
    calls.length = 0;
    scope.devices = [{id: 1, betrieb: 'deaktiviert'}, {id: 8, betrieb: 'normalbetrieb'}];
    scope.prepareInnoAmps();
    scope.prepareInnoAmps();
    return {scope, calls};
}

test('cancelling the delivery dialog leaves all devices alone', async () => {
    const {scope, calls} = openPage(false);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls, []);
    assert.equal(scope.ampResetPending, false);
    assert.equal(scope.devices[1].betrieb, 'normalbetrieb');
});

test('confirmation posts once without rescan or reboot', async () => {
    const {scope, calls} = openPage(true, true);
    await new Promise(resolve => setImmediate(resolve));
    assert.deepEqual(calls, [['api/amp_delivery.php', true]]);
    assert.equal(scope.devices[0].betrieb, 'normalbetrieb');
    assert.equal(scope.devices[1].betrieb, 'deaktiviert');
    assert.match(scope.ampResetMessage, /herunterfahren/);
});

test('a failed reset does not show success or change the device list', async () => {
    const {scope} = openPage(true, false);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(scope.devices[1].betrieb, 'normalbetrieb');
    assert.equal(scope.ampResetMessage, 'Fehler');
    assert.equal(scope.ampResetPending, false);
});
