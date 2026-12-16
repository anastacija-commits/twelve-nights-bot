"""Малює акварельне тло й текстури для колажу (запускати вручну, бот цього не робить).

Потрібні numpy, scipy і Pillow: python tools/make_collage_assets.py
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.ndimage import gaussian_filter, zoom

W, H = 1080, 1920
OUT = Path(__file__).resolve().parent.parent / "assets"
rng = np.random.default_rng(1224)


def noise(scale: float, w: int = W, h: int = H) -> np.ndarray:
    """Плавний шум 0..1 із розміром плям приблизно scale пікселів."""
    small = rng.standard_normal((int(h / scale) + 4, int(w / scale) + 4))
    big = zoom(small, (h / (small.shape[0] - 1), w / (small.shape[1] - 1)), order=3)[:h, :w]
    big = np.pad(big, ((0, h - big.shape[0]), (0, w - big.shape[1])), mode="edge")
    return np.clip(big / 4.4 + 0.5, 0, 1)


def fbm(scale: float, octaves: int = 5, w: int = W, h: int = H) -> np.ndarray:
    total, amp, norm = np.zeros((h, w)), 1.0, 0.0
    for _ in range(octaves):
        total += amp * noise(max(scale, 1.6), w, h)
        norm += amp
        amp *= 0.55
        scale /= 2.1
    total /= norm
    return np.clip((total - 0.5) * 2.1 + 0.5, 0, 1)


def smooth(a: float, b: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def rim(mask: np.ndarray, width: float) -> np.ndarray:
    """Темніша облямівка по краю плями, де збирається пігмент."""
    return np.clip(mask - gaussian_filter(mask, width), 0, 1) * 2


yy, xx = np.mgrid[0:H, 0:W].astype(float)

# папір: зерно холодного пресування
tooth = gaussian_filter(rng.standard_normal((H, W)), 1.1) * 2.4 + gaussian_filter(rng.standard_normal((H, W)), 2.6) * 5
light = np.gradient(tooth)[0] + np.gradient(tooth)[1]
grain = np.clip(0.5 + tooth * 0.16, 0, 1)            # 1 — заглибини, куди осідає пігмент
paper = np.array([247, 246, 241]) / 255
paper = paper[None, None] * (1 - 0.016 * light[..., None] * 2.2) * (1 - 0.02 * fbm(500)[..., None])

# нічне небо: мокра заливка з рваним нижнім краєм
edge = 432 + (fbm(420) - 0.5) * 95 + (fbm(70) - 0.5) * 40
softness = 5 + 60 * smooth(0.5, 0.72, noise(230))
sky = 1 - smooth(0, 1, (yy - edge) / softness + 0.5)
depth = 0.95 + 0.75 * np.exp(-((yy - 60) / 300) ** 2) - 0.25 * smooth(250, 470, yy)
flow = fbm(330, 6)
bloom_field = fbm(190, 4)
blooms = np.exp(-((bloom_field - 0.62) / 0.012) ** 2) * 0.07 - smooth(0.60, 0.80, bloom_field) * 0.22
pigment = sky * depth * (0.70 + 0.72 * flow + blooms) + rim(sky, 7) * 0.5

# місяць: незафарбований папір
mx, my, mr = 846, 214, 92
dist = np.hypot(xx - mx, yy - my) + (fbm(60, 3) - 0.5) * 7
moon = 1 - smooth(mr - 2, mr + 2, dist)
halo = np.exp(-np.clip(dist - mr, 0, None) / 60)
pigment = pigment * (1 - 0.42 * halo) * (1 - moon)
pigment += np.exp(-((dist - mr - 3) / 2.6) ** 2) * 0.22 * sky
pigment += moon * (smooth(0.5, 0.8, fbm(75, 4)) * 0.17 + 0.02)

# карпатські пагорби внизу: від далеких і світлих до ближчих
for base, amp, strength, tree, seed in [(1752, 58, 0.17, 0, 1), (1792, 46, 0.27, 17, 2), (1836, 34, 0.46, 34, 3), (1890, 20, 0.85, 62, 4)]:
    r = np.random.default_rng(seed * 7)
    x = np.arange(W)
    ridge = base + amp * (np.sin(x / 190 + seed * 1.9) * 0.55 + np.sin(x / 83 + seed) * 0.25 + np.sin(x / 400 + seed * 3) * 0.6)
    ss = 3
    im = Image.new("L", (W * ss, H * ss), 0)
    d = ImageDraw.Draw(im)
    d.polygon([(0, H * ss)] + [(int(a) * ss, float(b) * ss) for a, b in zip(x, ridge)] + [(W * ss, H * ss)], fill=255)
    if tree:
        px = -10.0
        while px < W + 10:
            gy = ridge[int(np.clip(px, 0, W - 1))] + 5
            th = tree * r.uniform(0.45, 1.25)
            if r.random() < 0.82:
                tiers = max(4, int(th / 6))
                for k in range(tiers):                       # ялина з ярусів гілок
                    ty = gy - th + th * k / tiers
                    half = (0.7 + (k + 1) * th * 0.21 / tiers) * r.uniform(0.75, 1.2)
                    d.polygon([(px * ss, (ty - th * 0.07) * ss), ((px - half) * ss, (ty + th * 1.35 / tiers) * ss),
                               ((px + half * r.uniform(0.8, 1.15)) * ss, (ty + th * 1.35 / tiers) * ss)], fill=255)
            px += tree * r.uniform(0.16, 0.5)
    m = np.asarray(im.resize((W, H), Image.LANCZOS), float) / 255
    m = np.clip(gaussian_filter(m, 0.8 if tree > 20 else 1.8), 0, 1)
    below = np.clip(yy - ridge[None, :], -60, None)
    mist = np.exp(-np.clip(below, 0, None) / (75 + 15 * seed))     # донизу шар розчиняється в тумані
    pigment += m * strength * (0.25 + 0.75 * mist) * (0.6 + 0.8 * fbm(130, 5)) + rim(m, 3) * strength * 0.25

# кілька крапель із пензля
for _ in range(16):
    cx, cy, r0 = rng.uniform(20, W - 20), rng.uniform(440, 486), rng.uniform(1.0, 3.4)
    pigment += (1 - smooth(r0 - 0.8, r0 + 0.8, np.hypot(xx - cx, yy - cy))) * 0.4

pigment = np.clip(pigment, 0, None) * (0.80 + 0.40 * grain)         # грануляція
absorb = np.array([1.60, 1.18, 0.72])                                # індиго
img = paper * np.exp(-pigment[..., None] * absorb)

# зорі: бризки білої гуаші
for _ in range(95):
    cx, cy = rng.uniform(0, W), rng.uniform(0, 400)
    if np.hypot(cx - mx, cy - my) < mr + 26:
        continue
    r0 = rng.choice([0.8, 1.0, 1.3, 1.9], p=[0.4, 0.3, 0.2, 0.1])
    y0, y1, x0, x1 = int(max(cy - 6, 0)), int(cy + 7), int(max(cx - 6, 0)), int(min(cx + 7, W))
    s = (1 - smooth(r0 - 0.7, r0 + 0.9, np.hypot(xx[y0:y1, x0:x1] - cx, yy[y0:y1, x0:x1] - cy))) * rng.uniform(0.5, 0.95)
    img[y0:y1, x0:x1] = img[y0:y1, x0:x1] * (1 - s[..., None]) + paper[y0:y1, x0:x1] * s[..., None]

OUT.mkdir(exist_ok=True)
Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8)).save(OUT / "collage_bg.jpg", quality=95, subsampling=0)

# текстури: край мазка (повільний шум) і зерно паперу для картин та олівця
edge_tex = 0.55 * fbm(46, 4) + 0.45 * fbm(11, 3)
Image.fromarray((np.clip((edge_tex - 0.5) * 1.5 + 0.5, 0, 1) * 255).astype(np.uint8)).save(OUT / "collage_edge.jpg", quality=92)
Image.fromarray((grain * 255).astype(np.uint8)).save(OUT / "collage_grain.jpg", quality=92)
