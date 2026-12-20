"""Run in a disposable directory on Linux. All repairs and device calls are doubles."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('watchdog', ROOT / 'rootfs/usr/local/lib/innotune/watchdog.py')
wd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wd)


def proc(name, args, stdin='', stdout='', pid='302', alive=True):
    p = Mock()
    p.name, p.args, p.path, p.alive = name, [name] + args, Path('/proc') / pid, alive
    p.fds = {'0': stdin, '1': stdout}
    p.option = lambda key: wd.Process.option(p, key)
    return p


class Guard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        env = patch.multiple(wd, SETTINGS=self.tmp, LMS_STOP=self.tmp / 'stop', LOCKS=(),
                             KNX_LOCK=self.tmp / 'knx.lock', PLAYER_LOCK=self.tmp / 'audio.lock',
                             run=Mock(), launch=Mock(), processes=Mock(return_value=[]),
                             power_flags=Mock(return_value=0))
        env.start()
        self.addCleanup(env.stop)
        self.last = {}

    def sample(self, now, apply=True):
        w = wd.Watch(self.last, now, apply)
        w.units = {k: {'ActiveState': 'active'} for k in wd.UNITS}
        w.online, w.cli, w.lan, w.procs, w.tcp, w.udp = {}, True, True, [], {}, {}
        w.interfaces = {'eth0'}
        w.units['xplhub']['UnitFileState'] = 'enabled'
        return w

    def test_knx_feedback_reconnects_without_touching_players(self):
        key = 'innotune-knx-feedback'
        (self.tmp / 'logitechmediaserver.txt').write_text('1')
        (self.tmp / 'knxrun.txt').write_text('1')
        self.last = {'checks': {key: {'failures': 2}}}
        with patch.object(Path, 'is_file', return_value=True):
            w = self.sample(700)
            w.units[key]['ActiveState'] = 'inactive'
            w.knx_feedback()
            w.repair()
            wd.run.assert_called_once_with('/var/www/knxrun.sh', 'feedback-start', timeout=8)
            wd.run.reset_mock()
            w = self.sample(800)
            w.units[key]['StatusText'] = 'subscribed'
            w.procs = [proc('knxcallback.sh', ['/var/www/knxcallback.sh'])]
            w.knx_feedback()
            self.assertEqual(w.checks[key]['level'], 'ok')
            self.assertFalse(w.pending)
            wd.run.assert_not_called()

    def test_lan_without_controller_needs_no_remote_reply(self):
        (self.tmp / 'logitechmediaserver.txt').write_text('1')
        (self.tmp / 'web_settings.txt').write_text('test\n80\n')
        w = self.sample(700)
        w.procs = [proc('xplhub', ['-interface', 'eth0'], 'socket:[75]')]
        w.udp = {'socket:[75]': 3865}
        with patch.object(wd, 'http', side_effect=[
                (200, b'innoControl'), (403, b'login_required'), (200, b'\xff\xd8'),
                (200, b'{"result":{"count":0}}')]) as web, patch.object(wd, 'answers', return_value=True):
            w.web()
            w.music()
            w.xpl()
        self.assertEqual(w.checks['xpl']['level'], 'ok')
        self.assertEqual([x.args[:2] for x in web.call_args_list],
                         [(80, '/scripts/app.js'), (80, '/api/watchdog.php'), (80, '/api/lox.php'),
                          (9000, '/jsonrpc.js')])
        self.assertEqual({c['level'] for c in w.checks.values()}, {'ok'})
        self.assertFalse(w.pending)
        wd.run.assert_not_called()

    def test_no_lan_at_boot_wifi_then_loss_and_reconnection(self):
        (self.tmp / 'web_settings.txt').write_text('test\n80\n')
        for n, (interface, expected) in enumerate([(None, 'off'), ('wlan0', 'ok'), (None, 'warn'), ('wlan0', 'ok')]):
            w = self.sample(720 + 60 * n)
            links = [{'ifname': name, 'flags': ['LOWER_UP'], 'addr_info': [{'scope': 'global'}]}
                     for name in ['inno-rescue', interface] if name]
            links.append({'ifname': 'eth0', 'flags': ['UP'], 'addr_info': [{'scope': 'global'}]})
            wd.run.return_value = json.dumps(links)
            w.network()
            w.xpl()
            self.assertEqual(w.checks['lan']['level'], expected)
            self.assertEqual(w.checks['xpl']['level'], 'off')
            if not interface:
                with patch.object(wd, 'http', side_effect=[(200, b'innoControl'), (403, b'login_required')]):
                    w.web()
                self.assertNotIn('lox', w.checks)
                for kind in ('shairport-sync', 'librespot'):
                    w.receiver(kind, '01', 0, '01', 'Zone', [])
                    self.assertEqual(w.checks[kind + '-01']['level'], 'off')
                self.assertNotIn('avahi-daemon', w.checks)
                self.assertNotIn('nqptp', w.checks)
            self.assertFalse(w.pending)
            self.last = w.result()
        self.assertTrue(all(call.args == ('ip', '-j', '-4', 'addr', 'show', 'up') for call in wd.run.call_args_list))

    def test_disabled_hub_never_restarted_even_with_lan(self):
        for state in ('disabled', 'masked', '', 'disabled'):
            w = self.sample(900)
            w.units['xplhub'].update(UnitFileState=state, ActiveState='inactive')
            w.xpl()
            self.last = w.result()
            self.assertEqual(w.checks['xpl']['level'], 'off')
            self.assertFalse(w.pending)
        wd.run.assert_not_called()

    def test_hub_failure_recovers_only_when_still_enabled(self):
        (self.tmp / 'logitechmediaserver.txt').write_text('1')
        for now in (600, 660, 720, 780):
            w = self.sample(now)
            w.xpl()
            if now == 720:
                w.units['xplhub']['UnitFileState'] = 'disabled'
            with patch.object(wd, 'units', return_value=w.units), patch.object(wd, 'network_interfaces', return_value={'eth0'}):
                w.repair()
            self.last = w.result()
            if now < 780:
                wd.run.assert_not_called()
                self.assertEqual(self.last['attempts'], {})
        wd.run.assert_called_once_with('systemctl', 'restart', '--no-block', 'xplhub.service')

    def test_poll_recovers_hub_independently_of_lyrion(self):
        for autostart, stopped in [('0', False), ('1', True), ('invalid', False)]:
            with self.subTest(autostart=autostart, stopped=stopped):
                wd.run.reset_mock()
                (self.tmp / 'logitechmediaserver.txt').write_text(autostart)
                wd.LMS_STOP.unlink(missing_ok=True)
                if stopped:
                    wd.LMS_STOP.touch()
                units = self.sample(600).units
                units['xplhub']['ActiveState'] = 'inactive'
                last = {}
                with patch.object(wd, 'units', return_value=units), patch.object(wd, 'sockets', return_value={}), \
                        patch.object(wd, 'network_interfaces', return_value={'eth0'}), \
                        patch.multiple(wd.Watch, system=wd.Watch.network, web=Mock(), knx=Mock(),
                                       audio=Mock(), central=Mock()), patch.object(wd, 'rpc') as rpc:
                    for now in (600, 660, 720):
                        last = wd.Watch(last, now, True).poll()
                        self.assertEqual(set(last['checks']), {'lan', 'lms', 'xpl'})
                        if now < 720:
                            wd.run.assert_not_called()
                    rpc.assert_not_called()
                self.assertEqual(last['attempts'], {'xpl': [720]})
                wd.run.assert_called_once_with('systemctl', 'restart', '--no-block', 'xplhub.service')

    def test_ethernet_lost_before_recovery(self):
        with patch.object(wd, 'units', return_value=self.sample(600).units), \
                patch.object(wd, 'network_interfaces', return_value={'wlan0'}):
            self.assertIs(wd.restart('xplhub'), False)
        wd.run.assert_not_called()

    def test_dispatcher_starts_only_inactive_enabled_hub_on_ethernet(self):
        hook = ROOT / 'rootfs/etc/NetworkManager/dispatcher.d/80-innotune-xpl'
        ctl = self.tmp / 'systemctl'
        ctl.write_text("""#!/bin/sh
case "$*" in
    "show --value -p ActiveState xplhub.service") echo "$ACTIVE" ;;
    "show --value -p UnitFileState xplhub.service") echo "$ENABLED" ;;
    *) echo "command $*" ;;
esac
""")
        ctl.chmod(0o700)
        for iface, event, active, enabled, start in [
                ('eth0', 'up', 'inactive', 'enabled', True),
                ('eth0', 'dhcp4-change', 'inactive', 'enabled-runtime', True),
                ('eth0', 'reapply', 'inactive', 'enabled', True),
                ('eth0', 'down', 'inactive', 'enabled', False),
                ('wlan0', 'up', 'inactive', 'enabled', False),
                ('eth0', 'up', 'inactive', 'masked', False),
                ('eth0', 'up', 'inactive', 'disabled', False),
                ('eth0', 'up', 'failed', 'enabled', False),
                ('eth0', 'up', 'activating', 'enabled', False),
                ('eth0', 'dhcp4-change', 'active', 'enabled', False)]:
            with self.subTest(iface=iface, event=event, active=active, enabled=enabled):
                # No host command can be found if the stub is unavailable.
                result = subprocess.run(['/bin/sh', hook, iface, event], timeout=3, check=True,
                                        env={'PATH': str(self.tmp), 'ACTIVE': active, 'ENABLED': enabled},
                                        text=True, capture_output=True)
                self.assertEqual(result.stderr, '')
                self.assertEqual(result.stdout.strip(), 'command --no-block start xplhub.service' if start else '')

    def test_ip_knx_waits_for_network_without_restart(self):
        (self.tmp / 'knxrun.txt').write_text('1')
        (self.tmp / 'knx.txt').write_text('3;1.1.1;192.0.2.1;3671;0')
        for now in (600, 660, 720):
            w = self.sample(now)
            w.lan = False
            w.units['knxd'].update(MainPID='0', ActiveState='inactive')
            w.knx()
            self.last = w.result()
            self.assertEqual(w.checks['knx']['level'], 'warn')
            self.assertFalse(w.pending)
        wd.run.assert_not_called()

    def test_limit_even_with_intervening_success(self):
        attempt = Mock()
        for t in range(600, 1501, 60):
            w = self.sample(t)
            w.check('a', 'A', t in (780, 1020), 'failed', attempt)
            w.repair()
            self.last = w.result()
            if t < 720:
                attempt.assert_not_called()
        self.assertEqual(attempt.call_count, 3)
        self.assertIn('Versuchslimit', w.checks['a']['detail'])
        self.assertIn('Wieder in Ordnung', [e['text'] for e in w.history])
        w = self.sample(4321)
        w.check('a', 'A', False, 'failed', attempt)
        w.repair()
        self.assertEqual(attempt.call_count, 4)

    def test_startup_busy_dry_and_cooldown(self):
        attempt = Mock()
        for t in (60, 120, 180, 240, 300, 360, 420, 480, 540, 600):
            w = self.sample(t, apply=t != 360)
            w.paused = t == 300
            w.check('a', 'A', False, 'bad', attempt)
            w.repair()
            self.last = w.result()
            self.assertEqual(attempt.call_count, int(t >= 420) + int(t >= 600))

    def test_voltage_rechecked_immediately_before_repair(self):
        attempt = Mock()
        wd.power_flags.side_effect = [0x50005, ValueError('bad reading'), 0x50000]
        for t in (600, 660, 720, 780, 840):
            w = self.sample(t)
            w.put('voltage', 'Spannung', 'Stabil')
            w.check('a', 'A', False, 'failed', attempt)
            w.repair()
            self.last = w.result()
            if t < 840:
                attempt.assert_not_called()
                self.assertEqual(self.last['attempts'], {})
            if t == 720:
                self.assertEqual(w.checks['voltage']['level'], 'error')
            if t == 780:
                self.assertEqual(w.checks['voltage']['level'], 'warn')
        attempt.assert_called_once_with()
        self.assertEqual(self.last['attempts'], {'a': [840]})

    def test_refuse_during_restore(self):
        with (self.tmp / 'lock').open('w') as f, patch.object(wd, 'LOCKS', (f.name,)):
            wd.fcntl.flock(f, wd.fcntl.LOCK_EX)
            self.assertTrue(wd.busy())

    def test_manual_stop_and_disabled_knx(self):
        (self.tmp / 'logitechmediaserver.txt').write_text('1')
        wd.LMS_STOP.touch()
        (self.tmp / 'knxrun.txt').write_text('0')
        w = self.sample(720)
        w.music()
        w.knx()
        wd.restart('lyrionmusicserver')
        wd.restart('knxd')
        wd.run.assert_not_called()
        self.assertEqual([x['level'] for x in w.checks.values()], ['off', 'off'])

    def test_usb_silent_bus_valid_and_monitor_separate(self):
        (self.tmp / 'knxrun.txt').write_text('1')
        w = self.sample(420)
        w.lan = False  # USB must still be checked in standalone mode.
        w.units['knxd'].update(MainPID='302', InvocationID='abcd')
        w.cli = False
        listener = proc('knxlistener.sh', ['/var/www/knxlistener.sh'], stdin='pipe:[112]')
        tool = proc('knxtool', ['groupsocketlisten', 'local:'], stdout='pipe:[112]')
        w.procs = [proc('knxd', ['-b', 'usb'], '/dev/bus/usb/fake'), listener, tool]
        with patch.object(Path, 'exists', return_value=True):
            w.knx()
            self.assertTrue(all(w.checks[k]['level'] == 'ok' for k in ('knx', 'knx-port', 'knx-input')))
            tool.fds['1'] = 'pipe:[225]'
            w.knx()
            self.assertEqual(w.checks['knx-input']['level'], 'warn')

    def test_missing_listener_only_restores_listener(self):
        (self.tmp / 'knxrun.txt').write_text('1')
        for t in (600, 660, 720):
            w = self.sample(t)
            w.units['knxd'].update(MainPID='302', InvocationID='abcd')
            w.procs = [proc('knxd', ['-b', 'ipt:192.0.2.1:3671'], 'socket:[12]')]
            w.udp = {'socket:[12]': 41234}
            w.cli = False
            w.knx()
            w.repair()
            self.last = w.result()
        self.assertEqual(wd.launch.call_count, 1)
        self.assertIn('groupsocketlisten local:', wd.launch.call_args.args[-1])
        wd.run.assert_not_called()

    def test_mac_split_by_running_binary(self):
        w = self.sample(800)
        mac = '00:00:00:00:02:05'
        w.online = {mac: {}}
        w.procs = [proc('squeezelite', ['-o', 'squeezere05', '-m', *mac.split(':'), '-s', '127.0.0.1'])]
        w.receiver('squeezelite', '05', 2, 're05', 'Test', ['2'] + [''] * 5 + [mac])
        self.assertEqual(w.checks['squeezelite-re05']['level'], 'ok')

    def test_targeted_missing_receiver_and_no_restart_of_other_half(self):
        config = ['2', '', 'A', 'B'] + [''] * 8 + ['spotify']
        (self.tmp / 'settings_player').mkdir()
        (self.tmp / 'settings_player/dev05.txt').write_text('\n'.join(config))
        for t in (600, 660, 720):
            w = self.sample(t)
            other = proc('librespot', ['--device', 'airplayli05'])
            w.procs = [other]
            w.receiver('librespot', '05', 2, 're05', 'B', config + [''] * 13)
            with patch.object(Path, 'glob', return_value=[self.tmp / 'id']):
                (self.tmp / 'id').write_text('sndc05')
                w.repair()
            other.terminate.assert_not_called()
            self.last = w.result()
        self.assertEqual(wd.launch.call_count, 1)
        self.assertIn('airplayre05', wd.launch.call_args.args)
        self.assertIn('/var/www/spotifyconnect.sh 05 1 re', wd.launch.call_args.args)
        wd.run.assert_not_called()

    def test_connected_player_never_killed_during_lms_failure(self):
        w = self.sample(720)
        w.online = None
        w.cli = False
        mac = '00:00:00:00:00:06'
        w.procs = [proc('squeezelite', ['-o', 'squeeze06', '-m', mac])]
        w.receiver('squeezelite', '06', 0, '06', 'Bad', ['1', '', '', '', mac])
        self.assertEqual(w.checks['squeezelite-06']['level'], 'ok')
        self.assertFalse(w.pending)

    def test_missing_squeezelite_during_manual_stop(self):
        wd.LMS_STOP.touch()
        for t in (600, 660, 720):
            w = self.sample(t)
            w.receiver('squeezelite', '06', 0, '06', 'Bad', ['1', '', '', '', '00:00:00:00:00:06'])
            w.repair()
            self.last = w.result()
            self.assertFalse(w.pending)
            self.assertEqual(w.checks['squeezelite-06']['level'], 'off')
        wd.launch.assert_not_called()

    def test_linein_no_start_for_stopped_and_guard_changed_pid(self):
        w = self.sample(780)
        p = self.tmp / 'status_line-in/line-inli05.txt'
        p.parent.mkdir()
        p.write_text('0\n0\n')
        w.linein('05', '2', 'li', {'05', '02'})
        self.assertFalse(w.checks)
        p.write_text('123\n\n02\n')
        w.procs = [proc('aplay', ['-D', 'LineInli05'], pid='456')]
        w.linein('05', '2', 'li', {'05', '02'})
        self.assertIn('Zuordnung', w.checks['linein-li05']['detail'])
        self.assertFalse(w.pending)

    def test_linein_resync_active_pair_after_two_hours_only(self):
        path = self.tmp / 'status_line-in/line-in05.txt'
        path.parent.mkdir()
        path.write_text('123\n456\n02\n')
        for t in (7000, 7300, 7360, 7420):
            w = self.sample(t)
            for pid, side in [('123', 'li'), ('456', 're')]:
                player = proc('aplay', ['-D', 'LineIn' + side + '05'], 'pipe:' + pid, pid=pid)
                player.start = 10
                w.procs += [player, proc('arecord', ['-D', 'plug:dsnoop02'], '', 'pipe:' + pid)]
            w.linein('05', '2', '', {'05', '02'})
            w.repair()
            self.last = w.result()
        wd.launch.assert_called_once_with('linein-05-7420', '/var/www/set_linein.sh', '05', '02', '2',
                                          '', 'watchdog', '123', '456')

    def test_stream_that_stands_still_does_not_change_playback(self):
        with patch.object(wd, 'rpc', return_value={'mode': 'play', 'time': 100}) as query:
            for t in (300, 360, 420, 480):
                w = self.sample(t)
                w.stream('zone', 'Zone', 'mac')
                self.last = w.result()
            self.assertEqual(w.checks['stream-zone']['level'], 'warn')
            self.assertTrue(all(c.args[1][0] == 'status' for c in query.call_args_list))
            self.assertFalse(w.pending)


@unittest.skipUnless(shutil.which('php-cgi'), 'requires PHP CGI')
class WatchdogApi(unittest.TestCase):
    def test_only_wait_for_missing_first_report_during_boot(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            uptime = folder / 'uptime'
            snapshot = folder / 'snapshot'
            api = folder / 'api.php'
            source = (ROOT / 'rootfs/var/www/InnoControl/api/watchdog.php').read_text()
            api.write_text(source.replace('/proc/uptime', str(uptime))
                           .replace('/run/innotune/watchdog.json', str(snapshot)))
            (folder / 'sess_fixture').write_text('logged_in|b:1;')

            def request(seconds, cookie='PHPSESSID=fixture'):
                uptime.write_text(f'{seconds} 500.00\n')
                env = dict(os.environ, REDIRECT_STATUS='200', REQUEST_METHOD='GET',
                           SCRIPT_FILENAME=str(api), HTTP_COOKIE=cookie)
                response = subprocess.check_output(['php-cgi', '-d', 'cgi.force_redirect=0', '-d',
                    'session.save_path=' + work, '-d', 'session.name=PHPSESSID'], env=env)
                return json.loads(response.split(b'\r\n\r\n', 1)[1])

            self.assertEqual(request(10, ''), {'error': 'login_required'})
            self.assertEqual(request(10), {'starting': True})
            self.assertEqual(request(119.99), {'starting': True})
            self.assertEqual(request(120), {'error': 'stale'})
            self.assertEqual(request('invalid'), {'error': 'stale'})
            snapshot.write_text('{')
            self.assertEqual(request(91), {'error': 'stale'})
            snapshot.write_text(json.dumps(dict(time=123, uptime=91, checks={'cards': {'level': 'warn'}})))
            self.assertEqual(request(92)['checks'], [{'level': 'warn'}])
            self.assertEqual(request(241)['time'], 123)
            self.assertEqual(request(242), {'error': 'stale'})


if __name__ == '__main__':
    unittest.main()
