const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ui = path.join(__dirname, '../rootfs/var/www/InnoControl');
const code = fs.readFileSync(path.join(ui, 'scripts/controller.js'), 'utf8');

function openPage() {
    const streams = [], hooks = new Map(), controller = {};
    const scope = {
        $applyAsync() {},
        $on(type, fn) { hooks.set(type, fn); return () => hooks.delete(type); }
    };
    const win = {
        EventSource: class {
            constructor(url) { this.url = url; streams.push(this); }
            close() { this.closed = true; }
            send(message) { this.onmessage({data: JSON.stringify(message)}); }
        },
        addEventListener(type, fn) { hooks.set(type, fn); },
        removeEventListener(type, fn) { assert.equal(hooks.get(type), fn); hooks.delete(type); }
    };
    vm.runInNewContext(code, {app: {controller(name, fn) { controller[name] = fn; }}});
    controller.KnxBusMonitorController(scope, win);
    return {scope, streams, hooks};
}

test('one live stream, bounded list, both address filters, manual stop and restart', () => {
    const {scope, streams, hooks} = openPage();
    assert.equal(streams.length, 0);
    scope.startBusMonitor();
    scope.startBusMonitor();
    const [feed] = streams;
    assert.equal(streams.length, 1);
    assert.equal(feed.url, 'api/knx_monitor.php');
    feed.send({type: 'heartbeat'});
    assert.equal(scope.monitor.state, 'starting');
    feed.send({type: 'ready'});
    assert.equal(scope.monitor.state, 'live');
    for (let i = 1; i <= 135; i++) {
        feed.send({type: 'telegram', time: i, source: '3.5.7', destination: '3/5/43', operation: 'Write', raw: '09', meaning: 'Lauter'});
    }
    const rows = scope.monitor.rows;
    assert.equal(rows.length, 120);
    assert.equal(rows[0].time, 135);
    assert.equal(rows.at(-1).time, 16);
    assert.equal(rows[0].operation, 'Schreiben');
    scope.monitor.source = '3.5.7';
    scope.monitor.destination = '3/5/43';
    assert.equal(scope.matchesKnxAddress(rows[0]), true);
    assert.equal(scope.matchesKnxAddress({...rows[0], destination: '13/5/43'}), false);
    assert.equal(scope.matchesKnxAddress({...rows[0], source: '3.5.71'}), false);
    const stale = feed.onmessage;
    scope.stopBusMonitor();
    assert.equal(feed.closed, true);
    assert.equal(hooks.size, 0);
    assert.equal(scope.monitor.rows.length, 120);
    scope.startBusMonitor();
    stale({data: '{"type":"ready"}'});
    assert.equal(scope.monitor.state, 'starting');
    assert.equal(scope.monitor.rows.length, 0);
});

test('route destruction, browser page exit and stream failures release the connection', () => {
    for (const reason of ['$destroy', 'pagehide', 'error', 'server', 'invalid']) {
        const {scope, hooks, streams} = openPage();
        scope.startBusMonitor();
        const [feed] = streams;
        if (reason === 'error') feed.onerror();
        else if (reason === 'server') feed.send({type: 'error', message: 'Dienst ist aus'});
        else if (reason === 'invalid') feed.onmessage({data: '<html>'});
        else hooks.get(reason)();
        assert.equal(feed.closed, true);
        assert.equal(hooks.size, 0);
        assert.equal(scope.monitor.state, 'stopped');
        if (reason === 'server') assert.equal(scope.monitor.error, 'Dienst ist aus');
    }
});
