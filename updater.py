"""
updater.py
Kijkt op GitHub (openbare releases) of er een nieuwere versie is, downloadt die, controleert de
SHA-256 en vervangt de draaiende .exe via een klein hulpscript dat wacht tot de oude gestopt is.
Windows: de gebouwde .exe. Raspberry Pi/Linux: de installatie is een git-checkout; bijwerken = die release
uitchecken, waarna systemd de helper opnieuw start.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request

REPO = 'pvdbcomputers/pvdb-print-helper'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
EXE_NAAM = 'PVDB-Print-Helper.exe'
_cache = {'tijd': 0.0, 'data': None}


def versie_tuple(v: str) -> tuple:
    v = v.strip().lstrip('vV')
    delen = []
    for d in v.split('.'):
        try:
            delen.append(int(''.join(c for c in d if c.isdigit()) or 0))
        except ValueError:
            delen.append(0)
    return tuple(delen)


MAP = os.path.dirname(os.path.abspath(__file__))


def is_pi_installatie() -> bool:
    return sys.platform.startswith('linux') and os.path.isdir(os.path.join(MAP, '.git'))


def mogelijk() -> bool:
    return (sys.platform == 'win32' and bool(getattr(sys, 'frozen', False))) or is_pi_installatie()


def _get(url: str, timeout: int = 10) -> bytes:
    req = urllib.request.Request(url, headers={'User-Agent': 'PVDB-Print-Helper', 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:   # noqa: S310 (vaste https-url)
        return r.read()


def laatste(huidig: str, ophalen=_get) -> dict:
    """{'nieuwer': bool, 'versie': 'x.y', 'exe': url, 'sha': url} of {'fout': ...}. Vijf minuten gecached."""
    if _cache['data'] is not None and time.time() - _cache['tijd'] < 300:
        data = _cache['data']
    else:
        try:
            data = json.loads(ophalen(API).decode('utf-8'))
        except Exception as e:
            return {'nieuwer': False, 'fout': f'Kon niet op updates controleren: {e}'}
        _cache.update(tijd=time.time(), data=data)
    versie = str(data.get('tag_name', '')).lstrip('vV')
    assets = {a.get('name'): a.get('browser_download_url') for a in data.get('assets', []) if isinstance(a, dict)}
    exe, sha = assets.get(EXE_NAAM), assets.get(EXE_NAAM + '.sha256')
    return {
        'nieuwer': bool(versie and (is_pi_installatie() or (exe and sha)) and versie_tuple(versie) > versie_tuple(huidig)),
        'versie': versie, 'exe': exe, 'sha': sha,
    }


def bijwerken(info: dict, ophalen=_get) -> str:
    """Downloadt, controleert en zet de vervanging klaar. Geeft het pad van het hulpscript terug."""
    if is_pi_installatie():
        tag = 'v' + str(info.get('versie', '')).lstrip('vV')
        if not all(c.isalnum() or c in '.v' for c in tag):
            raise RuntimeError('Onverwachte versie.')
        for cmd in (['git', '-C', MAP, 'fetch', '--tags', '--force', 'origin'], ['git', '-C', MAP, 'checkout', '-f', tag]):
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise RuntimeError((r.stderr or r.stdout).strip()[-300:] or 'git mislukt')
        return tag   # de aanroeper stopt het proces; systemd start de nieuwe versie
    for k in ('exe', 'sha'):
        if not str(info.get(k, '')).startswith('https://github.com/' + REPO + '/releases/download/'):
            raise RuntimeError('Onverwacht downloadadres.')
    if not mogelijk():
        raise RuntimeError('Bijwerken kan alleen in de .exe op Windows.')
    verwacht = ophalen(info['sha'], 30).decode('ascii', 'replace').split()[0].lower()
    data = ophalen(info['exe'], 120)
    if hashlib.sha256(data).hexdigest().lower() != verwacht:
        raise RuntimeError('Controle mislukt: download is beschadigd. Probeer het later opnieuw.')
    huidig = sys.executable
    nieuw = huidig + '.nieuw'
    with open(nieuw, 'wb') as f:
        f.write(data)
    script = os.path.join(tempfile.gettempdir(), 'pvdb_print_helper_update.cmd')
    with open(script, 'w', encoding='mbcs' if sys.platform == 'win32' else 'utf-8') as f:
        f.write(
            '@echo off\r\n'
            'set /a n=0\r\n'
            ':wacht\r\n'
            'timeout /t 1 /nobreak >nul\r\n'
            f'move /y "{nieuw}" "{huidig}" >nul 2>&1 && goto start\r\n'
            'set /a n+=1\r\n'
            'if %n% lss 60 goto wacht\r\n'
            'exit /b 1\r\n'
            ':start\r\n'
            f'start "" "{huidig}"\r\n'
            'del "%~f0"\r\n'
        )
    # Schone omgeving: anders denkt de nieuwe exe dat hij bij de oude (stoppende) exe hoort
    # en zoekt hij python312.dll in de tijdelijke map van de oude ("Failed to load Python DLL").
    env = {k: v for k, v in os.environ.items() if not (k.startswith('_MEI') or k.startswith('_PYI') or k == 'TCL_LIBRARY' or k == 'TK_LIBRARY')}
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    subprocess.Popen(['cmd', '/c', script], creationflags=0x08000000 | 0x00000008, env=env, close_fds=True)  # geen venster, los proces
    return script
