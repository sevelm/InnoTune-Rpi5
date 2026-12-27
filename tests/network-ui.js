// Network settings and the manual connection test use independent requests.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const js = fs.readFileSync(path.join(__dirname, '../rootfs/var/www/InnoControl/scripts/controller.js'), 'utf8');
const drain = () => new Promise(resolve => setImmediate(resolve));

function openPage() {
    const calls = [], scope = {};
    const http = {
        get(url) {
            const request = {
                url, success(fn) { this.accept = fn; return this; },
                error(fn) { this.reject = fn; return this; }, then() {}
            };
            calls.push(request);
            return request;
        },
        post(url, body, options) {
            return new Promise((resolve, reject) => calls.push({url, body, options, resolve, reject}));
        }
    };
    const app = {controller(name, init) {
        if (name === 'InnoController') init(scope, http, {}, {}, () => {}, {path: () => '/settings'});
    }};
    vm.runInNewContext(js, {app, angular: {extend: Object.assign}, setTimeout() {}});
    calls.length = 0;
    scope.getNetworkSettings();
    return {scope, calls};
}

test('do not submit an unread configuration or scan for Wi-Fi on page load', () => {
    const {scope, calls} = openPage();
    const form = {$valid: true};
    assert.deepEqual(calls.map(r => r.url), ['api/helper.php?shnet&format=json']);
    assert.equal(scope.canSaveNetwork(form), false);
    calls[0].reject();
    assert.equal(scope.network.failed, true);
    scope.getNetworkSettings();
    calls[1].accept({dhcp: '', ip: '192.0.2.5', gate: '192.0.2.1', subnet: '255.255.255.0',
        dns1: '192.0.2.1', dns2: '8.8.8.8', wlan: '0', ssid: '', psk: ''});
    assert.equal(scope.canSaveNetwork(form), true);
    assert.equal(scope.canSaveNetwork({$valid: false}), false);
    assert.equal(scope.ipPattern.test('192.0.2.300'), false);
    scope.network.subnet = '255.0.255.0';
    assert.equal(scope.canSaveNetwork(form), false);
    scope.network.subnet = '255.255.254.0';
    scope.network.dns2 = scope.network.dns1;
    assert.equal(scope.canSaveNetwork(form), false);
    scope.network.dns2 = '';
    assert.equal(scope.canSaveNetwork(form), true);
    scope.network.dhcp = 'dhcp';
    assert.equal(scope.canSaveNetwork({$valid: false}), true);
});

test('one click runs one server test, without sending form data, saving or rebooting', async () => {
    const {scope, calls} = openPage();
    scope.network.psk = 'do-not-send';
    scope.network.gate = '192.0.2.123';
    scope.testConnection();
    scope.testConnection();
    assert.equal(calls.length, 2);
    assert.equal(calls[1].url, 'api/network_test.php');
    assert.deepEqual(Object.keys(calls[1].body), []);
    assert.equal(calls[1].options.headers['X-InnoTune-Action'], 'network-test');
    calls[1].resolve({data: {checked: '12:00', interface: 'eth0',
        router: {target: '192.0.2.1', state: 'loss', sent: 10, received: 3, loss: 70, avg: 1.5},
        internet: {state: 'silent', sent: 10, received: 0, loss: 100},
        dns: {state: 'timeout'}}});
    await drain();
    const rows = scope.connectionTest.rows;
    assert.equal(rows[0].target, '192.0.2.1');
    assert.match(rows[0].text, /3\/10.*70 %.*1,5/);
    assert.match(rows[1].text, /0\/10.*100 %/);
    assert.match(rows[2].text, /Zeitüberschreitung/);
    assert.equal(scope.network.gate, '192.0.2.123');
    scope.testConnection();
    calls[2].reject({status: 409, data: {error: 'busy'}});
    await drain();
    assert.equal(scope.connectionTest.busy, false);
    assert.equal(scope.connectionTest.error, 'busy');
    assert.equal(scope.connectionTest.rows, undefined);
});
