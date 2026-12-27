"""Short, on-demand IPv4 check for InnoControl, run as the web user."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from ipaddress import IPv4Address
import json
import re
import subprocess
import time


INTERNET = '8.8.8.8'
HOST = 'api.lms-community.org'


def run(args, timeout):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          env={'LC_ALL': 'C', 'PATH': '/usr/bin:/usr/sbin:/bin:/sbin'})


def route():
    # Ask the kernel which route the internet probe will actually use.
    try:
        result = run(['/usr/sbin/ip', '-j', '-4', 'route', 'get', INTERNET], 1)
        if result.returncode:
            return '', ''
        entry = json.loads(result.stdout)[0]
        interface = entry.get('dev', '')
        gateway = entry.get('gateway')
        return interface, str(IPv4Address(gateway)) if gateway else ''
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return '', ''


def ping(target):
    if not target:
        return {'state': 'no_gateway'}
    try:
        # With -w, iputils can keep transmitting until ten *replies* arrive.
        # Bound the process instead so every run sends at most ten probes.
        result = run(['/usr/bin/ping', '-4', '-n', '-q', '-c', '10', '-i', '0.4',
                      '-W', '1', target], 7)
    except subprocess.TimeoutExpired:
        return {'target': target, 'state': 'timeout'}
    except OSError:
        return {'target': target, 'state': 'error'}
    # iputils can exit with status 1 even when some replies arrived.
    counts = re.search(r'(\d+) packets transmitted, (\d+) received', result.stdout)
    if not counts or result.returncode not in (0, 1):
        return {'target': target, 'state': 'error'}
    sent, received = map(int, counts.groups())
    if not sent or received > sent:
        return {'target': target, 'state': 'error'}
    summary = dict(target=target, sent=sent, received=received,
                   loss=round(100 * (sent - received) / sent),
                   state='ok' if received == sent else ('loss' if received else 'silent'))
    timing = re.search(r'min/avg/max/\w+ = [\d.]+/([\d.]+)/', result.stdout)
    if timing and received:
        summary['avg'] = round(float(timing[1]), 2)
    return summary


def resolve():
    started = time.monotonic()
    try:
        result = run(['/usr/bin/getent', 'ahostsv4', HOST], 3)
        state = 'ok' if result.returncode == 0 and result.stdout.strip() else 'failed'
    except subprocess.TimeoutExpired:
        state = 'timeout'
    except OSError:
        state = 'error'
    return dict(target=HOST, state=state, ms=round((time.monotonic() - started) * 1000))


def measure():
    interface, gateway = route()
    with ThreadPoolExecutor(max_workers=3) as pool:
        router = pool.submit(ping, gateway)
        internet = pool.submit(ping, INTERNET)
        dns = pool.submit(resolve)
        return dict(interface=interface, router=router.result(), internet=internet.result(),
                    dns=dns.result(), checked=datetime.now().strftime('%d.%m.%Y %H:%M:%S'))


if __name__ == '__main__':
    print(json.dumps(measure()))
