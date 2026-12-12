"""Tests voor de PVDB Print Helper die zonder Windows en zonder printer draaien: python tests/test_helper.py"""
import json
import os
import sys
import tempfile
import threading
import urllib.request
import urllib.error

HIER = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HIER))
os.environ['HOME'] = tempfile.mkdtemp()  # eigen, lege configmap

import escpos  # noqa: E402
import pvdb_print_helper as ph  # noqa: E402

fouten = 0


def ok(c, m):
    global fouten
    print(('PASS ' if c else 'FAIL ') + m)
    if not c:
        fouten += 1


# ---- ESC/POS ----
data = escpos.bon_naar_escpos([
    {'t': 'Kaatje Jans', 'a': 'c', 'b': True},
    {'t': 'OPHALEN 12:00', 'a': 'c', 's': 'wh'},
    {'hr': True},
    {'l': '2x Broodje gezond', 'r': '€ 11,00', 'b': True},
    {'t': 'Wit, zonder tomaat, extra bacon', 'ind': 3},
    {'t': 'x' * 100},
])
ok(data.startswith(b'\x1b@\x1bt\x13'), 'reset + PC858 code page')
ok(b'\x1da\x01' not in data and b'\x1ba\x01' in data, 'center alignment')
ok(b'\x1d!\x11OPHALEN 12:00\n' in data, 'double width+height for pickup time')
ok(b'-' * 48 + b'\n' in data, 'separator 48 wide')
ok(b'\xd5' in data, 'euro sign encoded in PC858 (0xD5)')
ok(b'2x Broodje gezond' + b' ' * (48 - 17 - 7) + b'\xd5 11,00\n' in data, 'two-column line right-aligns price')
ok(b'   Wit, zonder tomaat, extra bacon\n' in data, 'indent')
ok(data.count(b'x' * 48 + b'\n') == 2, 'long text wraps at 48')
ok(data.endswith(b'\x1dV\x42\x00'), 'ends with partial cut')
ok(not escpos.bon_naar_escpos([{'t': 'a'}], snijden=False).endswith(b'\x1dV\x42\x00'), 'no cut when disabled')
wide = escpos.bon_naar_escpos([{'t': 'y' * 30, 's': 'w'}])
ok(wide.count(b'y' * 24 + b'\n') == 1, 'double width wraps at 24')

# ---- HTTP-server ----
gestuurd = []
ph.stuur_naar_bonprinter = lambda printer, d: gestuurd.append((printer, d))
gewoon = []
ph.stuur_naar_gewone_printer = lambda printer, regels, breedte: gewoon.append((printer, regels, breedte))
ph.is_bonprinter = lambda naam: 'TM-' in naam
ph.printerlijst = lambda: {'printers': ['EPSON TM-T20III Receipt', 'HP LaserJet'], 'standaard': 'HP LaserJet', 'fout': None}
cfg = ph.lees_config()
cfg['token'] = 'geheim123'
cfg['herkomsten'] = ['https://kaatjejanszundert.nl', 'https://teelix.nl']
ph.schrijf_config(cfg)

server = ph.ThreadingHTTPServer(('127.0.0.1', 0), ph.Handler)
server.test_modus = True
threading.Thread(target=server.serve_forever, daemon=True).start()
import updater, time as _t
updater.is_pi_installatie = lambda: False  # tests draaien in een git-checkout; nooit echt bijwerken
updater._cache.update(tijd=_t.time(), data={'tag_name': 'v9.0', 'assets': [
    {'name': 'PVDB-Print-Helper.exe', 'browser_download_url': 'https://github.com/pvdbcomputers/pvdb-print-helper/releases/download/v9.0/PVDB-Print-Helper.exe'},
    {'name': 'PVDB-Print-Helper.exe.sha256', 'browser_download_url': 'https://github.com/pvdbcomputers/pvdb-print-helper/releases/download/v9.0/PVDB-Print-Helper.exe.sha256'}]})
basis = f'http://127.0.0.1:{server.server_address[1]}'


def req(pad, methode='GET', body=None, headers=None):
    r = urllib.request.Request(basis + pad, method=methode, data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(r) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


st, h, b = req('/status', headers={'Origin': 'https://kaatjejanszundert.nl'})
ok(st == 200 and json.loads(b)['versie'] == '2.17' and h.get('Access-Control-Allow-Origin') == 'https://kaatjejanszundert.nl', 'status + CORS for allowed site')
st, h, b = req('/status', headers={'Origin': 'https://evil.example'})
ok('Access-Control-Allow-Origin' not in h, 'no CORS for unknown site')
st, h, b = req('/printers', methode='OPTIONS', headers={'Origin': 'https://kaatjejanszundert.nl', 'Access-Control-Request-Private-Network': 'true'})
ok(st == 204 and h.get('Access-Control-Allow-Private-Network') == 'true' and 'X-Print-Token' in h.get('Access-Control-Allow-Headers', ''), 'preflight with private network access')
st, h, b = req('/printers', headers={'X-Print-Token': 'fout'})
ok(st == 403, 'printers need token')
st, h, b = req('/printers', headers={'X-Print-Token': 'geheim123'})
ok(st == 200 and 'EPSON TM-T20III Receipt' in json.loads(b)['printers'], 'printer list with token')
st, h, b = req('/printers', headers={'X-Teelix-Token': 'geheim123'})
ok(st == 200, 'old Teelix header still works')

bon = json.dumps({'printer': 'EPSON TM-T20III Receipt', 'regels': [{'t': 'BESTELLING #12', 's': 'wh'}]}).encode()
st, h, b = req('/print-bon', 'POST', bon, {'X-Print-Token': 'geheim123', 'Content-Type': 'application/json', 'Origin': 'https://kaatjejanszundert.nl'})
ok(st == 200 and gestuurd and gestuurd[-1][0] == 'EPSON TM-T20III Receipt' and b'BESTELLING #12' in gestuurd[-1][1], 'print-bon sends ESC/POS to chosen printer')
st, h, b = req('/print-bon', 'POST', bon, {'X-Print-Token': 'nee'})
ok(st == 403, 'print-bon refuses wrong token')
st, h, b = req('/print-bon', 'POST', json.dumps({'printer': 'x', 'regels': []}).encode(), {'X-Print-Token': 'geheim123'})
ok(st == 400, 'print-bon refuses empty receipt')

# Instellen alleen lokaal: een andere website mag de sleutel niet veranderen.
st, h, b = req('/instellen', 'POST', b'token=gekaapt', {'Origin': 'https://evil.example', 'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 403 and ph.lees_config()['token'] == 'geheim123', 'remote site cannot change token (CSRF)')
st, h, b = req('/instellen', 'POST', b'token=&herkomsten=https%3A%2F%2Fkaatjejanszundert.nl%0Ahttp%3A%2F%2Fonveilig.nl', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 200 and ph.lees_config() == {'token': 'geheim123', 'herkomsten': ['https://kaatjejanszundert.nl'], 'soorten': {}, 'autostart': True, 'printer': '', 'donker': True, 'breedtes': {}, 'ophalen': '', 'apparaten': {}}, 'local form saves sites (https only), empty token keeps old')
st, h, b = req('/testbon', 'POST', b'printer=EPSON+TM-T20III+Receipt', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 200 and b'Testbon gestuurd' in b and b'PVDB Print Helper' in gestuurd[-1][1], 'test receipt from local page')
st, h, b = req('/')
ok(st == 200 and b'EPSON TM-T20III Receipt' in b, 'local page lists printers')
st, h, b = req('/testbon', 'POST', b'printer=Brother+MFC-J5340DW+Printer', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 200 and b'gewone printer' in b and gewoon and gewoon[-1][0] == 'Brother MFC-J5340DW Printer', 'test receipt on normal A4 printer goes via driver')
st, h, b = req('/print-bon', 'POST', json.dumps({'printer': 'Brother MFC-J5340DW Printer', 'regels': [{'t': 'BESTELLING #7', 's': 'wh'}, {'l': '1x Brie', 'r': '€ 6,25'}]}).encode(), {'X-Print-Token': 'geheim123', 'Content-Type': 'application/json', 'Origin': 'https://kaatjejanszundert.nl'})
ok(st == 200 and json.loads(b)['soort'] == 'gewoon' and gewoon[-1][1][0]['tekst'] == 'BESTELLING #7', 'print-bon on A4 printer uses normal print')
st, h, b = req('/testbon', 'POST', b'printer=Brother+MFC-J5340DW+Printer&soort=bon', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 200 and b'als bonnenprinter' in b and ph.lees_config()['soorten'] == {'Brother MFC-J5340DW Printer': 'bon'}, 'chosen printer type is saved and used')
st, h, b = req('/')
ok(b'Brother MFC-J5340DW Printer = bonnenprinter' in b, 'page shows saved printer type')
st, h, b = req('/testbon', 'POST', b'printer=Brother+MFC-J5340DW+Printer&soort=auto', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(b'gewone printer' in b and ph.lees_config()['soorten'] == {}, 'auto removes saved choice')

import bon_opmaak
pr = bon_opmaak.bon_naar_printregels([{'l': '2x Broodje gezond', 'r': '€ 11,00'}, {'hr': True}, {'t': 'z' * 30, 's': 'wh'}, {'feed': 2}])
ok(pr[0]['tekst'] == '2x Broodje gezond' + ' ' * 24 + '€ 11,00' and len(pr[0]['tekst']) == 48, 'printregels two columns 48 wide')
ok(pr[1]['tekst'] == '-' * 48 and pr[2]['tekst'] == 'z' * 24 and pr[3]['tekst'] == 'z' * 6 and pr[4] == {'feed': 2}, 'printregels hr, wide wrap, feed')

import base64, io
from PIL import Image
buf = io.BytesIO(); im = Image.new('RGBA', (100, 20), (0, 0, 0, 0)); im.paste((0, 0, 0, 255), (0, 0, 50, 20)); im.save(buf, 'PNG')
logo = base64.b64encode(buf.getvalue()).decode()
d = escpos.bon_naar_escpos([{'img': logo, 'w': 0.5}])
i = d.find(b'\x1dv0\x00')
ok(i > 0 and d[i+4:i+6] == bytes([36, 0]), 'logo becomes GS v 0 raster, 288 dots wide')
ok(d[i+8] == 0xFF and d[i+8+35] == 0x00, 'logo: black left half, transparent right half is white')
buf = io.BytesIO(); im = Image.new('RGBA', (100, 20), (255, 255, 255, 0)); im.paste((255, 255, 255, 255), (0, 0, 50, 20)); im.save(buf, 'PNG')
d = escpos.bon_naar_escpos([{'img': base64.b64encode(buf.getvalue()).decode(), 'w': 0.5}])
i = d.find(b'\x1dv0\x00')
ok(d[i+8] == 0xFF and d[i+8+35] == 0x00, 'white logo on transparent prints black')
ok(b'\x1dB\x00    \x1dB\x01ZONDER ui\n' in escpos.bon_naar_escpos([{'t': 'ZONDER ui', 'ind': 4, 'inv': True}]), 'inverse text not on indent')
d = escpos.bon_naar_escpos([{'t': 'ZONDER ui', 'ind': 4, 'inv': True}, {'hr': '.'}])
ok(d.index(b'\x1dB\x00', d.index(b'ZONDER ui')) < d.index(b'....'), 'separator after black line is not black')
dk = escpos.bon_naar_escpos([{'t': 'dun'}], donker=True)
ok(b'\x1d(K\x02\x001\x06' in dk and b'\x1d(K\x02\x002\x01' in dk and b'\x1bG\x01' in dk and b'\x1bE\x01' in dk, 'donker: density, speed, double-strike, bold')
ok(b'\x1bG\x01' not in escpos.bon_naar_escpos([{'t': 'dun'}]), 'normal print unchanged')
ok(escpos.bon_naar_escpos([{'img': 'kapot!!'}, {'t': 'na'}]).find(b'na\n') > 0, 'broken logo is skipped, receipt still prints')
ok(bon_opmaak.bon_naar_printregels([{'img': logo}])[0]['img'] == logo, 'logo passed to normal printer')
st, h, b = req('/autostart', 'POST', b'', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 200 and ph.lees_config()['autostart'] is False and b'niet meer automatisch' in b, 'autostart can be turned off')
st, h, b = req('/autostart', 'POST', b'aan=1', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(ph.lees_config()['autostart'] is True, 'autostart on again')
st, h, b = req('/autostart', 'POST', b'', {'Origin': 'https://evil.example', 'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 403, 'other website cannot change autostart')
H = {'X-Print-Token': 'geheim123', 'Content-Type': 'application/json', 'Origin': 'https://kaatjejanszundert.nl'}
st, h, b = req('/voorkeur', 'POST', json.dumps({'printer': 'EPSON TM-T20III Receipt'}).encode(), H)
ok(st == 200 and ph.lees_config()['printer'] == 'EPSON TM-T20III Receipt', 'kitchen saves chosen printer in helper')
st, h, b = req('/printers', headers={'X-Print-Token': 'geheim123', 'Origin': 'https://kaatjejanszundert.nl'})
ok(json.loads(b)['voorkeur'] == 'EPSON TM-T20III Receipt', 'printer list returns remembered printer')
st, h, b = req('/print-bon', 'POST', json.dumps({'printer': '', 'regels': [{'t': 'zonder naam'}]}).encode(), H)
ok(st == 200 and gestuurd[-1][0] == 'EPSON TM-T20III Receipt', 'print without printer name uses remembered printer')
st, h, b = req('/voorkeur', 'POST', json.dumps({'printer': 'x'}).encode(), {'X-Print-Token': 'nee', 'Content-Type': 'application/json'})
ok(st == 403, 'voorkeur needs token')
st, h, b = req('/')
ok(b'<option selected>EPSON TM-T20III Receipt</option>' in b, 'helper page preselects remembered printer')
st, h, b = req('/')
ok(b'Nieuwe versie 9.0 beschikbaar' in b and b'Bijwerken naar 9.0' in b, 'page offers update')
ok(updater.versie_tuple('v2.10') > updater.versie_tuple('2.9') and not updater.laatste('9.0')['nieuwer'], 'version compare')
st, h, b = req('/bijwerken', 'POST', b'', {'Origin': 'https://evil.example', 'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 403, 'other website cannot trigger update')
st, h, b = req('/bijwerken', 'POST', b'', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 200 and b'alleen in de .exe' in b, 'update refused outside the Windows exe')
try:
    updater.bijwerken({'exe': 'https://evil.example/x.exe', 'sha': 'https://evil.example/x'})
    ok(False, 'foreign download url refused')
except RuntimeError as e:
    ok(True, 'foreign download url refused')

st, h, b = req('/voorkeur', 'POST', json.dumps({'printer': 'EPSON TM-T88IV Receipt', 'breedte': 42}).encode(), H)
ok(ph.lees_config()['breedtes'] == {'EPSON TM-T88IV Receipt': 42}, 'paper width remembered per printer')
st, h, b = req('/print-bon', 'POST', json.dumps({'printer': 'EPSON TM-T88IV Receipt', 'breedte': 48, 'regels': [{'hr': True}]}).encode(), H)
ok(st == 200 and b'-' * 42 + b'\n' in gestuurd[-1][1] and b'-' * 43 not in gestuurd[-1][1], 'saved width beats width sent by browser')
st, h, b = req('/')
ok(b'<option value="42" selected>' in b, 'helper page shows saved width')

# Automatisch ophalen
import ophalen
calls, gedrukt = [], []
def nephttp(url, token, methode='GET', timeout=15):
    calls.append((methode, url, token))
    if url.endswith('/printqueue'):
        return {'orders': [{'id': 21, 'bon': [{'t': 'BESTELLING #21'}]}, {'id': 22, 'bon': [{'t': 'B22'}]}], 'logo_hash': 'abc'}
    if url.endswith('/printlogo'):
        return {'logo': 'LOGO64'}
    return {'ok': True}
n = ophalen.ronde('https://kaatjejanszundert.nl/', 'tok', 'EPSON', lambda r: gedrukt.append(r), nephttp)
ok(n == 2 and gedrukt[0][0] == {'img': 'LOGO64', 'w': 0.45, 'a': 'c'} and gedrukt[0][1]['t'] == 'BESTELLING #21', 'pull: prints new orders with logo')
ok(calls[0] == ('GET', 'https://kaatjejanszundert.nl/wp-json/kjb/v1/printqueue', 'tok'), 'pull: right url and token')
calls.clear()
def kapot(r): raise RuntimeError('papier op')
n = ophalen.ronde('https://kaatjejanszundert.nl', 'tok', 'EPSON', kapot, nephttp)
ok(n == 0 and ('POST', 'https://kaatjejanszundert.nl/wp-json/kjb/v1/printqueue/21/mislukt', 'tok') in calls and 'papier op' in ophalen.STATUS['fout'], 'pull: failed print is handed back')
calls.clear()
n = ophalen.ronde('https://kaatjejanszundert.nl', 'tok', '', lambda r: None, nephttp)
ok(n == 0 and any(c[1].endswith('/21/mislukt') for c in calls) and any(c[1].endswith('/22/mislukt') for c in calls), 'pull: no printer chosen -> all handed back')
st, h, b = req('/ophalen', 'POST', b'site=https%3A%2F%2Fkaatjejanszundert.nl%2F', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(ph.lees_config()['ophalen'] == 'https://kaatjejanszundert.nl' and b'automatisch opgehaald' in b, 'pull site saved from local page')
st, h, b = req('/ophalen', 'POST', b'site=http%3A%2F%2Fonveilig.nl', {'Content-Type': 'application/x-www-form-urlencoded'})
ok(b'https://' in b and ph.lees_config()['ophalen'] == 'https://kaatjejanszundert.nl', 'pull site must be https')
st, h, b = req('/ophalen', 'POST', b'site=https%3A%2F%2Fevil.example', {'Origin': 'https://evil.example', 'Content-Type': 'application/x-www-form-urlencoded'})
ok(st == 403, 'other website cannot set pull site')

ok(ph.breedte_voor('EPSON TM-T88IV Receipt') == 42 and ph.breedte_voor('EPSON TM-T20III Receipt') == 48, 'breedte herkend aan printernaam')

# Pi-editie: netwerk-bonnenprinter (poort 9100) en adrescontrole
import socket as _sock, threading as _thr, printers_linux as _pl
ok(_pl.geldig_adres('192.168.1.50') and _pl.geldig_adres('10.0.0.5:9100') and _pl.geldig_adres('/dev/usb/lp0') and not _pl.geldig_adres('evil.com') and not _pl.geldig_adres('1.2.3.4:99999'), 'Pi: adrescontrole')
_ls = _sock.socket(); _ls.bind(('127.0.0.1', 0)); _ls.listen(1); _ontv = []
def _accept():
    c, _ = _ls.accept(); buf = b''
    while True:
        d = c.recv(65536)
        if not d: break
        buf += d
    _ontv.append(buf); c.close()
_t = _thr.Thread(target=_accept); _t.start()
_poort = _ls.getsockname()[1]
_cfg = {'apparaten': {'Keuken': f'127.0.0.1:{_poort}'}}
_pl.print_raw(_pl.adres_van(_cfg, 'Keuken'), b'\x1b@hallo')
_t.join(5); _ls.close()
ok(_ontv and _ontv[0] == b'\x1b@hallo', 'Pi: bon via netwerk (poort 9100) verstuurd')
try:
    _pl.adres_van(_cfg, 'Onbekend'); ok(False, 'Pi: onbekende printer geweigerd')
except RuntimeError:
    ok(True, 'Pi: onbekende printer geweigerd')

server.shutdown()
print('\n' + ('ALLES GOED' if not fouten else f'{fouten} MISLUKT'))
sys.exit(1 if fouten else 0)
