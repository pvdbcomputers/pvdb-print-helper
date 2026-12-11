"""
bon_opmaak.py
Zet bonregels (zelfde formaat als escpos.py) om in kant-en-klare printregels met vaste tekenbreedte.
Wordt gebruikt om op een GEWONE printer (inkjet/laser) af te drukken, waar ESC/POS niet werkt.
Alleen standaard-Python: hier te testen.
"""
from __future__ import annotations

import textwrap

GROOTTES = ('n', 'h', 'w', 'wh')


def bon_naar_printregels(regels: list, breedte: int = 48) -> list:
    """
    Geeft een lijst dicts terug: {"tekst": str, "a": l|c|r, "b": bool, "s": n|h|w|wh, "inv": bool}
    of {"feed": n}. Tekst is al afgebroken op de juiste breedte.
    """
    if not isinstance(regels, list):
        raise ValueError('regels moet een lijst zijn')
    uit = []
    for r in regels[:400]:
        if not isinstance(r, dict):
            continue
        if r.get('feed'):
            uit.append({'feed': max(0, min(int(r['feed']), 10))})
            continue
        if r.get('img'):
            uit.append({'img': str(r['img']), 'w': r.get('w', 0.7), 'a': r.get('a', 'c')})
            continue
        if r.get('hr'):
            teken = r['hr'] if isinstance(r['hr'], str) and len(r['hr']) == 1 else '-'
            uit.append({'tekst': teken * breedte, 'a': 'l', 'b': False, 's': 'n', 'inv': False})
            continue
        s = r.get('s', 'n') if r.get('s', 'n') in GROOTTES else 'n'
        cols = breedte // 2 if s in ('w', 'wh') else breedte
        basis = {'a': r.get('a', 'l') if r.get('a') in ('l', 'c', 'r') else 'l', 'b': bool(r.get('b')), 's': s, 'inv': bool(r.get('inv'))}
        if 'l' in r or 'r' in r:
            links, rechts = str(r.get('l', '')), str(r.get('r', ''))
            delen = textwrap.wrap(links, max(4, cols - len(rechts) - 1)) or ['']
            for i, deel in enumerate(delen):
                tekst = deel + ' ' * max(1, cols - len(deel) - len(rechts)) + rechts if i == len(delen) - 1 else deel
                uit.append(dict(basis, tekst=tekst, a='l'))
        else:
            inspring = int(r.get('ind', 0) or 0)
            for alinea in str(r.get('t', '')).split('\n'):
                for deel in textwrap.wrap(alinea, max(4, cols - inspring)) or ['']:
                    uit.append(dict(basis, tekst=' ' * inspring + deel, ind=inspring))
    return uit
