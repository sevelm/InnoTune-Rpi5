#!/usr/bin/python3
"""NetworkManager implementation of the existing InnoControl network interface."""
from pathlib import Path
import fcntl
import ipaddress
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid

settings=Path('/opt/innotune/settings')
TEST_LOCK = Path('/run/innotune-wifi-test.lock')
TEST_RESULT = Path('/opt/wlantest.txt')

def nm(*args,check=True):
    try:
        result=subprocess.run(['nmcli',*args],capture_output=True,text=True,timeout=45,
                              env={**os.environ, 'LC_ALL':'C.UTF-8'})
    except subprocess.TimeoutExpired:
        raise RuntimeError('Zeitüberschreitung bei NetworkManager') from None
    if check and result.returncode:
        # NetworkManager can echo the rejected property, including its value.
        if 'wifi-sec.psk' in args:
            raise RuntimeError('NetworkManager hat die WLAN-Zugangsdaten abgelehnt')
        raise RuntimeError(result.stderr.strip() or 'NetworkManager request failed')
    return result.stdout.rstrip('\r\n')

def credentials():
    text=(settings/'wpa_supplicant.conf').read_text(encoding='utf-8') if (settings/'wpa_supplicant.conf').exists() else ''
    values=[]
    for key in ['ssid','psk']:
        match=re.search(r'^\s*'+key+r'\s*=\s*("(?:\\.|[^"\\])*")\s*$',text,re.M)
        if not match:
            values.append('')
            continue
        try:
            values.append(json.loads(match.group(1)))
        except ValueError:
            # Older settings can contain a literal backslash, e.g. Büro\West.
            values.append(re.sub(r'\\(["\\])',r'\1',match.group(1)[1:-1]))
    return values


def store_credentials(ssid, psk, enabled):
    if enabled not in ('0','1'):
        raise ValueError('Ungültiger WLAN-Schalter')
    text = ('country=AT\nctrl_interface=DIR=/run/wpa_supplicant GROUP=netdev\n'
            'update_config=1\nnetwork={\n ssid=' + json.dumps(ssid, ensure_ascii=False) +
            '\n psk=' + json.dumps(psk, ensure_ascii=False) + '\n}\n')
    # Older installs have a world-readable settings file. Replace it atomically at 0600.
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=settings, delete=False) as out:
        temp = Path(out.name)
        try:
            out.write(text)
            out.close()
            temp.replace(settings/'wpa_supplicant.conf')
        finally:
            temp.unlink(missing_ok=True)
    (settings/'wlan.txt').write_text(enabled+'\n')

def device_ip(interface):
    data=json.loads(subprocess.check_output(['ip','-j','-4','addr','show','dev',interface],text=True))
    for entry in data:
        for addr in entry.get('addr_info',[]):
            if addr.get('scope')=='global': return addr['local'],str(ipaddress.IPv4Network('0.0.0.0/'+str(addr['prefixlen'])).netmask)
    return '',''

def ethernet_connection():
    active = nm('-g', 'GENERAL.CON-UUID', 'device', 'show', 'eth0', check=False)
    if active and active != '--':
        return active
    available = nm('-g', 'CONNECTIONS.AVAILABLE-CONNECTIONS', 'device', 'show', 'eth0', check=False)
    candidates = [row.split(' | ', 1)[0] for row in available.splitlines() if ' | ' in row]
    return candidates[0] if len(candidates) == 1 else ''

def show(field):
    wifi_flag=(settings/'wlan.txt').read_text().strip() if (settings/'wlan.txt').exists() else '0'
    interface='wlan0' if wifi_flag=='1' and nm('-g','GENERAL.STATE','device','show','wlan0',check=False).startswith('100') else 'eth0'
    address,mask=device_ip(interface)
    if interface == 'eth0' and not address and Path('/sys/class/net/inno-rescue').exists():
        address,mask=device_ip('inno-rescue')
    connection=ethernet_connection() if interface == 'eth0' else nm('-g','GENERAL.CONNECTION','device','show',interface,check=False)
    method=nm('-g','ipv4.method','connection','show',connection) if connection and connection!='--' else ''
    dhcp='dhcp' if method=='auto' else ''
    routes=json.loads(subprocess.check_output(['ip','-j','-4','route','show','default'],text=True))
    gateway=next((x.get('gateway','') for x in routes if x.get('dev')==interface),'')
    mac=(Path('/sys/class/net')/interface/'address').read_text().strip()
    wifi_mac=Path('/sys/class/net/wlan0/address').read_text().strip() if Path('/sys/class/net/wlan0/address').exists() else ''
    # nmcli 1.52 prints several addresses on one line separated by " | ".
    dns=nm('-g','IP4.DNS','device','show',interface).replace('|',' ').split()
    dns=(dns+['',''])[:2]
    ssid,psk=credentials()
    values=[dhcp,address,mask,gateway,mac,*dns,'1' if interface=='wlan0' else '0',ssid,psk,'false',wifi_mac]
    snapshot=settings/'network.txt'
    content='\n'.join(values[:7])+'\n\n'
    if not snapshot.exists() or snapshot.read_text() != content:
        snapshot.write_text(content)
    keys=['dhcp','ip','subnet','gate','mac','dns1','dns2','wlan','ssid','psk','wfailed','macwlan']
    if field == 'json':
        print(json.dumps(dict(zip(keys, values))))
    else:
        print(';'.join(values) if field=='all' else values[keys.index(field)])

def apply():
    values=(settings/'network.txt').read_text().splitlines()+['']*8
    dhcp=values[0].strip() in ('dhcp','1','true','auto')
    wifi=(settings/'wlan.txt').read_text().strip()=='1'
    interface='wlan0' if wifi else 'eth0'
    if wifi:
        ssid,psk=credentials()
        if not ssid: raise ValueError('WLAN-SSID fehlt')
        connection='innotune-wlan'
        if not nm('-g','connection.id','connection','show',connection,check=False):
            nm('connection','add','type','wifi','ifname',interface,'con-name',connection,'ssid',ssid)
        nm('connection','modify',connection,'802-11-wireless.ssid',ssid)
        if psk:
            nm('connection','modify',connection,'wifi-sec.key-mgmt','wpa-psk','wifi-sec.psk',psk)
        elif nm('-g','wifi-sec.key-mgmt','connection','show',connection,check=False) not in ('','--'):
            nm('connection','modify',connection,'remove','wifi-sec')
    else:
        connection=ethernet_connection()
        if not connection: raise ValueError('Kein eindeutiges Ethernet-Profil vorhanden')
    if dhcp:
        nm('connection','modify',connection,'ipv4.method','auto','ipv4.addresses','','ipv4.gateway','','ipv4.dns','')
    else:
        address=str(ipaddress.IPv4Address(values[1].strip()))
        prefix=ipaddress.IPv4Network('0.0.0.0/'+values[2].strip()).prefixlen
        gateway=str(ipaddress.IPv4Address(values[3].strip())) if values[3].strip() else ''
        dns=' '.join(str(ipaddress.IPv4Address(x.strip())) for x in values[5:7] if x.strip())
        nm('connection','modify',connection,'ipv4.method','manual','ipv4.addresses',address+'/'+str(prefix),'ipv4.gateway',gateway,'ipv4.dns',dns)
    subprocess.run(['systemd-run','--quiet','--on-active=2s','--unit=innotune-network-apply-'+str(__import__('os').getpid()),'/usr/bin/nmcli','connection','up',connection],check=True)
    print('ok')

def check_wifi_credentials(ssid, psk):
    if not isinstance(ssid, str) or not isinstance(psk, str):
        raise ValueError('Ungültige WLAN-Zugangsdaten')
    if len(ssid.encode('utf-8')) > 32 or any(c in ssid + psk for c in ('\x00', '\r', '\n')):
        raise ValueError('Ungültige WLAN-Zugangsdaten')


def test_wifi_connection(ssid, psk):
    profile = str(uuid.uuid4())
    security = ['wifi-sec.key-mgmt', 'wpa-psk', 'wifi-sec.psk-flags', '2'] if psk else []
    try:
        nm('connection', 'add', 'save', 'no', 'type', 'wifi', 'ifname', 'wlan0',
           'con-name', 'innotune-wlan-test-' + profile, 'connection.uuid', profile,
           'connection.autoconnect', 'no', 'ssid', ssid,
           'ipv4.method', 'auto', 'ipv4.may-fail', 'no', 'ipv4.never-default', 'yes',
           'ipv4.ignore-auto-dns', 'yes', 'ipv4.ignore-auto-routes', 'yes',
           'ipv6.method', 'disabled', *security)
        activate = ['--wait', '30', 'connection', 'up', 'uuid', profile, 'ifname', 'wlan0']
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir='/run') as secret:
            if psk:
                # nmcli's passwd-file is 0600 and lives only until activation completes.
                secret.write('802-11-wireless-security.psk:' + psk + '\n')
                secret.flush()
                activate.extend(['passwd-file', secret.name])
            nm(*activate)
        if nm('-g', 'GENERAL.CON-UUID', 'device', 'show', 'wlan0') == profile:
            return device_ip('wlan0')[0]
        return ''
    finally:
        # Also remove a profile created just before a failed/timed-out add.
        nm('--wait', '10', 'connection', 'delete', 'uuid', profile, check=False)
        if profile in nm('-t', '-f', 'UUID', 'connection', 'show').splitlines():
            raise RuntimeError('WLAN-Testprofil konnte nicht entfernt werden')


def wifi_test(ssid, psk):
    check_wifi_credentials(ssid, psk)
    with TEST_LOCK.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return ''
        address = ''
        try:
            # Never interrupt an active or connecting WLAN, including third-party profiles.
            active = nm('-g','GENERAL.CON-UUID','device','show','wlan0')
            state = nm('-g','GENERAL.STATE','device','show','wlan0').partition(' ')[0]
            if ssid and active in ('', '--') and state in ('20', '30'):
                radio = nm('radio','wifi')
                try:
                    if radio == 'disabled':
                        nm('radio','wifi','on')
                    address = test_wifi_connection(ssid, psk)
                finally:
                    if radio == 'disabled':
                        nm('radio','wifi','off')
        except (RuntimeError, OSError, subprocess.SubprocessError):
            address = ''
        # Keep the historical API output alongside the per-request browser result.
        TEST_RESULT.write_text('bound to '+address+'\n' if address else 'connection failed\n')
        return address


def main():
    action=sys.argv[1]
    if action=='show': show(sys.argv[2] if len(sys.argv)>2 else 'all')
    elif action=='set': apply()
    elif action=='wifi_scan':
        nm('radio','wifi','on')
        names=nm('--escape','no','-g','SSID','device','wifi','list','ifname','wlan0','--rescan','yes').splitlines()
        names=sorted(set(x for x in names if x and x!='--'))
        print(json.dumps(names) if sys.argv[2:] == ['json'] else ';'.join(names)+';')
    elif action in ('wifi_test','wifi_save'):
        stdin_json = sys.argv[2:] == ['--stdin-json']
        if stdin_json:
            data = json.load(sys.stdin)
            ssid, psk = data['ssid'], data['psk']
        else:
            ssid, psk = sys.argv[2:4]
        check_wifi_credentials(ssid, psk)
        if action == 'wifi_save':
            enabled = str(data['wlan']) if stdin_json else sys.argv[4]
            store_credentials(ssid, psk, enabled)
            print('ok')
        else:
            address = wifi_test(ssid, psk)
            if stdin_json or sys.argv[4:] == ['json']:
                print(json.dumps({'success':bool(address), 'ip':address}))
            else:
                print('1' if address else '0')
    else:
        raise ValueError('Unbekannte Netzwerkaktion')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('error: '+str(error),file=sys.stderr)
        sys.exit(1)
