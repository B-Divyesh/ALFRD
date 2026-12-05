"""Proven - motion-graphics launch video (no voiceover, ElevenLabs Music soundtrack).

    .venv/bin/python scripts/promo/promo.py --stills 3,12,30,44,55,63,68,76,84,90   # key frames -> data/promo/frames
    .venv/bin/python scripts/promo/promo.py                                        # full render -> data/promo/proven_promo.mp4

Pillow frames piped to ffmpeg. Every number shown is a real, Lean-verified figure from Helen Carter's records.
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
BG = (246, 245, 241)
INK = (20, 23, 31)
MUTED = (107, 114, 128)
LINE = (226, 224, 218)
CARD = (255, 255, 255)
ACCENT = (61, 90, 254)
ACCENT_SOFT = (232, 236, 255)
GREEN = (31, 157, 87)
GREEN_SOFT = (225, 245, 233)
RED = (214, 69, 69)
RED_SOFT = (253, 232, 232)
AMBER = (227, 155, 27)
AMBER_SOFT = (253, 243, 221)
WA_HEAD = (11, 110, 98)
WA_BG = (236, 229, 221)
WA_OUT = (217, 253, 211)

FONT = "/usr/share/fonts/inter/Inter.ttc"
FACES = {"reg": 0, "med": 10, "semi": 12, "bold": 14, "xbold": 16, "dbold": 32, "dxbold": 34, "dblack": 18}


@lru_cache(maxsize=None)
def font(face: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, size, index=FACES[face])


# ----------------------------------------------------------------------------- easing


def clamp(x: float, a: float = 0.0, b: float = 1.0) -> float:
    return a if x < a else b if x > b else x


def prog(t: float, a: float, b: float) -> float:
    return clamp((t - a) / (b - a)) if b > a else float(t >= a)


def ease_out(x: float) -> float:
    return 1 - (1 - x) ** 3


def ease_in_out(x: float) -> float:
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def back_out(x: float, s: float = 1.7) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    c3 = s + 1
    return 1 + c3 * (x - 1) ** 3 + s * (x - 1) ** 2


def lerp(a: float, b: float, x: float) -> float:
    return a + (b - a) * x


# ----------------------------------------------------------------------------- sprites (cached)

_cache: dict = {}


def _q(a: float, n: int = 20) -> float:
    return round(clamp(a) * n) / n


def with_alpha(key: str, spr: Image.Image, a: float) -> Image.Image:
    a = _q(a)
    if a >= 1:
        return spr
    k = ("alpha", key, a)
    if k not in _cache:
        s = spr.copy()
        s.putalpha(s.getchannel("A").point(lambda v: int(v * a)))
        _cache[k] = s
    return _cache[k]


def scaled(key: str, spr: Image.Image, sc: float) -> Image.Image:
    sc = round(sc * 40) / 40
    if abs(sc - 1) < 1e-6:
        return spr
    k = ("scale", key, sc)
    if k not in _cache:
        w, h = max(1, int(spr.width * sc)), max(1, int(spr.height * sc))
        _cache[k] = spr.resize((w, h), Image.LANCZOS)
    return _cache[k]


def text_sprite(s: str, face: str, size: int, color=INK) -> tuple[str, Image.Image]:
    key = f"t|{s}|{face}|{size}|{color}"
    if key not in _cache:
        f = font(face, size)
        x0, y0, x1, y1 = f.getbbox(s)
        asc, desc = f.getmetrics()
        img = Image.new("RGBA", (x1 - x0 + 4, asc + desc + 4), (0, 0, 0, 0))
        ImageDraw.Draw(img).text((2 - x0, 2), s, font=f, fill=color + (255,))
        _cache[key] = img
    return key, _cache[key]


def rrect_sprite(w: int, h: int, r: int, fill, shadow: float = 0.0, border=None, bw: int = 2) -> tuple[str, Image.Image, int]:
    """Anti-aliased rounded rectangle (2x supersampled) with optional soft shadow. Returns (key, img, margin)."""
    key = f"r|{w}|{h}|{r}|{fill}|{shadow}|{border}|{bw}"
    m = 40 if shadow else 0
    if key not in _cache:
        img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
        if shadow:
            sh = Image.new("RGBA", img.size, (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle((m, m + 10, m + w, m + h + 10), r, fill=(20, 23, 31, int(255 * shadow)))
            img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(18)))
        big = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(big)
        fc = fill + (255,) if len(fill) == 3 else fill
        if border:
            d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=border + (255,))
            d.rounded_rectangle((bw * 2, bw * 2, w * 2 - 1 - bw * 2, h * 2 - 1 - bw * 2), max(1, (r - bw) * 2), fill=fc)
        else:
            d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), r * 2, fill=fc)
        img.alpha_composite(big.resize((w, h), Image.LANCZOS), (m, m))
        _cache[key] = img
    return key, _cache[key], m


def circle_sprite(d: int, fill) -> tuple[str, Image.Image]:
    key = f"c|{d}|{fill}"
    if key not in _cache:
        big = Image.new("RGBA", (d * 4, d * 4), (0, 0, 0, 0))
        ImageDraw.Draw(big).ellipse((0, 0, d * 4 - 1, d * 4 - 1), fill=fill + (255,) if len(fill) == 3 else fill)
        _cache[key] = big.resize((d, d), Image.LANCZOS)
    return key, _cache[key]


def paste(canvas: Image.Image, spr: Image.Image, x: float, y: float) -> None:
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


def text(canvas, s, x, y, face="reg", size=40, color=INK, alpha=1.0, anchor="tl", scale=1.0):
    k, spr = text_sprite(s, face, size, color)
    put(canvas, k, spr, x, y, alpha, scale, anchor)
    return spr.size


def card(canvas, x, y, w, h, r=24, fill=CARD, shadow=0.10, border=None, alpha=1.0, scale=1.0, bw=2):
    k, spr, m = rrect_sprite(int(w), int(h), r, fill, shadow, border, bw)
    if scale != 1.0:
        cx, cy = x + w / 2, y + h / 2
        put(canvas, k, spr, cx, cy, alpha, scale, "cc")
    else:
        put(canvas, k, spr, x - m, y - m, alpha)


def pill(canvas, s, x, y, fill, color, size=30, face="semi", alpha=1.0, scale=1.0, pad=22, h=None, anchor="tl", border=None):
    k, tspr = text_sprite(s, face, size, color)
    hh = h or tspr.height + 18
    ww = tspr.width + pad * 2
    if anchor == "cc":
        x, y = x - ww / 2, y - hh / 2
    elif anchor == "tr":
        x = x - ww
    card(canvas, x, y, ww, hh, r=hh // 2, fill=fill, shadow=0, border=border, alpha=alpha, scale=scale)
    if scale == 1.0:
        put(canvas, k, tspr, x + ww / 2, y + hh / 2 + 1, alpha, 1.0, "cc")
    else:
        put(canvas, k, tspr, x + ww / 2, y + hh / 2 + 1, alpha, scale, "cc")
    return ww, hh


def check_sprite(d: int, fill=GREEN) -> tuple[str, Image.Image]:
    key = f"chk|{d}|{fill}"
    if key not in _cache:
        S = d * 4
        big = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        g = ImageDraw.Draw(big)
        g.ellipse((0, 0, S - 1, S - 1), fill=fill + (255,))
        g.line([(S * 0.28, S * 0.52), (S * 0.44, S * 0.68), (S * 0.73, S * 0.35)], fill=(255, 255, 255, 255), width=int(S * 0.1), joint="curve")
        _cache[key] = big.resize((d, d), Image.LANCZOS)
    return key, _cache[key]


def wrap(s: str, face: str, size: int, maxw: int) -> list[str]:
    f = font(face, size)
    words, lines, cur = s.split(), [], ""
    for w_ in words:
        t = (cur + " " + w_).strip()
        if f.getlength(t) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    return lines


@lru_cache(maxsize=1)
def background() -> Image.Image:
    bg = Image.new("RGBA", (W + 400, H + 400), BG + (255,))
    blob = Image.new("RGBA", bg.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(blob)
    g.ellipse((W - 300, -260, W + 500, 520), fill=ACCENT + (34,))
    g.ellipse((-200, H - 120, 700, H + 520), fill=GREEN + (22,))
    return Image.alpha_composite(bg, blob.filter(ImageFilter.GaussianBlur(120)))


# ----------------------------------------------------------------------------- shared chrome


def chrome(c, t, label: str, idx: int, a: float):
    text(c, "Proven", 80, 58, "dxbold", 40, INK, a)
    k, dot = circle_sprite(12, ACCENT)
    put(c, k, dot, 80 + font("dxbold", 40).getlength("Proven") + 8, 84, a)
    if label:
        text(c, f"{idx:02d}  {label}", W - 80, 64, "semi", 28, MUTED, a, "rt")


def headline(c, lines, x, y, t, start, size=84, face="dxbold", color=INK, gap=None, stagger=0.12, a=1.0):
    gap = gap or int(size * 1.12)
    for i, ln in enumerate(lines):
        p = ease_out(prog(t, start + i * stagger, start + i * stagger + 0.55))
        text(c, ln, x, y + i * gap + (1 - p) * 40, face, size, color, p * a)


# ----------------------------------------------------------------------------- phone


def phone_frame(w: int, h: int, dark_screen=False) -> tuple[str, Image.Image, int]:
    return rrect_sprite(w, h, 58, (18, 18, 22), 0.22)


def wa_bubble(msg: str, out: bool, maxw: int, size=27, header: str = "", badge: str = "") -> tuple[str, Image.Image]:
    key = f"wa|{msg}|{out}|{maxw}|{size}|{header}|{badge}"
    if key in _cache:
        return key, _cache[key]
    lines = wrap(msg, "reg", size, maxw - 40)
    f = font("reg", size)
    lh = int(size * 1.32)
    tw = max(f.getlength(l) for l in lines)
    hh = 0
    if header:
        tw = max(tw, font("bold", size - 4).getlength(header))
        hh = int(size * 1.3)
    bh = 0
    if badge:
        tw = max(tw, font("semi", size - 6).getlength(badge) + 40)
        bh = int(size * 1.5)
    bw_, bh_ = int(tw + 40), int(len(lines) * lh + 28 + hh + bh)
    k, base, m = rrect_sprite(bw_, bh_, 20, WA_OUT if out else CARD, 0.06)
    img = base.copy()
    d = ImageDraw.Draw(img)
    y = m + 14
    if header:
        d.text((m + 20, y), header, font=font("bold", size - 4), fill=(11, 110, 98, 255))
        y += hh
    for l in lines:
        d.text((m + 20, y), l, font=f, fill=INK + (255,))
        y += lh
    if badge:
        ck, cs = check_sprite(size - 4)
        img.alpha_composite(cs, (m + 20, y + 6))
        d.text((m + 20 + size + 2, y + 4), badge, font=font("semi", size - 6), fill=GREEN + (255,))
    _cache[key] = img
    return key, img


def typing_bubble(t: float) -> Image.Image:
    k, base, m = rrect_sprite(110, 56, 20, CARD, 0.06)
    img = base.copy()
    for i in range(3):
        ph = (t * 3.2 - i * 0.35) % 1.0
        r = 6 + 3 * max(0, math.sin(ph * math.pi))
        cx, cy = m + 30 + i * 25, m + 28
        ImageDraw.Draw(img).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(150, 156, 166, 255))
    return img


def draw_phone_chat(c, x, y, w, h, t, script, title="Keane & Keith", subtitle="online", alpha=1.0):
    """script: list of (time, kind, payload) where kind in msg_in/msg_out/typing."""
    k, fr, m = phone_frame(w, h)
    put(c, k, fr, x - m, y - m, alpha)
    sx, sy, sw, sh = x + 14, y + 14, w - 28, h - 28
    screen = Image.new("RGBA", (sw, sh), WA_BG + (255,))
    # header
    ImageDraw.Draw(screen).rectangle((0, 0, sw, 112), fill=WA_HEAD + (255,))
    ka, av = circle_sprite(56, (255, 255, 255))
    paste(screen, av, 28, 40)
    kk, lg = text_sprite("KK", "bold", 22, WA_HEAD)
    paste(screen, lg, 28 + 28 - lg.width // 2, 40 + 28 - lg.height // 2)
    kt, ts = text_sprite(title, "semi", 28, (255, 255, 255))
    paste(screen, ts, 100, 40)
    ks, ss = text_sprite(subtitle, "reg", 22, (214, 240, 235))
    paste(screen, ss, 100, 74)
    # bubbles laid out bottom-up
    items = []
    for (at, kind, payload) in script:
        if t < at:
            continue
        if kind == "typing":
            if t < payload:  # payload = end time
                items.append(("typing", typing_bubble(t), False, at))
            continue
        out = kind == "msg_out"
        bk, bspr = wa_bubble(**payload, out=out, maxw=int(sw * 0.82))
        items.append((bk, bspr, out, at))
    ybottom = sh - 24
    for bk, spr, out, at in reversed(items):
        p = ease_out(prog(t, at, at + 0.35))
        bx = sw - spr.width + 30 if out else -30 + 18
        by = ybottom - spr.height + 40 + (1 - p) * 30
        im = spr if bk == "typing" else with_alpha(bk, spr, p)
        paste(screen, im, bx + (0 if out else 0), by)
        ybottom -= spr.height - 80 + 14
        if ybottom < 120:
            break
    ImageDraw.Draw(screen).rectangle((0, 0, sw, 112), fill=WA_HEAD + (255,))
    paste(screen, av, 28, 40)
    paste(screen, lg, 28 + 28 - lg.width // 2, 40 + 28 - lg.height // 2)
    paste(screen, ts, 100, 40)
    paste(screen, ss, 100, 74)
    mask = rrect_sprite(sw, sh, 46, (255, 255, 255))[1].getchannel("A")
    screen.putalpha(mask)
    if alpha < 1:
        screen.putalpha(screen.getchannel("A").point(lambda v: int(v * alpha)))
    paste(c, screen, sx, sy)


# ----------------------------------------------------------------------------- scenes
# Each scene: (start, end, label, fn(c, t_local, dur))


def s_cold(c, t, d):
    lines = [("It's 2048.", 0.2, 150, "dblack"), ("Keane & Keith look after 600 clients.", 1.9, 70, "dbold"),
             ("Their agents do the work overnight.", 3.4, 70, "dbold")]
    for i, (s, at, size, face) in enumerate(lines):
        p = ease_out(prog(t, at, at + 0.7))
        y = 300 + i * 150 + (1 - p) * 60
        if i == 0:
            y = 280 + (1 - p) * 60
        col = ACCENT if i == 0 else INK
        if i == 1:
            n = int(lerp(60, 600, ease_in_out(prog(t, at + 0.2, at + 1.2))))
            s = f"Keane & Keith look after {n} clients."
        text(c, s, W / 2, y + (40 if i else 0), face, size, col, p, "ct")
    # moon / night accent
    p = ease_out(prog(t, 3.4, 4.4))
    kc, cs = circle_sprite(26, AMBER)
    put(c, kc, cs, W / 2 + 560, 744, p)


def s_brief(c, t, d):
    text(c, "ALFRD HACKATHON  ·  ALFRD × COGNITION", 160, 210, "bold", 34, ACCENT, ease_out(prog(t, 0.1, 0.6)))
    headline(c, ["Agents in the Middle"], 156, 262, t, 0.3, size=128, face="dblack")
    chips = [("Advise", True), ("Close", False), ("Chase", False)]
    x = 160
    for i, (s, lead) in enumerate(chips):
        p = back_out(prog(t, 1.4 + i * 0.18, 1.9 + i * 0.18))
        a = clamp(prog(t, 1.4 + i * 0.18, 1.7 + i * 0.18))
        ww, hh = pill(c, s, x, 470, ACCENT if lead else CARD, (255, 255, 255) if lead else INK, 44, "bold", a, max(0.01, p), 36,
                      84, border=None if lead else LINE)
        if lead:
            text(c, "our lead route", x + ww / 2, 568, "semi", 28, ACCENT, ease_out(prog(t, 2.2, 2.7)), "ct")
        x += ww + 26
    # client card
    p = ease_out(prog(t, 3.0, 3.8))
    cx = lerp(W + 40, 1040, p)
    card(c, cx, 690, 760, 250, 30, CARD, 0.12, alpha=p)
    kc, av = circle_sprite(120, ACCENT_SOFT)
    put(c, kc, av, cx + 50, 755, p)
    text(c, "HC", cx + 110, 815, "bold", 44, ACCENT, p, "cc")
    text(c, "Client: Helen Carter", cx + 200, 740, "bold", 44, INK, p)
    text(c, "Landlord · 3 flats in Walthamstow", cx + 200, 802, "reg", 32, MUTED, p)
    pill(c, "Making Tax Digital from April 2026", cx + 200, 856, AMBER_SOFT, (150, 98, 8), 28, "semi", p)
    text(c, "Synthetic Keane & Keith pack, revealed at 10:00", 160, 760, "med", 34, MUTED, ease_out(prog(t, 2.6, 3.2)))
    text(c, "Bank exports · statements · invoices · chats · voice notes", 160, 812, "reg", 32, MUTED, ease_out(prog(t, 2.8, 3.4)))


FILES = [("PDF", "Hartwell bank PDFs", RED), ("PDF", "Hollybush agent statements", RED), ("PDF", "Mortgage printouts", RED),
         ("PDF", "Invoices", RED), ("CHAT", "WhatsApp", GREEN), ("VOICE", "Voice notes", ACCENT), ("NEW", "A late statement in this-week/", AMBER)]


def file_card(i: int) -> tuple[str, Image.Image]:
    tag, name, col = FILES[i]
    key = f"file|{i}"
    if key not in _cache:
        k, base, m = rrect_sprite(640, 104, 22, CARD, 0.10)
        img = base.copy()
        tk, tile = rrect_sprite(84, 68, 14, col)
        img.alpha_composite(tile, (m + 18, m + 18))
        d = ImageDraw.Draw(img)
        f = font("bold", 24 if len(tag) > 3 else 28)
        d.text((m + 18 + 42, m + 18 + 34), tag, font=f, fill=(255, 255, 255, 255), anchor="mm")
        d.text((m + 126, m + 52), name, font=font("semi", 36), fill=INK + (255,), anchor="lm")
        _cache[key] = img
    return key, _cache[key]


def s_mess(c, t, d):
    headline(c, ["Real files.", "Real mess."], 160, 330, t, 0.1, size=110, face="dblack")
    text(c, "As they arrived - nothing tidied by hand.", 160, 600, "med", 36, MUTED, ease_out(prog(t, 0.8, 1.4)))
    rnd = random.Random(7)
    for i in range(len(FILES)):
        at = 0.5 + i * 0.45
        p = ease_out(prog(t, at, at + 0.7))
        if p <= 0:
            continue
        ang0 = rnd.uniform(-1, 1)
        sx, sy = rnd.choice([(W + 300, rnd.uniform(0, H)), (rnd.uniform(900, W), -200), (rnd.uniform(900, W), H + 200)])
        tx, ty = 1060 + (i % 2) * 40, 150 + i * 118
        x, y = lerp(sx, tx, p), lerp(sy, ty, p)
        k, spr = file_card(i)
        rot = round(lerp(ang0 * 14, ang0 * 2.5, p))
        if rot:
            rk = f"{k}|rot{rot}"
            if rk not in _cache:
                _cache[rk] = spr.rotate(rot, resample=Image.BICUBIC, expand=True)
            k, spr = rk, _cache[rk]
        put(c, k, spr, x, y, clamp(p * 1.5))


STAGES = ["Ingest", "Integrity", "Classify", "Conserve", "Reconcile", "Compute", "Review", "Deliver"]
LEAN_STAGES = {"Integrity", "Conserve", "Reconcile", "Compute"}


def s_pipeline(c, t, d):
    headline(c, ["Proven reads it all -", "and proves every number."], 160, 170, t, 0.1, size=88, face="dblack")
    x0, y0, cw, ch, gap = 160, 470, 180, 150, 20
    lit_at = [2.0 + i * 1.05 for i in range(8)]
    # connector line
    total_w = 8 * cw + 7 * gap
    lp = prog(t, 2.0, lit_at[-1] + 0.5)
    card(c, x0, y0 + ch / 2 - 3, total_w, 6, 3, LINE, 0)
    if lp > 0:
        card(c, x0, y0 + ch / 2 - 3, max(6, total_w * lp), 6, 3, GREEN, 0)
    for i, s in enumerate(STAGES):
        appear = ease_out(prog(t, 0.9 + i * 0.08, 1.4 + i * 0.08))
        lit = prog(t, lit_at[i], lit_at[i] + 0.35)
        x = x0 + i * (cw + gap)
        sc = 1.0 + 0.06 * math.sin(math.pi * lit) if 0 < lit < 1 else 1.0
        card(c, x, y0 + (1 - appear) * 30, cw, ch, 22, GREEN_SOFT if lit >= 1 else CARD, 0.08,
             border=GREEN if lit > 0 else LINE, alpha=appear, scale=sc, bw=3)
        text(c, f"{i + 1}", x + 22, y0 + 18 + (1 - appear) * 30, "bold", 28, GREEN if lit > 0 else MUTED, appear)
        text(c, s, x + cw / 2, y0 + 92 + (1 - appear) * 30, "bold", 30, INK, appear, "cc")
        if lit > 0:
            ck, cs = check_sprite(40)
            put(c, ck, cs, x + cw - 30, y0 + 30, lit, back_out(lit), "cc")
        if s in LEAN_STAGES and lit >= 1:
            pill(c, "Lean ✓", x + cw / 2, y0 + ch + 40, GREEN, (255, 255, 255), 24, "bold", ease_out(prog(t, lit_at[i] + 0.2, lit_at[i] + 0.6)), anchor="cc")
    n = int(round(67 * ease_in_out(prog(t, 2.2, lit_at[-1] + 0.4))))
    a = ease_out(prog(t, 1.8, 2.3))
    text(c, f"{n} / 67", 160, 760, "dblack", 120, GREEN if n == 67 else INK, a)
    text(c, "claims proved by the Lean 4 kernel", 160 + font("dblack", 120).getlength("67 / 67") + 40, 800, "semi", 44, INK, a)
    text(c, "No £ figure reaches a person without a certificate.", 160, 930, "med", 38, MUTED, ease_out(prog(t, 10.5, 11.2)))


ADVISE_SCRIPT = [
    (0.6, "msg_out", {"msg": "Quick one, how much should I put aside for tax this year?"}),
    (1.6, "typing", 2.6),
    (2.6, "msg_in", {"msg": "Give me a sec - Fiona is checking it."}),
    (4.4, "msg_in", {"msg": "Approve the answer for Helen? Reply YES 7F2K9A", "header": "For Fiona (accountant)"}),
    (6.6, "msg_out", {"msg": "YES 7F2K9A"}),
    (7.4, "typing", 8.6),
    (8.6, "msg_in", {"msg": "Put aside £6,979.11 by 31 January - about £3,489.56 a month.", "badge": "12/12 proved"}),
]


def s_advise(c, t, d):
    pill(c, "ADVISE", 160, 200, ACCENT, (255, 255, 255), 30, "bold", ease_out(prog(t, 0.1, 0.5)))
    headline(c, ["Helen asks", "on WhatsApp."], 160, 280, t, 0.2, size=104, face="dblack")
    steps = [("Reads her statements, bank and invoices", 1.2), ("Fiona approves - once", 4.6), ("Helen gets a proved answer", 8.8)]
    for i, (s, at) in enumerate(steps):
        p = ease_out(prog(t, at, at + 0.5))
        ck, cs = check_sprite(44, GREEN if t > at + 0.3 else LINE)
        put(c, ck, cs, 160, 560 + i * 92 + (1 - p) * 20, p)
        text(c, s, 224, 562 + i * 92 + (1 - p) * 20, "semi", 40, INK, p)
    pa = ease_out(prog(t, 0.0, 0.8))
    draw_phone_chat(c, 1150, 70 + (1 - pa) * 80, 520, 940, t, ADVISE_SCRIPT, alpha=pa)


def s_catch(c, t, d):
    headline(c, ["It catches what", "she didn't ask."], 160, 170, t, 0.1, size=92, face="dblack")
    p = ease_out(prog(t, 0.9, 1.5))
    x, y = 160, 430
    card(c, x, y + (1 - p) * 30, 820, 300, 28, CARD, 0.12, alpha=p)
    card(c, x, y + (1 - p) * 30, 14, 300, 7, RED, 0, alpha=p)
    pill(c, "CRITICAL", x + 50, y + 34 + (1 - p) * 30, RED_SOFT, RED, 26, "bold", p)
    for i, ln in enumerate(["£2,480.77 is the new tenant's", "deposit - protect it by 31 Oct"]):
        text(c, ln, x + 50, y + 104 + i * 54 + (1 - p) * 30, "bold", 44, INK, p)
    text(c, "Up to £7,442.31 at risk", x + 50, y + 226 + (1 - p) * 30, "semi", 38, RED, p)
    # call screen
    pc = ease_out(prog(t, 2.4, 3.2))
    px, py, pw, ph = 1230, 60 + (1 - pc) * 80, 470, 950
    k, fr, m = rrect_sprite(pw, ph, 58, (18, 18, 22), 0.22)
    put(c, k, fr, px - m, py - m, pc)
    k2, scr, m2 = rrect_sprite(pw - 28, ph - 28, 46, (24, 28, 40))
    put(c, k2, scr, px + 14, py + 14, pc)
    cx, cy = px + pw / 2, py + 300
    for i in range(3):
        ph_ = ((t * 0.9) + i / 3) % 1.0
        r = int(120 + ph_ * 120)
        kr, ring = circle_sprite(r * 2, (120, 140, 255, int(110 * (1 - ph_))))
        put(c, kr, ring, cx, cy, pc, 1.0, "cc")
    ka, av = circle_sprite(200, ACCENT)
    put(c, ka, av, cx, cy, pc, 1.0, "cc")
    text(c, "KK", cx, cy, "dblack", 72, (255, 255, 255), pc, "cc")
    text(c, "Keane & Keith assistant", cx, cy + 170, "bold", 36, (255, 255, 255), pc, "ct")
    text(c, "ElevenLabs voice", cx, cy + 220, "med", 30, (170, 180, 210), pc, "ct")
    secs = int(max(0, t - 3.2))
    text(c, f"00:{secs:02d}", cx, cy + 268, "semi", 30, (170, 180, 210), pc, "ct")
    # waveform
    if pc > 0:
        wl = Image.new("RGBA", (pw - 100, 120), (0, 0, 0, 0))
        g = ImageDraw.Draw(wl)
        n = 34
        for i in range(n):
            amp = 0.25 + 0.75 * abs(math.sin(t * 7.3 + i * 0.55) * math.sin(t * 2.1 + i * 0.23))
            bh = 8 + amp * 104
            bx = i * ((pw - 100) / n)
            g.rounded_rectangle((bx, 60 - bh / 2, bx + 7, 60 + bh / 2), 3, fill=(130, 150, 255, int(255 * pc)))
        paste(c, wl, px + 50, cy + 350)
    # decision
    p2 = ease_out(prog(t, 6.2, 6.8))
    kb, bub = wa_bubble("Yes, message Helen", True, 420, 30, header="Fiona")
    put(c, kb, bub, 160, 790 + (1 - p2) * 20, p2)
    p3 = back_out(prog(t, 7.6, 8.2))
    if p3 > 0:
        pill(c, "✓  Decision recorded", 640, 830, GREEN, (255, 255, 255), 32, "bold", clamp(p3), max(0.05, p3), anchor="cc")


WATERFALL = [("Rent", 630000, "start"), ("Fees", -94320, "minus"), ("Set-up", -36000, "minus"), ("Repairs", -360300, "minus"),
             ("Deposit", 248077, "flag"), ("Paid", 387457, "end")]


def gbp(p: int) -> str:
    s = f"£{abs(p) // 100:,}.{abs(p) % 100:02d}"
    return ("−" + s) if p < 0 else ("+" + s if p > 0 and False else s)


def s_explain(c, t, d):
    # part A (0-5.5): waterfall; part B (5.5-10): chancellor
    if t < 5.6:
        a = 1 - prog(t, 5.2, 5.6)
        headline(c, ["It explains itself."], 160, 150, t, 0.1, size=92, face="dblack", a=a)
        text(c, "Where your October money went", 160, 268, "semi", 40, MUTED, ease_out(prog(t, 0.4, 0.9)) * a)
        # mini phone with video thumb
        pp = ease_out(prog(t, 0.2, 0.9)) * a
        k, fr, m = rrect_sprite(300, 560, 44, (18, 18, 22), 0.2)
        put(c, k, fr, 160 - m, 380 - m, pp)
        k2, th, m2 = rrect_sprite(272, 340, 26, ACCENT)
        put(c, k2, th, 174, 450, pp)
        kp, play = circle_sprite(96, (255, 255, 255))
        put(c, kp, play, 310, 620, pp, 1.0, "cc")
        tri = Image.new("RGBA", (40, 44), (0, 0, 0, 0))
        ImageDraw.Draw(tri).polygon([(4, 0), (40, 22), (4, 44)], fill=ACCENT + (255,))
        put(c, "tri", tri, 316, 620, pp, 1.0, "cc")
        text(c, "0:41 · voiced", 310, 820, "semi", 26, MUTED, pp, "ct")
        # waterfall
        gx, gy, gh = 620, 380, 520
        scale = gh / 630000
        run = 0
        for i, (lab, v, kind) in enumerate(WATERFALL):
            at = 0.6 + i * 0.55
            p = ease_out(prog(t, at, at + 0.5)) * a
            if kind == "start":
                top, bot, col = 630000, 0, GREEN
                run = 630000
            elif kind == "end":
                top, bot, col = v, 0, ACCENT
            else:
                nxt = run + v
                top, bot = max(run, nxt), min(run, nxt)
                col = AMBER if kind == "flag" else RED
                run = nxt
            bx = gx + i * 200
            y_top, y_bot = gy + gh - top * scale, gy + gh - bot * scale
            hh = (y_bot - y_top) * (p if p > 0 else 0)
            if p > 0:
                card(c, bx, y_bot - hh if kind in ("start", "end", "flag") else y_top, 150, max(4, hh), 12, col, 0, alpha=1.0 * a)
                amt = gbp(v) if kind != "flag" else "+" + gbp(v)
                text(c, amt, bx + 75, y_top - 52, "bold", 30, col if kind != "start" else GREEN, p, "ct")
                text(c, lab, bx + 75, gy + gh + 22, "semi", 30, INK, p, "ct")
                if kind == "flag":
                    text(c, "not yours", bx + 75, gy + gh + 62, "semi", 26, AMBER, p, "ct")
                if kind == "end":
                    text(c, "= bank ✓", bx + 75, gy + gh + 62, "bold", 26, GREEN, p, "ct")
        return
    t2 = t - 5.6
    headline(c, ["The Chancellor's", "April 2027 change"], 160, 140, t2, 0.0, size=84, face="dblack")
    rows = [("Basic rate", 20, 22), ("Higher rate", 40, 42), ("Top rate", 45, 47)]
    for i, (lab, b, af) in enumerate(rows):
        y = 400 + i * 120
        p = ease_out(prog(t2, 0.4 + i * 0.25, 1.2 + i * 0.25))
        text(c, lab, 160, y, "semi", 36, INK, p)
        card(c, 460, y + 2, 560 * b / 50 * p + 4, 22, 11, LINE, 0, alpha=p)
        card(c, 460, y + 32, 560 * af / 50 * p + 4, 22, 11, RED, 0, alpha=p)
        text(c, f"{b}% → {af}%", 460 + 560 * af / 50 + 30, y + 14, "bold", 36, RED, p)
    p = ease_out(prog(t2, 1.6, 2.2))
    card(c, 1180, 380, 600, 380, 30, CARD, 0.12, alpha=p)
    text(c, "Tax on Helen's flats", 1220, 420, "semi", 34, MUTED, p)
    text(c, "£12,658.75", 1220, 480, "bold", 52, MUTED, p)
    text(c, "→ £13,196.54", 1220, 548, "bold", 60, INK, p)
    p2 = back_out(prog(t2, 2.4, 2.9))
    if p2 > 0:
        pill(c, "+£537.79 a year", 1220, 650, RED_SOFT, RED, 36, "bold", clamp(p2), max(0.05, p2))
    p3 = ease_out(prog(t2, 2.9, 3.4))
    k, tile, m = rrect_sprite(84, 84, 16, GREEN)
    put(c, k, tile, 1180 - m + 20, 800 - m, p3)
    text(c, "XLS", 1180 + 62, 842, "bold", 26, (255, 255, 255), p3, "cc")
    text(c, "Before / after spreadsheet", 1300, 820, "semi", 34, INK, p3)


def s_devin(c, t, d):
    headline(c, ["Devin is the", "main agent."], 160, 170, t, 0.1, size=96, face="dblack")
    text(c, "Ask for anything. It does the work end to end.", 160, 420, "med", 40, MUTED, ease_out(prog(t, 0.7, 1.2)))
    text(c, "Every figure it states must carry a Lean certificate.", 160, 476, "med", 34, MUTED, ease_out(prog(t, 1.0, 1.5)))
    p = back_out(prog(t, 2.0, 2.5))
    if p > 0:
        pill(c, "COMING NEXT", 160, 600, AMBER, (255, 255, 255), 30, "bold", clamp(p), max(0.05, p))
    pb = ease_out(prog(t, 2.4, 2.9))
    kb, bub = wa_bubble("File my quarterly update", True, 520, 34, header="Helen")
    put(c, kb, bub, 160 - 40, 670 + (1 - pb) * 20 - 40, pb)
    items = [("Devin prepares the MTD update", 3.4), ("Lean proves every box", 4.6), ("Fiona approves once", 5.8), ("Submitted to HMRC", 7.2)]
    pc = ease_out(prog(t, 2.8, 3.4))
    card(c, 1040, 300, 720, 560, 32, CARD, 0.12, alpha=pc)
    pill(c, "Coming next", 1720, 330, AMBER_SOFT, (150, 98, 8), 26, "bold", pc, anchor="tr")
    text(c, "Quarterly update · end to end", 1090, 340, "bold", 34, INK, pc)
    for i, (s, at) in enumerate(items):
        y = 430 + i * 104
        done = prog(t, at, at + 0.4)
        a = ease_out(prog(t, at - 0.6, at - 0.2)) * pc
        if done > 0:
            ck, cs = check_sprite(52, GREEN if i != 2 else ACCENT)
            put(c, ck, cs, 1116, y + 26, a, back_out(done), "cc")
        else:
            k_, ring = circle_sprite(52, LINE)
            put(c, k_, ring, 1116, y + 26, a, 1.0, "cc")
        text(c, s, 1166, y + 6, "bold" if i == 2 else "semi", 38, ACCENT if i == 2 else INK, a)
        if i == 2:
            text(c, "the only human step", 1166, y + 56, "med", 26, ACCENT, a)


FEATURES = [("WhatsApp", GREEN), ("Telegram", ACCENT), ("iMessage", ACCENT), ("ElevenLabs calls & voice notes", INK),
            ("Devin agent", INK), ("Lean 4 proofs", GREEN), ("Rule-change news (GOV.UK)", AMBER),
            ("Excel · Word · PowerPoint · PDF", GREEN), ("Shared links", ACCENT), ("Paste a key → connected", RED)]


def s_features(c, t, d):
    headline(c, ["Everything, where people already work."], 160, 150, t, 0.0, size=72, face="dblack")
    cols, cw, ch, gx, gy = 5, 306, 230, 22, 26
    x0, y0 = 160, 330
    for i, (s, col) in enumerate(FEATURES):
        r, cc = divmod(i, cols)
        at = 0.5 + i * 0.16
        p = back_out(prog(t, at, at + 0.45))
        if p <= 0:
            continue
        x, y = x0 + cc * (cw + gx), y0 + r * (ch + gy)
        card(c, x, y, cw, ch, 26, CARD, 0.10, alpha=clamp(p * 2), scale=max(0.05, 0.6 + 0.4 * p))
        kd, dot = circle_sprite(22, col)
        put(c, kd, dot, x + 30, y + 30, clamp(p * 2))
        lines = wrap(s, "bold", 34, cw - 60)
        for j, ln in enumerate(lines):
            text(c, ln, x + 30, y + 78 + j * 44, "bold", 34, INK, clamp(p * 2))


def s_end(c, t, d):
    p = ease_out(prog(t, 0.1, 0.9))
    text(c, "Proven", W / 2, 330 + (1 - p) * 40, "dblack", 200, INK, p, "ct")
    kc, dot = circle_sprite(34, ACCENT)
    put(c, kc, dot, W / 2 + font("dblack", 200).getlength("Proven") / 2 + 20, 520 + (1 - p) * 40, p)
    p2 = ease_out(prog(t, 0.7, 1.3))
    text(c, "The agent in the middle whose numbers come with proofs.", W / 2, 620, "semi", 48, INK, p2, "ct")
    p3 = ease_out(prog(t, 1.2, 1.8))
    text(c, "Alfrd × Cognition  ·  Agents in the Middle", W / 2, 720, "bold", 38, ACCENT, p3, "ct")
    text(c, "Keane & Keith synthetic data, Alfrd (CC BY 4.0)", W / 2, 960, "med", 28, MUTED, p3, "ct")


SCENES = [
    (0.0, 6.0, "", s_cold),
    (6.0, 15.0, "The brief", s_brief),
    (15.0, 22.0, "The mess", s_mess),
    (22.0, 36.0, "The pipeline", s_pipeline),
    (36.0, 50.0, "Advise", s_advise),
    (50.0, 60.0, "Catches the risk", s_catch),
    (60.0, 70.0, "Explains itself", s_explain),
    (70.0, 80.0, "Devin", s_devin),
    (80.0, 88.0, "Features", s_features),
    (88.0, 92.0, "", s_end),
]


def render_frame(t: float) -> Image.Image:
    bg = background()
    ox = int(200 + 60 * math.sin(t * 0.13))
    oy = int(200 + 40 * math.cos(t * 0.11))
    c = bg.crop((ox, oy, ox + W, oy + H))
    for i, (a, b, label, fn) in enumerate(SCENES):
        if a <= t < b or (i == len(SCENES) - 1 and t >= a):
            lt, dur = t - a, b - a
            fade = min(prog(lt, 0, 0.35), 1 - prog(lt, dur - 0.35, dur)) if i not in (0,) else 1 - prog(lt, dur - 0.35, dur)
            if i == len(SCENES) - 1:
                fade = prog(lt, 0, 0.35)
            layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            if label or i > 0:
                chrome(layer, t, label, i, 1.0)
            fn(layer, lt, dur)
            if fade < 0.999:
                layer.putalpha(layer.getchannel("A").point(lambda v: int(v * fade)))
            c.alpha_composite(layer)
            break
    return c.convert("RGB")


def main() -> None:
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
            render_frame(t).save(p)
            print(p)
        return
    music = Path(a.music)
    dur = a.t1 - a.t0
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-"]
    if music.exists():
        cmd += ["-ss", f"{a.t0}", "-i", str(music), "-filter_complex",
                f"[1:a]atrim=0:{dur},afade=t=in:st=0:d=0.6,afade=t=out:st={max(0, dur - 3)}:d=3[aud]",
                "-map", "0:v", "-map", "[aud]", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
            "-t", f"{dur}", a.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    n = int(round(dur * FPS))
    t0 = time.time()
    for i in range(n):
        t = a.t0 + i / FPS
        proc.stdin.write(render_frame(t).tobytes())
        if i % 125 == 0:
            el = time.time() - t0
            print(f"frame {i}/{n}  t={t:5.1f}s  {el:5.1f}s elapsed", flush=True)
    proc.stdin.close()
    proc.wait()
    print(f"done in {time.time() - t0:.1f}s -> {a.out}")
    sys.exit(proc.returncode)


if __name__ == "__main__":
    main()
