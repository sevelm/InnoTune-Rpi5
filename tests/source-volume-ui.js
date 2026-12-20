const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const controller = fs.readFileSync(path.join(__dirname, '../rootfs/var/www/InnoControl/scripts/controller.js'), 'utf8');

function openPage(route) {
    const scope = {};
    const reads = [];
    const http = {get(url) {
        return {success(done) {
            if (url.endsWith('?activedevices')) done('1;1;0;1');
            if (url.endsWith('?mappeddevices')) done('1;1;1;1');
            if (url.includes('?getdevice&dev=')) {
                const mode = ['1', '0', '1', '2'][Number(url.slice(-2)) - 1];
                done(mode + ';'.repeat(16));
            }
            if (url.includes('?vol&dev=')) {
                reads.push(url.slice(-2));
                done('100;90;80;70');
            }
            return this;
        }, error() { return this; }, then() {}};
    }};
    const app = {controller(name, init) {
        if (name === 'InnoController') init(scope, http, {}, {}, () => {}, {path: () => route});
    }};
    vm.runInNewContext(controller, {app, setTimeout() {}});
    return {scope, reads};
}

test('opening devices or selecting a device for configuration skips source levels', () => {
    const {scope, reads} = openPage('/devices');
    scope.selectDevice(1);
    assert.deepEqual(reads, []);
});

test('the mixer reads only the selected amplifier and scales its four sources', () => {
    const {scope, reads} = openPage('/volumemixer');
    assert.deepEqual(reads, []);
    scope.selectDevice(4);
    assert.deepEqual(reads, ['04']);
    assert.deepEqual(Object.values(scope.selectedDevice.vol), [10, 9, 8, 7]);
});

test('Line-In populates active stereo and split controls, skipping offline and disabled devices', () => {
    const {scope, reads} = openPage('/linein');
    assert.deepEqual(reads, ['01', '04']);
    assert.equal(scope.devices.find(device => device.id === 4).vol.linein, 7);
});
