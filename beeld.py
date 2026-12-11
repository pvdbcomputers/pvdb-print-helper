"""
beeld.py
Logo's op de bon: een PNG/JPG (base64) omzetten naar zwart-wit.
- naar ESC/POS-raster (GS v 0) voor bonnenprinters
- naar een PIL-afbeelding voor gewone printers (gdi_print_win)
Gebruikt Pillow; hier te testen.
"""
from __future__ import annotations

import base64
import io

MAX_BYTES = 1_500_000


def laad(b64: str):
    from PIL import Image
    ruw = base64.b64decode(b64.split(',', 1)[-1], validate=False)
    if len(ruw) > MAX_BYTES:
        raise ValueError('logo te groot')
    img = Image.open(io.BytesIO(ruw))
    img.load()
    if img.width > 3000 or img.height > 3000:
        img.thumbnail((3000, 3000))
    img = img.convert('RGBA')
    alfa = img.getchannel('A')
    lo, hi = alfa.getextrema()
    if lo < 128 <= hi:
        # Logo met transparantie (vaak wit, voor een donkere header): alles wat niet doorzichtig is, wordt zwart.
        return alfa.point(lambda a: 0 if a >= 128 else 255)
    wit = Image.new('RGBA', img.size, (255, 255, 255, 255))
    wit.alpha_composite(img)
    return wit.convert('L')


def geschaald(img, breedte_px: int):
    from PIL import Image
    breedte_px = max(8, int(breedte_px))
    if img.width != breedte_px:
        hoogte = max(1, round(img.height * breedte_px / img.width))
        img = img.resize((breedte_px, hoogte), Image.LANCZOS)
    return img


def naar_escpos(img, breedte_dots: int) -> bytes:
    """Raster in banden van max. 128 regels (veilig voor kleine printerbuffers)."""
    breedte_dots = max(8, breedte_dots // 8 * 8)
    zw = geschaald(img, breedte_dots).point(lambda p: 0 if p < 160 else 255).convert('1')
    bytes_per_regel = breedte_dots // 8
    uit = bytearray()
    for top in range(0, zw.height, 128):
        band = zw.crop((0, top, breedte_dots, min(zw.height, top + 128)))
        data = bytes(b ^ 0xFF for b in band.tobytes())   # PIL: 1 = wit, ESC/POS: 1 = zwart
        h = band.height
        uit += b'\x1dv0\x00' + bytes([bytes_per_regel & 0xFF, bytes_per_regel >> 8, h & 0xFF, h >> 8]) + data
    return bytes(uit)
