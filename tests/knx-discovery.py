"""Verify KNXnet/IP discovery replies without connecting to a gateway."""
import importlib.util
from pathlib import Path
import socket
import unittest


path = Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune/knx-discover.py'
spec = importlib.util.spec_from_file_location('knx_discover', path)
discovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(discovery)


def response(services, ip='192.168.10.8'):
    endpoint = b'\x08\x01' + socket.inet_aton(ip) + bytes.fromhex('0e57')
    name = 'Büro KNX'.encode('latin-1').ljust(30, b'\0')
    device = bytes([54, 1]) + bytes(12) + socket.inet_aton('224.0.23.12') + bytes(6) + name
    body = endpoint + device + bytes([2 + len(services), 2]) + bytes(services)
    return bytes.fromhex('06100202') + (6 + len(body)).to_bytes(2, 'big') + body


class Discovery(unittest.TestCase):
    peer = ('192.168.10.9', 3671)

    def test_extract_modes_and_control_endpoint(self):
        for services, tunnel, routing in [([4, 1], True, False), ([5, 1], False, True), ([4, 2, 5, 1], True, True)]:
            data = discovery.parse_response(response(services), self.peer)
            self.assertEqual(data, dict(name='Büro KNX', ip='192.168.10.8', port=3671,
                                        multicast='224.0.23.12', tunneling=tunnel, routing=routing))
        data = discovery.parse_response(response([4, 1], '0.0.0.0'), self.peer)
        self.assertEqual(data['ip'], self.peer[0])

    def test_reject_incomplete_or_irrelevant_replies(self):
        packet = response([4, 1])
        for invalid in [packet[:-2], packet.replace(b'\x36\x01', b'\x00\x01'),
                        response([3, 1]), response([4, 0]), response([4, 1], '224.0.23.12')]:
            self.assertIsNone(discovery.parse_response(invalid, self.peer))


if __name__ == '__main__':
    unittest.main()
