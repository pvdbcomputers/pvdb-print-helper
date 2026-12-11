"""
autostart.py
Laat de helper automatisch meestarten met Windows (voor de ingelogde gebruiker, geen beheerrechten nodig)
via HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run.
Alleen actief in de gebouwde .exe op Windows; elders doet het niets.
"""
from __future__ import annotations

import sys

SLEUTEL = r'Software\Microsoft\Windows\CurrentVersion\Run'
NAAM = 'PVDB Print Helper'


def mogelijk() -> bool:
    return sys.platform == 'win32' and bool(getattr(sys, 'frozen', False))


def zet(aan: bool) -> None:
    if not mogelijk():
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SLEUTEL, 0, winreg.KEY_SET_VALUE) as k:
        if aan:
            winreg.SetValueEx(k, NAAM, 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            try:
                winreg.DeleteValue(k, NAAM)
            except FileNotFoundError:
                pass


def staat_aan() -> bool:
    if not mogelijk():
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, SLEUTEL) as k:
            waarde, _ = winreg.QueryValueEx(k, NAAM)
            return bool(waarde)
    except OSError:
        return False
