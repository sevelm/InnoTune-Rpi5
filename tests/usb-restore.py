#!/usr/bin/python3
"""Reproduce the two board layouts with six active Amps and nine saved sockets."""

import importlib.util
from pathlib import Path
import unittest


path = Path(__file__).resolve().parents[1] / 'rootfs/var/www/innotune_usb_restore.py'
spec = importlib.util.spec_from_file_location('usb_restore', path)
usb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usb)
OLD = '/devices/platform/ff540000.usb/usb1'
NEW = '/devices/platform/axi/1000120000.pcie/1f00200000.usb/xhci-hcd.0/usb1'


def socket(root, dotted):
    parts = dotted.split('.')
    bus = root.rsplit('usb', 1)[1]
    nodes = [bus + '-' + '.'.join(parts[:k]) for k in range(1, len(parts)+1)]
    return '/'.join([root, *nodes, nodes[-1] + ':1.0', 'sound/card'])


class USBRestore(unittest.TestCase):
    def setUp(self):
        branches = ['1', '3.1', '4.1', '3.2.1', '3.3.1', '3.4.1', '4.2.1', '4.3.1', '4.4.1']
        self.saved = {socket(OLD, '1.1.'+s): f'{i:02}' for i, s in enumerate(branches, 1)}
        self.here = {socket(NEW, '1.'+s): f'{i:02}' for i, s in enumerate(branches, 1)}
        self.active = {'01', '02', '03', '05', '06', '09'}
        self.online = {p: z for p, z in self.saved.items() if z in self.active}
        self.current = {p: 'sndc' + str(i+1).zfill(2) for i, p in enumerate(
            sorted(p for p, z in self.here.items() if z in self.active))}

    def plan(self, **args):
        defaults = dict(saved=usb.render(self.saved), previous=usb.render(self.online), current=self.current)
        defaults.update(args)
        return usb.match_usb(**defaults)

    def test_six_connected_on_new_root_preserve_nine_slots(self):
        report, full, active = self.plan()
        self.assertEqual(report['status'], 'matched')
        self.assertEqual(usb.read_map(active), {p: z for p, z in self.here.items() if z in self.active})
        self.assertEqual(usb.read_map(full), self.here)
        self.assertEqual(report['reserved'], ['04', '07', '08'])
        self.assertEqual(report['unplaced'], [])

    def test_same_root_identifies_sockets_even_if_other_amps_were_online_at_export(self):
        back = {p: '' for p, z in self.saved.items() if z in ('04', '09')}
        report, full, active = self.plan(current=back)
        self.assertEqual(usb.read_map(full), self.saved)
        self.assertEqual(set(usb.read_map(active).values()), {'04', '09'})
        self.assertEqual(set(report['reserved']), set(self.saved.values()) - {'04','09'})

    def test_missing_old_inventory_never_guesses_subset(self):
        report, full, active = self.plan(previous=None)
        self.assertEqual(report['status'], 'choice')
        self.assertEqual(len(report['pending']), 6)
        self.assertIsNone(full)
        self.assertIsNone(active)
        report, full, active = self.plan(previous=None, current=dict.fromkeys(self.here))
        self.assertEqual(usb.read_map(full), self.here)
        self.assertEqual(report['status'], 'matched')

    def test_historically_duplicated_socket_with_one_neighbor_offline(self):
        old = {socket(OLD, '1.1.3.1'): '01', socket(OLD, '1.1.4.1'): '08'}
        p = socket(NEW, '1.4.1')
        opts = dict(saved=usb.render(old), previous=usb.render({next(iter(old)):'01'}), current={p:''})
        report, full, active = self.plan(**opts)
        self.assertEqual(report['status'], 'choice')
        self.assertEqual(report['zones'], ['01','08'])
        self.assertIsNone(full)
        report, full, active = self.plan(**opts, choices={p:'08'})
        self.assertEqual(usb.read_map(full), {p:'08'})
        self.assertEqual(report['unplaced'], ['01'])

    def test_two_identical_controllers_offer_manual_mapping(self):
        old = {socket(OLD, '1.2'): '02', socket(OLD.replace('540000','580000'), '1.2'): '10'}
        new = {socket(NEW, '2.2'): '', socket(NEW.replace('xhci-hcd.0','xhci-hcd.1'), '2.2'): ''}
        self.assertEqual(len(new), 2)
        report, full, active = self.plan(saved=usb.render(old), previous=None, current=new)
        self.assertEqual(report['status'], 'choice')
        self.assertEqual(report['assigned'], {})
        self.assertEqual(report['zones'], ['02','10'])
        with self.assertRaises(ValueError):
            self.plan(saved=usb.render(old), previous=None, current=new, choices=dict.fromkeys(new,'10'))

    def test_disconnected_and_later(self):
        report, full, active = self.plan(current={})
        self.assertEqual(report['status'], 'choice')
        self.assertIsNone(full)
        report, full, active = self.plan(current={}, choices={'action':'later'})
        self.assertEqual((report['status'], full, active), ('deferred', None, None))

    def test_new_card_can_use_a_free_slot_only_after_manual_confirmation(self):
        stored = {socket(NEW, '1.1'): '01'}
        new = socket(NEW, '1.3')
        live = dict.fromkeys([*stored, new])
        options = dict(saved=usb.render(stored), previous=None, current=live, extra_zones={'07','01'})
        report, full, active = self.plan(**options)
        self.assertEqual(report['assigned'], stored)
        self.assertEqual(report['zones'], ['07'])
        self.assertEqual(report['extra'], ['07'])
        self.assertIsNone(full)
        report, full, active = self.plan(**options, choices={new:'07'})
        self.assertEqual(usb.read_map(active), {**stored, new:'07'})
        self.assertEqual(report['reserved'], [])

    def test_reject_duplicate_and_unverified_device_paths(self):
        b = usb.render(self.saved)
        for invalid in [b+b.splitlines()[0], b.replace(b'1-1/1-1.1/',b'1-5/1-1.1/'),
                        b.replace(b'/platform/',b'/../'), b.replace(b'/usb1/',b'/usb2/')]:
            with self.assertRaises(ValueError):
                self.plan(saved=invalid)
        with self.assertRaises(ValueError):
            self.plan(previous=usb.render({next(iter(self.saved)):'10'}))


if __name__ == '__main__':
    unittest.main()
