"""Exercise KNX and playlist monitor subscriptions against a simulated Lyrion CLI."""
import importlib.util
from pathlib import Path
import socket
import threading
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('events', ROOT / 'rootfs/var/www/innotune_knx_events.py')
events = importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)


class Done(Exception):
    pass


class TransportTest(unittest.TestCase):
    def test_selects_only_the_requested_event_parser(self):
        for args, script in [([], '/var/www/knxcallback.sh'),
                             (['--playlist-monitor'], '/var/www/lmslistener.sh')]:
            with self.subTest(script=script), mock.patch.object(events, 'supervise') as supervisor, \
                    mock.patch.object(events.subprocess, 'run') as command:
                events.main(args)
                client = object()
                supervisor.call_args.kwargs['parse'](client)
                command.assert_called_once_with([script], stdin=client, check=True)

    def test_disconnect_resubscribe_and_rejected_handshake(self):
        requests, payloads, reports, waits = [], [], [], []
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen()
            listener.settimeout(4)

            def serve():
                for response in (b'unsupported\n', b'listen 1\nevent A\n', b'listen 1\nevent B\n'):
                    client, _ = listener.accept()
                    with client, client.makefile('rb') as request:
                        client.settimeout(3)
                        requests.append(request.readline())
                        client.sendall(response)

            def parse(client):
                with client.makefile('rb') as stream:
                    payloads.append(stream.read())  # waits for EOF

            def retry(delay):
                waits.append(delay)
                if len(waits) == 3:
                    raise Done

            worker = threading.Thread(target=serve, daemon=True)
            worker.start()
            try:
                with self.assertRaises(Done):
                    events.supervise(listener.getsockname(), parse, reports.append, retry)
            finally:
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(requests, [b'listen 1\n'] * 3)
        self.assertEqual(payloads, [b'event A\n', b'event B\n'])
        self.assertEqual(waits, [1, 2, 4])
        self.assertEqual(reports, ['READY=1\nSTATUS=connecting', 'STATUS=connecting', 'STATUS=subscribed',
                                   'STATUS=connecting', 'STATUS=subscribed', 'STATUS=connecting'])

    def test_knx_and_lms_share_only_one_managed_subscriber(self):
        launcher = (ROOT / 'rootfs/var/www/knxrun.sh').read_text()
        controls = (ROOT / 'rootfs/var/www/sudoscript.sh').read_text()
        self.assertIn('flock -x 9', launcher)
        self.assertIn('feedback_unit=innotune-knx-feedback.service', launcher)
        self.assertIn('--unit="$feedback_unit"', launcher)
        self.assertNotIn('nc -q', launcher)
        self.assertNotIn('/var/www/knxcallback.sh', controls)

    def test_outage_backoff_is_bounded_and_resets_after_stable_session(self):
        waits = []
        durations = [0] * 6 + [60] + [0]
        times = iter(t for elapsed in durations for t in (0, elapsed))

        def retry(delay):
            waits.append(delay)
            if len(waits) == len(durations):
                raise Done

        with mock.patch.object(events, 'session', side_effect=ConnectionRefusedError):
            with self.assertRaises(Done):
                events.supervise(report=lambda text: None, wait=retry, clock=lambda: next(times))
        self.assertEqual(waits, [1, 2, 4, 8, 15, 15, 1, 2])


if __name__ == '__main__':
    unittest.main()
