"""Verify KNX USB identification and the permissions rule without a KNX bus."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune/knx-usb.py'
spec = importlib.util.spec_from_file_location('knx_usb', SOURCE)
usb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usb)


class UsbTest(unittest.TestCase):
    def test_only_knx_application_usage_in_a_well_formed_descriptor(self):
        knx = bytes.fromhex('06 a0 ff 09 01 a1 01 75 08 95 3f c0')
        self.assertTrue(usb.knx_descriptor(knx))
        for descriptor in (
                bytes.fromhex('05 01 09 06 a1 01 c0'),  # keyboard
                knx.replace(b'\xa0\xff', b'\x00\xff'), knx[:-1],
                bytes.fromhex('fe 07 00 06 a0 ff 09 01 a1 01'),  # data in long item
                bytes.fromhex('05 01 09 06 a1 01') + knx + bytes.fromhex('c0')):
            with self.subTest(descriptor=descriptor):
                self.assertFalse(usb.knx_descriptor(descriptor))

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux sysfs paths')
    def test_profile_is_read_from_direct_interface_only(self):
        with tempfile.TemporaryDirectory() as folder:
            port = Path(folder) / '3-2'
            hid = port / '3-2:1.0' / '0003:28C2:000C.0001'
            hid.mkdir(parents=True)
            (hid / 'report_descriptor').write_bytes(bytes.fromhex('06 a0 ff 09 01 a1 01 c0'))
            self.assertTrue(usb.knx_hid(port))
            self.assertFalse(usb.knx_hid(port.parent))

    def test_catalog_combines_lists_ignoring_commented_examples_and_duplicates(self):
        rules = 'ATTR{idVendor}=="28c2", ATTR{idProduct}=="000c", OWNER="knxd"\n'
        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder)
            distro = local / 'debian' / '60-knxd.rules'
            distro.parent.mkdir()
            distro.write_text('# Debian\n' + rules + '# ' + rules.replace('000c', 'dead'))
            (local / '70-knxd.rules').write_text('# Historic\n' + rules)
            (local / '92-innotune-knx-abcd-0001.rules').write_text('# New\n' + rules.replace('000c', '0001').replace('28c2', 'abcd'))
            with patch.object(usb, 'LOCAL_RULES', local), patch.object(usb, 'DISTRO_RULES', distro):
                self.assertEqual(usb.models(), {('28c2', '000c'): 'Debian', ('abcd', '0001'): 'New'})

    @unittest.skipUnless(sys.platform.startswith('linux'), 'udev uses Linux')
    def test_grant_rejects_absent_models_and_keeps_model_rule_exact(self):
        dev = dict(vendor='abcd', product='0001', name='Line\n# two', port='3-2',
                   allowed=False, known=False)
        with tempfile.TemporaryDirectory() as folder:
            local = Path(folder)
            with patch.object(usb, 'LOCAL_RULES', local), patch.object(usb, 'DISTRO_RULES', local / 'absent'), \
                    patch.object(usb, 'interfaces', return_value=[dev]) as devices, \
                    patch.object(usb.subprocess, 'run') as command:
                with self.assertRaises(ValueError):
                    usb.grant('1234', 'beef')
                self.assertFalse(list(local.iterdir()))
                command.assert_not_called()
                devices.side_effect = [[dev], [dict(dev, allowed=True, known=True)]]
                usb.grant('abcd', '0001')
                self.assertEqual(command.call_count, 2)
                self.assertIn('--attr-match=idVendor=abcd', command.call_args.args[0])
                self.assertIn('--attr-match=idProduct=0001', command.call_args.args[0])
                rules, = local.iterdir()
                self.assertEqual(rules.stat().st_mode & 0o777, 0o644)
                self.assertEqual(rules.read_text().splitlines(), [
                    '# Line # two',
                    'SUBSYSTEM=="usb", ENV{DEVTYPE}=="usb_device", ATTR{idVendor}=="abcd", '
                    'ATTR{idProduct}=="0001", OWNER="knxd", MODE="0600"'])
                command.reset_mock()
                devices.side_effect = None
                devices.return_value = [dict(dev, allowed=True, known=True)]
                usb.grant('abcd', '0001')
                command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
