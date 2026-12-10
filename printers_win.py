"""
printers_win.py
Praat met Windows zelf om de echte printerlijst op te halen. Gebruikt pywin32 (win32print).
Dit bestand wordt alleen geladen op Windows (zie teelix_print_helper.py); op een andere computer
raakt dit bestand niet in gebruik.

LET OP: dit onderdeel is hier NIET te testen, want deze omgeving heeft geen Windows en geen
printers. Dit is geschreven volgens de documentatie van pywin32, maar moet op een echte
Windows-computer worden uitgeprobeerd voordat het bij kwekers wordt geïnstalleerd.
"""
from __future__ import annotations


def windows_printerlijst() -> dict:
    import win32print  # alleen hier geïmporteerd: bestaat alleen op Windows, met pywin32 geïnstalleerd

    printers = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)
    namen = sorted(p[2] for p in printers)  # p[2] is de printernaam
    try:
        standaard = win32print.GetDefaultPrinter()
    except Exception:
        standaard = None
    return {'printers': namen, 'standaard': standaard, 'fout': None}
