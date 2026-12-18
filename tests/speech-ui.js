// Run with node --test tests/speech-ui.js. No network or audio output.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const ui = path.join(__dirname, '../rootfs/var/www/InnoControl');
const source = fs.readFileSync(path.join(ui, 'scripts/controller.js'), 'utf8');

function openPage() {
    const controllers = {}, calls = [];
    vm.runInNewContext(source, {app: {controller(name, fn) { controllers[name] = fn; }}});
    const scope = {rssvoice: {}};
    const http = {get(url, options) {
        assert.equal(options.cache, false);
        return {then(ok, fail) { calls.push({url, ok, fail}); }};
    }};
    controllers.SpeechPreviewController(scope, http, {location: {origin: 'http://innotune.test:8041'}});
    return {scope, calls, state: scope.preview};
}

test('playback and Loxone link stay on the speech page', () => {
    const view = fs.readFileSync(path.join(ui, 'subpages/voiceoutput.php'), 'utf8');
    assert.match(view, /id="playbtn" ng-click="playSpeech\(\)"/);
    assert.match(view, /ng-click="\$event.preventDefault\(\); playSpeech\(\)"/);
    assert.doesNotMatch(view, /<a [^>]*id="copyElement"[^>]*target=|playtts\(/);
    assert.match(view, /id="ttsStatus" role="status"/);
});

test('encode speech for PHP and suppress blank or duplicate playback requests', () => {
    const {scope, calls, state} = openPage();
    state.text = ' ';
    scope.updateSpeechLink();
    scope.playSpeech();
    assert.equal(calls.length, 0);
    state.text = 'Küche & Büro + 10% #1? %20';
    scope.rssvoice.selectedLanguage = 'de-de';
    scope.updateSpeechLink();
    scope.playSpeech();
    scope.playSpeech();
    assert.equal(calls.length, 1);
    const url = new URL(calls[0].url);
    assert.equal(url.origin, 'http://innotune.test:8041');
    assert.equal(url.pathname, '/api/tts.php');
    assert.equal(url.searchParams.get('text'), 'Küche & Büro + 10% #1? %2520');
    assert.equal(url.searchParams.get('lang'), 'de-de');
    assert.equal(state.busy, true);
    calls[0].ok({status: 200, data: 'Sprachausgabe beendet.'});
    assert.equal(state.busy, false);
    assert.equal(state.message, 'Sprachausgabe beendet.');
});

test('show plain errors inline, allow retry and ignore stale or HTML responses', () => {
    const {scope, calls, state} = openPage();
    state.text = 'Test';
    scope.updateSpeechLink();
    scope.playSpeech();
    calls[0].fail({status: 503, data: 'MPD nicht erreichbar.', headers: () => 'text/plain; charset=UTF-8'});
    assert.equal(state.busy, false);
    assert.equal(state.failed, true);
    assert.equal(state.message, 'MPD nicht erreichbar.');
    scope.playSpeech();
    state.text = 'Neue Ansage';
    scope.updateSpeechLink();
    calls[1].ok({status: 200, data: 'Sprachausgabe beendet.'});
    assert.equal(state.message, '');
    scope.playSpeech();
    calls[2].ok({status: 200, data: '<html>Login</html>', headers: () => 'text/html'});
    assert.equal(state.failed, true);
    assert.doesNotMatch(state.message, /Login/);
});
