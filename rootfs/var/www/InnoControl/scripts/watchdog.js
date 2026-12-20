/* The watchdog runs independently. This view only reads its latest snapshot. */
app.run(['$rootScope', '$http', '$interval', function (root, http, interval) {
    'use strict';
    function unavailable() {
        root.watchdog = {level: 'error', text: 'Keine aktuelle Prüfung verfügbar'};
        root.watchdogAlert = true;
    }
    function refresh() {
        http.get('api/watchdog.php', {timeout: 5000, cache: false}).then(function (response) {
            var data = response.data;
            if (data && data.starting === true && !data.checks) {
                root.watchdog = {level: 'starting', text: 'System wird gestartet – erste Prüfung ausstehend'};
                root.watchdogAlert = false;
                return;
            }
            if (!data || !Array.isArray(data.checks) || !data.checks.length) return unavailable();
            data.issues = [];
            data.rest = [];
            data.level = 'ok';
            data.checks.forEach(function (item) {
                if (item.level === 'error' || item.level === 'warn') {
                    data.issues.push(item);
                    if (data.level !== 'error') data.level = item.level;
                } else {
                    data.rest.push(item);
                }
            });
            data.text = {ok: 'Alle aktiven Prüfungen in Ordnung', warn: 'Hinweis zur Anlage',
                         error: 'Störung erkannt'}[data.level];
            root.watchdog = data;
            root.watchdogAlert = data.issues.length > 0;
        }, unavailable);
    }
    refresh();
    interval(refresh, 30000);
}]);
