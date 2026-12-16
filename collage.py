"""Колаж «Мій 2027» для сторіс в Instagram: акварель, олівець і папір, 1080×1920.

Тло й текстури намальовано заздалегідь (tools/make_pictures.py), тут бот лише ставить картини й підписи.
Один шрифт, один накрес, два розміри.
"""

import math
import random
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

W, H = 1080, 1920
MARGIN = 66
GAP_X, GAP_Y = 30, 10
LABEL = 50                            # місце під назву місяця
GRID_TOP, GRID_BOTTOM = 440, 1570     # згори й знизу Instagram накриває сторіс своїми кнопками
FOOTER_Y = 1636
PAPER, INK, GRAPHITE = (246, 245, 240), (66, 66, 74), (62, 64, 74)
HOMOGLYPHS = str.maketrans({"і": "i", "ї": "ï", "І": "I", "Ї": "Ï"})    # у шрифті немає українських і/ї, латинські такі самі
ROOT = Path(__file__).parent


@lru_cache
def _font(size: int) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(ROOT / "fonts" / "Jost.ttf"), size)
    font.set_variation_by_axes([220 if size > 60 else 320])
    return font


@lru_cache
def _asset(name: str, mode: str) -> Image.Image:
    im = Image.open(ROOT / "assets" / name).convert(mode)
    im.load()
    return im


def make_thumb(data: bytes, size: int = 1000) -> bytes:
    """Зменшує картину, щоб тримати її в пам'яті для наступних колажів."""
    im = ImageOps.exif_transpose(Image.open(BytesIO(data))).convert("RGB")
    im.thumbnail((size, size), Image.LANCZOS)
    out = BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def _brush_mask(w: int, h: int, inset: int, seed: int) -> Image.Image:
    """Прямокутник із нерівним краєм, ніби картину покладено пензлем на папір."""
    rnd = random.Random(seed)
    tex = _asset("collage_edge.jpg", "L")
    x, y = rnd.randrange(W - w), rnd.randrange(H - h)
    tex = tex.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(2.2))
    base = Image.new("L", (w, h), 0)
    ImageDraw.Draw(base).rectangle((inset, inset, w - inset - 1, h - inset - 1), fill=255)
    base = base.filter(ImageFilter.GaussianBlur(6))
    mixed = Image.blend(base, tex, 0.3)                        # 0.7·форма + 0.3·шум
    return mixed.point([max(0, min(255, round((v - 104) * 5))) for v in range(256)])


def _painted(data: bytes, w: int, h: int, seed: int, under: Image.Image) -> Image.Image:
    pic = ImageOps.fit(Image.open(BytesIO(data)).convert("RGB"), (w, h), Image.LANCZOS, centering=(0.5, 0.4))
    pic = ImageEnhance.Color(pic).enhance(0.88)
    pic = Image.blend(pic, Image.new("RGB", (w, h), PAPER), 0.07)
    pic = Image.blend(pic, ImageChops.multiply(pic, under), 0.9)    # фарба лежить на папері, а не поверх нього
    outer = _brush_mask(w, h, 7, seed)
    # пігмент збирається біля краю мазка
    rim = ImageChops.subtract(outer, outer.filter(ImageFilter.GaussianBlur(7))).point([min(150, v * 2) for v in range(256)])
    pic = Image.composite(ImageChops.multiply(pic, Image.new("RGB", (w, h), (112, 122, 160))), pic, rim)
    return Image.composite(pic, under, outer)


def _pencil_frame(layer: ImageDraw.ImageDraw, box: tuple[int, int, int, int], rnd: random.Random, scale: int):
    """Рамка від руки: лінії трохи тремтять і виходять за кути."""
    x0, y0, x1, y1 = box
    for ax, ay, bx, by in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
        length = math.hypot(bx - ax, by - ay)
        ux, uy = (bx - ax) / length, (by - ay) / length
        a, b = -rnd.uniform(3, 13), length + rnd.uniform(3, 13)
        tilt, phase = rnd.uniform(-1.6, 1.6), rnd.uniform(0, 6)
        pts = []
        for i in range(25):
            t = a + (b - a) * i / 24
            off = tilt * (t / length - 0.5) + 0.7 * math.sin(phase + t / 41) + rnd.uniform(-0.18, 0.18)
            pts.append(((ax + ux * t - uy * off) * scale, (ay + uy * t + ux * off) * scale))
        layer.line(pts, fill=rnd.randrange(165, 215), width=round(1.5 * scale), joint="curve")


def _grid(count: int) -> tuple[int, int]:
    cols = 1 if count <= 2 else 2 if count <= 6 else 3
    return cols, math.ceil(count / cols)


def build(pictures: list[tuple[str, bytes]], title: str, footer: str) -> bytes:
    """pictures — пари (назва місяця, зображення), від 1 до 12. Повертає JPEG."""
    im = _asset("collage_bg.jpg", "RGB").copy()
    cols, rows = _grid(len(pictures))
    cell_w = (W - 2 * MARGIN - GAP_X * (cols - 1)) // cols
    cell_h = min((GRID_BOTTOM - GRID_TOP - GAP_Y * (rows - 1)) // rows, round(cell_w * 1.25) + LABEL)
    pic_h = cell_h - LABEL

    scale = 2
    pencil = Image.new("L", (W * scale, H * scale), 0)
    pencil_draw = ImageDraw.Draw(pencil)
    rnd = random.Random(2027)
    spots = []
    for i, (label, data) in enumerate(pictures):
        row, col = divmod(i, cols)
        x, y = MARGIN + col * (cell_w + GAP_X), GRID_TOP + row * (cell_h + GAP_Y)
        under = im.crop((x, y, x + cell_w, y + pic_h))
        im.paste(_painted(data, cell_w, pic_h, i + 1, under), (x, y))
        _pencil_frame(pencil_draw, (x, y, x + cell_w, y + pic_h), rnd, scale)
        spots.append((x, y + pic_h, label))

    # олівець чіпляється за зерно паперу
    grain = _asset("collage_grain.jpg", "L").point([max(70, min(255, 330 - v)) for v in range(256)])
    pencil = ImageChops.multiply(pencil.resize((W, H), Image.LANCZOS), grain)
    im.paste(Image.new("RGB", (W, H), GRAPHITE), (0, 0), pencil)

    draw = ImageDraw.Draw(im)
    draw.text((MARGIN - 4, 350), title.translate(HOMOGLYPHS), font=_font(140), fill=INK, anchor="ls")
    small = _font(33)
    for x, y, label in spots:
        draw.text((x + 1, y + 34), label.translate(HOMOGLYPHS), font=small, fill=INK, anchor="ls")
    draw.text((MARGIN, FOOTER_Y), footer.translate(HOMOGLYPHS), font=small, fill=INK, anchor="ls")

    out = BytesIO()
    im.save(out, "JPEG", quality=94, subsampling=0)
    return out.getvalue()
