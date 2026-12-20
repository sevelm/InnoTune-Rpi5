<div class="demo-card-wide mdl-card mdl-shadow--2dp mdl-cell mdl-cell--12-col" id="watchdog-status">
  <style>
    #watchdog-status .wd-row { display:flex; justify-content:space-between; flex-wrap:wrap; gap:4px 12px;
      padding:7px 0; border-top:1px solid #e0e0e0; overflow-wrap:anywhere }
    #watchdog-status .wd-row > span { margin-left:auto }
    #watchdog-status .wd-starting { color:#006b80 }
    #watchdog-status .wd-ok { color:#17683b }
    #watchdog-status .wd-warn { color:#925400 }
    #watchdog-status .wd-error { color:#b3261e }
    #watchdog-status .wd-off { color:#666 }
    #watchdog-status summary { cursor:pointer; padding:10px 0; color:#006b80 }
  </style>
  <div class="mdl-card__title">
    <h2 class="mdl-card__title-text">Systemüberwachung</h2>
  </div>
  <div class="mdl-card__supporting-text">
    <strong role="status" ng-class="'wd-' + watchdog.level">{{watchdog.text || 'Prüfung wird geladen …'}}</strong>
    <p ng-if="watchdog.time">Letzte Prüfung am {{watchdog.time * 1000 | date:'dd.MM.yyyy, HH:mm:ss'}}</p>
    <div ng-repeat="item in watchdog.issues track by $index" class="wd-row" ng-class="'wd-' + item.level">
      <b>{{item.name}}</b><span>{{item.detail}}</span>
    </div>
    <details ng-if="watchdog.rest.length">
      <summary>Weitere Prüfungen ({{watchdog.rest.length}})</summary>
      <div ng-repeat="item in watchdog.rest track by $index" class="wd-row">
        {{item.name}}<span ng-class="'wd-' + item.level">{{item.detail}}</span>
      </div>
    </details>
    <details ng-if="watchdog.history.length">
      <summary>Letzte Änderungen seit dem Start</summary>
      <div ng-repeat="entry in watchdog.history track by $index" class="wd-row">
        <b>{{entry.time * 1000 | date:'dd.MM. HH:mm:ss'}} · {{entry.name}}</b><span>{{entry.text}}</span>
      </div>
    </details>
  </div>
</div>
