"""Колаж «Мій 2027»: вертикальна картинка 1080×1920 для сторіс в Instagram."""

import math
import random
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

W, H = 1080, 1920
MARGIN = 64
GAP = 26
LABEL = 50                  # місце під назву місяця
GRID_TOP, GRID_BOTTOM = 432, 1596   # згори й знизу Instagram накриває сторіс своїми кнопками
NIGHT_TOP, NIGHT_BOTTOM = (13, 17, 43), (45, 34, 74)
GOLD, CREAM = (232, 205, 150), (244, 238, 226)
FONT_PATH = Path(__file__).with_name("fonts") / "EBGaramond.ttf"


def _font(size: int, weight: int = 500) -> ImageFont.FreeTypeFont:
    font = ImageFont.truetype(str(FONT_PATH), size)
    font.set_variation_by_axes([weight])
    return font


def make_thumb(data: bytes, size: int = 1000) -> bytes:
    """Зменшує картину, щоб тримати її в пам'яті для наступних колажів."""
    im = ImageOps.exif_transpose(Image.open(BytesIO(data))).convert("RGB")
    im.thumbnail((size, size), Image.LANCZOS)
    out = BytesIO()
    im.save(out, "JPEG", quality=90)
    return out.getvalue()


def _background() -> Image.Image:
    column = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        column.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(NIGHT_TOP, NIGHT_BOTTOM)))
    im = column.resize((W, H))
    draw = ImageDraw.Draw(im, "RGBA")
    rnd = random.Random(12)
    for _ in range(260):
        x, y = rnd.randrange(W), rnd.randrange(H)
        r = rnd.choice((1, 1, 1, 2, 2, 3))
        if MARGIN - 10 < x < W - MARGIN + 10 and 230 < y < 1690:
            continue    # не сиплемо зорі на текст і картини
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 246, 220, rnd.randrange(50, 170)))
    return im


def _grid(count: int) -> tuple[int, int]:
    cols = 1 if count <= 2 else 2 if count <= 6 else 3
    return cols, math.ceil(count / cols)


def build(pictures: list[tuple[str, bytes]], title: str, subtitle: str, footer: str) -> bytes:
    """pictures — пари (назва місяця, зображення), від 1 до 12. Повертає JPEG."""
    im = _background()
    draw = ImageDraw.Draw(im)
    draw.text((W / 2, 294), title, font=_font(112, 500), fill=GOLD, anchor="mm")
    draw.text((W / 2, 374), subtitle, font=_font(38, 400), fill=CREAM, anchor="mm")

    cols, rows = _grid(len(pictures))
    cell_w = (W - 2 * MARGIN - GAP * (cols - 1)) // cols
    cell_h = min((GRID_BOTTOM - GRID_TOP - GAP // 2 * (rows - 1)) // rows, round(cell_w * 1.3) + LABEL)
    pic_h = cell_h - LABEL
    grid_h = cell_h * rows + GAP // 2 * (rows - 1)
    top = GRID_TOP + (GRID_BOTTOM - GRID_TOP - grid_h) // 2
    font = _font(34 if cols == 3 else 40, 500)
    mask = Image.new("L", (cell_w * 2, pic_h * 2), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, cell_w * 2 - 1, pic_h * 2 - 1), radius=24, fill=255)
    mask = mask.resize((cell_w, pic_h), Image.LANCZOS)

    for i, (label, data) in enumerate(pictures):
        row, col = divmod(i, cols)
        in_row = min(cols, len(pictures) - row * cols)      # неповний останній ряд — по центру
        left = (W - in_row * cell_w - GAP * (in_row - 1)) // 2
        x = left + col * (cell_w + GAP)
        y = top + row * (cell_h + GAP // 2)
        pic = Image.open(BytesIO(data)).convert("RGB")
        pic = ImageOps.fit(pic, (cell_w, pic_h), Image.LANCZOS, centering=(0.5, 0.4))
        im.paste(pic, (x, y), mask)
        draw.text((x + cell_w / 2, y + pic_h + LABEL / 2 - 2), label, font=font, fill=CREAM, anchor="mm")

    draw.text((W / 2, 1650), footer, font=_font(38, 500), fill=GOLD, anchor="mm")
    out = BytesIO()
    im.save(out, "JPEG", quality=93)
    return out.getvalue()
