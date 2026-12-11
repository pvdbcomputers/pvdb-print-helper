"""
escpos.py
Zet een bon (een lijst regels met opmaak) om in ESC/POS-opdrachten: de taal die vrijwel elke
bonnenprinter spreekt (Epson TM-T20/TM-T88, Star in ESC/POS-modus, en de meeste goedkope 80 mm-printers).

Een regel is een dict:
    {"t": "tekst", "a": "l|c|r", "b": true/false, "s": "n|h|w|wh", "inv": true/false}
    a  = uitlijning (links, midden, rechts)
    b  = vet
    s  = grootte: n normaal, h dubbel hoog, w dubbel breed, wh dubbel hoog en breed
    inv= wit op zwart
Of een twee-koloms regel: {"l": "links", "r": "rechts", "b": ..., "s": ...}
Of een scheidingslijn: {"hr": true}  (of {"hr": "="})
Of extra witruimte: {"feed": 2}
Of een logo: {"img": "<base64 PNG>", "w": 0.7, "a": "c"}  (w = deel van de papierbreedte)

Dit bestand gebruikt alleen standaard-Python en is dus ook zonder Windows en zonder printer te testen.
"""
from __future__ import annotations

import textwrap

ESC = b'\x1b'
GS = b'\x1d'

GROOTTE = {'n': 0x00, 'h': 0x01, 'w': 0x10, 'wh': 0x11}
UITLIJNING = {'l': 0, 'c': 1, 'r': 2}


def _codeer(tekst: str) -> bytes:
    # PC858 = West-Europees mét euroteken. Wat er niet in past, wordt vervangen in plaats van te crashen.
    vervang = {'‘': "'", '’': "'", '“': '"', '”': '"', '–': '-', '—': '-', '…': '...', '×': 'x'}
    for k, v in vervang.items():
        tekst = tekst.replace(k, v)
    return tekst.encode('cp858', errors='replace')


def bon_naar_escpos(regels: list, breedte: int = 48, snijden: bool = True, lade: bool = False, donker: bool = False) -> bytes:
    """
    breedte = aantal tekens per regel in normale grootte (80 mm-printer: 48, 58 mm-printer: 32).
    donker  = alle tekst vet + dubbel aangezet, hoogste printdichtheid en laagste snelheid
              (dichtheid/snelheid: Epson GS ( K; printers die dat niet kennen negeren het).
    """
    if not isinstance(regels, list):
        raise ValueError('regels moet een lijst zijn')
    uit = bytearray()
    uit += ESC + b'@'          # printer resetten
    uit += ESC + b't' + bytes([19])  # tekentabel PC858 (euroteken)
    if donker:
        uit += GS + b'(K' + bytes([2, 0, 49, 6])   # printdichtheid +6 (maximaal)
        uit += GS + b'(K' + bytes([2, 0, 50, 1])   # printsnelheid 1 (langzaamst = zwartst)
        uit += ESC + b'G\x01'                       # dubbel aanzetten

    for r in regels[:400]:     # bovengrens: een bon is nooit honderden regels
        if not isinstance(r, dict):
            continue
        if r.get('feed'):
            uit += ESC + b'd' + bytes([max(0, min(int(r['feed']), 10))])
            continue
        if r.get('img'):
            try:
                import beeld
                dots = max(384, min(breedte * 12, 576))   # 48 tekens = 576 punten, 42 = 504, 32 = 384
                fractie = max(0.2, min(float(r.get('w', 0.7) or 0.7), 1.0))
                uit += ESC + b'a' + bytes([UITLIJNING.get(r.get('a', 'c'), 1)])
                uit += beeld.naar_escpos(beeld.laad(str(r['img'])), int(dots * fractie))
                uit += b'\n'
            except Exception:
                pass   # logo kapot of Pillow ontbreekt: bon gewoon zonder logo
            continue
        if r.get('hr'):
            teken = r['hr'] if isinstance(r['hr'], str) and len(r['hr']) == 1 else '-'
            uit += ESC + b'a\x00' + ESC + b'E\x00' + GS + b'!\x00' + GS + b'B\x00'
            uit += _codeer(teken * breedte) + b'\n'
            continue

        grootte = r.get('s', 'n') if r.get('s', 'n') in GROOTTE else 'n'
        cols = breedte // 2 if grootte in ('w', 'wh') else breedte
        uit += ESC + b'a' + bytes([UITLIJNING.get(r.get('a', 'l'), 0)])
        uit += ESC + b'E' + (b'\x01' if (r.get('b') or donker) else b'\x00')
        uit += GS + b'B' + (b'\x01' if r.get('inv') else b'\x00')
        uit += GS + b'!' + bytes([GROOTTE[grootte]])

        if 'l' in r or 'r' in r:
            links, rechts = str(r.get('l', '')), str(r.get('r', ''))
            ruimte = cols - len(rechts) - 1
            delen = textwrap.wrap(links, max(4, ruimte)) or ['']
            for i, deel in enumerate(delen):
                if i == len(delen) - 1:
                    regel = deel + ' ' * max(1, cols - len(deel) - len(rechts)) + rechts
                else:
                    regel = deel
                uit += _codeer(regel) + b'\n'
        else:
            tekst = str(r.get('t', ''))
            inspring = int(r.get('ind', 0) or 0)
            for alinea in tekst.split('\n'):
                delen = textwrap.wrap(alinea, max(4, cols - inspring)) or ['']
                for deel in delen:
                    if r.get('inv') and inspring:
                        # inspringing niet zwart maken, alleen de tekst zelf
                        uit += GS + b'B\x00' + _codeer(' ' * inspring) + GS + b'B\x01' + _codeer(deel) + b'\n'
                    else:
                        uit += _codeer(' ' * inspring + deel) + b'\n'

    # Terug naar normaal, doorvoeren zodat het papier voorbij het mes komt, en afsnijden.
    uit += ESC + b'E\x00' + GS + b'B\x00' + GS + b'!\x00' + ESC + b'a\x00'
    if lade:
        uit += ESC + b'p\x00\x19\xfa'   # kassalade openen (pin 2)
    uit += ESC + b'd' + bytes([4])
    if snijden:
        uit += GS + b'V' + bytes([66, 0])  # gedeeltelijk afsnijden met doorvoer
    return bytes(uit)
