"""Verify passive KNX stream decoding and session cleanup."""
import importlib.util
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import tempfile
import time
import unittest


MODULE = Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune/knx-monitor.py'
spec = importlib.util.spec_from_file_location('knx_monitor', MODULE)
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


class Monitor(unittest.TestCase):
    def test_only_mapped_volume_groups_get_direction(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, 'knxcmd.txt')
            path.write_text('3/5/42|2|1|radio\n3/5/43|2|2|player|5|1\n5/1/20|0|command|command\n')
            groups = monitor.volume_addresses(path)
        self.assertEqual(groups, {'3/5/43'})
        for value in range(16):
            event = monitor.telegram(f'Write from 3.5.7 to 3/5/43: {value:02x} ', groups)
            self.assertEqual(event['meaning'], ('Stopp' if value in (0, 8) else 'Lauter' if value > 8 else 'Leiser'))
            self.assertEqual((event['raw'], event['source'], event['destination']), (f'{value:02X}', '3.5.7', '3/5/43'))
        self.assertEqual(monitor.telegram('Write from 3.5.7 to 3/5/42: 01', groups)['meaning'], '')
        self.assertEqual(monitor.telegram('Write from 3.5.7 to 3/5/43: 10', groups)['meaning'], '')
        self.assertEqual(monitor.telegram('Response from 3.5.7 to 3/5/43: 09', groups)['operation'], 'Response')

    def test_read_unknown_and_multiple_bytes(self):
        groups = {'3/5/43'}
        self.assertEqual(monitor.telegram('Read from 3.5.7 to 3/5/43', groups)['raw'], '')
        event = monitor.telegram('Unknown APDU from 3.5.7 to 3/5/43: 01 2b ', groups)
        self.assertEqual((event['raw'],event['operation'],event['meaning']), ('01 2B','Unknown APDU',''))
        self.assertEqual(monitor.telegram('Write from 3.5.7 to 3/5/43: 01 02', groups)['meaning'], '')
        self.assertIsNone(monitor.telegram('Read failed', groups))
        self.assertIsNone(monitor.telegram('Write from 3.5.7 to 3/5/43: zz', groups))

    @unittest.skipUnless(sys.platform == 'linux', 'abstract UNIX sockets on Linux')
    def test_two_slots_released_on_close(self):
        with monitor.take_slot(), monitor.take_slot():
            with self.assertRaises(ValueError):
                monitor.take_slot()
        with monitor.take_slot():
            pass

    @unittest.skipUnless(sys.platform == 'linux', 'Linux parent death signal')
    def test_reader_exits_when_web_worker_dies(self):
        # Run the real streaming lifecycle with a fake bus source and no KNX socket.
        with tempfile.TemporaryDirectory() as temp:
            marker = Path(temp, 'child.pid')
            fake_source = Path(temp, 'source.py')
            fake_source.write_text("""import os, sys, time
from pathlib import Path
Path(sys.argv[1]).write_text(str(os.getpid()))
time.sleep(30)
""")
            program = """import importlib.util, sys
from pathlib import Path
from unittest.mock import patch
spec = importlib.util.spec_from_file_location('monitor', sys.argv[1])
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)
monitor.COMMANDS = Path(sys.argv[2] + '.missing')
monitor.TOOL = [sys.executable, sys.argv[3], sys.argv[2]]
with patch.object(monitor.subprocess, 'run') as check:
    check.return_value.returncode = 0
    monitor.run()
"""
            parent = subprocess.Popen([sys.executable, '-B', '-c', program, str(MODULE), str(marker), str(fake_source)],
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                self.assertTrue(select.select([parent.stdout], [], [], 4)[0])
                self.assertIn(b'"ready"', parent.stdout.readline())
                deadline = time.monotonic() + 2
                while not marker.exists() and time.monotonic() < deadline:
                    time.sleep(.02)
                self.assertTrue(marker.exists())
                child = int(marker.read_text())
                self.assertTrue(select.select([parent.stdout], [], [], 2)[0])
                self.assertIn(b'"heartbeat"', parent.stdout.readline())
                parent.kill()
                parent.wait(timeout=2)
                deadline = time.monotonic()+2
                while time.monotonic() < deadline:
                    stat = Path(f'/proc/{child}/stat')
                    try:
                        if stat.read_text().split()[2] == 'Z':
                            break
                    except FileNotFoundError:
                        break
                    time.sleep(.02)
                else:
                    os.kill(child, signal.SIGKILL)
                    self.fail('Bus reader survived parent death')
            finally:
                parent.kill()
                parent.wait(timeout=2)
                parent.stdout.close()
                parent.stderr.close()


if __name__ == '__main__':
    unittest.main()
