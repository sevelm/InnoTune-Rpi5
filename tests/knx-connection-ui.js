// Exercise the Angular controller with local requests only.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ui = path.join(__dirname, '../rootfs/var/www/InnoControl');
const controller = fs.readFileSync(path.join(ui, 'scripts/controller.js'), 'utf8');
const template = fs.readFileSync(path.join(ui, 'subpages/knx.php'), 'utf8');
const connection = 'api/knx_connection.php';
const discovery = 'api/knx_discover.php';
const diag = 'api/knx_status.php';
const drain = () => new Promise(resolve => setImmediate(resolve));

function openPage() {
    const calls = [], scope = {};
    function request(method, url, data, config) {
        return new Promise((resolve, reject) => calls.push({method, url, data, config, resolve, reject}));
    }
    const http = {
        get(url) {
            if ([connection, diag, 'api/equalizer.php'].includes(url)) {
                return request('GET', url);
            }
            return {success() { return this; }, error() { return this; }};
        },
        post(url, data, config) { return request('POST', url, data, config); }
    };
    const app = {controller(name, init) { init(scope, http, {}, {}, () => {}, {}); }};
    vm.runInNewContext(controller, {app});
    scope.getKnxSettings();
    return {scope, calls, take: url => calls.splice(calls.findIndex(c => c.url === url), 1)[0]};
}

function settings(type = '1') {
    return {settings: {type, address: '1.1.200', gateway: '', port: 3671,
        multicast: '224.0.23.12', interface: '', nat: false}, running: true, interfaces: ['eth0']};
}

test('opening the USB page or finding an IP device never switches or saves KNX', async () => {
    const {scope, calls, take} = openPage();
    take(connection).resolve({data: settings()});
    take(diag).resolve({data: {service: 'active', activeMode: 'usb', lastTelegram: null}});
    await drain();
    assert.equal(scope.knxForm.loaded, true);
    assert.equal(scope.knx.type, '1');
    assert.equal(Boolean(scope.knxForm.helpOpen), false);
    scope.findKnxGateways();
    assert.equal(calls.some(c => c.url === discovery), false);
    scope.knx.type = '3';
    scope.editKnxConnection();
    scope.findKnxGateways();
    scope.findKnxGateways();
    const search = take(discovery);
    assert.equal(search.config.headers['X-InnoTune-Action'], 'knx-discover');
    const gateway = {name: 'Gateway', ip: '192.168.1.27', port: 3672, routing: false, tunneling: true};
    search.resolve({data: {devices: [gateway]}});
    await drain();
    assert.equal(scope.knx.gateway, '');
    scope.pickKnxGateway(gateway);
    assert.equal(scope.knx.gateway, gateway.ip);
    assert.equal(scope.knx.port, 3672);
    scope.restartKnx();
    assert.equal(calls.filter(c => !c.url.includes('equalizer')).length, 0);
    scope.knx.nat = true;
    scope.saveKnxSettings(true);
    const save = take(connection);
    assert.equal(save.config.headers['X-InnoTune-Action'], 'knx-connection');
    assert.deepEqual({...save.data}, {type: '3', address: '1.1.200', port: 3672,
        gateway: '192.168.1.27', nat: true});
    save.resolve({data: {...settings('3'), settings: {...settings('3').settings, ...save.data}}});
    await drain();
    assert.equal(scope.knxForm.changed, false);
    assert.equal(scope.knxDiag.data.activeMode, 'usb');
    assert.equal(calls.some(c => c.method === 'POST' && c.data.action), false);
    scope.restartKnx();
    const start = take(connection);
    assert.equal(start.method, 'POST');
    assert.deepEqual({...start.data}, {action: 'start'});
    assert.equal(start.config.headers['X-InnoTune-Action'], 'knx-connection');
    start.resolve({data: settings('3')});
    await drain();
    take(diag).resolve({data: {activeMode: 'tunnel', service: 'active', tunnel: 'established', lastTelegram: null}});
    await drain();
    assert.equal(scope.knxDiag.data.tunnel, 'established');
});

test('routing preserves its multicast port; errors keep the draft and manual entry available', async () => {
    const {scope, take} = openPage();
    take(connection).resolve({data: settings('2')});
    take(diag).resolve({data: {service: 'active', activeMode: 'routing', lastTelegram: 1780000000}});
    await drain();
    const router = {ip: '192.168.1.27', routing: true, multicast: '239.100.0.2', port: 5555};
    scope.knx.port = 4000;
    scope.pickKnxGateway(router);
    assert.equal(scope.knx.multicast, router.multicast);
    assert.equal(scope.knx.port, 4000);
    assert.equal(scope.knxGatewayFits({tunneling: true, ip: router.ip}), false);
    scope.findKnxGateways();
    take(discovery).resolve({data: {devices: []}});
    await drain();
    assert.equal(scope.knxDiscovery.searched, true);
    scope.saveKnxSettings(true);
    const req = take(connection);
    assert.deepEqual({...req.data}, {type: '2', address: '1.1.200', port: 4000,
        multicast: router.multicast, interface: ''});
    req.reject({data: {error: 'Schnittstelle entfernt'}});
    await drain();
    assert.equal(scope.knxForm.error, 'Schnittstelle entfernt');
    assert.equal(scope.knxForm.changed, true);
    scope.stopKnx();
    const stop = take(connection);
    assert.deepEqual({...stop.data}, {action: 'stop'});
    stop.resolve({data: {...settings('2'), running: false}});
    await drain();
    assert.equal(scope.knxForm.changed, true);
    assert.equal(scope.knxForm.running, false);
    take(diag).reject({});
    await drain();
    assert.equal(scope.knxDiag.data, null);
    assert.equal(scope.knx.multicast, router.multicast);
    assert.match(template, /ng-if="knxForm.helpOpen"/);
    assert.match(template, /ng-switch-when="established"/);
});
