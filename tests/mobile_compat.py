"""Verify the Pi adapter against a checked-out InnoPlayMobile m/ directory."""
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'rootfs/usr/local/lib/innotune'))
from mobile_compat import prepare, sync_web_port


if __name__ == '__main__':
    source = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        paths = [stage / name for name in ('index.html', 'mf7.js')]
        for path in paths:
            shutil.copyfile(source / path.name, path)
        prepare(stage)
        first = [path.read_bytes() for path in paths]
        prepare(stage)
        assert first == [path.read_bytes() for path in paths]
        combined = b'\n'.join(first)
        assert b'/#/docs' in combined and b'?reboot' not in combined and b'?update' not in combined
        assert b'InnoTune/master/version.txt' not in combined
        assert all(term not in first[1] for term in
                   (b'vpn_title', b'vpn_running', b'vpn_connect', b'vpn_disconnect', b'vpn_checkbox'))
        assert b'data-langkey="server"' in first[1] and b'data-langkey="more_info"' in first[1]
        # Refuse to replace an unknown future upstream action.
        original = (source / 'mf7.js').read_text(encoding='utf-8')
        (stage / 'mf7.js').write_text(original.replace('//button for updating the server',
                                                        '//button for updating the server (new)'), encoding='utf-8')
        try:
            prepare(stage)
        except ValueError:
            pass
        else:
            raise AssertionError('Modified upstream update logic was overwritten')

        config, portfile = stage / 'lighttpd.conf', stage / 'port.json'
        config.write_text('server.port                 = 8100\nserver.name = "example"\n')
        sync_web_port(config, portfile)
        assert portfile.read_bytes() == b'{"port":8100}\n'
        config.write_text('server.port = 70000\n')
        try:
            sync_web_port(config, portfile)
        except ValueError:
            pass
        else:
            raise AssertionError('Invalid port accepted')
        assert portfile.read_bytes() == b'{"port":8100}\n'
    print('Mobile update link, compatibility guards and configurable HTTP port OK')
