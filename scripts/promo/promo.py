"""Proven - motion-graphics launch video (no voiceover; ElevenLabs Music soundtrack).

    .venv/bin/python scripts/promo/music.py music_v2_5                         # once: data/promo/music.mp3
    .venv/bin/python scripts/promo/promo.py --stills 3,8,15,30,44,54,63,66,74,77,81,84,90
    .venv/bin/python scripts/promo/promo.py                                    # -> data/promo/proven_promo.mp4

Pillow frames piped to ffmpeg. Every number shown is a real, Lean-verified figure from Helen Carter's records.
Style: near-white with a soft blue glow, one royal-blue accent, deep-blue and navy beat frames, frosted cards,
kinetic letter reveals, gentle camera drift, film grain and vignette.
"""
from __future__ import annotations

import argparse
import math
import random
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "promo"
W, H, FPS = 1920, 1080, 25
DURATION = 92.0

# ----------------------------------------------------------------------------- design tokens
BG = (247, 248, 251)
INK = (17, 20, 28)
MUTED = (110, 118, 135)
FAINT = (197, 202, 214)
BORDER = (227, 231, 240)
CARD = (255, 255, 255)
ACCENT = (47, 91, 211)
ACCENT_SOFT = (231, 237, 252)
DEEP = (46, 76, 158)
NAVY = (7, 11, 22)
SLATE = (150, 160, 180)
RED = (214, 64, 64)
RED_SOFT = (252, 233, 233)
WHITE = (255, 255, 255)
WA_HEAD = (11, 110, 98)
WA_BG = (236, 229, 221)
WA_OUT = (217, 253, 211)

FONT = "/usr/share/fonts/inter/Inter.ttc"
FACES = {"reg": 0, "med": 10, "semi": 12, "bold": 14, "dmed": 28, "dsemi": 30, "dbold": 32, "dreg": 20}


@lru_cache(maxsize=None)
def font(face: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size, index=FACES[face])


# ----------------------------------------------------------------------------- easing


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def prog(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def back_out(x, s=1.6):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    return 1 + (s + 1) * (x - 1) ** 3 + s * (x - 1) ** 2


def lerp(a, b, x):
    return a + (b - a) * x


# ----------------------------------------------------------------------------- sprites (cached)

_cache: dict = {}
OFF = 4


def with_alpha(key, spr, a):
    a = round(clamp(a) * 24) / 24
    if a >= 1:
        return spr
    k = ("A", key, a)
    if k not in _cache:
        s = spr.copy()
        s.putalpha(s.getchannel("A").point(lambda v: int(v * a)))
        _cache[k] = s
    return _cache[k]


def scaled(key, spr, sc):
    sc = round(sc * 40) / 40
    if abs(sc - 1) < 1e-6:
        return spr
    k = ("S", key, sc)
    if k not in _cache:
        _cache[k] = spr.resize((max(1, int(spr.width * sc)), max(1, int(spr.height * sc))), Image.LANCZOS)
    return _cache[k]


def text_sprite(s, face, size, color=INK):
    key = f"t|{s}|{face}|{size}|{color}"
    if key not in _cache:
        f = font(face, size)
        x0, y0, x1, y1 = f.getbbox(s)
        asc, desc = f.getmetrics()
        img = Image.new("RGBA", (int(max(x1, f.getlength(s))) + 2 * OFF + max(0, -x0), asc + desc + 2 * OFF), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((OFF + max(0, -x0), OFF), s, font=f, fill=color + (255,))
        _cache[key] = img
    return key, _cache[key]


def rrect_sprite(w, h, r, fill, shadow=0.0, border=None):
    """Anti-aliased rounded rect (2x supersampled), 1px border, optional big soft shadow. Returns (key, img, margin)."""
    key = f"r|{w}|{h}|{r}|{fill}|{shadow}|{border}"
    m = 60 if shadow else 0
    if key not in _cache:
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        if shadow:
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((m + 6, m + 18, m + w - 6, m + h + 14), r, fill=(30, 45, 90, int(255 * shadow)))
            img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(26)))
        big = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        fc = fill + (255,) if len(fill) == 3 else fill
        if border:
            d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=border + (255,) if len(border) == 3 else border)
            d.rounded_rectangle((2, 2, w * 2 - 3, h * 2 - 3), max(1, r * 2 - 2), fill=fc)
        else:
            d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=fc)
        img.alpha_composite(big.resize((w, h), Image.LANCZOS), (m, m))
        _cache[key] = img
    return key, _cache[key], m


def circle_sprite(d, fill):
    key = f"c|{d}|{fill}"
    if key not in _cache:
        big = Image.new("RGBA", (d * 4, d * 4), (0, 0, 0, 0))
        ImageDraw.Draw(big).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=fill + (255,) if len(fill) == 3 else fill)
        _cache[key] = big.resize((d, d), Image.LANCZOS)
    return key, _cache[key]


def check_sprite(d, fill=ACCENT, tick=WHITE):
    key = f"chk|{d}|{fill}|{tick}"
    if key not in _cache:
        S = d * 4
        big = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        g = ImageDraw.Draw(big)
        g.ellipse((0, 0, S - 1, S - 1), fill=fill + (255,))
        g.line([(S * 0.28, S * 0.52), (S * 0.44, S * 0.68), (S * 0.73, S * 0.35)], fill=tick + (255,), width=int(S * 0.1), joint="curve")
        _cache[key] = big.resize((d, d), Image.LANCZOS)
    return key, _cache[key]


@lru_cache(maxsize=None)
def glow_sprite(d, color, strength):
    img = Image.new("RGBA", (d, d), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse((d * 0.2, d * 0.2, d * 0.8, d * 0.8), fill=color + (strength,))
    return img.filter(ImageFilter.GaussianBlur(d * 0.12))


def paste(canvas, spr, x, y):
    x, y = int(round(x)), int(round(y))
    sx, sy = max(0, -x), max(0, -y)
    ex, ey = min(spr.width, canvas.width - x), min(spr.height, canvas.height - y)
    if ex <= sx or ey <= sy:
        return
    part = spr if (sx, sy, ex, ey) == (0, 0, spr.width, spr.height) else spr.crop((sx, sy, ex, ey))
    canvas.alpha_composite(part, (x + sx, y + sy))


def put(canvas, key, spr, x, y, alpha=1.0, scale=1.0, anchor="tl"):
    if alpha <= 0.01:
        return
    if scale != 1.0:
        spr = scaled(key, spr, scale)
        key = f"{key}@{round(scale * 40) / 40}"
    spr = with_alpha(key, spr, alpha)
    w, h = spr.size
    if anchor[0] == "c":
        x -= w / 2
    elif anchor[0] == "r":
        x -= w
    if anchor[1] == "c":
        y -= h / 2
    elif anchor[1] == "b":
        y -= h
    paste(canvas, spr, x, y)


def text(c, s, x, y, face="med", size=40, color=INK, alpha=1.0, anchor="tl", scale=1.0):
    k, spr = text_sprite(s, face, size, color)
    if anchor == "tl":
        put(c, k, spr, x - OFF, y - OFF, alpha, scale)
    else:
        put(c, k, spr, x, y, alpha, scale, anchor)
    return spr.size


def tracked_width(s, face, size, track):
    f = font(face, size)
    return sum(f.getlength(ch) for ch in s) + size * track * max(0, len(s) - 1)


def kinetic(c, s, x, y, face, size, color, t, start, anchor="l", track=0.015, per=0.018, dur=0.45, a=1.0, rise=0.35):
    """Letters fade and slide in one after another (generous tracking)."""
    f = font(face, size)
    tr = size * track
    x0 = x - tracked_width(s, face, size, track) / 2 if anchor == "c" else x
    cx = x0
    for i, ch in enumerate(s):
        p = ease_out(prog(t, start + i * per, start + i * per + dur))
        if ch != " " and p > 0:
            text(c, ch, cx, y + (1 - p) * size * rise, face, size, color, p * a)
        cx += f.getlength(ch) + tr


def card(c, x, y, w, h, r=20, fill=CARD, shadow=0.12, border=BORDER, alpha=1.0, scale=1.0):
    k, spr, m = rrect_sprite(int(w), int(h), r, fill, shadow, border)
    if scale != 1.0:
        put(c, k, spr, x + w / 2, y + h / 2, alpha, scale, "cc")
    else:
        put(c, k, spr, x - m, y - m, alpha)


def pill(c, s, x, y, fill, color, size=30, face="semi", alpha=1.0, scale=1.0, pad=24, h=None, anchor="tl", border=None, check=False):
    k, ts = text_sprite(s, face, size, color)
    hh = h or int(size * 1.9)
    cw = int(size * 0.95) if check else 0
    ww = ts.width - 2 * OFF + pad * 2 + (cw + 10 if check else 0)
    if anchor == "cc":
        x, y = x - ww / 2, y - hh / 2
    elif anchor == "tr":
        x -= ww
    card(c, x, y, ww, hh, hh // 2, fill, 0, border, alpha, scale)
    if scale == 1.0:
        tx = x + pad
        if check:
            ck, cs = check_sprite(cw, ACCENT if fill != ACCENT else WHITE, WHITE if fill != ACCENT else ACCENT)
            put(c, ck, cs, tx, y + (hh - cw) / 2, alpha)
            tx += cw + 10
        put(c, k, ts, tx - OFF, y + hh / 2, alpha, 1.0, "lc")
    else:
        put(c, k, ts, x + ww / 2, y + hh / 2, alpha, scale, "cc")
    return ww, hh


def wrap(s, face, size, maxw):
    f = font(face, size)
    out, cur = [], ""
    for w_ in s.split():
        t = (cur + " " + w_).strip()
        if f.getlength(t) <= maxw or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w_
    return out + ([cur] if cur else [])


# ----------------------------------------------------------------------------- backgrounds and post


@lru_cache(maxsize=1)
def _curves():
    img = Image.new("RGBA", (W + 600, H + 400), (0, 0, 0, 0))
    g = ImageDraw.Draw(img)
    for k in range(7):
        pts = []
        for i in range(0, img.width + 1, 12):
            y = img.height * (0.25 + 0.08 * k) + 140 * math.sin(i / (420 + 60 * k) + k * 0.9) + 60 * math.sin(i / 170 + k)
            pts.append((i, y))
        g.line(pts, fill=(60, 110, 240, 150 - k * 12), width=2)
    glow = img.filter(ImageFilter.GaussianBlur(10))
    return Image.alpha_composite(glow, img)


@lru_cache(maxsize=32)
def _bg_light(fx, fy, strength):
    c = Image.new("RGBA", (W, H), BG + (255,))
    paste(c, glow_sprite(1500, ACCENT, strength), fx - 750, fy - 750)
    return c


def bg_light(t, fx=W / 2, fy=H / 2, strength=70):
    return _bg_light(int(fx), int(fy), strength).copy()


def bg_deep(t):
    c = Image.new("RGBA", (W, H), DEEP + (255,))
    paste(c, glow_sprite(1600, (110, 150, 255), 90), W / 2 - 800 + 40 * math.sin(t * 0.3), H / 2 - 900)
    return c


def bg_navy(t):
    c = Image.new("RGBA", (W, H), NAVY + (255,))
    cv = _curves()
    ox = int(300 + 220 * math.sin(t * 0.12))
    paste(c, cv.crop((ox, 120, ox + W, 120 + H)), 0, 0)
    paste(c, glow_sprite(1400, ACCENT, 60), W - 1100, -500)
    return c


@lru_cache(maxsize=1)
def _vignette():
    g = Image.radial_gradient("L").resize((W, H), Image.BILINEAR)
    a = g.point(lambda v: int(min(255, (v / 255) ** 2.6 * 42)))
    v = Image.new("RGBA", (W, H), (10, 14, 28, 0))
    v.putalpha(a)
    return v


@lru_cache(maxsize=1)
def _grain():
    out = []
    for i in range(8):
        n = Image.effect_noise((W, H), 70).convert("L")
        layer = Image.merge("RGBA", (n, n, n, Image.new("L", (W, H), 6)))
        out.append(layer)
    return out


@lru_cache(maxsize=1)
def _overlays():
    return [Image.alpha_composite(_vignette(), g) for g in _grain()]


@lru_cache(maxsize=1)
def _lut():
    r = [int(4 + v * 0.982) for v in range(256)]
    g = [int(5 + v * 0.981) for v in range(256)]
    b = [int(8 + v * 0.975) for v in range(256)]
    return r + g + b


def post(img, t, i_frame):
    z = 1.018 + 0.012 * math.sin(2 * math.pi * t / 16)
    cw, ch = W / z, H / z
    cx, cy = W / 2 + 14 * math.sin(t * 0.21), H / 2 + 9 * math.cos(t * 0.17)
    cx, cy = clamp(cx, cw / 2, W - cw / 2), clamp(cy, ch / 2, H - ch / 2)
    img = img.resize((W, H), Image.BILINEAR, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))
    img.alpha_composite(_overlays()[i_frame % 8])
    return img.convert("RGB").point(_lut())


# ----------------------------------------------------------------------------- shared pieces


def chrome(c, label, idx, dark=False):
    col = WHITE if dark else INK
    text(c, "Proven", 80, 52, "dsemi", 38, col)
    k, dot = circle_sprite(11, ACCENT if not dark else (120, 160, 255))
    put(c, k, dot, 80 + font("dsemi", 38).getlength("Proven") + 8, 80)
    if label:
        text(c, f"{idx:02d}   {label.upper()}", W - 80, 60, "semi", 24, (170, 180, 205) if dark else MUTED, 1.0, "rt")


def wa_bubble(msg, out, maxw, size=27, header="", badge="", attach=None):
    key = f"wa|{msg}|{out}|{maxw}|{size}|{header}|{badge}|{attach}"
    if key in _cache:
        return key, _cache[key]
    lines = wrap(msg, "reg", size, maxw - 40)
    f = font("reg", size)
    lh = int(size * 1.32)
    tw = max(f.getlength(l) for l in lines)
    hh = int(size * 1.3) if header else 0
    if header:
        tw = max(tw, font("bold", size - 4).getlength(header))
    bh = int(size * 1.5) if badge else 0
    if badge:
        tw = max(tw, font("semi", size - 6).getlength(badge) + 40)
    ah = 0
    if attach:
        tw = max(tw, len(attach) * 86)
        ah = 74
    bw_, bh_ = int(tw + 40), int(len(lines) * lh + 28 + hh + bh + ah)
    k, base, m = rrect_sprite(bw_, bh_, 18, WA_OUT if out else CARD, 0.05, None)
    img = base.copy()
    d = ImageDraw.Draw(img)
    y = m + 14
    if header:
        d.text((m + 20, y), header, font=font("bold", size - 4), fill=WA_HEAD + (255,))
        y += hh
    for l in lines:
        d.text((m + 20, y), l, font=f, fill=INK + (255,))
        y += lh
    if badge:
        ck, cs = check_sprite(size - 4)
        img.alpha_composite(cs, (m + 20, y + 6))
        d.text((m + 20 + size + 2, y + 4), badge, font=font("semi", size - 6), fill=ACCENT + (255,))
        y += bh
    if attach:
        for j, (tag, col) in enumerate(attach):
            tk, tile, _ = rrect_sprite(76, 60, 12, col)
            img.alpha_composite(tile, (m + 20 + j * 86, y + 4))
            d.text((m + 20 + j * 86 + 38, y + 34), tag, font=font("bold", 20), fill=WHITE + (255,), anchor="mm")
    _cache[key] = img
    return key, img


def typing_bubble(t):
    k, base, m = rrect_sprite(110, 56, 18, CARD, 0.05, None)
    img = base.copy()
    for i in range(3):
        ph = (t * 3.2 - i * 0.35) % 1.0
        r = 6 + 3 * max(0, math.sin(ph * math.pi))
        cx, cy = m + 30 + i * 25, m + 28
        ImageDraw.Draw(img).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(150, 156, 166, 255))
    return img


def draw_phone_chat(c, x, y, w, h, t, script, alpha=1.0, title="Keane & Keith", subtitle="online"):
    k, fr, m = rrect_sprite(w, h, 58, (18, 18, 22), 0.25, None)
    put(c, k, fr, x - m, y - m, alpha)
    sw, sh = w - 28, h - 28
    screen = Image.new("RGBA", (sw, sh), WA_BG + (255,))
    items = []
    for (at, kind, payload) in script:
        if t < at:
            continue
        if kind == "typing":
            if t < payload:
                items.append(("typing", typing_bubble(t), False, at))
            continue
        bk, bspr = wa_bubble(**payload, out=kind == "msg_out", maxw=int(sw * 0.82))
        items.append((bk, bspr, kind == "msg_out", at))
    yb = sh - 20
    for bk, spr, out, at in reversed(items):
        p = ease_out(prog(t, at, at + 0.35))
        m_ = 60 if bk != "typing" else 0
        bx = (sw - spr.width + m_ - 18) if out else (18 - m_)
        by = yb - spr.height + m_ + (1 - p) * 30
        paste(screen, spr if bk == "typing" else with_alpha(bk, spr, p), bx, by)
        yb -= spr.height - 2 * m_ + 14
        if yb < 120:
            break
    g = ImageDraw.Draw(screen)
    g.rectangle((0, 0, sw, 112), fill=WA_HEAD + (255,))
    ka, av = circle_sprite(56, WHITE)
    paste(screen, av, 28, 40)
    kk, lg = text_sprite("KK", "bold", 22, WA_HEAD)
    paste(screen, lg, 56 - lg.width // 2, 68 - lg.height // 2)
    _, ts = text_sprite(title, "semi", 28, WHITE)
    paste(screen, ts, 100 - OFF, 40 - OFF)
    _, ss = text_sprite(subtitle, "reg", 22, (214, 240, 235))
    paste(screen, ss, 100 - OFF, 76 - OFF)
    screen.putalpha(rrect_sprite(sw, sh, 46, WHITE)[1].getchannel("A"))
    if alpha < 1:
        screen.putalpha(screen.getchannel("A").point(lambda v: int(v * alpha)))
    paste(c, screen, x + 14, y + 14)


# ----------------------------------------------------------------------------- scenes
# fn(t_local) -> RGBA image (full frame, opaque)


def s_cold(t):
    c = bg_light(t, W / 2, H / 2 - 40, 60)
    kinetic(c, "It's 2048.", W / 2, 300, "dsemi", 150, ACCENT, t, 0.2, "c", per=0.05)
    p = ease_out(prog(t, 1.7, 2.3))
    n = int(lerp(60, 600, ease_in_out(prog(t, 1.9, 2.9))))
    text(c, f"Keane & Keith look after {n} clients.", W / 2, 560 + (1 - p) * 30, "dmed", 66, INK, p, "ct")
    kinetic(c, "Their agents do the work overnight.", W / 2, 680, "dmed", 66, MUTED, t, 3.0, "c", per=0.02)
    return c


MSG_SCRIPT = [
    (0.8, "msg_out", {"msg": "Can you sort my tax for this year?"}),
    (1.6, "typing", 2.5),
    (2.5, "msg_in", {"msg": "Done - here's the answer, the spreadsheet and the proof.", "attach": (("XLSX", (33, 140, 80)), ("PPTX", (210, 90, 40)), ("PDF", RED))}),
]


def s_message(t):
    c = bg_light(t, 640, 520, 70)
    kinetic(c, "Everything happens", 160, 230, "dsemi", 92, INK, t, 0.1)
    kinetic(c, "in a message.", 160, 336, "dsemi", 92, ACCENT, t, 0.45)
    lines = ["It lives in your messages.", "Nothing to install. No new subscriptions.",
             "Banking, filing, analysis, Excel, PowerPoint - handled."]
    for i, ln in enumerate(lines):
        st = 1.6 + i * 0.75
        p = ease_out(prog(t, st, st + 0.5))
        ck, cs = check_sprite(36)
        put(c, ck, cs, 160, 520 + i * 84 + (1 - p) * 16, p)
        text(c, ln, 214, 518 + i * 84 + (1 - p) * 16, "med", 40, INK, p)
    pa = ease_out(prog(t, 0.0, 0.8))
    draw_phone_chat(c, 1250, 120 + (1 - pa) * 80, 460, 840, t, MSG_SCRIPT, pa)
    return c


def s_brief(t):
    c = bg_deep(t)
    chrome(c, "The brief", 3, dark=True)
    text(c, "ALFRD HACKATHON  ·  ALFRD × COGNITION", 160, 200, "semi", 30, (190, 205, 255), ease_out(prog(t, 0.1, 0.6)))
    kinetic(c, "Agents in the Middle", 156, 250, "dsemi", 124, WHITE, t, 0.3, per=0.03)
    x = 160
    for i, (s, lead) in enumerate([("Advise", True), ("Close", False), ("Chase", False)]):
        at = 1.6 + i * 0.18
        p = back_out(prog(t, at, at + 0.5))
        if p <= 0:
            continue
        ww, hh = pill(c, s, x, 470, WHITE if lead else DEEP, ACCENT if lead else WHITE, 44, "semi", clamp(p * 2), 1.0, 40,
                      88, border=None if lead else (150, 175, 240))
        if lead:
            text(c, "our lead route", x + ww / 2, 576, "med", 28, (200, 215, 255), ease_out(prog(t, 2.3, 2.8)), "ct")
        x += ww + 26
    text(c, "Synthetic Keane & Keith pack, revealed at 10:00:", 160, 720, "med", 34, (200, 215, 255), ease_out(prog(t, 2.6, 3.1)))
    text(c, "bank exports · statements · invoices · chats · voice notes", 160, 772, "reg", 32, (200, 215, 255), ease_out(prog(t, 2.8, 3.3)))
    p = ease_out(prog(t, 3.2, 4.0))
    cx = lerp(W + 40, 1080, p)
    card(c, cx, 660, 720, 280, 24, CARD, 0.25, BORDER, p)
    kc, av = circle_sprite(116, ACCENT_SOFT)
    put(c, kc, av, cx + 44, 700, p)
    text(c, "HC", cx + 102, 758, "semi", 44, ACCENT, p, "cc")
    text(c, "Client: Helen Carter", cx + 190, 700, "semi", 42, INK, p)
    text(c, "Landlord · 3 flats", cx + 190, 760, "reg", 32, MUTED, p)
    pill(c, "Making Tax Digital from April 2026", cx + 44, 846, ACCENT_SOFT, ACCENT, 28, "semi", p)
    return c


FILES = [("PDF", "Hartwell bank PDFs", RED), ("PDF", "Hollybush agent statements", RED), ("PDF", "Mortgage printouts", RED),
         ("PDF", "Invoices", RED), ("CHAT", "WhatsApp", (33, 140, 80)), ("AUDIO", "Voice notes", ACCENT),
         ("NEW", "A late statement in this-week/", DEEP)]


def file_card(i):
    tag, name, col = FILES[i]
    key = f"file|{i}"
    if key not in _cache:
        k, base, m = rrect_sprite(660, 100, 18, CARD, 0.10, BORDER)
        img = base.copy()
        tk, tile, _ = rrect_sprite(84, 64, 12, col)
        img.alpha_composite(tile, (m + 18, m + 18))
        d = ImageDraw.Draw(img)
        d.text((m + 60, m + 50), tag, font=font("bold", 22 if len(tag) > 3 else 26), fill=WHITE + (255,), anchor="mm")
        d.text((m + 126, m + 50), name, font=font("semi", 34), fill=INK + (255,), anchor="lm")
        _cache[key] = img
    return key, _cache[key]


def s_mess(t):
    c = bg_light(t, 1400, 540, 55)
    chrome(c, "The mess", 4)
    kinetic(c, "Real files.", 160, 330, "dsemi", 108, INK, t, 0.1)
    kinetic(c, "Real mess.", 160, 456, "dsemi", 108, ACCENT, t, 0.5)
    text(c, "As they arrived - nothing tidied by hand.", 160, 640, "med", 36, MUTED, ease_out(prog(t, 1.0, 1.5)))
    rnd = random.Random(7)
    for i in range(len(FILES)):
        at = 0.4 + i * 0.42
        p = ease_out(prog(t, at, at + 0.7))
        ang0 = rnd.uniform(-1, 1)
        sx, sy = rnd.choice([(W + 300, rnd.uniform(0, H)), (rnd.uniform(900, W), -200), (rnd.uniform(900, W), H + 200)])
        if p <= 0:
            continue
        tx, ty = 1080 + (i % 2) * 36, 150 + i * 116
        k, spr = file_card(i)
        rot = round(lerp(ang0 * 14, ang0 * 2.5, p))
        if rot:
            rk = f"{k}|rot{rot}"
            if rk not in _cache:
                _cache[rk] = spr.rotate(rot, resample=Image.BICUBIC, expand=True)
            k, spr = rk, _cache[rk]
        put(c, k, spr, lerp(sx, tx, p) - 60, lerp(sy, ty, p) - 60, clamp(p * 1.5))
    return c


STAGES = ["Ingest", "Integrity", "Classify", "Conserve", "Reconcile", "Compute", "Review", "Deliver"]
STAGE_NOTE = ["26 files pinned by hash", "every balance continues (Lean)", "92 / 92 lines, a named rule each",
              "no penny lost or counted twice (Lean)", "payouts = bank (Lean)", "Close + Advise figures (Lean)",
              "judgement calls go to Fiona", "the figure gate"]


def s_pipeline(t):
    c = bg_light(t, 560, 560, 75)
    chrome(c, "The pipeline", 5)
    kinetic(c, "Proven reads it all -", 160, 150, "dsemi", 64, INK, t, 0.05, per=0.012)
    kinetic(c, "and proves every number.", 160, 228, "dsemi", 64, ACCENT, t, 0.35, per=0.012)
    pos = clamp((t - 1.6) / 1.15, 0, 7)  # current stage index (float)
    pos = math.floor(pos) + ease_in_out(pos - math.floor(pos)) if pos < 7 else 7
    cy = 660
    for i, s in enumerate(STAGES):
        dist = i - pos
        if abs(dist) > 2.3:
            continue
        y = cy + dist * 140
        cur = 1 - clamp(abs(dist))
        a = clamp(1 - abs(dist) / 2.4) * ease_out(prog(t, 0.6, 1.2))
        size = int(lerp(52, 84, cur))
        col = tuple(int(lerp(f, i_, cur)) for f, i_ in zip(FAINT, INK))
        text(c, s, 210, y, "dsemi" if cur > 0.5 else "dmed", size, col, a, "lc")
        text(c, f"{i + 1:02d}", 160, y, "semi", 26, ACCENT if cur > 0.5 else FAINT, a, "lc")
        if cur > 0.6:
            text(c, STAGE_NOTE[i], 214, y + 56, "med", 28, MUTED, a * (cur - 0.6) / 0.4)
    # right: proof card
    pc = ease_out(prog(t, 1.0, 1.6))
    x, y = 1000, 360
    card(c, x, y + (1 - pc) * 30, 760, 470, 24, CARD, 0.14, BORDER, pc)
    text(c, "Lean 4 kernel", x + 48, y + 44 + (1 - pc) * 30, "semi", 30, MUTED, pc)
    n = int(round(67 * ease_in_out(prog(t, 1.8, 10.6))))
    text(c, f"{n} / 67", x + 48, y + 92 + (1 - pc) * 30, "dsemi", 128, ACCENT if n == 67 else INK, pc)
    text(c, "claims proved", x + 52, y + 252 + (1 - pc) * 30, "med", 36, INK, pc)
    for j, s in enumerate(["Read", "Proved", "Approved"]):
        at = 3.0 + j * 3.0
        p = back_out(prog(t, at, at + 0.45))
        if p > 0:
            pill(c, s, x + 48 + j * 228, y + 340, ACCENT_SOFT, ACCENT, 30, "semi", clamp(p * 2), 1.0, 20, 62, check=True)
    text(c, "No £ figure reaches a person without a certificate.", 160, 960, "med", 34, MUTED, ease_out(prog(t, 10.4, 11.0)))
    return c


ADVISE_SCRIPT = [
    (0.6, "msg_out", {"msg": "Quick one, how much should I put aside for tax this year?"}),
    (1.6, "typing", 2.6),
    (2.6, "msg_in", {"msg": "Give me a sec - Fiona is checking it."}),
    (4.4, "msg_in", {"msg": "Approve the answer for Helen? Reply YES 7F2K9A", "header": "For Fiona (accountant)"}),
    (6.6, "msg_out", {"msg": "YES 7F2K9A"}),
    (7.4, "typing", 8.6),
    (8.6, "msg_in", {"msg": "Put aside £6,979.11 by 31 January - about £3,489.56 a month.", "badge": "12/12 proved"}),
]


def s_advise(t):
    c = bg_light(t, 1400, 540, 70)
    chrome(c, "Advise", 6)
    pill(c, "ADVISE", 160, 190, ACCENT, WHITE, 28, "semi", ease_out(prog(t, 0.1, 0.5)))
    kinetic(c, "Helen asks", 160, 280, "dsemi", 100, INK, t, 0.2)
    kinetic(c, "on WhatsApp.", 160, 392, "dsemi", 100, ACCENT, t, 0.5)
    for i, (s, at) in enumerate([("Reads her statements, bank and invoices", 1.2), ("Fiona approves - once", 4.6),
                                 ("Helen gets a proved answer", 8.8)]):
        p = ease_out(prog(t, at, at + 0.5))
        ck, cs = check_sprite(42, ACCENT if t > at + 0.3 else FAINT)
        put(c, ck, cs, 160, 580 + i * 92 + (1 - p) * 20, p)
        text(c, s, 222, 580 + i * 92 + (1 - p) * 20, "med", 38, INK, p)
    pa = ease_out(prog(t, 0.0, 0.8))
    draw_phone_chat(c, 1170, 70 + (1 - pa) * 80, 520, 940, t, ADVISE_SCRIPT, pa)
    return c


def s_catch(t):
    c = bg_navy(t)
    chrome(c, "The risk", 7, dark=True)
    kinetic(c, "It catches what", 160, 170, "dsemi", 88, WHITE, t, 0.1)
    kinetic(c, "she didn't ask.", 160, 270, "dsemi", 88, (130, 165, 255), t, 0.4)
    p = ease_out(prog(t, 0.9, 1.5))
    x, y = 160, 430
    card(c, x, y + (1 - p) * 30, 840, 300, 22, CARD, 0.3, None, p)
    card(c, x, y + (1 - p) * 30, 12, 300, 6, RED, 0, None, p)
    pill(c, "RISK", x + 48, y + 34 + (1 - p) * 30, RED_SOFT, RED, 24, "bold", p)
    for i, ln in enumerate(["£2,480.77 is the new tenant's", "deposit - protect it by 31 Oct"]):
        text(c, ln, x + 48, y + 104 + i * 54 + (1 - p) * 30, "semi", 42, INK, p)
    text(c, "Up to £7,442.31 at risk", x + 48, y + 226 + (1 - p) * 30, "semi", 36, RED, p)
    pc = ease_out(prog(t, 2.2, 3.0))
    px, py, pw, ph = 1250, 110 + (1 - pc) * 80, 460, 900
    k, fr, m = rrect_sprite(pw, ph, 58, (28, 30, 38), 0.4, None)
    put(c, k, fr, px - m, py - m, pc)
    k2, scr, _ = rrect_sprite(pw - 28, ph - 28, 46, (16, 22, 40))
    put(c, k2, scr, px + 14, py + 14, pc)
    cx, cy = px + pw / 2, py + 300
    for i in range(3):
        ph_ = ((t * 0.9) + i / 3) % 1.0
        r = int(120 + ph_ * 120)
        kr, ring = circle_sprite(r * 2, (90, 130, 255, int(90 * (1 - ph_))))
        put(c, kr, ring, cx, cy, pc, 1.0, "cc")
    ka, av = circle_sprite(200, ACCENT)
    put(c, ka, av, cx, cy, pc, 1.0, "cc")
    text(c, "KK", cx, cy, "dsemi", 72, WHITE, pc, "cc")
    text(c, "Keane & Keith assistant", cx, cy + 170, "semi", 34, WHITE, pc, "ct")
    text(c, "ElevenLabs voice", cx, cy + 218, "med", 28, (160, 175, 215), pc, "ct")
    text(c, f"00:{int(max(0, t - 3.0)):02d}", cx, cy + 262, "semi", 28, (160, 175, 215), pc, "ct")
    if pc > 0:
        wl = Image.new("RGBA", (pw - 100, 120), (0, 0, 0, 0))
        g = ImageDraw.Draw(wl)
        n = 34
        for i in range(n):
            amp = 0.25 + 0.75 * abs(math.sin(t * 7.3 + i * 0.55) * math.sin(t * 2.1 + i * 0.23))
            bh = 8 + amp * 104
            bx = i * ((pw - 100) / n)
            g.rounded_rectangle((bx, 60 - bh / 2, bx + 7, 60 + bh / 2), 3, fill=(120, 155, 255, int(255 * pc)))
        paste(c, wl, px + 50, cy + 340)
    p2 = ease_out(prog(t, 5.8, 6.4))
    kb, bub = wa_bubble("Yes, message Helen", True, 420, 30, header="Fiona")
    put(c, kb, bub, 160 - 60, 790 - 60 + (1 - p2) * 20, p2)
    p3 = back_out(prog(t, 7.0, 7.6))
    if p3 > 0:
        pill(c, "Decision recorded", 560, 800, ACCENT, WHITE, 30, "semi", clamp(p3 * 2), 1.0, 26, 70, check=True)
    return c


WATERFALL = [("Rent", 630000, "start"), ("Fees", -94320, "minus"), ("Set-up", -36000, "minus"), ("Repairs", -360300, "minus"),
             ("Deposit", 248077, "flag"), ("Paid", 387457, "end")]


def gbp(p):
    s = f"£{abs(p) // 100:,}.{abs(p) % 100:02d}"
    return ("−" + s) if p < 0 else s


def s_explain(t):
    c = bg_light(t, 1100, 600, 60)
    chrome(c, "Explains itself", 8)
    if t < 5.0:
        a = 1 - prog(t, 4.7, 5.0)
        kinetic(c, "It explains itself.", 160, 140, "dsemi", 84, INK, t, 0.1, a=a)
        text(c, "A voiced video for Helen: where October's money went", 160, 250, "med", 36, MUTED, ease_out(prog(t, 0.4, 0.9)) * a)
        pp = ease_out(prog(t, 0.2, 0.9)) * a
        k, fr, m = rrect_sprite(300, 560, 44, (18, 18, 22), 0.2, None)
        put(c, k, fr, 160 - m, 380 - m, pp)
        k2, th, _ = rrect_sprite(272, 532, 32, DEEP)
        put(c, k2, th, 174, 394, pp)
        kp, play = circle_sprite(96, WHITE)
        put(c, kp, play, 310, 640, pp, 1.0, "cc")
        tri = Image.new("RGBA", (40, 44), (0, 0, 0, 0))
        ImageDraw.Draw(tri).polygon([(4, 0), (40, 22), (4, 44)], fill=DEEP + (255,))
        put(c, "tri", tri, 316, 640, pp, 1.0, "cc")
        text(c, "0:41 · ElevenLabs voice", 310, 840, "semi", 24, WHITE, pp, "ct")
        gx, gy, gh = 640, 400, 480
        sc = gh / 630000
        run = 0
        for i, (lab, v, kind) in enumerate(WATERFALL):
            at = 0.6 + i * 0.5
            p = ease_out(prog(t, at, at + 0.5))
            if kind == "start":
                top, bot, col = 630000, 0, ACCENT
                run = 630000
            elif kind == "end":
                top, bot, col = v, 0, DEEP
            else:
                nxt = run + v
                top, bot = max(run, nxt), min(run, nxt)
                col = RED if kind == "flag" else SLATE
                run = nxt
            bx = gx + i * 196
            yt, yb = gy + gh - top * sc, gy + gh - bot * sc
            hh = (yb - yt) * p
            if p <= 0:
                continue
            grow_up = kind in ("start", "end", "flag")
            card(c, bx, (yb - hh) if grow_up else yt, 148, max(4, hh), 12, col, 0, None, a)
            text(c, ("+" if kind == "flag" else "") + gbp(v), bx + 74, yt - 50, "semi", 28, col, p * a, "ct")
            text(c, lab, bx + 74, gy + gh + 20, "semi", 30, INK, p * a, "ct")
            if kind == "flag":
                text(c, "not hers", bx + 74, gy + gh + 60, "semi", 26, RED, p * a, "ct")
            if kind == "end":
                text(c, "= bank ✓", bx + 74, gy + gh + 60, "semi", 26, ACCENT, p * a, "ct")
        return c
    t2 = t - 5.0
    kinetic(c, "The Chancellor's", 160, 150, "dsemi", 80, INK, t2, 0.0)
    kinetic(c, "April 2027 change", 160, 240, "dsemi", 80, ACCENT, t2, 0.25)
    for i, (lab, b, af) in enumerate([("Basic rate", 20, 22), ("Higher rate", 40, 42), ("Top rate", 45, 47)]):
        y = 420 + i * 124
        p = ease_out(prog(t2, 0.4 + i * 0.2, 1.2 + i * 0.2))
        text(c, lab, 160, y, "semi", 34, INK, p)
        card(c, 430, y + 2, 420 * b / 50 * p + 4, 20, 10, FAINT, 0, None, p)
        card(c, 430, y + 32, 420 * af / 50 * p + 4, 20, 10, ACCENT, 0, None, p)
        text(c, f"{b}% → {af}%", 430 + 420 * af / 50 + 28, y + 10, "semi", 34, ACCENT, p)
    p = ease_out(prog(t2, 1.4, 2.0))
    card(c, 1180, 400, 600, 360, 24, CARD, 0.14, BORDER, p)
    text(c, "Tax on Helen's flats", 1224, 440, "med", 32, MUTED, p)
    text(c, "£12,658.75", 1224, 494, "semi", 48, MUTED, p)
    text(c, "→ £13,196.54", 1224, 556, "dsemi", 62, INK, p)
    p2 = back_out(prog(t2, 2.2, 2.7))
    if p2 > 0:
        pill(c, "+£537.79 a year", 1224, 660, ACCENT_SOFT, ACCENT, 34, "semi", clamp(p2 * 2))
    p3 = ease_out(prog(t2, 2.8, 3.3))
    k, tile, _ = rrect_sprite(80, 80, 16, (33, 140, 80))
    put(c, k, tile, 1180, 820, p3)
    text(c, "XLSX", 1220, 860, "bold", 22, WHITE, p3, "cc")
    text(c, "Before / after spreadsheet", 1290, 838, "semi", 34, INK, p3)
    return c


AGENTS = ["Claude Code", "Codex", "Muse", "Dots"]


def s_devin(t):
    c = bg_light(t, 1300, 560, 60)
    chrome(c, "Devin · coming next", 9)
    if t < 5.6:
        a = 1 - prog(t, 5.3, 5.6)
        kinetic(c, "Devin is the main agent.", 160, 150, "dsemi", 76, INK, t, 0.1, a=a, per=0.012)
        text(c, "Ask for anything. It does the work end to end.", 160, 260, "med", 38, MUTED, ease_out(prog(t, 0.6, 1.1)) * a)
        text(c, "Every figure it states must carry a Lean certificate.", 160, 314, "med", 32, MUTED, ease_out(prog(t, 0.9, 1.4)) * a)
        p = back_out(prog(t, 1.2, 1.7))
        if p > 0:
            pill(c, "COMING NEXT", 160, 420, DEEP, WHITE, 28, "semi", clamp(p * 2) * a)
        pb = ease_out(prog(t, 1.5, 2.0)) * a
        kb, bub = wa_bubble("File my quarterly update", True, 520, 34, header="Helen")
        put(c, kb, bub, 160 - 60, 520 - 60 + (1 - pb) * 20, pb)
        pc = ease_out(prog(t, 1.6, 2.2)) * a
        card(c, 1020, 240, 760, 600, 24, CARD, 0.14, BORDER, pc)
        text(c, "Quarterly update", 1068, 284, "semi", 34, INK, pc)
        pill(c, "Coming next", 1736, 276, ACCENT_SOFT, ACCENT, 24, "semi", pc, anchor="tr")
        for i, (s, at) in enumerate([("Devin prepares the MTD update", 2.4), ("Lean proves every box", 3.1),
                                     ("Fiona approves once", 3.8), ("Submitted to HMRC", 4.5)]):
            y = 380 + i * 110
            done = prog(t, at, at + 0.35)
            al = ease_out(prog(t, at - 0.5, at - 0.15)) * pc
            if done > 0:
                ck, cs = check_sprite(52, ACCENT)
                put(c, ck, cs, 1094, y + 26, al, back_out(done), "cc")
            else:
                k_, ring = circle_sprite(52, BORDER)
                put(c, k_, ring, 1094, y + 26, al, 1.0, "cc")
            text(c, s, 1146, y + 6, "semi", 38, ACCENT if i == 2 else INK, al)
            if i == 2:
                text(c, "the only human step", 1146, y + 56, "med", 26, ACCENT, al)
        return c
    t2 = t - 5.6
    kinetic(c, "Bring your own agent.", 160, 150, "dsemi", 76, INK, t2, 0.0, per=0.012)
    text(c, "Proven exposes an MCP server: verified figures,", 160, 262, "med", 36, MUTED, ease_out(prog(t2, 0.4, 0.9)))
    text(c, "documents and approvals for any assistant.", 160, 310, "med", 36, MUTED, ease_out(prog(t2, 0.5, 1.0)))
    p = back_out(prog(t2, 0.6, 1.1))
    if p > 0:
        pill(c, "COMING NEXT", 160, 400, DEEP, WHITE, 28, "semi", clamp(p * 2))
    hx, hy = 1300, 600
    ph = back_out(prog(t2, 0.5, 1.1))
    for i, name in enumerate(AGENTS):
        ang = -math.pi / 2 + i * 2 * math.pi / len(AGENTS) + 0.05 * math.sin(t2)
        ex, ey = hx + 360 * math.cos(ang), hy + 300 * math.sin(ang)
        at = 1.0 + i * 0.25
        pl = ease_out(prog(t2, at, at + 0.5))
        if pl > 0:
            ln = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(ln).line([(hx, hy), (lerp(hx, ex, pl), lerp(hy, ey, pl))], fill=ACCENT + (120,), width=3)
            c.alpha_composite(ln)
            pill(c, name, ex, ey, CARD, INK, 30, "semi", pl, 1.0, 26, 66, anchor="cc", border=BORDER)
    if ph > 0:
        kg, gl = circle_sprite(250, ACCENT)
        put(c, kg, gl, hx, hy, clamp(ph * 2), max(0.05, ph), "cc")
        text(c, "Proven", hx, hy - 22, "dsemi", 44, WHITE, clamp(ph * 2), "cc")
        text(c, "MCP", hx, hy + 28, "semi", 30, (205, 218, 255), clamp(ph * 2), "cc")
    return c


def s_beats(t):
    c = bg_deep(t)
    words = ["Read", "Prove", "Approve", "Ship"]
    i = min(3, int(t / 0.55))
    lt = t - i * 0.55
    p = back_out(prog(lt, 0, 0.35))
    pill(c, words[i], W / 2, H / 2, WHITE, ACCENT, 96, "dsemi", clamp(p * 2), max(0.05, p), 70, 190, anchor="cc")
    for j in range(4):
        kd, dot = circle_sprite(16, WHITE if j <= i else (110, 140, 220))
        put(c, kd, dot, W / 2 - 60 + j * 40, H / 2 + 170)
    return c


FEATURES = ["WhatsApp", "Telegram", "iMessage", "ElevenLabs calls & voice notes", "Devin agent", "Lean 4 proofs",
            "Rule-change news (GOV.UK)", "Excel · Word · PowerPoint · PDF", "Shared links", "Paste a key → connected"]


def s_features(t):
    c = bg_light(t, W / 2, 620, 55)
    chrome(c, "Features", 10)
    kinetic(c, "Everything, where people already work.", 160, 150, "dsemi", 66, INK, t, 0.0, per=0.01)
    cols, cw, ch, gx, gy = 5, 306, 220, 22, 26
    for i, s in enumerate(FEATURES):
        r, cc = divmod(i, cols)
        at = 0.3 + i * 0.11
        p = back_out(prog(t, at, at + 0.45))
        if p <= 0:
            continue
        x, y = 160 + cc * (cw + gx), 320 + r * (ch + gy)
        card(c, x, y, cw, ch, 22, CARD, 0.12, BORDER, clamp(p * 2), max(0.05, 0.6 + 0.4 * p))
        if p >= 0.98:
            ck, cs = check_sprite(34)
            put(c, ck, cs, x + 28, y + 28)
            for j, ln in enumerate(wrap(s, "semi", 32, cw - 56)):
                text(c, ln, x + 28, y + 86 + j * 42, "semi", 32, INK)
    return c


@lru_cache(maxsize=1)
def _sphere_points():
    pts = []
    rnd = random.Random(3)
    n = 900
    for i in range(n):
        yv = 1 - (i / (n - 1)) * 2
        r = math.sqrt(1 - yv * yv)
        th = math.pi * (3 - math.sqrt(5)) * i
        pts.append((math.cos(th) * r, yv, math.sin(th) * r, rnd.random()))
    return pts


def s_end(t):
    c = bg_navy(t)
    g = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(g)
    R, cx, cy = 520, W / 2, H + 180
    rot = t * 0.25
    appear = ease_out(prog(t, 0.0, 1.2))
    for (x, y, z, tw) in _sphere_points():
        xr = x * math.cos(rot) + z * math.sin(rot)
        zr = -x * math.sin(rot) + z * math.cos(rot)
        if zr < -0.2:
            continue
        px, py = cx + xr * R, cy + y * R
        if py > H + 10:
            continue
        b = (0.35 + 0.65 * (zr + 1) / 2) * appear * (0.7 + 0.3 * math.sin(t * 3 + tw * 6))
        s = 1.6 + 1.6 * (zr + 1) / 2
        d.ellipse((px - s, py - s, px + s, py + s), fill=(110, 150, 255, int(255 * clamp(b))))
    c.alpha_composite(g.filter(ImageFilter.GaussianBlur(1.2)))
    c.alpha_composite(g)
    p = ease_out(prog(t, 0.3, 1.1))
    kinetic(c, "Proven", W / 2, 190, "dsemi", 180, WHITE, t, 0.3, "c", per=0.06)
    text(c, "The agent in the middle whose numbers come with proofs.", W / 2, 440, "med", 44, WHITE, ease_out(prog(t, 1.0, 1.6)), "ct")
    text(c, "Everything happens in a message.", W / 2, 510, "med", 36, (150, 180, 255), ease_out(prog(t, 1.4, 2.0)), "ct")
    text(c, "ALFRD × COGNITION  ·  AGENTS IN THE MIDDLE", W / 2, 600, "semi", 30, (170, 190, 240), ease_out(prog(t, 1.8, 2.4)), "ct")
    text(c, "Text  +1 (205) 261-1117  -  one number, everything handled.", W / 2, 680, "semi", 34, WHITE, ease_out(prog(t, 2.2, 2.8)), "ct")
    text(c, "Keane & Keith synthetic data, Alfrd (CC BY 4.0)", W / 2, 1010, "med", 22, (120, 135, 175), p, "ct")
    return c


SCENES = [
    (0.0, 5.0, s_cold),
    (5.0, 12.0, s_message),
    (12.0, 19.0, s_brief),
    (19.0, 25.0, s_mess),
    (25.0, 37.0, s_pipeline),
    (37.0, 50.0, s_advise),
    (50.0, 59.0, s_catch),
    (59.0, 69.0, s_explain),
    (69.0, 80.0, s_devin),
    (80.0, 82.4, s_beats),
    (82.4, 86.5, s_features),
    (86.5, 92.0, s_end),
]
XF = 0.22  # half-width of the crossfade window at each cut


def scene_at(i, t):
    a, b, fn = SCENES[i]
    return fn(clamp(t - a, 0, b - a))


def render_frame(t, i_frame=0):
    for i, (a, b, fn) in enumerate(SCENES):
        if a <= t < b or i == len(SCENES) - 1:
            break
    img = scene_at(i, t)
    if i + 1 < len(SCENES) and t > b - XF:
        img = Image.blend(img, scene_at(i + 1, t), ease_in_out(prog(t, b - XF, b + XF)))
    elif i > 0 and t < a + XF:
        img = Image.blend(scene_at(i - 1, t), img, ease_in_out(prog(t, a - XF, a + XF)))
    if t < 0.4:
        img = Image.blend(Image.new("RGBA", (W, H), BG + (255,)), img, t / 0.4)
    if t > DURATION - 0.8:
        img = Image.blend(img, Image.new("RGBA", (W, H), NAVY + (255,)), prog(t, DURATION - 0.8, DURATION))
    return post(img, t, i_frame)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", default="")
    ap.add_argument("--out", default=str(OUT_DIR / "proven_promo.mp4"))
    ap.add_argument("--music", default=str(OUT_DIR / "music.mp3"))
    ap.add_argument("--from", dest="t0", type=float, default=0.0)
    ap.add_argument("--to", dest="t1", type=float, default=DURATION)
    a = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if a.stills:
        (OUT_DIR / "frames").mkdir(exist_ok=True)
        for s in a.stills.split(","):
            t = float(s)
            p = OUT_DIR / "frames" / f"t{t:05.1f}.png"
            t1 = time.time()
            render_frame(t, int(t * FPS)).save(p)
            print(p, f"{(time.time() - t1) * 1000:.0f} ms")
        return
    music = Path(a.music)
    dur = a.t1 - a.t0
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if music.exists():
        cmd += ["-ss", f"{a.t0}", "-i", str(music), "-filter_complex",
                f"[1:a]atrim=0:{dur},afade=t=in:st=0:d=0.8,afade=t=out:st={max(0, dur - 3)}:d=3[aud]",
                "-map", "0:v", "-map", "[aud]", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-t", f"{dur}", a.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(round(dur * FPS))
    t0 = time.time()
    for i in range(n):
        t = a.t0 + i / FPS
        proc.stdin.write(render_frame(t, i).tobytes())
        if i % 125 == 0:
            print(f"frame {i}/{n}  t={t:5.1f}s  {time.time() - t0:5.1f}s elapsed", flush=True)
    proc.stdin.close()
    proc.wait()
    print(f"done in {time.time() - t0:.1f}s -> {a.out}")
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
