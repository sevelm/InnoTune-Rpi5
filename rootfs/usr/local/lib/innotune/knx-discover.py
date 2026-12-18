#!/usr/bin/python3 -I
"""Discover KNXnet/IP endpoints on local multicast interfaces on demand."""
import ipaddress
import json
import selectors
import socket
import struct
import subprocess
import sys
import time
from contextlib import ExitStack


DISCOVERY = ('224.0.23.12', 3671)


def local_addresses():
    result = subprocess.run(['/usr/sbin/ip', '-j', '-4', 'address', 'show', 'up'],
                            check=True, stdout=subprocess.PIPE, timeout=2)
    addresses = []
    for link in json.loads(result.stdout):
        if 'MULTICAST' not in link['flags'] or 'LOOPBACK' in link['flags']:
            continue
        # Skip the InnoTune direct-cable rescue address on its virtual interface.
        if link['ifname'].split('@')[0] == 'inno-rescue':
            continue
        for info in link.get('addr_info', []):
            if info['family'] == 'inet' and info.get('scope') in ('global', 'link'):
                addresses.append(info['local'])
    return addresses


def parse_response(packet, peer):
    if len(packet) < 14 or packet[:4] != b'\x06\x10\x02\x02':
        return None
    if int.from_bytes(packet[4:6], 'big') != len(packet) or packet[6:8] != b'\x08\x01':
        return None
    ip = ipaddress.IPv4Address(packet[8:12])
    if ip.is_unspecified:
        ip = ipaddress.IPv4Address(peer[0])
    if ip.is_multicast or ip.is_loopback or int(ip) == 0xffffffff:
        return None
    port = int.from_bytes(packet[12:14], 'big') or peer[1]
    device = None
    services = set()
    offset = 14
    while offset < len(packet):
        size = packet[offset]
        if size < 2 or offset + size > len(packet):
            return None
        dib = packet[offset:offset + size]
        if dib[1] == 1 and size == 54:
            group = ipaddress.IPv4Address(dib[14:18])
            name = dib[24:].split(b'\0', 1)[0].decode('latin-1')
            name = ' '.join(''.join(c if c.isprintable() else ' ' for c in name).split())
            device = dict(ip=str(ip), port=port, name=name or str(ip),
                          multicast=str(group) if group.is_multicast else '')
        elif dib[1] == 2 and size % 2 == 0:
            services.update(dib[i] for i in range(2, size, 2) if dib[i + 1])
        offset += size
    if device and services.intersection({4, 5}):
        return dict(device, tunneling=4 in services, routing=5 in services)
    return None


def discover():
    addresses = local_addresses()
    found = {}
    with ExitStack() as stack:
        selector = stack.enter_context(selectors.DefaultSelector())
        for local in addresses:
            sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
            try:
                sock.bind((local, 0))
                address = socket.inet_aton(local)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, address)
                sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
                request = struct.pack('!BBHHBB4sH', 6, 16, 0x0201, 14, 8, 1, address, sock.getsockname()[1])
                sock.sendto(request, DISCOVERY)
            except OSError:
                continue
            selector.register(sock, selectors.EVENT_READ)
        if not selector.get_map():
            raise ValueError('Keine aktive Netzwerkschnittstelle für die KNX/IP-Suche verfügbar.')
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and len(found) < 128:
            for key, _ in selector.select(max(0, deadline - time.monotonic())):
                packet, peer = key.fileobj.recvfrom(2048)
                device = parse_response(packet, peer)
                # USB mode also advertises knxd as an IP server. Never offer our own endpoint.
                if device and peer[0] not in addresses and device['ip'] not in addresses:
                    found[(device['ip'], device['port'])] = device
    return sorted(found.values(), key=lambda dev: (dev['name'].casefold(), dev['ip'], dev['port']))


if __name__ == '__main__':
    try:
        print(json.dumps({'devices': discover()}))
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({'error': 'KNX/IP-Suche fehlgeschlagen: ' + str(error)}))
        sys.exit(1)
