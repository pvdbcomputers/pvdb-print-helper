"""
PVDB Print Helper  (opvolger van de Teelix Print Helper)
=========================================================
Klein hulpprogramma dat op de computer zelf draait, zodat een website (Teelix, de bestelmodule van
Kaatje Jans, ...) printers op deze computer kan gebruiken zonder afdrukvenster.

- Luistert ALLEEN op 127.0.0.1 (deze computer zelf); nooit van buitenaf of over het netwerk bereikbaar.
- Printen en de printerlijst opvragen kan alleen met de juiste geheime sleutel (header
  X-Print-Token, of X-Teelix-Token zoals Teelix al gebruikt).
- Alleen websites die in de lijst "toegestane websites" staan, krijgen antwoord in de browser.
- Instellen: open http://127.0.0.1:51888 in een browser op deze computer.

Adressen
    GET  /status      naam, versie, gekoppeld ja/nee
    GET  /printers    printerlijst (sleutel nodig)
    POST /print-pdf   {"html", "printer"}            HTML -> PDF -> printer (Teelix, A4-printers)
    POST /print-bon   {"printer", "regels", ...}     bon direct als ESC/POS naar een bonnenprinter

Starten: python pvdb_print_helper.py
Een .exe maken (op Windows, met Python):
    pip install pywin32 pyinstaller
    pyinstaller --onefile --noconsole --name "PVDB Print Helper" pvdb_print_helper.py
"""
from __future__ import annotations

import hmac
import html as htmlmod
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

VERSIE = '2.0'
POORT = 51888
MAX_BYTES = 8 * 1024 * 1024

STANDAARD_HERKOMSTEN = ['https://teelix.nl', 'https://www.teelix.nl']
LOKAAL = ('http://127.0.0.1', 'http://localhost')


def _basismap() -> str:
    if sys.platform == 'win32':
        return os.environ.get('APPDATA', os.path.expanduser('~'))
    return os.path.expanduser('~')


def configmap() -> str:
    pad = os.path.join(_basismap(), 'PVDBPrintHelper')
    os.makedirs(pad, exist_ok=True)
    return pad


def config_pad() -> str:
    return os.path.join(configmap(), 'instellingen.json')


def lees_config() -> dict:
    cfg = {'token': '', 'herkomsten': list(STANDAARD_HERKOMSTEN)}
    pad = config_pad()
    oud = os.path.join(_basismap(), 'TeelixPrintHelper', 'instellingen.json')
    bron = pad if os.path.isfile(pad) else (oud if os.path.isfile(oud) else None)
    if bron:
        try:
            with open(bron, 'r', encoding='utf-8') as f:
                data = json.load(f)
            cfg['token'] = str(data.get('token', ''))
            if isinstance(data.get('herkomsten'), list):
                cfg['herkomsten'] = [str(h).strip().rstrip('/') for h in data['herkomsten'] if str(h).strip()]
        except (OSError, ValueError):
            pass
    return cfg


def schrijf_config(cfg: dict) -> None:
    with open(config_pad(), 'w', encoding='utf-8') as f:
        json.dump({'token': cfg.get('token', ''), 'herkomsten': cfg.get('herkomsten', [])}, f, indent=2)


def printerlijst() -> dict:
    if sys.platform == 'win32':
        try:
            from printers_win import windows_printerlijst
            return windows_printerlijst()
        except Exception as e:
            return {'printers': [], 'standaard': None, 'fout': f'Printers ophalen mislukt: {e}'}
    return {'printers': [], 'standaard': None, 'fout': 'Dit besturingssysteem wordt nog niet ondersteund (alleen Windows).'}


def stuur_naar_bonprinter(printernaam: str, data: bytes) -> None:
    """Los gezet zodat de tests dit kunnen vervangen; op Windows gaat het via win32print RAW."""
    from raw_print_win import print_raw
    print_raw(printernaam, data)


def testbon_regels() -> list:
    return [
        {'t': 'PVDB Print Helper', 'a': 'c', 'b': True, 's': 'wh'},
        {'t': 'Testbon', 'a': 'c'},
        {'hr': True},
        {'l': 'Normaal', 'r': '€ 1,00'},
        {'t': 'Vet', 'b': True},
        {'t': 'Dubbel hoog', 's': 'h'},
        {'t': 'GROOT', 's': 'wh', 'a': 'c'},
        {'hr': '='},
        {'t': 'Werkt dit? Dan kan de bonnenprinter direct printen.', 'a': 'c'},
    ]


class Handler(BaseHTTPRequestHandler):
    server_version = f'PVDBPrintHelper/{VERSIE}'

    def log_message(self, format, *args):  # noqa: A002
        pass

    # ---- herkomst en sleutel ----

    def _herkomst(self) -> str:
        return self.headers.get('Origin', '')

    def _origin_toegestaan(self) -> bool:
        h = self._herkomst().rstrip('/')
        return h in lees_config()['herkomsten'] or h.startswith(LOKAAL)

    def _lokaal_formulier(self) -> bool:
        """Instellen mag alleen vanaf het eigen lokale pagina'tje, niet vanaf een willekeurige website."""
        h = self._herkomst()
        return h == '' or h == 'null' or h.startswith(LOKAAL)

    def _token_klopt(self) -> bool:
        verwacht = lees_config()['token']
        gekregen = self.headers.get('X-Print-Token') or self.headers.get('X-Teelix-Token') or ''
        return verwacht != '' and hmac.compare_digest(verwacht.encode(), gekregen.encode())

    def _cors_headers(self, origin_ok: bool) -> None:
        if origin_ok and self._herkomst():
            self.send_header('Access-Control-Allow-Origin', self._herkomst())
            self.send_header('Vary', 'Origin')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Print-Token, X-Teelix-Token')
        self.send_header('Access-Control-Max-Age', '600')
        # Chrome "Private Network Access": een https-website mag 127.0.0.1 alleen met deze toestemming benaderen.
        self.send_header('Access-Control-Allow-Private-Network', 'true')

    def _json(self, status: int, data: dict, origin_ok: bool = True) -> None:
        body = json.dumps(data).encode('utf-8')
        self.send_response(status)
        self._cors_headers(origin_ok)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- verzoeken ----

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors_headers(self._origin_toegestaan())
        self.end_headers()

    def do_GET(self) -> None:
        pad = urlparse(self.path).path
        origin_ok = self._origin_toegestaan()
        if pad == '/':
            self._pagina()
            return
        if pad == '/status':
            self._json(200, {'naam': 'PVDB Print Helper', 'versie': VERSIE, 'gekoppeld': lees_config()['token'] != '', 'bonprint': True}, origin_ok)
            return
        if pad == '/printers':
            if not self._token_klopt():
                self._json(403, {'fout': 'Ongeldige of ontbrekende sleutel.'}, origin_ok)
                return
            self._json(200, printerlijst(), origin_ok)
            return
        self._json(404, {'fout': 'Onbekend adres.'}, origin_ok)

    def do_POST(self) -> None:
        pad = urlparse(self.path).path
        origin_ok = self._origin_toegestaan()
        lengte = int(self.headers.get('Content-Length', 0) or 0)
        ruw = self.rfile.read(lengte) if lengte > 0 else b''
        if lengte > MAX_BYTES:
            self._json(413, {'fout': 'Te groot om af te drukken.'}, origin_ok)
            return

        if pad in ('/instellen', '/testbon'):
            if not self._lokaal_formulier():
                self._json(403, {'fout': 'Instellen kan alleen op deze computer zelf.'}, False)
                return
            velden = parse_qs(ruw.decode('utf-8'))
            if pad == '/instellen':
                cfg = lees_config()
                token = velden.get('token', [''])[0].strip()
                if token:
                    cfg['token'] = token
                herk = velden.get('herkomsten', [None])[0]
                if herk is not None:
                    cfg['herkomsten'] = [h.strip().rstrip('/') for h in herk.splitlines() if h.strip().startswith('https://')]
                schrijf_config(cfg)
                self._pagina(melding='Opgeslagen.')
            else:
                printer = velden.get('printer', [''])[0].strip()
                try:
                    from escpos import bon_naar_escpos
                    stuur_naar_bonprinter(printer, bon_naar_escpos(testbon_regels()))
                    self._pagina(melding=f'Testbon gestuurd naar {printer}.')
                except Exception as e:
                    self._pagina(melding=f'Testbon mislukt: {e}', fout=True)
            return

        if pad not in ('/print-pdf', '/print-bon'):
            self._json(404, {'fout': 'Onbekend adres.'}, origin_ok)
            return
        if not self._token_klopt():
            self._json(403, {'fout': 'Ongeldige of ontbrekende sleutel.'}, origin_ok)
            return
        try:
            gegevens = json.loads(ruw.decode('utf-8'))
            if not isinstance(gegevens, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            self._json(400, {'fout': 'Ongeldig verzoek.'}, origin_ok)
            return
        printernaam = str(gegevens.get('printer', '')).strip()
        if printernaam == '':
            self._json(400, {'fout': 'Geen printernaam meegekregen.'}, origin_ok)
            return

        if pad == '/print-bon':
            regels = gegevens.get('regels')
            if not isinstance(regels, list) or not regels:
                self._json(400, {'fout': 'Geen bonregels meegekregen.'}, origin_ok)
                return
            try:
                from escpos import bon_naar_escpos
                data = bon_naar_escpos(
                    regels,
                    breedte=max(24, min(int(gegevens.get('breedte', 48) or 48), 64)),
                    snijden=bool(gegevens.get('snijden', True)),
                    lade=bool(gegevens.get('lade', False)),
                )
            except (ValueError, TypeError) as e:
                self._json(400, {'fout': f'Ongeldige bon: {e}'}, origin_ok)
                return
            if sys.platform != 'win32' and not getattr(self.server, 'test_modus', False):
                self._json(501, {'fout': 'Rechtstreeks afdrukken kan alleen op Windows.'}, origin_ok)
                return
            try:
                stuur_naar_bonprinter(printernaam, data)
            except Exception as e:
                self._json(502, {'fout': str(e)}, origin_ok)
                return
            self._json(200, {'ok': True, 'bytes': len(data)}, origin_ok)
            return

        # /print-pdf (Teelix): ongewijzigd gedrag
        html = str(gegevens.get('html', ''))
        if html == '':
            self._json(400, {'fout': 'Geen inhoud meegekregen.'}, origin_ok)
            return
        if sys.platform != 'win32':
            self._json(501, {'fout': 'Rechtstreeks afdrukken wordt nog niet ondersteund op dit besturingssysteem.'}, origin_ok)
            return
        try:
            from direct_print_win import DirectPrintFout, html_naar_printer
            werkmap = os.path.join(configmap(), 'tijdelijk')
            os.makedirs(werkmap, exist_ok=True)
            html_naar_printer(html, printernaam, werkmap)
        except Exception as e:
            self._json(502, {'fout': str(e)}, origin_ok)
            return
        self._json(200, {'ok': True}, origin_ok)

    # ---- lokaal instelpagina'tje ----

    def _pagina(self, melding: str = '', fout: bool = False) -> None:
        cfg = lees_config()
        huidig = cfg['token']
        verborgen = (huidig[:4] + '…') if huidig else '(nog niet ingesteld)'
        printers = printerlijst()
        opties = ''.join(
            f'<option{" selected" if p == printers.get("standaard") else ""}>{htmlmod.escape(p)}</option>'
            for p in printers.get('printers', [])
        )
        e = htmlmod.escape
        pagina = f"""<!doctype html><html lang="nl"><head><meta charset="utf-8">
<title>PVDB Print Helper</title>
<style>body{{font-family:Segoe UI,sans-serif;max-width:36rem;margin:2.5rem auto;padding:0 1rem;color:#222}}
input,textarea,select{{width:100%;padding:.5rem;box-sizing:border-box;font:inherit}}button{{padding:.5rem 1rem;margin-top:.5rem}}
fieldset{{border:1px solid #ddd;border-radius:8px;margin:1rem 0;padding:.5rem 1rem 1rem}}
.ok{{color:#2f6b3a;font-weight:600}}.fout{{color:#b42318;font-weight:600}}small{{color:#666}}</style></head><body>
<h1>PVDB Print Helper <small>v{VERSIE}</small></h1>
<p>Dit programma draait en luistert alleen op deze computer.</p>
{f'<p class="{"fout" if fout else "ok"}">{e(melding)}</p>' if melding else ''}
<form method="post" action="/instellen"><fieldset><legend>Koppelen</legend>
<label>Sleutel (staat in Teelix bij Instellingen &gt; Afdrukken, of op het keukenscherm van de bestelmodule)</label>
<p>Huidige sleutel: <code>{e(verborgen)}</code></p>
<input type="text" name="token" autocomplete="off" placeholder="Plak hier de sleutel (leeg = niet wijzigen)">
<label style="display:block;margin-top:.8rem">Toegestane websites (één per regel, beginnend met https://)</label>
<textarea name="herkomsten" rows="4">{e(chr(10).join(cfg['herkomsten']))}</textarea>
<button type="submit">Opslaan</button></fieldset></form>
<form method="post" action="/testbon"><fieldset><legend>Testbon</legend>
<label>Bonnenprinter</label>
<select name="printer">{opties or '<option value="">(geen printers gevonden)</option>'}</select>
<button type="submit">Testbon printen</button>
<p><small>{e(printers.get('fout') or '')}</small></p></fieldset></form>
</body></html>"""
        body = pagina.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    server = ThreadingHTTPServer(('127.0.0.1', POORT), Handler)
    print(f'PVDB Print Helper {VERSIE} draait op http://127.0.0.1:{POORT} (alleen deze computer kan erbij)')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
