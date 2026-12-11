"""
ophalen.py
Achtergrond-taak: haalt elke paar seconden nieuwe betaalde bestellingen op bij de website
(WordPress-plugin Kaatje Jans Broodjes, /wp-json/kjb/v1/printqueue) en print ze direct.
Zo hoeft er geen browser of keukenscherm open te staan.
De website geeft elke bestelling maar één keer uit; mislukt het printen, dan zet de helper hem terug.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request

INTERVAL = 5          # seconden tussen twee vragen
STATUS = {'actief': False, 'laatst': 0.0, 'fout': '', 'geprint': 0, 'laatste_bon': ''}
_logo = {'hash': None, 'b64': ''}


def _http(url: str, token: str, methode: str = 'GET', timeout: int = 15) -> dict:
    # Altijd POST met de sleutel ook in de body: sommige hosts halen eigen headers weg,
    # en POST wordt nooit door een cache onthouden.
    req = urllib.request.Request(url, method='POST', data=json.dumps({'token': token}).encode('utf-8'),
                                 headers={'X-Print-Token': token, 'Content-Type': 'application/json',
                                          'User-Agent': 'PVDB-Print-Helper', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 (adres ingesteld op deze pc)
        return json.loads(r.read().decode('utf-8') or '{}')


def ronde(site: str, token: str, printer: str, druk, http=_http) -> int:
    """Eén keer ophalen en printen. druk(regels) print een bon. Geeft het aantal geprinte bonnen terug."""
    basis = site.rstrip('/') + '/wp-json/kjb/v1'
    data = http(basis + '/printqueue', token)
    geprint = 0
    orders = data.get('orders') or []
    if orders and data.get('logo_hash') and data.get('logo_hash') != _logo['hash']:
        try:
            _logo['b64'] = (http(basis + '/printlogo', token).get('logo') or '')
            _logo['hash'] = data.get('logo_hash')
        except Exception:
            pass
    if not data.get('logo_hash'):
        _logo.update(hash=None, b64='')
    for i, o in enumerate(orders):
        try:
            if not printer:
                raise RuntimeError('Geen printer gekozen op deze pc.')
            regels = ([{'img': _logo['b64'], 'w': 0.45, 'a': 'c'}] if _logo['b64'] else []) + list(o.get('bon') or [])
            druk(regels)
            geprint += 1
            STATUS['laatste_bon'] = f"#{o.get('id')} om {time.strftime('%H:%M:%S')}"
        except Exception as e:
            STATUS['fout'] = f"Bon #{o.get('id')} niet geprint: {e}"
            # Deze en alle volgende terug in de wachtrij (ze waren al opgeëist).
            for rest in orders[i:]:
                try:
                    http(f"{basis}/printqueue/{int(rest.get('id', 0))}/mislukt", token, 'POST')
                except Exception:
                    pass
            break
    return geprint


def start(lees_config, druk_bon) -> None:
    def lus():
        while True:
            cfg = lees_config()
            site, token = (cfg.get('ophalen') or '').strip(), cfg.get('token', '')
            STATUS['actief'] = bool(site and token)
            if STATUS['actief']:
                printer = cfg.get('printer', '')
                breedte = cfg.get('breedtes', {}).get(printer, 48)
                try:
                    fout_voor = STATUS['fout']
                    n = ronde(site, token, printer, lambda regels: druk_bon(printer, regels, breedte))
                    STATUS['geprint'] += n
                    STATUS['laatst'] = time.time()
                    if STATUS['fout'] == fout_voor:
                        STATUS['fout'] = ''
                except Exception as e:
                    STATUS['fout'] = f'Website niet bereikbaar: {e}'
            time.sleep(INTERVAL)
    threading.Thread(target=lus, daemon=True, name='ophalen').start()
