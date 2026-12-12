"""
printers_linux.py
Printen op Linux / Raspberry Pi: rechtstreeks ESC/POS naar de bonnenprinter, zonder driver.
- Netwerkprinter: IP-adres (poort 9100), bijv. "192.168.1.50" of "192.168.1.50:9100".
- USB-printer: het apparaat /dev/usb/lp0 (de gebruiker moet in de groep "lp" zitten).
Printers die je op de instellingenpagina toevoegt staan in de config onder 'apparaten' (naam -> adres);
aangesloten USB-printers worden vanzelf gevonden.
"""
from __future__ import annotations

import glob
import os
import socket


def usb_apparaten() -> list:
    return sorted(glob.glob('/dev/usb/lp*'))


def alle(cfg: dict) -> dict:
    """Naam -> adres van alle bekende printers."""
    apparaten = dict(cfg.get('apparaten') or {})
    for pad in usb_apparaten():
        if pad not in apparaten.values():
            apparaten['USB-bonnenprinter (' + os.path.basename(pad) + ')'] = pad
    return apparaten


def printerlijst(cfg: dict) -> dict:
    namen = list(alle(cfg))
    fout = None if namen else 'Nog geen printer. Voeg hieronder een netwerkprinter toe (IP-adres) of sluit een USB-bonnenprinter aan.'
    return {'printers': namen, 'standaard': namen[0] if namen else None, 'fout': fout}


def adres_van(cfg: dict, naam: str) -> str:
    apparaten = alle(cfg)
    if naam in apparaten:
        return apparaten[naam]
    if naam.startswith('/dev/') or _lijkt_ip(naam):
        return naam
    raise RuntimeError(f'Printer "{naam}" is niet bekend op deze Pi.')


def _lijkt_ip(tekst: str) -> bool:
    host = tekst.rsplit(':', 1)[0] if tekst.count(':') == 1 else tekst
    delen = host.split('.')
    return len(delen) == 4 and all(d.isdigit() and 0 <= int(d) <= 255 for d in delen)


def geldig_adres(adres: str) -> bool:
    adres = adres.strip()
    if adres.startswith('/dev/usb/lp'):
        return True
    if not _lijkt_ip(adres):
        return False
    if ':' in adres:
        poort = adres.rsplit(':', 1)[1]
        return poort.isdigit() and 0 < int(poort) < 65536
    return True


def print_raw(adres: str, data: bytes, timeout: float = 10.0) -> None:
    if adres.startswith('/dev/'):
        try:
            with open(adres, 'wb', buffering=0) as f:
                f.write(data)
        except PermissionError:
            raise RuntimeError(f'Geen toegang tot {adres}. Zet de gebruiker in de groep "lp" (sudo usermod -aG lp $USER) en herstart.')
        except FileNotFoundError:
            raise RuntimeError(f'{adres} niet gevonden. Staat de USB-printer aan en is hij aangesloten?')
        return
    host, poort = (adres.rsplit(':', 1) + ['9100'])[:2] if ':' in adres else (adres, '9100')
    try:
        with socket.create_connection((host, int(poort)), timeout=timeout) as s:
            s.sendall(data)
    except OSError as e:
        raise RuntimeError(f'Printer op {host}:{poort} niet bereikbaar ({e}). Staat hij aan en klopt het IP-adres?')
