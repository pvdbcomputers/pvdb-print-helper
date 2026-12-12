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
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

VERSIE = '2.17'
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
    cfg = {'token': '', 'herkomsten': list(STANDAARD_HERKOMSTEN), 'soorten': {}, 'autostart': True, 'printer': '', 'donker': True, 'breedtes': {}, 'ophalen': '', 'apparaten': {}}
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
            cfg['printer'] = str(data.get('printer', '') or '')
            if 'donker' in data:
                cfg['donker'] = bool(data['donker'])
            cfg['ophalen'] = str(data.get('ophalen', '') or '')
            if isinstance(data.get('breedtes'), dict):
                cfg['breedtes'] = {str(k): int(v) for k, v in data['breedtes'].items() if str(v).isdigit() and int(v) in (32, 42, 48)}
            if 'autostart' in data:
                cfg['autostart'] = bool(data['autostart'])
            if isinstance(data.get('apparaten'), dict):
                cfg['apparaten'] = {str(k)[:60]: str(v)[:60] for k, v in data['apparaten'].items()}
            if isinstance(data.get('soorten'), dict):
                cfg['soorten'] = {str(k): v for k, v in data['soorten'].items() if v in ('bon', 'gewoon')}
        except (OSError, ValueError):
            pass
    return cfg


def schrijf_config(cfg: dict) -> None:
    with open(config_pad(), 'w', encoding='utf-8') as f:
        json.dump({'token': cfg.get('token', ''), 'herkomsten': cfg.get('herkomsten', []), 'soorten': cfg.get('soorten', {}), 'autostart': bool(cfg.get('autostart', True)), 'printer': cfg.get('printer', ''), 'donker': bool(cfg.get('donker', True)), 'breedtes': cfg.get('breedtes', {}), 'ophalen': cfg.get('ophalen', ''), 'apparaten': cfg.get('apparaten', {})}, f, indent=2)


def printerlijst() -> dict:
    if sys.platform == 'win32':
        try:
            from printers_win import windows_printerlijst
            return windows_printerlijst()
        except Exception as e:
            return {'printers': [], 'standaard': None, 'fout': f'Printers ophalen mislukt: {e}'}
    if sys.platform.startswith('linux'):
        import printers_linux
        return printers_linux.printerlijst(lees_config())
    return {'printers': [], 'standaard': None, 'fout': 'Dit besturingssysteem wordt nog niet ondersteund (Windows of Linux/Raspberry Pi).'}


def stuur_naar_bonprinter(printernaam: str, data: bytes) -> None:
    """Los gezet zodat de tests dit kunnen vervangen; op Windows gaat het via win32print RAW."""
    if sys.platform.startswith('linux'):
        import printers_linux
        printers_linux.print_raw(printers_linux.adres_van(lees_config(), printernaam), data)
        return
    from raw_print_win import print_raw
    print_raw(printernaam, data)


def stuur_naar_gewone_printer(printernaam: str, printregels: list, breedte: int) -> None:
    """Gewone printer (inkjet/laser): bon als tekst via de Windows-driver."""
    if sys.platform != 'win32':
        raise RuntimeError('Op de Raspberry Pi kan alleen een bonnenprinter (ESC/POS). Kies bij Soort printer "Bonnenprinter".')
    from gdi_print_win import print_gdi
    print_gdi(printernaam, printregels, breedte)


def is_bonprinter(printernaam: str) -> bool:
    if sys.platform != 'win32':
        return True
    try:
        from gdi_print_win import is_bonprinter as _is
        return _is(printernaam)
    except Exception:
        return True


def soort_van(printernaam: str) -> str:
    """Ingestelde soort voor deze printer, anders automatisch herkend."""
    gekozen = lees_config()['soorten'].get(printernaam)
    if gekozen in ('bon', 'gewoon'):
        return gekozen
    return 'bon' if is_bonprinter(printernaam) else 'gewoon'


def breedte_voor(printernaam: str) -> int:
    """Papierbreedte (tekens) voor deze printer: wat op deze pc is ingesteld, anders herkennen aan de naam."""
    b = lees_config().get('breedtes', {}).get(printernaam)
    if b:
        return int(b)
    import re
    return 42 if re.search(r'T88|TM-?T70|TM-?m30', printernaam or '', re.I) else 48


def druk_bon(printernaam: str, regels: list, breedte: int = 48, snijden: bool = True, lade: bool = False, modus: str = 'auto') -> str:
    """
    modus 'bon' = bonnenprinter (ESC/POS RAW), 'gewoon' = gewone printer (tekst via driver).
    'auto' = wat op deze pc bij die printer is ingesteld, anders zelf herkennen aan de drivernaam.
    Geeft 'bon' of 'gewoon' terug.
    """
    if modus not in ('bon', 'gewoon'):
        modus = soort_van(printernaam)
    if modus == 'bon':
        from escpos import bon_naar_escpos
        stuur_naar_bonprinter(printernaam, bon_naar_escpos(regels, breedte=breedte, snijden=snijden, lade=lade, donker=lees_config().get('donker', True)))
    else:
        from bon_opmaak import bon_naar_printregels
        stuur_naar_gewone_printer(printernaam, bon_naar_printregels(regels, breedte), breedte)
    return modus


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
            lijst = printerlijst()
            c = lees_config()
            lijst['voorkeur'] = c.get('printer', '')
            lijst['breedtes'] = c.get('breedtes', {})
            self._json(200, lijst, origin_ok)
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

        if pad == '/bijwerken':
            if not self._lokaal_formulier():
                self._json(403, {'fout': 'Bijwerken kan alleen op deze computer zelf.'}, False)
                return
            try:
                import updater
                info = updater.laatste(VERSIE)
                if not info.get('nieuwer'):
                    self._pagina(melding=info.get('fout') or 'Je hebt al de nieuwste versie.')
                    return
                updater.bijwerken(info)
            except Exception as e:
                self._pagina(melding=f'Bijwerken mislukt: {e}', fout=True)
                return
            self._pagina(melding=f'Versie {info["versie"]} wordt geïnstalleerd. Over een paar seconden start de helper opnieuw; ververs dan deze pagina.')
            threading.Timer(1.0, lambda: os._exit(0)).start()
            return

        if pad == '/ophalen':
            if not self._lokaal_formulier():
                self._json(403, {'fout': 'Instellen kan alleen op deze computer zelf.'}, False)
                return
            site = parse_qs(ruw.decode('utf-8')).get('site', [''])[0].strip().rstrip('/')
            if site and not site.startswith('https://'):
                self._pagina(melding='Het adres moet met https:// beginnen.', fout=True)
                return
            cfg = lees_config()
            cfg['ophalen'] = site
            if site and site not in cfg['herkomsten']:
                cfg['herkomsten'].append(site)
            schrijf_config(cfg)
            self._pagina(melding=f'Bestellingen worden nu automatisch opgehaald van {site}.' if site else 'Automatisch ophalen staat uit.')
            return

        if pad == '/apparaat':
            # Raspberry Pi / Linux: netwerk- of USB-bonnenprinter toevoegen of verwijderen.
            if not self._lokaal_formulier():
                self._json(403, {'fout': 'Instellen kan alleen op deze computer zelf.'}, False)
                return
            velden = parse_qs(ruw.decode('utf-8'))
            cfg = lees_config()
            weg = velden.get('weg', [''])[0]
            if weg:
                cfg['apparaten'].pop(weg, None)
                schrijf_config(cfg)
                self._pagina(melding=f'{weg} verwijderd.')
                return
            import printers_linux
            naam = velden.get('naam', [''])[0].strip()[:60] or 'Bonnenprinter'
            adres = velden.get('adres', [''])[0].strip()
            if not printers_linux.geldig_adres(adres):
                self._pagina(melding='Vul een IP-adres in (bijv. 192.168.1.50) of /dev/usb/lp0.', fout=True)
                return
            cfg['apparaten'][naam] = adres
            if not cfg.get('printer'):
                cfg['printer'] = naam
            schrijf_config(cfg)
            self._pagina(melding=f'{naam} ({adres}) toegevoegd. Kies hem hieronder en print een testbon.')
            return

        if pad == '/autostart':
            if not self._lokaal_formulier():
                self._json(403, {'fout': 'Instellen kan alleen op deze computer zelf.'}, False)
                return
            aan = parse_qs(ruw.decode('utf-8')).get('aan', [''])[0] == '1'
            cfg = lees_config()
            cfg['autostart'] = aan
            schrijf_config(cfg)
            try:
                import autostart
                autostart.zet(aan)
                self._pagina(melding='Start nu automatisch met Windows.' if aan else 'Start niet meer automatisch met Windows.')
            except Exception as e:
                self._pagina(melding=f'Instellen mislukt: {e}', fout=True)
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
                keuze = velden.get('soort', ['auto'])[0]
                cfg = lees_config()
                cfg['donker'] = velden.get('donker', [''])[0] == '1'
                br = velden.get('breedte', [''])[0]
                if printer and br in ('32', '42', '48'):
                    cfg['breedtes'][printer] = int(br)
                if printer:
                    cfg['printer'] = printer
                if keuze in ('bon', 'gewoon'):
                    cfg['soorten'][printer] = keuze
                else:
                    cfg['soorten'].pop(printer, None)
                schrijf_config(cfg)
                try:
                    soort = druk_bon(printer, testbon_regels(), breedte_voor(printer))
                    uitleg = 'als bonnenprinter' if soort == 'bon' else 'als gewone printer (A4)'
                    self._pagina(melding=f'Testbon gestuurd naar {printer} ({uitleg}).')
                except Exception as e:
                    self._pagina(melding=f'Testbon mislukt: {e}', fout=True)
            return

        if pad not in ('/print-pdf', '/print-bon', '/voorkeur'):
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
        if pad == '/voorkeur':
            # Keukenscherm onthoudt de gekozen printer ook hier, op de pc zelf.
            cfg = lees_config()
            cfg['printer'] = printernaam[:200]
            if str(gegevens.get('breedte', '')) in ('32', '42', '48') and printernaam:
                cfg['breedtes'][printernaam] = int(gegevens['breedte'])
            if gegevens.get('soort') in ('bon', 'gewoon'):
                cfg['soorten'][printernaam] = gegevens['soort']
            schrijf_config(cfg)
            self._json(200, {'ok': True, 'printer': cfg['printer']}, origin_ok)
            return
        if printernaam == '' and pad == '/print-bon':
            printernaam = lees_config().get('printer', '')
        if printernaam == '':
            self._json(400, {'fout': 'Geen printer gekozen. Kies hem op het keukenscherm (Printer) of op http://127.0.0.1:51888.'}, origin_ok)
            return

        if pad == '/print-bon':
            regels = gegevens.get('regels')
            if not isinstance(regels, list) or not regels:
                self._json(400, {'fout': 'Geen bonregels meegekregen.'}, origin_ok)
                return
            try:
                # Op deze pc ingestelde papierbreedte gaat voor (zelfde voor elke browser/link).
                cfg_b = lees_config()
                breedte = cfg_b.get('breedtes', {}).get(printernaam)
                if not breedte:
                    # Nog niets ingesteld op deze pc: neem de breedte van het keukenscherm over en onthoud hem,
                    # zodat het automatisch printen dezelfde breedte gebruikt.
                    if str(gegevens.get('breedte', '')) in ('32', '42', '48'):
                        breedte = int(gegevens['breedte'])
                        cfg_b['breedtes'][printernaam] = breedte
                        schrijf_config(cfg_b)
                    else:
                        breedte = breedte_voor(printernaam)
                from bon_opmaak import bon_naar_printregels
                bon_naar_printregels(regels, breedte)  # controleren
            except (ValueError, TypeError) as e:
                self._json(400, {'fout': f'Ongeldige bon: {e}'}, origin_ok)
                return
            if sys.platform != 'win32' and not sys.platform.startswith('linux') and not getattr(self.server, 'test_modus', False):
                self._json(501, {'fout': 'Rechtstreeks afdrukken kan alleen op Windows of Linux/Raspberry Pi.'}, origin_ok)
                return
            try:
                soort = druk_bon(printernaam, regels, breedte,
                                 snijden=bool(gegevens.get('snijden', True)),
                                 lade=bool(gegevens.get('lade', False)),
                                 modus=str(gegevens.get('modus', 'auto')))
            except Exception as e:
                self._json(502, {'fout': str(e)}, origin_ok)
                return
            self._json(200, {'ok': True, 'soort': soort}, origin_ok)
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
            f'<option{" selected" if p == (cfg.get("printer") or printers.get("standaard")) else ""}>{htmlmod.escape(p)}</option>'
            for p in printers.get('printers', [])
        )
        e = htmlmod.escape
        namen = {'bon': 'bonnenprinter', 'gewoon': 'gewone printer'}
        try:
            import autostart
            autostart_mogelijk, autostart_aan = autostart.mogelijk(), autostart.staat_aan()
        except Exception:
            autostart_mogelijk, autostart_aan = False, False
        try:
            import updater
            update = updater.laatste(VERSIE) if (updater.mogelijk() or getattr(self.server, 'test_modus', False)) else {}
        except Exception:
            update = {}
        if update.get('nieuwer'):
            update_tekst = f'Nieuwe versie {update["versie"]} beschikbaar.'
        elif update.get('fout'):
            update_tekst = update['fout']
        elif update:
            update_tekst = 'Je hebt de nieuwste versie.'
        else:
            update_tekst = 'Updates werken in de .exe op Windows en in de Pi-installatie.'
        try:
            import ophalen as _oph
            st = _oph.STATUS
            if not cfg.get('ophalen'):
                ophaal_tekst = 'Staat uit.'
            elif st.get('fout'):
                ophaal_tekst = 'Let op: ' + st['fout']
            elif st.get('laatst'):
                ophaal_tekst = 'Werkt. Laatst gekeken om ' + time.strftime('%H:%M:%S', time.localtime(st['laatst'])) + (f". Laatste bon: {st['laatste_bon']}" if st.get('laatste_bon') else '') + f". Geprint sinds opstarten: {st.get('geprint', 0)}."
            else:
                ophaal_tekst = 'Bezig met verbinden…'
        except Exception:
            ophaal_tekst = ''
        pi_blok = ''
        if sys.platform.startswith('linux'):
            rijen = ''.join(
                f'<li>{e(n)} – <code>{e(a)}</code> <form method="post" action="/apparaat" style="display:inline"><input type="hidden" name="weg" value="{e(n)}"><button type="submit" style="margin:0;padding:.1rem .5rem">verwijderen</button></form></li>'
                for n, a in cfg.get('apparaten', {}).items())
            pi_blok = f"""<fieldset><legend>Printers op deze Pi</legend>
<p>Netwerkprinter: vul het IP-adres in (poort 9100). Een USB-bonnenprinter wordt vanzelf gevonden.</p>
<ul>{rijen or '<li>Nog geen netwerkprinter toegevoegd.</li>'}</ul>
<form method="post" action="/apparaat"><label>Naam</label><input type="text" name="naam" placeholder="Bonnenprinter keuken">
<label style="display:block;margin-top:.5rem">IP-adres of USB-apparaat</label><input type="text" name="adres" placeholder="192.168.1.50 of /dev/usb/lp0">
<button type="submit">Toevoegen</button></form>
<p><small>Start automatisch mee met de Pi (systemd).</small></p></fieldset>"""
        _gekozen = cfg.get('printer') or printers.get('standaard') or ''
        huidige_breedte = breedte_voor(_gekozen)
        soorten_tekst = ', '.join(f'{k} = {namen[v]}' for k, v in cfg['soorten'].items())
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
<form method="post" action="/ophalen"><fieldset><legend>Bestellingen automatisch printen</legend>
<p>De helper haalt elke paar seconden nieuwe betaalde bestellingen op en print ze. Er hoeft dan geen keukenscherm open te staan; alleen deze pc moet aanstaan.</p>
<label>Website (leeg = uit)</label>
<input type="text" name="site" value="{e(cfg.get('ophalen', ''))}" placeholder="https://kaatjejanszundert.nl">
<p><small>{e(ophaal_tekst)}</small></p>
<button type="submit">Opslaan</button></fieldset></form>
<form method="post" action="/bijwerken"><fieldset><legend>Updates</legend>
<p>Deze versie: <strong>{VERSIE}</strong>. {e(update_tekst)}</p>
{'<button type="submit">Bijwerken naar ' + e(update.get('versie', '')) + '</button>' if update.get('nieuwer') else ''}
</fieldset></form>
{pi_blok}<form method="post" action="/autostart"{' hidden' if sys.platform != 'win32' else ''}><fieldset><legend>Opstarten</legend>
<label style="font-weight:normal"><input type="checkbox" name="aan" value="1" style="width:auto" {'checked' if cfg.get('autostart', True) else ''}> Automatisch starten met Windows</label>
<p><small>{'Staat aan.' if autostart_aan else ('Staat uit.' if autostart_mogelijk else 'Alleen in de .exe op Windows.')}</small></p>
<button type="submit">Opslaan</button></fieldset></form>
<form method="post" action="/testbon"><fieldset><legend>Testbon</legend>
<label>Printer (bonnenprinter of gewone A4-printer)</label>
<select name="printer">{opties or '<option value="">(geen printers gevonden)</option>'}</select>
<label style="display:block;margin-top:.8rem">Papier</label>
<select name="breedte">
<option value="48"{' selected' if huidige_breedte == 48 else ''}>80 mm – 48 tekens per regel (o.a. TM-T20)</option>
<option value="42"{' selected' if huidige_breedte == 42 else ''}>80 mm – 42 tekens per regel (o.a. TM-T88)</option>
<option value="32"{' selected' if huidige_breedte == 32 else ''}>58 mm – 32 tekens per regel</option>
</select>
<label style="display:block;margin-top:.8rem">Soort printer</label>
<select name="soort">
<option value="auto">Automatisch herkennen</option>
<option value="bon">Bonnenprinter (80/58 mm, ESC/POS)</option>
<option value="gewoon">Gewone printer (A4, inkjet/laser)</option>
</select>
<label style="font-weight:normal;display:block;margin-top:.8rem"><input type="checkbox" name="donker" value="1" style="width:auto" {'checked' if cfg.get('donker', True) else ''}> Donker printen (dikke letters, hoogste dichtheid, langzamer) – alleen bonnenprinters</label>
<p><small>Wordt per printer onthouden. Ingesteld: {e(soorten_tekst) or 'nog niets'}</small></p>
<button type="submit">Opslaan en testbon printen</button>
<p><small>{e(printers.get('fout') or '')}</small></p></fieldset></form>
</body></html>"""
        body = pagina.encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    # Eerste keer (of exe verplaatst): zet zichzelf in de opstartlijst, tenzij uitgezet.
    try:
        import autostart
        if lees_config().get('autostart', True):
            autostart.zet(True)
    except Exception:
        pass
    server = ThreadingHTTPServer(('127.0.0.1', POORT), Handler)
    try:
        import ophalen
        ophalen.start(lees_config, lambda printer, regels, breedte: druk_bon(printer, regels, breedte_voor(printer)))
    except Exception:
        pass
    print(f'PVDB Print Helper {VERSIE} draait op http://127.0.0.1:{POORT} (alleen deze computer kan erbij)')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
