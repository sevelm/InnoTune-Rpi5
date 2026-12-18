#!/usr/bin/python3 -I
"""Keep a local Lyrion event subscription for KNX feedback or the playlist monitor."""
import argparse
import os
import socket
import subprocess
import time


ADDRESS = ('127.0.0.1', 9090)
PARSER = '/var/www/knxcallback.sh'


def notify(message):
    address = os.environ.get('NOTIFY_SOCKET')
    if address:
        if address.startswith('@'):
            address = '\0' + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
            channel.sendto(message.encode('ascii'), address)


def run_parser(connection, script=PARSER):
    # The parser reads directly from the blocking socket. EOF at a Lyrion
    # restart ends this instance and discards its per-connection state.
    subprocess.run([script], stdin=connection, check=True)


def session(address, parse, report):
    with socket.create_connection(address, timeout=5) as connection:
        connection.sendall(b'listen 1\n')
        # Consume only the acknowledgement. The first event can already be in
        # the same TCP packet and must still reach the parser.
        with connection.makefile('rb', buffering=0) as response:
            if response.readline(64).rstrip(b'\r\n') != b'listen 1':
                raise ConnectionError('Lyrion did not confirm the event subscription')
        connection.settimeout(None)
        report('STATUS=subscribed')
        parse(connection)


def supervise(address=ADDRESS, parse=run_parser, report=notify, wait=time.sleep, clock=time.monotonic):
    report('READY=1\nSTATUS=connecting')
    delay = 1
    while True:
        started = clock()
        try:
            session(address, parse, report)
        except (OSError, subprocess.CalledProcessError):
            pass
        report('STATUS=connecting')
        if clock() - started >= 30:
            delay = 1
        wait(delay)
        delay = min(delay * 2, 15)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--playlist-monitor', action='store_true', help='run the optional playlist monitor')
    options = parser.parse_args(argv)
    script = '/var/www/lmslistener.sh' if options.playlist_monitor else PARSER
    supervise(parse=lambda connection: run_parser(connection, script))


if __name__ == '__main__':
    main()
