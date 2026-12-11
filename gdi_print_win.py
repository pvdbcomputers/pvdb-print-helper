"""
gdi_print_win.py
Drukt een bon af op een GEWONE Windows-printer (inkjet/laser, bv. Brother/HP) via de Windows-driver,
zonder venster. Lettertype Consolas (vaste breedte), bon-kolom van max. 90 mm links bovenaan het vel.

Ook: is_bonprinter() kijkt aan de drivernaam of het een bonnenprinter is (dan gaat het via ESC/POS RAW).

LET OP: hier niet te testen (geen Windows). Gebaseerd op de pywin32-documentatie (win32ui/win32print).
"""
from __future__ import annotations

BON_WOORDEN = (
    'tm-', 'tm ', 'epson tm', 'star ', 'tsp', 'pos', 'receipt', 'thermal', 'bon',
    'generic / text', 'text only', '80mm', '80 mm', '58mm', '58 mm', 'xprinter', 'xp-',
    'bixolon', 'srp-', 'citizen ct', 'sewoo', 'rongta', 'munbyn', 'zjiang', 'hprt', 'sunmi',
)


def _drivernaam(printernaam: str) -> str:
    import win32print
    h = win32print.OpenPrinter(printernaam)
    try:
        info = win32print.GetPrinter(h, 2)
        return str(info.get('pDriverName', '') or '')
    finally:
        win32print.ClosePrinter(h)


def is_bonprinter(printernaam: str) -> bool:
    namen = printernaam.lower()
    try:
        namen += ' ' + _drivernaam(printernaam).lower()
    except Exception:
        pass
    return any(w in namen for w in BON_WOORDEN)


class GdiPrintFout(Exception):
    pass


def print_gdi(printernaam: str, printregels: list, breedte: int = 48, documentnaam: str = 'Bon') -> None:
    import win32con
    import win32ui

    dc = win32ui.CreateDC()
    try:
        dc.CreatePrinterDC(printernaam)
    except Exception as e:
        raise GdiPrintFout(f'Printer "{printernaam}" niet gevonden of niet bereikbaar: {e}') from e

    try:
        dpi_x = dc.GetDeviceCaps(win32con.LOGPIXELSX)
        dpi_y = dc.GetDeviceCaps(win32con.LOGPIXELSY)
        pagina_b = dc.GetDeviceCaps(win32con.HORZRES)
        pagina_h = dc.GetDeviceCaps(win32con.VERTRES)

        marge = int(dpi_x * 0.25)                       # ~6 mm
        kolom = min(pagina_b - 2 * marge, int(dpi_x * 90 / 25.4))   # max 90 mm breed
        cw = max(1, kolom // breedte)                   # tekenbreedte in pixels
        ch = int(cw * 1.9)                              # tekenhoogte
        regel_h = int(ch * 1.15)
        boven = int(dpi_y * 0.25)

        fonts = {}

        def font(s: str, vet: bool):
            sleutel = (s, vet)
            if sleutel not in fonts:
                fonts[sleutel] = win32ui.CreateFont({
                    'name': 'Consolas',
                    'height': ch * (2 if s in ('h', 'wh') else 1),
                    'width': cw * (2 if s in ('w', 'wh') else 1),
                    'weight': 700 if vet else 400,
                })
            return fonts[sleutel]

        dc.StartDoc(documentnaam)
        dc.StartPage()
        dc.SetBkMode(win32con.TRANSPARENT)
        y = boven
        for r in printregels:
            if 'img' in r:
                try:
                    import beeld
                    from PIL import ImageWin
                    fractie = max(0.2, min(float(r.get('w', 0.7) or 0.7), 1.0))
                    img = beeld.geschaald(beeld.laad(r['img']), int(kolom * fractie))
                    if y + img.height > pagina_h - boven:
                        dc.EndPage()
                        dc.StartPage()
                        dc.SetBkMode(win32con.TRANSPARENT)
                        y = boven
                    x = marge + max(0, (kolom - img.width) // 2) if r.get('a', 'c') == 'c' else marge
                    ImageWin.Dib(img.convert('RGB')).draw(dc.GetHandleOutput(), (x, y, x + img.width, y + img.height))
                    y += img.height + regel_h // 2
                except Exception:
                    pass   # bon gewoon zonder logo
                continue
            if 'feed' in r:
                y += regel_h * int(r['feed'])
                continue
            s = r.get('s', 'n')
            hoog = regel_h * (2 if s in ('h', 'wh') else 1)
            if y + hoog > pagina_h - boven:
                dc.EndPage()
                dc.StartPage()
                dc.SetBkMode(win32con.TRANSPARENT)
                y = boven
            tekst = r.get('tekst', '')
            tw = cw * (2 if s in ('w', 'wh') else 1) * len(tekst)
            if r.get('a') == 'c':
                x = marge + max(0, (kolom - tw) // 2)
            elif r.get('a') == 'r':
                x = marge + max(0, kolom - tw)
            else:
                x = marge
            dc.SelectObject(font(s, bool(r.get('b'))))
            if r.get('inv'):
                breedte_teken = cw * (2 if s in ('w', 'wh') else 1)
                ind = int(r.get('ind', 0) or 0)
                dc.FillSolidRect((x + ind * breedte_teken, y, x + tw, y + hoog), 0x000000)
                dc.SetTextColor(0xFFFFFF)
            else:
                dc.SetTextColor(0x000000)
            dc.TextOut(x, y, tekst)
            y += hoog
        dc.EndPage()
        dc.EndDoc()
    except GdiPrintFout:
        raise
    except Exception as e:
        try:
            dc.AbortDoc()
        except Exception:
            pass
        raise GdiPrintFout(f'Afdrukken mislukt: {e}') from e
    finally:
        dc.DeleteDC()
