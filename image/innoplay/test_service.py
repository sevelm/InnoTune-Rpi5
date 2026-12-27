import json
from pathlib import Path
import runpy
import tempfile
import unittest
from xml.etree import ElementTree

service = runpy.run_path(str(Path(__file__).with_name('innoplay-service.py')))


class InnoPlayTest(unittest.TestCase):
    def test_clone_and_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            serial = root / 'sys/firmware/devicetree/base/serial-number'
            web = root / 'var/www/InnoControl/innoplay.json'
            avahi = root / 'etc/avahi/services/innotune.service'
            for path in (serial, web, avahi):
                path.parent.mkdir(parents=True)
            serial.write_bytes(b'1000000012345678\0')
            service['prepare'](root)
            key = json.loads(web.read_text())['id']
            self.assertRegex(key, '^[a-f0-9]{24}$')
            self.assertNotIn('12345678', avahi.read_text())
            xml = ElementTree.parse(avahi)
            self.assertEqual(xml.findtext('service/type'), '_innotune._tcp')
            self.assertEqual(xml.findtext('service/port'), '9000')
            self.assertEqual([x.text for x in xml.findall('service/txt-record')],
                             ['path=/m/', 'id=' + key])
            before = [f.stat().st_ino for f in (web, avahi)]
            service['prepare'](root)
            self.assertEqual(before, [f.stat().st_ino for f in (web, avahi)])
            serial.write_bytes(b'1000000012345679\0')
            service['prepare'](root)
            self.assertNotEqual(json.loads(web.read_text())['id'], key)
            self.assertNotIn(key, avahi.read_text())
            serial.write_bytes(b'0000000000000000\0')
            with self.assertRaises(ValueError):
                service['prepare'](root)
            self.assertFalse(web.exists())
            self.assertFalse(avahi.exists())


if __name__ == '__main__':
    unittest.main()
