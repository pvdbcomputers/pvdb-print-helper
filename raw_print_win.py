"""
raw_print_win.py
Stuurt ruwe printeropdrachten (ESC/POS) rechtstreeks naar een Windows-printer, zonder venster en
zonder PDF ertussen. Werkt met elke bonnenprinter waarvan de Windows-driver "RAW" doorlaat
(Epson TM-serie, Star, en de "Generic / Text Only"-driver).

LET OP: hier niet te testen (geen Windows, geen printer). Gebaseerd op de pywin32-documentatie
van win32print. Eerst proberen op de pc met de bonnenprinter.
"""
from __future__ import annotations


class RawPrintFout(Exception):
    pass


def print_raw(printernaam: str, data: bytes, documentnaam: str = 'Bon') -> None:
    import win32print  # alleen op Windows, met pywin32

    try:
        h = win32print.OpenPrinter(printernaam)
    except Exception as e:
        raise RawPrintFout(f'Printer "{printernaam}" niet gevonden of niet bereikbaar: {e}') from e
    try:
        win32print.StartDocPrinter(h, 1, (documentnaam, None, 'RAW'))
        try:
            win32print.StartPagePrinter(h)
            win32print.WritePrinter(h, data)
            win32print.EndPagePrinter(h)
        finally:
            win32print.EndDocPrinter(h)
    except Exception as e:
        raise RawPrintFout(f'Afdrukken mislukt: {e}') from e
    finally:
        win32print.ClosePrinter(h)
