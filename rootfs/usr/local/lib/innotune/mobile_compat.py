"""Adapt the InnoPlayMobile settings page to the services available on the Pi."""
import hashlib
import os
from pathlib import Path
import re
import tempfile


PORT_FILE = Path('/usr/share/squeezeboxserver/HTML/EN/html/innotune-web-port.json')
LIGHTTPD = Path('/etc/lighttpd/lighttpd.conf')


def sync_web_port(config=LIGHTTPD, destination=PORT_FILE):
    """Expose just the configured HTTP port to the mobile skin on the LMS origin."""
    matches = re.findall(r'(?m)^\s*server\.port\s*=\s*(\d+)\s*(?:#.*)?$', config.read_text())
    if len(matches) != 1 or not 1 <= int(matches[0]) <= 65535:
        raise ValueError('InnoControl-Port in lighttpd.conf nicht eindeutig')
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as handle:
        tmp = Path(handle.name)
    try:
        tmp.write_bytes(f'{{"port":{int(matches[0])}}}\n'.encode('ascii'))
        tmp.chmod(0o644)
        os.replace(tmp, destination)
    finally:
        tmp.unlink(missing_ok=True)


def replace_block(text, start, end, digest, replacement):
    left = text.index(start)
    right = text.index(end, left + len(start))
    if hashlib.sha256(text[left:right].encode()).hexdigest() != digest:
        raise ValueError('Die Update-Funktion des neuen InnoPlayMobile-Skins muss geprüft werden.')
    return text[:left] + replacement + text[right:]


def prepare(directory: Path) -> None:
    """Prepare the update link and remove legacy remote maintenance from the staged skin."""
    html_file = directory / 'index.html'
    js_file = directory / 'mf7.js'
    html = html_file.read_text(encoding='utf-8')
    js = js_file.read_text(encoding='utf-8')
    versioned_js = r'(?<=mf7\.js\?v=)([\w.-]+)(?=")'
    if '<!-- InnoControl handles Pi update checks. -->' not in html:
        html = replace_block(html, '    //loads the newest available version', '</script>',
                             '1d952eb63e83dff4014a346c2e42191b80366d7fa8fcae52cfcaa058bee0c512', '')
        html, count = re.subn(versioned_js, r'\1&amp;innotune=1', html)
        if count != 1:
            raise ValueError('Der Verweis auf mf7.js ist nicht eindeutig.')
        html = html.replace('<!-- Path to your app js-->',
                            '<!-- Path to your app js-->\n<!-- InnoControl handles Pi update checks. -->')
        if '<!-- InnoControl handles Pi update checks. -->' not in html:
            raise ValueError('Der Skriptbereich des Skins wurde verändert.')

    if "click.innotuneUpdate" not in js:
        js = replace_block(
            js,
            '''                '               <li class="item-divider" data-langkey="innotune_version"''',
            '''                '               <li class="item-divider" data-langkey="server"''',
            '58a01312c83d6ac63db226dd60e12ec9341140c51f8c5922942fdb76f4816f7e',
            '''                '               <li class="item-divider" data-langkey="innotune_version">InnoTune-Version</li>' +
                '               <li class="item-content">' +
                '                   <button type="button" id="updatelink" class="button text-color-white op" data-langkey="update">Update</button>' +
                '               </li>' +
''')
        js = replace_block(js, '                    //shows available server version', '                    //loads the vpn state',
                           '440f77ebb949ca828c670160892e02729425010a4e18cf2f59f0d257fd0fa432', '')
        js = replace_block(
            js, '                    //button for updating the server', '\n                }\n            }\n        },\n',
            '4eea9ac579aaa9039748c243ad691d34e4da41fb144392e4044eea719e2deb29',
            """                    $('#updatelink').off('click.innotuneUpdate').on('click.innotuneUpdate', function () {
                        $.ajax({url: '/html/innotune-web-port.json', dataType: 'json', cache: false})
                            .done(function (settings) {
                                if (Number.isInteger(settings.port) && settings.port > 0 && settings.port <= 65535) {
                                    window.location.assign('http://' + window.location.hostname + ':' + settings.port + '/#/docs');
                                } else {
                                    app.dialog.alert(langDocument['update_error_text']);
                                }
                            })
                            .fail(function () { app.dialog.alert(langDocument['update_error_text']); });
                    });""")
    # Layout 2 already has the Pi update link, immediately after the VPN handler.
    if 'data-langkey="vpn_title"' in js:
        divider = '''                '               <li class="item-divider" data-langkey="'''
        js = replace_block(js, divider + 'vpn_title"', divider + 'more_info"',
                           'a43f1f72b17952f56e743a9acd01deb5aba9eab378d54790efbf2ad472a30fdc', '')
        js = replace_block(js, '                    //loads the vpn state',
                           """                    $('#updatelink').off('click.innotuneUpdate')""",
                           'c33e7386e2cd3fe7e2e886c53824c72337cefd44602a6dfd6fbc6c1d12a9a43b', '')
    if re.search(r'\b(?:vpn_(?:running|connect|disconnect|checkbox|state|title)|grant_access)\b', js):
        raise ValueError('Die Fernwartungsfunktion des neuen InnoPlayMobile-Skins muss geprüft werden.')
    if ('/InnoTune/master/version.txt' in html + js or '?update' in js or '?reboot' in js
            or '/#/docs' not in js or '&amp;innotune=1' not in html):
        raise ValueError('Die Update-Verweise des Skins müssen geprüft werden.')
    html_file.write_text(html, encoding='utf-8', newline='\n')
    js_file.write_text(js, encoding='utf-8', newline='\n')


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sync-web-port', action='store_true', required=True)
    parser.parse_args()
    sync_web_port()
