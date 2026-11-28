"""Branded verse card for Morning Devotional Facebook posts (1080x1350, 4:5).

Styles use the WCR stage photo (stage_bg.jpg, words removed), faded so the text leads.
"""
from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

ASSETS = Path(__file__).with_name("fonts")
W, H = 1080, 1350
BG = (10, 12, 22)
INK = (244, 239, 230)
MUTED = (190, 186, 178)
AMBER = (242, 163, 58)
LINE = (90, 80, 70)
DEFAULT_STYLE = "stage"


def _font(name, size):
    return ImageFont.truetype(str(ASSETS / name), size)


def _wrap(draw, text, font, max_w):
    lines, cur = [], ""
    for w in text.split():
        t = f"{cur} {w}".strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def _cover(img, box):
    """Crop img (x0,y0,x1,y1) and scale to fill W x H."""
    return ImageOps.fit(img.crop(box), (W, H), Image.LANCZOS)


def _grain(img, amount=18, seed=7):
    rnd = random.Random(seed)
    noise = Image.effect_noise((W // 2, H // 2), 60).resize((W, H)).convert("L")
    noise = ImageEnhance.Contrast(noise).enhance(1.4)
    grain = Image.merge("RGB", (noise, noise, noise))
    return Image.blend(img, grain, amount / 255 * 1.6 if rnd else 0.1)


def _vignette(img, strength=0.75):
    mask = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(mask)
    d.ellipse([-W * 0.25, -H * 0.15, W * 1.25, H * 1.15], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(220))
    dark = Image.new("RGB", (W, H), (0, 0, 0))
    return Image.composite(img, Image.blend(img, dark, strength), mask)


def _fade(img, darkness, desat):
    img = ImageEnhance.Color(img).enhance(1 - desat)
    return Image.blend(img, Image.new("RGB", (W, H), (8, 8, 10)), darkness)


def _bottom_gradient(img, start=0.45, color=(8, 8, 10)):
    grad = Image.new("L", (1, H))
    for y in range(H):
        t = max(0.0, (y / H - start) / (1 - start))
        grad.putpixel((0, y), int(255 * min(1, t * 1.3)))
    grad = grad.resize((W, H))
    return Image.composite(Image.new("RGB", (W, H), color), img, grad)


def background(style: str):
    photo = Image.open(ASSETS / "stage_bg.jpg").convert("RGB")
    if style == "stage":          # lights and drums, faded
        img = _fade(_cover(photo, (360, 0, 808, 560)).filter(ImageFilter.GaussianBlur(2)), 0.62, 0.45)
        img = _vignette(img, 0.6)
    elif style == "brick":        # brick wall, warm and gritty
        img = _fade(_cover(photo, (0, 0, 448, 560)).filter(ImageFilter.GaussianBlur(1.5)), 0.66, 0.30)
        img = _vignette(img, 0.7)
    elif style == "haze":         # whole stage, soft blur, very faded
        img = _fade(_cover(photo, (150, 0, 598, 560)).filter(ImageFilter.GaussianBlur(14)), 0.58, 0.55)
    elif style == "spotlight":    # lights in the top half, fading to black for the text
        img = _fade(_cover(photo, (430, 0, 830, 500)), 0.45, 0.40)
        img = _bottom_gradient(img, 0.25)
    else:
        raise ValueError(style)
    return _grain(img)


def render(title: str, reference: str, number: int, out: Path, style: str = DEFAULT_STYLE) -> Path:
    img = background(style)
    d = ImageDraw.Draw(img)
    margin, max_w = 110, W - 220
    top = 560 if style == "spotlight" else 170

    eyebrow = _font("oswald-latin-500-normal.woff", 34)
    d.text((margin, top), f"MORNING DEVOTIONAL  ·  #{number}", font=eyebrow, fill=AMBER)
    d.line([margin, top + 60, margin + 120, top + 60], fill=AMBER, width=4)

    size = 112 if style != "spotlight" else 96
    while True:
        tf = _font("oswald-latin-600-normal.woff", size)
        lines = _wrap(d, title.upper(), tf, max_w)
        if len(lines) <= (5 if style != "spotlight" else 4) or size <= 60:
            break
        size -= 8
    y, step = top + 130, int(size * 1.1)
    for ln in lines:
        d.text((margin + 3, y + 4), ln, font=tf, fill=(0, 0, 0))   # soft drop shadow
        d.text((margin, y), ln, font=tf, fill=INK)
        y += step
    d.text((margin, y + 36), reference, font=_font("source-serif-4-latin-400-italic.woff", 54), fill=MUTED)

    d.line([margin, H - 230, W - margin, H - 230], fill=LINE, width=2)
    r, gap = 34, 34 * 2 + 14
    lf = _font("oswald-latin-600-normal.woff", 34)
    for i, ch in enumerate("WCR"):
        x = margin + r + i * gap
        d.ellipse([x - r, H - 140 - r, x + r, H - 140 + r], outline=INK, width=3)
        d.text((x, H - 139), ch, font=lf, fill=INK, anchor="mm")
    d.text((margin + 2 * gap + 2 * r + 36, H - 140), "WEST COAST REVIVAL",
           font=_font("oswald-latin-500-normal.woff", 40), fill=INK, anchor="lm")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "JPEG", quality=92)
    return out
