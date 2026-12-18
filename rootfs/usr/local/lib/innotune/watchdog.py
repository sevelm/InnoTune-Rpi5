#!/usr/bin/python3 -I
"""One local, bounded health pass. No playback commands, bus writes or reboots."""
import fcntl
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time

SETTINGS = Path('/opt/innotune/settings')
RUN = Path('/run/innotune')
STATE = RUN / 'watchdog.json'
LMS_STOP = Path('/run/innotune-lms-stopped')
KNX_LOCK = '/run/innotune-knx-run.lock'
PLAYER_LOCK = '/run/innotune-players.lock'
LOCKS = ('/var/lib/innotune/server-update/update.lock', '/run/innotune-php/update.lock',
         '/run/lock/innotune-settings-backup.lock', PLAYER_LOCK, KNX_LOCK,
         '/run/innotune-playlist-monitor.lock', '/run/innotune-linein.lock')
UNITS = ('lyrionmusicserver', 'lighttpd', 'innotune-php', 'mpd', 'xplhub', 'innotune-rack',
         'avahi-daemon', 'nqptp', 'knxd', 'innotune-knx-feedback', 'innotune-playlist-monitor',
         'innotune-players')
LEVEL = {'off': 0, 'ok': 0, 'warn': 1, 'error': 2}


def read(path, default=''):
    try:
        return Path(path).read_text(errors='replace').strip()
    except OSError:
        return default


def setting(name):
    return read(SETTINGS / name).partition('\n')[0]


def run(*args, timeout=4):
    return subprocess.run(args, text=True, capture_output=True, check=True, timeout=timeout).stdout


def power_flags():
    raw = run('vcgencmd', 'get_throttled').strip()
    if not re.fullmatch(r'throttled=0x[0-9a-fA-F]+', raw):
        raise ValueError('invalid voltage status')
    return int(raw.partition('=')[2], 16)


def busy():
    for path in LOCKS:
        try:
            with open(path, 'rb') as lock:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def units():
    data = run('systemctl', 'show', '-p', 'Id,MainPID,ActiveState,StatusText,InvocationID,UnitFileState',
               *(name + '.service' for name in UNITS), 'mpd.socket')
    result = {}
    for block in data.strip().split('\n\n'):
        info = dict(line.split('=', 1) for line in block.splitlines() if '=' in line)
        result[info['Id'].removesuffix('.service')] = info
    if not set(UNITS).issubset(result):
        raise ValueError('incomplete systemd data')
    return result


def restart(unit):
    if unit == 'lyrionmusicserver' and (LMS_STOP.exists() or setting('logitechmediaserver.txt') != '1'):
        return
    if unit.startswith(('knxd', 'innotune-knx')) and setting('knxrun.txt') != '1':
        return
    if unit == 'innotune-playlist-monitor' and setting('lmswa.txt') != '1':
        return
    if unit == 'xplhub' and (not xpl_enabled(units()) or 'eth0' not in network_interfaces()):
        return False
    run('systemctl', 'restart', '--no-block', unit + '.service')


def xpl_enabled(services):
    # This is the local UDP hub. No external controller needs to be present.
    return services.get('xplhub', {}).get('UnitFileState') in ('enabled', 'enabled-runtime')


def network_interfaces():
    net = json.loads(run('ip', '-j', '-4', 'addr', 'show', 'up'))
    return {dev['ifname'] for dev in net if 'LOWER_UP' in dev['flags']
            and dev['ifname'].startswith(('eth', 'en', 'wlan', 'wl', 'br', 'bond'))
            and any(a['scope'] == 'global' for a in dev.get('addr_info', []))}


def launch(name, *args):
    # A recovered process must survive the end of this oneshot. Pass argv literally.
    run('systemd-run', '--quiet', '--collect', '--service-type=exec', '--expand-environment=no',
        '--property=ExitType=cgroup', '--property=TimeoutStopSec=5', '--working-directory=/var/www',
        '--unit=innotune-recover-' + name, '--', *args)


def link(path):
    try:
        return os.readlink(path)
    except OSError:
        return ''


class Process:
    def __init__(self, path):
        self.path = path
        self.args = (path / 'cmdline').read_bytes().decode(errors='replace').rstrip('\0').split('\0')
        self.name = read(path / 'comm')
        fields = (path / 'stat').read_text().rsplit(')', 1)[1].split()
        self.start = int(fields[19])
        self.alive = fields[0] not in ('X', 'Z', 'T', 't')
        self.fds = {p.name: link(p) for p in (path / 'fd').iterdir()}

    def option(self, key):
        return self.args[self.args.index(key) + 1] if key in self.args[:-1] else ''

    def terminate(self):
        # Pin the PID before checking it again. Never signal an unrelated process.
        fd = os.pidfd_open(int(self.path.name))
        try:
            current = Process(self.path)
            if (self.start, self.args) != (current.start, current.args):
                raise ValueError('PID changed')
            signal.pidfd_send_signal(fd, signal.SIGTERM)
        finally:
            os.close(fd)


def processes():
    names = {'shairport-sync', 'librespot', 'squeezelite', 'aplay', 'arecord', 'playmonitor',
             'knxd', 'knxtool', 'knxlistener.sh', 'knxcallback.sh', 'lmslistener.sh', 'xplhub',
             'set_player.sh', 'create_asound.s', 'set_linein.sh'}
    result = []
    for path in Path('/proc').glob('[0-9]*'):
        if read(path / 'comm') in names:
            try:
                result.append(Process(path))
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
    return result


def sockets(protocol, state):
    result = {}
    for suffix in ('', '6'):
        for line in read('/proc/net/' + protocol + suffix).splitlines()[1:]:
            cols = line.split()
            if cols[3] in state:
                result['socket:[' + cols[9] + ']'] = int(cols[1].split(':')[1], 16)
    return result


def http(port, path, body=None):
    conn = HTTPConnection('127.0.0.1', port, timeout=2.5)
    try:
        conn.request('POST' if body else 'GET', path, body, {'Content-Type': 'application/json'})
        response = conn.getresponse()
        return response.status, response.read(256 * 1024)
    except (OSError, HTTPException):
        return 0, b''
    finally:
        conn.close()


def rpc(player, command):
    data = json.dumps({'id': 1, 'method': 'slim.request', 'params': [player, command]})
    status, body = http(9000, '/jsonrpc.js', data)
    if status == 200:
        try:
            return json.loads(body)['result']
        except (ValueError, KeyError, TypeError):
            pass
    return None


def answers(port, request, prefix, greeting=b''):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=1.5) as conn, conn.makefile('rb') as data:
            if greeting and not data.readline(128).startswith(greeting):
                return False
            conn.sendall(request + b'\n')
            return data.readline(128).startswith(prefix)
    except OSError:
        return False


class Watch:
    def __init__(self, previous, now, apply):
        self.old = previous
        self.now = now
        self.apply = apply
        self.checks = {}
        self.history = previous.get('history', [])[:12]
        self.attempts = {k: [t for t in v if 0 <= now - t < 3600]
                         for k, v in previous.get('attempts', {}).items()}
        self.pending = []
        self.progress = {}
        self.present = previous.get('present', [])
        self.network_seen = previous.get('network_seen', False)
        self.interfaces = set()
        self.lan = False
        self.paused = False

    def event(self, name, text):
        self.history.insert(0, {'time': int(time.time()), 'name': name, 'text': text})
        if self.apply:
            print(name, text, flush=True)

    def put(self, key, name, detail, level='ok', action=None):
        old = self.old.get('checks', {}).get(key, {})
        failures = 0
        if action and level == 'error':
            failures = old.get('failures', 0) + 1
            if failures < 3:
                level, detail = 'warn', f'{detail} ({failures}/3)'
            elif self.apply:
                last = self.attempts.get(key, [])
                if len(last) >= 3:
                    detail += ' · Versuchslimit erreicht'
                elif last and self.now - last[-1] < 180:
                    detail += ' · Wartezeit'
                else:
                    self.pending.append((key, action))
        old_level = old.get('level', 'off')
        if LEVEL[level] and level != old_level and not (key == 'voltage' and LEVEL[old_level]):
            self.event(name, detail)
        elif level == 'ok' and LEVEL[old_level]:
            self.event(name, 'Wieder in Ordnung')
        self.checks[key] = dict(name=name, detail=detail, level=level, failures=failures)

    def check(self, key, name, good, detail, action=None, success='In Ordnung'):
        self.put(key, name, success if good else detail, 'ok' if good else 'error', action)
        return good

    def repair(self):
        # One action per poll. A bad network or incomplete snapshot must not cause a restart wave.
        if not self.pending or self.paused or self.now < 300 or busy():
            return
        # A network timeout can separate the first voltage sample and recovery by several seconds.
        try:
            if power_flags() & 1:
                self.undervoltage()
                return
        except (OSError, ValueError, subprocess.SubprocessError):
            self.put('voltage', 'Spannung', 'Messung fehlt · Reparatur ausgesetzt', 'warn')
            return
        key, action = self.pending[0]
        self.attempts.setdefault(key, []).append(self.now)
        entry = self.checks[key]
        try:
            if action() is False:  # Configuration changed before recovery.
                self.attempts[key].pop()
                return
            msg = 'Rotation ausgeführt' if key == 'logs' else 'Neustart angefordert'
        except (OSError, ValueError, subprocess.SubprocessError):
            msg = 'Rotation fehlgeschlagen' if key == 'logs' else 'Neustart fehlgeschlagen'
        entry['detail'] += ' · ' + msg
        self.event(entry['name'], msg)

    def result(self):
        return dict(checks=self.checks, history=self.history[:12], uptime=self.now, time=int(time.time()),
                    attempts={k: v for k, v in self.attempts.items() if v},
                    present=self.present, progress=self.progress, network_seen=self.network_seen)

    def active(self, key):
        return self.units.get(key, {}).get('ActiveState') == 'active'

    def named(self, name):
        return [p for p in self.procs if p.name == name]

    def service(self, key, label):
        return self.check(key, label, self.active(key), 'Dienst ausgefallen', lambda: restart(key), 'Aktiv')

    def undervoltage(self):
        self.paused = True
        self.put('voltage', 'Spannung', 'Unterspannung liegt an · Neustarts ausgesetzt', 'error')

    def network(self):
        # A local installation needs neither a default route nor access to the Internet.
        self.interfaces = network_interfaces()
        self.lan = bool(self.interfaces)
        if self.lan:
            self.network_seen = True
            self.put('lan', 'Netzwerk', 'Verbunden · ' + ', '.join(sorted(self.interfaces)))
        elif self.network_seen:
            self.put('lan', 'Netzwerk', 'Lokale Verbindung unterbrochen', 'warn')
        else:
            self.put('lan', 'Netzwerk', 'Lokaler Betrieb ohne Netzwerk', 'off')

    def system(self):
        fs = os.statvfs('/')
        mb = fs.f_bavail * fs.f_frsize // (1024 * 1024)
        self.put('space', 'SD-Karte', f'{mb} MB frei', 'error' if mb < 256 else 'warn' if mb < 512 else 'ok')
        ro = bool(fs.f_flag & os.ST_RDONLY)
        errors = sum(int(read(p, '0')) for p in Path('/sys/fs/ext4').glob('*/errors_count'))
        self.check('fs', 'Dateisystem', not (ro or errors), 'Nur lesbar' if ro else f'{errors} ext4-Fehler')
        logs = [Path(p) for p in ('/var/www/checkprocesses.log', '/var/log/knxlistener', '/var/log/knxcallback')]
        logs.extend(Path('/var/www/InnoControl/log') / (name + '.log')
                    for name in ('lmswa', 'tcpdump9090', 'tcpdump9000', 'udpdump3865'))
        if any(f.is_file() and not f.is_symlink() and f.stat().st_size > 2097152 for f in logs):
            self.check('logs', 'Protokolle', False, 'Größenlimit überschritten',
                       lambda: run('/usr/sbin/logrotate', '/etc/logrotate.d/innotune', timeout=10))
        else:
            self.put('logs', 'Protokolle', 'Im Größenlimit')
        self.paused |= ro
        self.check('hardware', 'Hardware-Watchdog', read('/sys/class/watchdog/watchdog0/state') == 'active',
                   'Nicht aktiv', success='Aktiv')
        self.network()
        raw = read('/sys/class/thermal/thermal_zone0/temp')
        temp = int(raw) / 1000 if raw.isdigit() else None
        self.put('cpu', 'CPU-Temperatur', f'{temp:.1f} °C' if temp is not None else 'Keine Messung',
                 'error' if temp is None or temp >= 80 else 'warn' if temp >= 70 else 'ok')
        self.service('innotune-rack', 'Gehäusesteuerung')
        if setting('gpio/coding') == '1':
            ext = setting('gpio/sensor_temp')
            valid = setting('gpio/sensor_online') == '1' and ext.lstrip('-').isdigit()
            self.check('sensor', 'Rack-Sensor', valid, 'Keine Messung', success=ext + ' °C')
            fan = setting('gpio/fan_options').split(';')
            manual = fan[0] == '1'
            on = fan[-1] == '1'
            demand = temp is None or temp >= 65 or (valid and int(ext) >= 55)
            if not manual and demand and not on:
                # The relay controller samples asynchronously at 200 ms intervals.
                time.sleep(.6)
                on = setting('gpio/fan_options').split(';')[-1] == '1'
                current = read('/sys/class/thermal/thermal_zone0/temp')
                demand = (not current.isdigit() or int(current) >= 65000 or (valid and int(ext) >= 55))
            self.check('fan', 'Lüfterrelais', len(fan) == 3 and (on or not demand),
                       'Schaltzustand prüfen', success=('Handbetrieb' if manual else 'Automatik') + (' · Ein' if on else ' · Aus'))
        flags = power_flags()
        # journalctl --grep also returns 1 for an empty match set.
        journal = subprocess.run(['journalctl', '-q', '-k', '-b', '--since=-15min', '-n1', '--no-pager',
                                  '-g', '(?i)under.?voltage detected', '-o', 'short-monotonic'],
                                 text=True, capture_output=True, timeout=3)
        if journal.returncode and (journal.returncode != 1 or journal.stderr):
            self.put('journal', 'Spannungsverlauf', 'Kernelprotokoll nicht lesbar', 'warn')
        recent = journal.stdout.strip()
        if flags & 1:
            self.undervoltage()
        elif recent:
            self.put('voltage', 'Spannung', 'Unterspannung in den letzten 15 Minuten', 'warn')
        else:
            self.put('voltage', 'Spannung', 'Aktuell stabil · früherer Einbruch seit Start' if flags & 65536 else 'Kein Einbruch seit Start')

    def web(self):
        port = read(SETTINGS / 'web_settings.txt').splitlines()[1]
        if not port.isdecimal() or not 1 <= int(port) <= 65535:
            self.put('web', 'InnoControl', 'Web-Port prüfen', 'error')
            return
        port = int(port)
        code, data = http(port, '/scripts/app.js')
        if not self.check('web', 'InnoControl · HTTP', code == 200 and b'innoControl' in data,
                          'Webserver antwortet nicht' if not code else 'Webdatei prüfen',
                          (lambda: restart('lighttpd')) if not code else None):
            return
        code, data = http(port, '/api/watchdog.php')
        if not self.check('php', 'InnoControl · PHP', code == 403 and b'login_required' in data,
                          'PHP antwortet nicht' if code in (0, 500, 502, 503, 504) else 'Statuszugang prüfen',
                          (lambda: run('systemctl', 'restart', '--no-block', 'innotune-php.service', 'lighttpd.service'))
                          if code in (0, 502, 503, 504) else None):
            return
        # No player ID: lox.php serves its local placeholder without requesting any artwork.
        if self.lan:
            code, data = http(port, '/api/lox.php')
            self.check('lox', 'Lokale Bildschnittstelle', code == 200 and data.startswith(b'\xff\xd8'),
                       'Platzhalterbild prüfen', success='Platzhalterbild verfügbar')

    def music(self):
        self.online = None
        self.cli = False
        enabled = setting('logitechmediaserver.txt')
        if enabled not in ('0', '1'):
            self.put('lms', 'Lyrion', 'Einstellung prüfen', 'error')
            return
        if enabled == '0' or LMS_STOP.exists():
            self.put('lms', 'Lyrion', 'Manuell gestoppt' if LMS_STOP.exists() else 'Autostart aus', 'off')
            return
        players = rpc('', ['players', 0, 99])
        self.cli = answers(9090, b'version ?', b'version ')
        api = isinstance(players, dict) and 'count' in players and (
            isinstance(players.get('players_loop'), list) or not int(players['count']))
        if api:
            self.online = {p['playerid'].lower(): p for p in players.get('players_loop', []) if int(p.get('connected', 0))}
        self.check('lms', 'Lyrion', api and self.cli, 'Keine Antwort · ' + ('API' if not api else 'Steuerung'),
                   lambda: restart('lyrionmusicserver'), 'API und Steuerung erreichbar')
        if self.cli and setting('lmswa.txt') == '1':
            self.subscription(False)

    def xpl(self):
        label = 'Lokaler xPL-Hub'
        if not xpl_enabled(self.units):
            self.put('xpl', label, 'Deaktiviert', 'off')
        elif 'eth0' not in self.interfaces:
            self.put('xpl', label, 'Kein Ethernet mit IPv4', 'off')
        else:
            hub = any(p.alive and 3865 in (self.udp.get(fd) for fd in p.fds.values()) for p in self.named('xplhub'))
            self.check('xpl', label, hub, 'UDP-Port nicht belegt', lambda: restart('xplhub'), 'UDP 3865 gebunden')

    def subscription(self, knx):
        unit = 'innotune-knx-feedback' if knx else 'innotune-playlist-monitor'
        label = 'KNX · Rückmeldungen' if knx else 'Lyrion · Playlist-Überwachung'
        script = 'knxcallback.sh' if knx else 'lmslistener.sh'
        parser = any(p.alive and '/var/www/' + script in p.args for p in self.named(script))
        if not Path('/var/www/innotune_knx_events.py').is_file():
            self.check(unit, label, parser, 'Älteren Listener prüfen', success='Listener aktiv')
            return
        live = self.active(unit) and self.units[unit].get('StatusText') == 'subscribed' and parser

        def recover():
            if LMS_STOP.exists() or setting('logitechmediaserver.txt') != '1':
                return
            if self.active(unit):
                restart(unit)
            elif knx:
                run('/var/www/knxrun.sh', 'feedback-start', timeout=8)
            else:
                run('/var/www/sudoscript.sh', 'lmswa', 'sync', timeout=8)
        self.check(unit, label, live, 'Ereignisverbindung fehlt', recover, 'Mit Lyrion verbunden')

    def knx(self):
        state = setting('knxrun.txt')
        if state != '1':
            self.put('knx', 'KNX', 'Deaktiviert' if state == '0' else 'Einstellung prüfen',
                     'off' if state == '0' else 'error')
            return
        info = self.units['knxd']
        device = next((p for p in self.named('knxd') if p.path.name == info['MainPID']), None)
        mode = device.option('-b').partition(':')[0] if device else ''
        driver = {'usb': 'USB', 'ip': 'IP-Routing', 'ipt': 'IP-Tunnel', 'iptn': 'IP-Tunnel'}.get(mode)
        if not self.lan and (mode in ('ip', 'ipt', 'iptn') or
                             (not device and setting('knx.txt').partition(';')[0] in ('0', '2', '3'))):
            self.put('knx', 'KNX · IP', 'Lokales Netzwerk erforderlich', 'warn')
            return
        up = self.active('knxd') and device and device.alive
        if not self.check('knx', 'KNX · Dienst', bool(up), 'knxd nicht bereit',
                          (lambda: restart('knxd')) if self.lan or mode == 'usb' or
                          setting('knx.txt').partition(';')[0] == '1' else None, 'Aktiv'):
            return
        fds = device.fds.values()
        if mode == 'usb':
            connected = any(f.startswith('/dev/bus/usb/') and Path(f).exists() for f in fds)
        elif driver:
            connected = self.lan and any(fd in self.udp for fd in fds)
        else:
            connected = False
        self.check('knx-port', 'KNX · Schnittstelle', connected, (driver or 'Treiber') + ' prüfen',
                   (lambda: restart('knxd')) if driver and (mode == 'usb' or self.lan) else None,
                   (driver or '') + ' geöffnet')
        listeners = [p for p in self.named('knxlistener.sh') if '/var/www/knxlistener.sh' in p.args]
        pipes = {p.fds.get('1') for p in self.named('knxtool') if p.alive and
                 p.args[1:] == ['groupsocketlisten', 'local:'] and p.fds.get('1', '').startswith('pipe:')}
        pairs = [p for p in listeners if p.alive and p.fds.get('0') in pipes]
        # A silent bus is normal. The separate web monitor is not a command listener.
        detail = 'Empfang bereit'
        stamp = read('/run/innotune-knx-last-telegram').split()
        if len(stamp) == 2 and stamp[0] == info['InvocationID'] and stamp[1].isdigit():
            detail += ' · Letztes Telegramm ' + time.strftime('%d.%m. %H:%M:%S', time.localtime(int(stamp[1])))

        def recover_listener():
            with open(KNX_LOCK, 'a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                if setting('knxrun.txt') != '1':
                    return
                current = [p for p in processes() if p.name == 'knxlistener.sh']
                if listeners and len(current) == 1 and current[0].path == listeners[0].path:
                    listeners[0].terminate()
                    for _ in range(20):
                        if not listeners[0].path.exists():
                            break
                        time.sleep(.1)
                    else:
                        raise ValueError('listener still running')
                elif current:
                    return
                launch('knx-listener', '/bin/bash', '-o', 'pipefail', '-c',
                       '/usr/bin/knxtool groupsocketlisten local: | /var/www/knxlistener.sh >/dev/null')
        self.check('knx-input', 'KNX · Befehle', len(pairs) == 1, 'Empfangskette prüfen',
                   recover_listener if len(listeners) <= 1 and connected else None, detail)
        if self.cli:
            self.subscription(True)
        else:
            self.put('innotune-knx-feedback', 'KNX · Rückmeldungen', 'Wartet auf Lyrion', 'off')

    def linein(self, num, mode, side, cards):
        key = 'linein-' + side + num
        file = SETTINGS / f'status_line-in/line-in{side}{num}.txt'
        lines = read(file).splitlines()
        if not lines or lines[0] in ('', '0'):
            return
        name = f'Line-In · {num} {side}'.rstrip()
        pair = mode == '2' and not side
        if len(lines) < 3 or not all(pid.isdecimal() and int(pid) > 1 for pid in lines[:2 if pair else 1]):
            self.put(key, name, 'Statusdatei prüfen', 'warn')
            return
        source = lines[2]
        if source not in cards:
            self.put(key, name, 'Eingang fehlt', 'error')
            return
        routes = ('li', 're') if pair else (side,)
        players = [p for p in self.named('aplay') if p.option('-D') in ['LineIn' + s + num for s in routes]]
        capture = {p.fds.get('1') for p in self.named('arecord') if p.alive and
                   p.option('-D') == 'plug:dsnoop' + source and p.fds.get('1', '').startswith('pipe:')}
        ids = lines[:len(routes)]
        if any(p.path.name not in ids for p in players):
            self.put(key, name, 'Geänderte Zuordnung prüfen', 'warn')
            return
        live = len(players) == len(routes) and all(p.alive and p.fds.get('0') in capture for p in players)
        drift = live and any(self.now - p.start / os.sysconf('SC_CLK_TCK') >= 7200 for p in players)

        def renew():
            # The script checks this snapshot under its own lock, including the stop case.
            launch(key + '-' + str(self.now), '/var/www/set_linein.sh', num, source, mode, side,
                   'watchdog', lines[0], lines[1])
        self.check(key, name, live and not drift, 'Neusynchronisierung fällig' if drift else 'Audiopfad unterbrochen',
                   renew, 'Eingang ' + source)

    def audio(self):
        cards = {i[4:] for i in (read(p) for p in Path('/proc/asound').glob('card*/id'))
                 if re.fullmatch('sndc(0[1-9]|10)', i)}
        mapped = {row[4:6] for row in read(SETTINGS / 'mapping.txt').splitlines() if re.match('sndc(0[1-9]|10);', row)}
        self.present = sorted((set(self.present) | cards) & mapped)
        missing = mapped - cards
        lost = set(self.present) - cards
        summary = f'{len(cards)} angeschlossen'
        if missing:
            summary += ' · Offline ' + ', '.join(sorted(missing))
        if not cards and not mapped:
            self.put('cards', 'USB-Soundkarten', 'Keine Zuordnung vorhanden', 'warn')
        else:
            self.put('cards', 'USB-Soundkarten', summary, 'error' if lost or not cards else 'ok')
        if cards - mapped:
            self.put('mapping', 'USB-Zuordnung', 'Zuordnung prüfen · ' + ', '.join(sorted(cards - mapped)), 'warn')
        self.check('monitor', 'Audiopriorität', any(p.alive for p in self.named('playmonitor')),
                   'Playmonitor fehlt', (lambda: launch('playmonitor', '/var/www/src/playmonitor'))
                   if not self.named('playmonitor') else None, 'Playmonitor aktiv')
        # Check network helpers only for configured receivers that can actually use them.
        for num in sorted(cards):
            cfg = read(SETTINGS / f'settings_player/dev{num}.txt').splitlines()
            if not cfg or cfg[0] not in ('0', '1', '2'):
                self.put('dev' + num, 'InnoAmp ' + num, 'Konfiguration prüfen', 'warn')
                continue
            if cfg[0] == '0':
                continue
            cfg += [''] * 13
            self.linein(num, cfg[0], '', cards)
            for index in ([0] if cfg[0] == '1' else [1, 2]):
                side = ('', 'li', 're')[index]
                if side:
                    self.linein(num, cfg[0], side, cards)
                zone = side + num
                label = cfg[index + 1][:70] or 'InnoAmp ' + zone
                for kind, field in [('squeezelite', 4), ('shairport-sync', 7), ('librespot', 10)]:
                    if cfg[field + index]:
                        self.receiver(kind, num, index, zone, label, cfg)

    def receiver(self, kind, num, index, zone, label, cfg):
        title, flag, device = {'squeezelite': ('Squeezelite', '-o', 'squeeze'),
                               'librespot': ('Spotify', '--device', 'airplay'),
                               'shairport-sync': ('AirPlay', '-d', 'airplay')}[kind]
        key = kind + '-' + zone
        name = title + ' · ' + label
        if kind != 'squeezelite':
            if not self.lan:
                self.put(key, name, 'Wartet auf lokales Netzwerk', 'off')
                return
            if 'avahi-daemon' not in self.checks:
                self.service('avahi-daemon', 'Geräteerkennung · Avahi')
            if kind == 'shairport-sync' and 'nqptp' not in self.checks:
                self.service('nqptp', 'AirPlay · Zeitsynchronisation')
        mac = cfg[index + 4].lower()
        target = device + zone
        matches = [p for p in self.named(kind) if p.option(flag) == target]
        if len(matches) > 1:
            self.put(key, name, 'Mehrfach gestartet', 'error')
            return
        proc = matches[0] if matches else None
        if kind == 'squeezelite' and not proc and LMS_STOP.exists():
            self.put(key, name, 'Lyrion manuell gestoppt', 'off')
            return
        live = proc and proc.alive
        detail = 'Empfänger fehlt'
        if live and kind == 'squeezelite':
            # Squeezelite tokenises the colon-separated MAC in argv in place.
            parts = proc.args[proc.args.index('-m') + 1:] if '-m' in proc.args else []
            actual = ':'.join(parts[:6]) if parts and len(parts[0]) == 2 else proc.option('-m')
            if not mac or actual.lower() != mac:
                self.put(key, name, 'Player-Adresse prüfen', 'warn')
                return
            if self.online is not None:
                live = mac in self.online
                detail = 'Keine Verbindung zu Lyrion'
                if live and int(self.online[mac].get('isplaying', 0)):
                    self.stream(key, name, mac)
        elif live:
            live = any(fd in self.tcp for fd in proc.fds.values())
            detail = 'Kein Empfangsport'

        def recover():
            with open(PLAYER_LOCK, 'a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                current = read(SETTINGS / f'settings_player/dev{num}.txt').splitlines() + [''] * 13
                if current != cfg or not any(read(p) == 'sndc' + num for p in Path('/proc/asound').glob('card*/id')):
                    return
                if kind == 'squeezelite' and (LMS_STOP.exists() or setting('logitechmediaserver.txt') != '1'):
                    return
                found = [p for p in processes() if p.name == kind and p.option(flag) == target]
                if proc:
                    proc.terminate()
                    for _ in range(20):
                        if not proc.path.exists():
                            break
                        time.sleep(.1)
                    else:
                        raise ValueError('still running')
                elif found:
                    return
                player = cfg[index + 1]
                extra = ('', ' li', ' re')[index]
                callback = f'/var/www/spotifyconnect.sh {num} '
                if kind == 'squeezelite':
                    launch(key, '/usr/bin/squeezelite-armv6hf', '-b', '2048:4096', '-a', '60:16:16:0',
                           '-r', '44100,44100', '-R', '-u', 'hMX', '-o', target, '-n', player, '-m', mac)
                elif kind == 'librespot':
                    launch(key, '/root/librespot', '-q', '--name', player, '--cache', '/tmp', '--bitrate',
                           '320', '--initial-volume', '30', '--backend', 'alsa', '--device', target,
                           '--onevent', callback + '1' + extra)
                else:
                    base = 10000 if setting('logitechmediaserver.txt') == '1' else 11000
                    launch(key, '/usr/bin/shairport-sync', '-w', '-p', str(base + 10 * int(num) + index + 1),
                           '-a', player, '--on-start', callback + '1' + extra, '--on-stop', callback + '0' + extra,
                           '-o', 'alsa', '--', '-d', target)
        if kind == 'squeezelite':
            can_retry = self.cli and self.online is not None and not LMS_STOP.exists()
        else:
            can_retry = self.lan and self.active('avahi-daemon') and (kind != 'shairport-sync' or self.active('nqptp'))
        self.check(key, name, live, detail, recover if can_retry else None,
                   'Mit Lyrion verbunden' if kind == 'squeezelite' and self.online is not None else 'Bereit')

    def stream(self, key, label, mac):
        # A stale time counter is a hint, never a reason to interrupt a radio stream.
        status = rpc(mac, ['status', '-', 1, 'tags:'])
        if not status or status.get('mode') != 'play' or 'time' not in status or status.get('sync_master'):
            return
        value = status['time']
        old = self.old.get('progress', {}).get(key, {})
        same = old.get('same', 0) + 1 if old.get('value') == value else 0
        self.progress[key] = dict(value=value, same=same)
        if same >= 3:
            self.put('stream-' + key, label, 'Wiedergabezeit steht · Stream prüfen', 'warn')

    def poll(self):
        self.units = units()
        self.procs = processes()
        self.tcp = sockets('tcp', ('0A',))
        self.udp = sockets('udp', ('07', '01'))
        self.cli = False
        self.online = None
        self.paused = busy() or any(p.name in ('set_player.sh', 'create_asound.s', 'set_linein.sh') for p in self.procs)
        if self.paused:
            self.put('busy', 'Wartung', 'Konfiguration oder Update läuft', 'off')
        for action in (self.system, self.web, self.music, self.xpl, self.knx, self.audio, self.central):
            try:
                action()
            except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as exc:
                self.paused = True
                self.put('probe-' + action.__name__, 'Prüfung · ' + action.__name__, type(exc).__name__, 'error')
        if self.apply:
            self.repair()
        return self.result()

    def central(self):
        self.check('mpd', 'Zentralplayer · MPD', answers(6600, b'ping', b'OK', b'OK MPD '),
                   'Keine Antwort', lambda: restart('mpd'), 'Antwort erhalten')


def main():
    if sys.argv[1:] not in (['--check'], ['--run']):
        raise SystemExit('watchdog.py --check | --run')
    apply = sys.argv[1] == '--run'
    now = int(time.clock_gettime(time.CLOCK_BOOTTIME))
    try:
        previous = json.loads(read(STATE, '{}'))
    except ValueError:
        previous = {}
    if now - previous.get('uptime', now) > 150:
        previous.pop('checks', None)
        previous.pop('progress', None)
    if apply:
        RUN.mkdir(exist_ok=True, mode=0o755)
        with (RUN / 'watchdog.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            data = Watch(previous, now, True).poll()
            temp = STATE.with_suffix('.tmp')
            temp.write_text(json.dumps(data, ensure_ascii=False))
            temp.replace(STATE)
    else:
        print(json.dumps(Watch(previous, now, False).poll(), ensure_ascii=False))


if __name__ == '__main__':
    main()
