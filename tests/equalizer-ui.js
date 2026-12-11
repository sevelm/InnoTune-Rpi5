// Run with node --test tests/equalizer-ui.js. Requests stay inside the test.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ui = path.join(__dirname, '../rootfs/var/www/InnoControl');
const controller = fs.readFileSync(path.join(ui, 'scripts/controller.js'), 'utf8');

function openPage() {
    const scope = {};
    const status = [];
    const resets = [];
    function request(queue, body) {
        return new Promise((resolve, reject) => queue.push({body, resolve, reject}));
    }
    const http = {
        get(url) {
            if (url === 'api/equalizer.php') return request(status);
            return {success() { return this; }, error() { return this; }};
        },
        post(url, body) {
            assert.equal(url, 'api/equalizer.php');
            return request(resets, body);
        }
    };
    const app = {controller(name, init) { init(scope, http, {}, {}, () => {}, {}); }};
    vm.runInNewContext(controller, {app});
    return {scope, status, resets};
}

const drain = () => new Promise(resolve => setImmediate(resolve));

test('repair affects only its zone after confirmation, then reads current warnings', async () => {
    const {scope, status, resets} = openPage();
    const office = {id: 1, name: 'Büro', eq: {low: 2, mid: 3, high: 4}};
    const other = {id: 10, eq: {low: 3, mid: 4, high: 5}};
    scope.devices = [office, other];
    scope.lmsstate = 'error';
    scope.selectedDevice = office;
    status.shift().resolve({data: {invalid: ['01', '10']}});
    await drain();
    assert.equal(scope.eqZoneLabel('01'), 'InnoAmp 01 (Büro)');
    scope.resetEqSettings();
    scope.resetEqSettings();
    assert.equal(resets.length, 1);
    assert.equal(resets[0].body.zone, '01');
    assert.equal(office.eq.low, 2);
    scope.selectedDevice = other;
    resets.shift().resolve({data: {ok: true}});
    await drain();
    status.shift().resolve({data: {invalid: ['10']}});
    await drain();
    assert.deepEqual(Object.values(office.eq), [7, 7, 7]);
    assert.equal(other.eq.low, 3);
    assert.equal(scope.eqProfileInvalid(1), false);
    assert.equal(scope.eqProfileInvalid(10), true);
    assert.equal(scope.lmsstate, 'error');
});

test('failed reset and failed status read preserve the warning and levels', async () => {
    const {scope, status, resets} = openPage();
    const device = {id: 10, eq: {low: 1, mid: 2, high: 3}};
    scope.selectedDevice = device;
    status.shift().resolve({data: {invalid: ['10']}});
    await drain();
    scope.resetEqSettings();
    assert.equal(resets[0].body.zone, '10');
    resets.shift().reject({data: {error: 'Testfehler'}});
    await drain();
    assert.equal(scope.eqResets[10].pending, false);
    assert.equal(scope.eqResets[10].message, 'Testfehler');
    status.shift().reject({});
    await drain();
    assert.equal(scope.eqStatusUnavailable, true);
    assert.equal(scope.eqProfileInvalid(10), true);
    assert.deepEqual(Object.values(device.eq), [1, 2, 3]);
});
