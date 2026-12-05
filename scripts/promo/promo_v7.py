"""Alfie launch video v7 (v6 + real explainer video playing in the phone + Lean card) (v5 + tighter opening + fuller filing beat) (v3 + a 'how it works' beat; parallel segment render) - one human story, one font family, a 3D phone, an audible call.

    .venv/bin/python scripts/promo/dialogue.py                        # once: ElevenLabs call lines (cached)
    .venv/bin/python scripts/promo/promo_v3.py --stills 9,16,24,32,48,55,61
    .venv/bin/python scripts/promo/promo_v3.py                        # -> data/promo/proven_promo_v3.mp4
"""
from __future__ import annotations

import argparse
import array
import json
import math
import subprocess
import sys
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import promo as P  # noqa: E402  (sprite helpers, grain/vignette post, backgrounds)

ROOT = P.ROOT
OUT = ROOT / "data" / "promo"
V3 = OUT / "v7"
W, H, FPS = P.W, P.H, P.FPS
INK, ACCENT, NAVY, WHITE, BG = P.INK, P.ACCENT, P.NAVY, P.WHITE, P.BG
GREEN = (30, 150, 90)
SOFT_INK = (90, 98, 115)
clamp, prog, ease_out, back_out, lerp, ease_in_out = P.clamp, P.prog, P.ease_out, P.back_out, P.lerp, P.ease_in_out

# ----------------------------------------------------------------------------- timeline
DLG = json.loads((V3 / "dialogue.json").read_text())
INS = 10.0  # the inserted 'how it works' beat
CADD = 6.8  # extra time in the 'Answers' beat for the in-phone video
CALL_RING, CALL_ACCEPT = 22.35 + INS + CADD, 24.75 + INS + CADD
_t = CALL_ACCEPT + 0.6
LINE_AT = []
for d in DLG:
    LINE_AT.append(_t)
    _t += d["duration"] + 0.5
CALL_END = _t - 0.5 + 0.3
B = {"a": 0.0, "b": 5.75, "c": 11.25, "w": 20.25 + CADD, "d": 20.25 + CADD + INS, "e": CALL_END + 1.4, }
B["pill"] = B["e"] + 7.5
B["f"] = B["pill"] + 1.7
B["end"] = B["f"] + 9.0
DURATION = B["end"] + 5.8

CAPTIONS = [  # (line index, spoken share, speaker, caption text)
    (0, "Hi Fiona, it's the Keane and Keith assistant.", "Assistant", "Hi Fiona, it's the Keane and Keith assistant."),
    (0, "Helen's new tenant paid a two thousand four hundred and eighty pound deposit, and it isn't protected yet.", "Assistant",
     "Helen's new tenant paid a £2,480 deposit, and it isn't protected yet."),
    (0, "Shall I message her to sort it today?", "Assistant", "Shall I message her to sort it today?"),
    (1, "Yes please, do it now.", "Fiona", "Yes please, do it now."),
    (2, "Done. I've sent Helen the steps and copied you in.", "Assistant", "Done. I've sent Helen the steps and copied you in."),
]


def caption_windows():
    out = []
    for li, d in enumerate(DLG):
        parts = [c for c in CAPTIONS if c[0] == li]
        total = sum(len(c[1]) for c in parts)
        t = LINE_AT[li]
        for c in parts:
            dur = d["duration"] * len(c[1]) / total
            out.append((t, t + dur, c[2], c[3]))
            t += dur
    return out


CAPS = caption_windows()

# ----------------------------------------------------------------------------- audio
MUSIC_SKIP = 0.28  # seconds trimmed from the music lead-in


def build_audio() -> Path:
    """Dialogue placed on the timeline + the ElevenLabs music track, ducked to 15% under speech."""
    out = V3 / "mix.m4a"
    dlg = V3 / "dialogue.wav"
    inputs, filt = [], []
    for i, d in enumerate(DLG):
        inputs += ["-i", d["file"]]
        ms = int(LINE_AT[i] * 1000)
        filt.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo,adelay={ms}|{ms},volume=2.0[d{i}]")
    n = len(DLG)
    ms = int((B["c"] + PLAY0) * 1000)
    inputs += ["-ss", f"{EXP_SRC0}", "-t", f"{PLAY_LEN}", "-i", EXPLAINER]
    filt.append(f"[{n}:a]aresample=44100,aformat=channel_layouts=stereo,afade=t=in:st=0:d=0.12,"
                f"afade=t=out:st={PLAY_LEN - 0.25:.2f}:d=0.25,adelay={ms}|{ms},volume=1.7[d{n}]")
    filt.append("".join(f"[d{i}]" for i in range(len(DLG) + 1)) + f"amix=inputs={len(DLG) + 1}:normalize=0,apad,atrim=0:{DURATION}[out]")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", *inputs, "-filter_complex", ";".join(filt), "-map", "[out]", str(dlg)], check=True)
    a, b = LINE_AT[0] - 0.5, CALL_END + 0.2
    a2, b2 = B["c"] + PLAY0 - 0.2, B["c"] + PLAY0 + PLAY_LEN
    win = lambda x, y: f"clip((t-{x - 0.5:.2f})/0.5,0,1)*clip(({y + 0.6:.2f}-t)/0.6,0,1)"  # noqa: E731
    duck = f"volume='1-0.88*max({win(a, b)},{win(a2, b2)})':eval=frame"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", str(MUSIC_SKIP), "-i", str(OUT / "music.mp3"), "-i", str(dlg), "-filter_complex",
                    f"[0:a]atrim=0:{DURATION},asetpts=PTS-STARTPTS,{duck},afade=t=in:st=0:d=0.12,afade=t=out:st={DURATION - 3.5:.2f}:d=3.5[m];"
                    f"[m][1:a]amix=inputs=2:normalize=0,alimiter=limit=0.95[o]", "-map", "[o]", "-c:a", "aac", "-b:a", "192k", str(out)], check=True)
    return out


@lru_cache(maxsize=1)
def envelope() -> list[float]:
    """Per-frame loudness of the dialogue (drives the waveform)."""
    raw = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", str(V3 / "dialogue.wav"), "-ac", "1", "-ar", "8000",
                                   "-f", "s16le", "-"])
    s = array.array("h", raw)
    per = 8000 // FPS
    env = []
    for i in range(0, len(s), per):
        chunk = s[i:i + per]
        env.append(math.sqrt(sum(v * v for v in chunk) / max(1, len(chunk))) / 32768 if chunk else 0.0)
    peak = max(env) or 1
    return [min(1.0, v / peak * 1.4) for v in env]


# ----------------------------------------------------------------------------- text (one family: Inter Regular + SemiBold)


def words_in(c, s, x, y, t, start, size=76, face="semi", color=INK, accent_words=(), per=0.09, a=1.0, anchor="l"):
    f = P.font(face, size)
    sp = f.getlength(" ")
    total = sum(f.getlength(w) for w in s.split()) + sp * (len(s.split()) - 1)
    cx = x - total / 2 if anchor == "c" else x
    for i, w in enumerate(s.split()):
        p = ease_out(prog(t, start + i * per, start + i * per + 0.6))
        if p > 0:
            col = ACCENT if w.strip(".,") in accent_words else color
            P.text(c, w, cx, y + (1 - p) * 26, face, size, col, p * a)
        cx += f.getlength(w) + sp


def _word_sprite(w, face, size, color, r):
    key = f"wb|{w}|{face}|{size}|{color}|{r}"
    if key not in P._cache:
        k, spr = P.text_sprite(w, face, size, color)
        if r > 0:
            pad = r * 3
            big = Image.new("RGBA", (spr.width + 2 * pad, spr.height + 2 * pad), (0, 0, 0, 0))
            big.alpha_composite(spr, (pad, pad))
            spr = big.filter(ImageFilter.GaussianBlur(r))
        P._cache[key] = (spr, r * 3 if r > 0 else 0)
    return key, P._cache[key]


def line(c, s, cx, y, t, t_in, t_out=None, size=72, color=INK, accent=(), face="reg", per=0.12, a=1.0):
    """Reference-style line: words arrive one at a time (blur -> sharp, short rise, fade in);
    on exit each word fades, rises and softens. Centred on cx."""
    f = P.font(face, size)
    words = s.split()
    accent = {x.strip(".,:") for x in accent}
    faces = ["semi" if w.strip(".,:") in accent else face for w in words]
    widths = [P.font(fc, size).getlength(w) for w, fc in zip(words, faces)]
    sp = f.getlength(" ")
    x = cx - (sum(widths) + sp * (len(words) - 1)) / 2
    for i, (w, fc, ww) in enumerate(zip(words, faces, widths)):
        p = ease_out(prog(t, t_in + i * per, t_in + i * per + 0.6))
        q = ease_out(prog(t, t_out + i * 0.05, t_out + i * 0.05 + 0.45)) if t_out is not None else 0.0
        alpha = p * (1 - q) * a
        if alpha > 0.01:
            r = int(round(7 * (1 - p) + 5 * q))
            col = ACCENT if w.strip(".,:") in accent else color
            k, (spr, pad) = _word_sprite(w, fc, size, col, r)
            P.put(c, k, spr, x - P.OFF - pad, y - P.OFF - pad + (1 - p) * 26 - q * 22, alpha)
        x += ww + sp


TEXT_CX = 600  # centre of the free area beside the phone


# ----------------------------------------------------------------------------- phone

PW, PH = 430, 880
SW, SH, INSET = PW - 20, PH - 20, 10


def _solve(A, b):
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        M[col], M[piv] = M[piv], M[col]
        for r in range(n):
            if r != col and M[r][col]:
                f = M[r][col] / M[col][col]
                for k in range(col, n + 1):
                    M[r][k] -= f * M[col][k]
    return [M[i][n] / M[i][i] for i in range(n)]


def persp_coeffs(dst, src):
    A, b = [], []
    for (x, y), (X, Y) in zip(dst, src):
        A.append([x, y, 1, 0, 0, 0, -x * X, -y * X]); b.append(X)
        A.append([0, 0, 0, x, y, 1, -x * Y, -y * Y]); b.append(Y)
    return _solve(A, b)


def project(yaw, pitch, roll, cx, cy, scale=1.0, f=2600.0):
    ya, pi, ro = math.radians(yaw), math.radians(pitch), math.radians(roll)
    pts = []
    for (x, y) in ((-PW / 2, -PH / 2), (PW / 2, -PH / 2), (PW / 2, PH / 2), (-PW / 2, PH / 2)):
        x, y = x * scale, y * scale
        x, y = x * math.cos(ro) - y * math.sin(ro), x * math.sin(ro) + y * math.cos(ro)
        x, z = x * math.cos(ya), -x * math.sin(ya)
        y, z = y * math.cos(pi) - z * math.sin(pi), y * math.sin(pi) + z * math.cos(pi)
        k = f / (f + z)
        pts.append((cx + x * k, cy + y * k))
    return pts


@lru_cache(maxsize=1)
def phone_body():
    S = 2
    img = Image.new("RGBA", (PW * S, PH * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, PW * S - 1, PH * S - 1), 68 * S, fill=(58, 60, 68, 255))
    d.rounded_rectangle((3 * S, 3 * S, PW * S - 1 - 3 * S, PH * S - 1 - 3 * S), 65 * S, fill=(14, 15, 19, 255))
    return img.resize((PW, PH), Image.LANCZOS)


@lru_cache(maxsize=1)
def screen_mask():
    S = 2
    m = Image.new("L", (SW * S, SH * S), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, SW * S - 1, SH * S - 1), 58 * S, fill=255)
    return m.resize((SW, SH), Image.LANCZOS)


@lru_cache(maxsize=1)
def reflection():
    g = Image.new("L", (SW, SH), 0)
    d = ImageDraw.Draw(g)
    for i in range(SW + SH):
        a = max(0, 26 - abs(i - (SW + SH) * 0.32) * 0.09)
        d.line([(i, 0), (i - SH, SH)], fill=int(a))
    out = Image.new("RGBA", (SW, SH), (255, 255, 255, 0))
    out.putalpha(g)
    return out


@lru_cache(maxsize=1)
def island():
    S = 4
    img = Image.new("RGBA", (126 * S, 36 * S), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, 126 * S - 1, 36 * S - 1), 18 * S, fill=(0, 0, 0, 255))
    return img.resize((126, 36), Image.LANCZOS)


@lru_cache(maxsize=2)
def shadow_sprite(dark):
    img = Image.new("RGBA", (PW + 300, PH + 300), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((150, 150, 150 + PW, 150 + PH), 70, fill=(10, 18, 40, 150 if dark else 70))
    return img.filter(ImageFilter.GaussianBlur(40))


def compose_phone(screen: Image.Image) -> Image.Image:
    ph = phone_body().copy()
    scr = screen.convert("RGBA")
    scr.alpha_composite(reflection())
    scr.putalpha(screen_mask())
    ph.alpha_composite(scr, (INSET, INSET))
    ph.alpha_composite(island(), ((PW - 126) // 2, INSET + 16))
    return ph


def draw_phone(c, screen, t, cx=1300, cy=560, extra=None, dark=False):
    """3D phone: slow yaw/pitch/roll drift + float bob + buzz; `extra` adds (dx, dy, dyaw, dpitch, droll, scale)."""
    dx, dy, dyaw, dpit, drol, sc = extra or (0, 0, 0, 0, 0, 1.0)
    yaw = -10 + 7 * math.sin(t * 0.33) + dyaw
    pitch = 5 * math.sin(t * 0.27 + 1.0) + dpit
    roll = 2.2 * math.sin(t * 0.21 + 2.0) + drol
    bob = 12 * math.sin(t * 0.9)
    cx, cy = cx + dx, cy + dy + bob
    pts = project(yaw, pitch, roll, cx, cy, sc)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    x0, y0, x1, y1 = int(min(xs)) - 2, int(min(ys)) - 2, int(max(xs)) + 2, int(max(ys)) + 2
    sh = shadow_sprite(dark)
    P.paste(c, sh, cx - sh.width / 2 + 40 + yaw * 2, cy - sh.height / 2 + 60)
    flat = compose_phone(screen)
    coeffs = persp_coeffs([(x - x0, y - y0) for x, y in pts], [(0, 0), (PW, 0), (PW, PH), (0, PH)])
    warped = flat.transform((x1 - x0, y1 - y0), Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    P.paste(c, warped, x0, y0)


def buzz(t, times, frames=9):
    """Short lateral shake + roll jitter after each event time."""
    for at in times:
        k = (t - at) * FPS
        if 0 <= k < frames:
            s = 1 if int(k) % 2 == 0 else -1
            return (s * 4.5, 0, 0, 0, s * 1.0, 1.0)
    return (0, 0, 0, 0, 0, 1.0)


def ring_buzz(t):
    if CALL_RING <= t < CALL_ACCEPT:
        ph = (t - CALL_RING) % 0.7
        if ph < 0.42:
            s = 1 if int(t * FPS) % 2 == 0 else -1
            return (s * 5, 0, 0, 0, s * 1.2, 1.0)
    return (0, 0, 0, 0, 0, 1.0)


# ----------------------------------------------------------------------------- phone screens (drawn flat, before the transform)


def _bubble(text, out, maxw=300, size=27):
    key = f"v3b|{text}|{out}|{maxw}|{size}"
    if key in P._cache:
        return P._cache[key]
    lines = P.wrap(text, "reg", size, maxw - 36)
    f = P.font("reg", size)
    lh = int(size * 1.3)
    w = int(max(f.getlength(l) for l in lines) + 36)
    h = len(lines) * lh + 24
    S = 2
    img = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    ImageDraw.Draw(img).rounded_rectangle((0, 0, w * S - 1, h * S - 1), 22 * S, fill=(ACCENT if out else (236, 238, 243)) + (255,))
    img = img.resize((w, h), Image.LANCZOS)
    d = ImageDraw.Draw(img)
    for i, l in enumerate(lines):
        d.text((18, 11 + i * lh), l, font=f, fill=(WHITE if out else INK) + (255,))
    P._cache[key] = img
    return img


def _typing(t):
    img = Image.new("RGBA", (92, 50), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, 91, 49), 22, fill=(236, 238, 243, 255))
    for i in range(3):
        r = 5 + 2.5 * max(0, math.sin(((t * 3 - i * 0.33) % 1) * math.pi))
        cx = 26 + i * 20
        d.ellipse((cx - r, 25 - r, cx + r, 25 + r), fill=(150, 156, 168, 255))
    return img


def _video_thumb():
    key = "v3thumb"
    if key not in P._cache:
        w, h = 300, 200
        img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), 44, fill=P.DEEP + (255,))
        d.ellipse((w - 50, h - 50, w + 50, h + 50), fill=(255, 255, 255, 235))
        d.polygon([(w - 16, h - 26), (w + 28, h), (w - 16, h + 26)], fill=P.DEEP + (255,))
        img = img.resize((w, h), Image.LANCZOS)
        ImageDraw.Draw(img).text((18, h - 40), "Where your money went", font=P.font("semi", 20), fill=(220, 228, 255, 255))
        P._cache[key] = img
    return P._cache[key]


def _excel_chip():
    key = "v3xl"
    if key not in P._cache:
        w, h = 236, 64
        img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), 30, fill=(236, 238, 243, 255))
        d.rounded_rectangle((16, 16, 16 + 64, h * 2 - 16), 12, fill=(33, 140, 80, 255))
        img = img.resize((w, h), Image.LANCZOS)
        d = ImageDraw.Draw(img)
        d.text((24, 32), "X", font=P.font("semi", 22), fill=WHITE + (255,), anchor="mm")
        d.text((56, 32), "The working.xlsx", font=P.font("semi", 21), fill=INK + (255,), anchor="lm")
        P._cache[key] = img
    return P._cache[key]


def _header(scr, title="Keane & Keith"):
    d = ImageDraw.Draw(scr)
    d.rectangle((0, 0, SW, 130), fill=(250, 250, 252, 255))
    d.line([(0, 130), (SW, 130)], fill=(232, 234, 240, 255), width=1)
    k, av = P.circle_sprite(48, ACCENT)
    P.paste(scr, av, SW / 2 - 24, 62)
    d.text((SW / 2, 86), "KK", font=P.font("semi", 18), fill=WHITE + (255,), anchor="mm")
    d.text((SW / 2, 117), title, font=P.font("semi", 18), fill=INK + (255,), anchor="mm")


def chat_screen(t, msgs):
    """msgs: list of (at, kind, payload) with kind in out/in/typing/thumb/xl/stamp. Bottom-anchored stack."""
    scr = Image.new("RGBA", (SW, SH), (255, 255, 255, 255))
    items = []
    for at, kind, payload in msgs:
        if t < at:
            continue
        if kind == "typing":
            if t < payload:
                items.append((at, _typing(t), False))
            continue
        if kind == "thumb":
            items.append((at, _video_thumb(), False))
        elif kind == "xl":
            items.append((at, _excel_chip(), False))
        else:
            items.append((at, _bubble(payload, kind == "out"), kind == "out"))
    y = SH - 40
    for at, img, out in reversed(items):
        p = ease_out(prog(t, at, at + 0.35))
        x = SW - img.width - 22 if out else 22
        P.paste(scr, P.with_alpha(f"v3i{id(img)}", img, p) if p < 1 else img, x, y - img.height + (1 - p) * 24)
        y -= img.height + 14
    _header(scr)
    return scr


def call_screen(t):
    scr = Image.new("RGBA", (SW, SH), (12, 18, 38, 255))
    P.paste(scr, P.glow_sprite(700, ACCENT, 90), SW / 2 - 350, 40)
    d = ImageDraw.Draw(scr)
    ringing = t < CALL_ACCEPT
    cx, cy = SW / 2, 300
    for i in range(3):
        ph_ = ((t * 0.8) + i / 3) % 1.0
        r = int(90 + ph_ * 90)
        k, ring = P.circle_sprite(r * 2, (110, 145, 255, int(80 * (1 - ph_))))
        P.paste(scr, ring, cx - r, cy - r)
    k, av = P.circle_sprite(150, ACCENT)
    P.paste(scr, av, cx - 75, cy - 75)
    d.text((cx, cy), "KK", font=P.font("semi", 52), fill=WHITE + (255,), anchor="mm")
    d.text((cx, cy + 130), "Keane & Keith", font=P.font("semi", 32), fill=WHITE + (255,), anchor="mm")
    d.text((cx, cy + 170), "assistant", font=P.font("semi", 32), fill=WHITE + (255,), anchor="mm")
    d.text((cx, cy + 214), "Incoming call" if ringing else "Connected", font=P.font("reg", 22), fill=(165, 180, 220, 255), anchor="mm")
    if ringing:
        for x, col in ((cx - 110, (220, 70, 70)), (cx + 110, (40, 175, 95))):
            k, b = P.circle_sprite(96, col)
            P.paste(scr, b, x - 48, SH - 190)
    else:
        env = envelope()
        i0 = int(t * FPS)
        n = 26
        for j in range(n):
            v = env[i0 - (n - 1 - j)] if 0 <= i0 - (n - 1 - j) < len(env) else 0
            v = v * (0.55 + 0.45 * abs(math.sin(j * 1.7 + t * 6)))
            bh = 6 + v * 112
            bx = SW / 2 - n * 13 / 2 + j * 13
            d.rounded_rectangle((bx, 615 - bh / 2, bx + 7, 615 + bh / 2), 4, fill=(130, 160, 255, 255))
        k, b = P.circle_sprite(90, (220, 70, 70))
        P.paste(scr, b, cx - 45, SH - 150)
    return scr


def stamp_screen(t):
    scr = Image.new("RGBA", (SW, SH), (255, 255, 255, 255))
    b = _bubble("£6,979.11 by 31 January.", False, 340, 30)
    P.paste(scr, b, 22, 380)
    p = back_out(prog(t, 1.2, 1.7))
    if p > 0:
        w, h = 200, 60
        img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        dd = ImageDraw.Draw(img)
        dd.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), 60, fill=(229, 245, 236, 255), outline=GREEN + (255,), width=4)
        img = img.resize((w, h), Image.LANCZOS)
        ck, cs = P.check_sprite(32, GREEN)
        img.alpha_composite(cs, (18, 14))
        ImageDraw.Draw(img).text((60, 30), "proved", font=P.font("semi", 24), fill=GREEN + (255,), anchor="lm")
        img = img.rotate(-6, resample=Image.BICUBIC, expand=True)
        s = max(0.05, p)
        img = img.resize((max(1, int(img.width * s)), max(1, int(img.height * s))), Image.LANCZOS)
        P.paste(scr, P.with_alpha(f"stamp{s:.2f}", img, clamp(p * 2)), 22 + b.width - img.width / 2 - 30, 380 + b.height + 20 - img.height / 2 + 30)
    _header(scr)
    return scr


def approve_screen(t, tap_at):
    scr = Image.new("RGBA", (SW, SH), (246, 247, 250, 255))
    d = ImageDraw.Draw(scr)
    card_y = 260
    k, cd, m = P.rrect_sprite(SW - 44, 360, 28, WHITE, 0.10, P.BORDER)
    P.paste(scr, cd, 22 - m, card_y - m)
    d.text((48, card_y + 40), "Quarterly update", font=P.font("semi", 32), fill=INK + (255,))
    d.text((48, card_y + 90), "Prepared and checked.", font=P.font("reg", 24), fill=SOFT_INK + (255,))
    d.text((48, card_y + 124), "Ready for your approval.", font=P.font("reg", 24), fill=SOFT_INK + (255,))
    done = t >= tap_at + 0.25
    bx, by, bw, bh = 48, card_y + 220, SW - 96, 84
    k, btn, _ = P.rrect_sprite(bw, bh, 42, GREEN if done else ACCENT)
    press = 1 - 0.05 * math.sin(math.pi * prog(t, tap_at - 0.1, tap_at + 0.2))
    if press < 1:
        btn = btn.resize((int(bw * press), int(bh * press)), Image.LANCZOS)
    P.paste(scr, btn, bx + (bw - btn.width) / 2, by + (bh - btn.height) / 2)
    d.text((bx + bw / 2, by + bh / 2), "Approved" if done else "Approve", font=P.font("semi", 30), fill=WHITE + (255,), anchor="mm")
    rp = prog(t, tap_at, tap_at + 0.6)
    if 0 < rp < 1:
        r = 20 + 70 * ease_out(rp)
        ov = Image.new("RGBA", scr.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov).ellipse((bx + bw / 2 - r, by + bh / 2 - r, bx + bw / 2 + r, by + bh / 2 + r), outline=(255, 255, 255, int(220 * (1 - rp))), width=5)
        scr.alpha_composite(ov)
    fp = prog(t, tap_at - 0.8, tap_at)
    if fp < 1 or t < tap_at + 0.4:
        fy = lerp(by + 260, by + bh / 2, ease_out(fp))
        k, dot = P.circle_sprite(56, (20, 23, 31, 70))
        P.paste(scr, dot, bx + bw / 2 - 28, fy - 28)
    _header(scr)
    return scr


# ----------------------------------------------------------------------------- beats


def beat_a(t):
    c = P.bg_light(t, W / 2, H / 2, 60)
    line(c, "Alfie lets you live in the future.", W / 2, 490, t, 0.05, 2.55, 76, INK, ("Alfie",))
    line(c, "Your accountant's agents work overnight.", W / 2, 490, t, 2.85, 5.25, 68, INK, ("overnight.",))
    return c


C_MSGS = [(0.8, "out", "How much should I put aside for tax?"), (1.6, "typing", 2.8),
          (2.8, "in", "£6,979.11 by 31 January."), (3.8, "thumb", None), (4.7, "xl", None)]


def beat_b(t):
    c = P.bg_light(t, 1300, 560, 70)
    line(c, "And you just text.", TEXT_CX, 500, t, 0.2, 5.2, 72, INK, ("text.",))
    p = prog(t, 0.9, 2.4)
    e = back_out(p, 1.2)
    extra = (lerp(500, 0, e), lerp(700, 0, e), lerp(-38, 0, e), lerp(30, 0, e), lerp(-14, 0, e), 1.0)
    if p > 0:
        draw_phone(c, chat_screen(0, []), B["b"] + t, extra=extra)
    return c


EXPLAINER = "/home/d/yastavulu/alfrd/data/storage/org_keane_keith/explainers/file_f4f1894b18b2_october_payout.mp4"
EXP_SRC0, PLAY_LEN = 8.55, 7.8     # two full narrated sentences of the real explainer
TAP_V, PLAY0 = 5.6, 6.5
SHRINK0 = PLAY0 + PLAY_LEN
THUMB = (22, 542, 322, 742)        # where the video thumbnail sits in the chat
EXP_DIR = V3 / "explainer"


def ensure_frames():
    if not EXP_DIR.exists() or len(list(EXP_DIR.glob("*.jpg"))) < 10:
        EXP_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-ss", f"{EXP_SRC0}", "-t", f"{PLAY_LEN}", "-i", EXPLAINER,
                        "-vf", f"fps={FPS},scale={SW}:-2", "-q:v", "2", str(EXP_DIR / "f_%04d.jpg")], check=True)


@lru_cache(maxsize=1)
def _n_frames():
    return len(list(EXP_DIR.glob("*.jpg")))


@lru_cache(maxsize=6)
def video_panel(i):
    fr = Image.open(EXP_DIR / f"f_{i + 1:04d}.jpg").convert("RGBA")
    panel = Image.new("RGBA", (SW, SH), fr.getpixel((4, 4)))
    panel.paste(fr, (0, (SH - fr.height) // 2))
    return panel


def video_chat_screen(t):
    """The chat; a tap lands on the video message, it expands to fill the phone, plays, and shrinks back."""
    scr = chat_screen(t, C_MSGS)
    tx, ty = (THUMB[0] + THUMB[2]) / 2, (THUMB[1] + THUMB[3]) / 2
    fp = prog(t, TAP_V - 0.7, TAP_V)
    if fp > 0 and t < TAP_V + 0.25:
        k, dot = P.circle_sprite(56, (20, 23, 31, 70))
        P.paste(scr, dot, tx - 28, lerp(ty + 240, ty, ease_out(fp)) - 28)
    rp = prog(t, TAP_V, TAP_V + 0.45)
    if 0 < rp < 1:
        r = 20 + 70 * ease_out(rp)
        ov = Image.new("RGBA", scr.size, (0, 0, 0, 0))
        ImageDraw.Draw(ov).ellipse((tx - r, ty - r, tx + r, ty + r), outline=(255, 255, 255, int(230 * (1 - rp))), width=5)
        scr.alpha_composite(ov)
    e = ease_in_out(prog(t, TAP_V + 0.2, PLAY0)) * (1 - ease_in_out(prog(t, SHRINK0, SHRINK0 + 0.7)))
    if e <= 0:
        return scr
    panel = video_panel(int(clamp((t - PLAY0) * FPS, 0, _n_frames() - 1)))
    if e >= 0.999:
        return panel.copy()
    x0, y0 = lerp(THUMB[0], 0, e), lerp(THUMB[1], 0, e)
    w, h = max(2, int(lerp(THUMB[2], SW, e) - x0)), max(2, int(lerp(THUMB[3], SH, e) - y0))
    small = panel.resize((w, h), Image.BILINEAR)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), int(lerp(22, 2, e)), fill=int(255 * clamp(e * 4)))
    small.putalpha(mask)
    P.paste(scr, small, x0, y0)
    return scr


def beat_c(t):
    c = P.bg_light(t, 1300, 560, 70)
    line(c, "Answers, with the working.", TEXT_CX, 500, t, 0.4, 4.9, 64, INK, ("working.",))
    line(c, "Confused by a number?", TEXT_CX, 500, t, 5.2, 7.6, 64, INK, ("number?",))
    line(c, "Alfie sends a video.", TEXT_CX, 500, t, 7.9, 10.8, 68, INK, ("video.",))
    line(c, "Made for you, in seconds.", TEXT_CX, 500, t, 11.1, 14.6, 64, INK, ("seconds.",))
    draw_phone(c, video_chat_screen(t), B["c"] + t, extra=buzz(t, [2.8, 3.8, 4.7]))
    return c


NODES = [("Twilio", "carries messages and calls"), ("Devin", "does the work"),
         ("Lean", "proves every number"), ("ElevenLabs", "gives it a voice")]
NODE_X = [220, 560, 900, 1240]
NODE_Y, NODE_D = 590, 190
ARR = [3.0, 4.5, 6.0, 7.5]      # when each node lights up
FLY0, FLY1 = 8.3, 8.9           # the pulse flies back into the phone
WF_CX, PHONE_DX, PHONE_SC = 730, 330, 0.78


def _pulse(c, x, y, a):
    if a <= 0.01:
        return
    P.put(c, "pulse_glow", P.glow_sprite(150, ACCENT, 235), x, y, a, 1.0, "cc")
    k, ring = P.circle_sprite(26, ACCENT)
    P.put(c, k, ring, x, y, a, 1.0, "cc")
    k, core = P.circle_sprite(12, WHITE)
    P.put(c, k, core, x, y, a, 1.0, "cc")


def beat_w(t):
    c = P.bg_light(t, 1300, 560, 70)
    line(c, "Behind every message,", WF_CX, 190, t, 0.2, 9.0, 64)
    line(c, "a team at work.", WF_CX, 284, t, 0.9, 9.05, 64, INK, ("team",))
    line(c, "Nothing reaches you unproven.", WF_CX, 880, t, 6.6, 9.0, 46, INK, ("unproven.",))
    out = 1 - ease_out(prog(t, 9.0, 9.5))
    x0, x1 = NODE_X[0], NODE_X[-1]
    lp = ease_in_out(prog(t, 1.6, 2.6))
    if lp > 0:
        P.card(c, x0, NODE_Y - 1, max(4, (x1 - x0) * lp), 3, 1, (205, 211, 225), 0, None, out)
    # pulse travelling between nodes (drawn behind the circles)
    px, travelling = float(NODE_X[0]), 0.0
    for i in range(1, 4):
        p = prog(t, ARR[i] - 0.6, ARR[i])
        px += (NODE_X[i] - NODE_X[i - 1]) * ease_in_out(p)
        if 0 < p < 1:
            travelling = min(1.0, p * 6, (1 - p) * 6)
    if px > x0 and t >= ARR[0]:
        P.card(c, x0, NODE_Y - 1, max(4, px - x0), 3, 1, ACCENT, 0, None, out)
    _pulse(c, px, NODE_Y, travelling * out)
    for i, (name, cap) in enumerate(NODES):
        ap = back_out(prog(t, 1.7 + i * 0.15, 2.2 + i * 0.15))
        if ap <= 0:
            continue
        end_active = ARR[i + 1] - 0.45 if i < 3 else FLY0 + 0.1
        active, done = ARR[i] <= t < end_active, t >= end_active
        pop = prog(t, ARR[i], ARR[i] + 0.5)
        sc = max(0.05, ap) * (1 + 0.24 * math.sin(math.pi * pop) * (1 - pop))
        a_ = clamp(ap * 2) * out
        P.card(c, NODE_X[i] - NODE_D / 2, NODE_Y - NODE_D / 2, NODE_D, NODE_D, NODE_D // 2, ACCENT if active else WHITE, 0.12,
               None if active else (ACCENT if done else P.BORDER), a_, sc if abs(sc - 1) > 0.012 else 1.0)
        P.text(c, name, NODE_X[i], NODE_Y, "semi", 30, WHITE if active else (INK if done else (150, 158, 175)), a_, "cc")
        cp = ease_out(prog(t, ARR[i] + 0.1, ARR[i] + 0.6))
        for j, ln in enumerate(P.wrap(cap, "reg", 28, 290)):
            P.text(c, ln, NODE_X[i], NODE_Y + NODE_D / 2 + 30 + j * 38 + (1 - cp) * 14, "reg", 28, SOFT_INK, cp * out, "ct")
    m = ease_in_out(prog(t, 0.8, 1.8)) * (1 - ease_in_out(prog(t, 9.15, 9.72)))
    bz = buzz(t, [FLY1], 7)
    draw_phone(c, chat_screen(99, C_MSGS), B["w"] + t, extra=(PHONE_DX * m + bz[0], 0, -5 * m, 0, bz[4], 1 - (1 - PHONE_SC) * m))
    if FLY0 <= t < FLY1 + 0.2:
        f = ease_in_out(prog(t, FLY0, FLY1))
        ax, ay, bx, by = NODE_X[3] + NODE_D / 2, NODE_Y, 1300 + PHONE_DX - 40, 560
        mx, my = (ax + bx) / 2, NODE_Y - 230
        qx = (1 - f) ** 2 * ax + 2 * (1 - f) * f * mx + f * f * bx
        qy = (1 - f) ** 2 * ay + 2 * (1 - f) * f * my + f * f * by
        _pulse(c, qx, qy, min(1.0, prog(t, FLY0, FLY0 + 0.12)) * (1 - prog(t, FLY1, FLY1 + 0.2)))
    return c


def beat_d(t):
    c = P.bg_navy(t)
    gt = B["d"] + t
    line(c, "It notices what you didn't ask.", TEXT_CX, 500, t, 0.3, CALL_ACCEPT - B["d"] - 0.2, 56, WHITE, ("didn't", "ask."))
    if gt < CALL_RING - 0.2:
        draw_phone(c, chat_screen(99, C_MSGS[-3:]), gt, dark=True)
    else:
        draw_phone(c, call_screen(gt), gt, extra=ring_buzz(gt), dark=True)
    for (a, b, who, txt) in CAPS:
        if a - 0.15 <= gt < b + 0.3:
            p = ease_out(prog(gt, a - 0.15, a + 0.2)) * (1 - prog(gt, b + 0.05, b + 0.3))
            P.text(c, who, TEXT_CX, 430, "semi", 32, (140, 170, 255) if who == "Assistant" else (255, 205, 120), p, "ct")
            for i, ln in enumerate(P.wrap(txt, "reg", 46, 840)):
                P.text(c, ln, TEXT_CX, 492 + i * 62, "reg", 46, WHITE, p, "ct")
    return c


LEAN_ROWS = ("Bank balance continues", "Payout matches the statement", "Tax bands applied", "Instalments cover the total")


def lean_screen(t):
    scr = Image.new("RGBA", (SW, SH), (255, 255, 255, 255))
    by = 170
    b = _bubble("£6,979.11 by 31 January.", False, 340, 30)
    P.paste(scr, b, 22, by)
    cw, ch = SW - 44, 350
    cin, cout = ease_out(prog(t, 0.4, 0.8)), ease_in_out(prog(t, 3.3, 3.75))
    a = cin * (1 - cout)
    if a > 0.01:
        k, base, m = P.rrect_sprite(cw, ch, 28, WHITE, 0.10, P.BORDER)
        img = base.copy()
        P.text(img, "Lean 4", m + 26, m + 22, "semi", 28, INK)
        avail = cw - 26 - 26 - 40
        size = next((z for z in (23, 22, 21, 20, 19, 18, 17) if max(P.font("reg", z).getlength(r) for r in LEAN_ROWS) <= avail), 17)
        for i, label in enumerate(LEAN_ROWS):
            at = 1.0 + i * 0.35
            p = ease_out(prog(t, at, at + 0.25))
            y = m + 84 + i * 48
            P.text(img, label, m + 26, y, "reg", size, INK, 0.35 + 0.65 * p)
            cp = back_out(prog(t, at, at + 0.3))
            if cp > 0:
                ck, cs = P.check_sprite(28, GREEN)
                P.put(img, ck, cs, m + cw - 40, y + 14, clamp(cp * 2), max(0.05, cp), "cc")
        fp = ease_out(prog(t, 2.5, 2.85))
        P.text(img, "12 of 12 proved", m + 26, m + 290 + (1 - fp) * 8, "semi", 24, GREEN, fp)
        if a < 1:
            img.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
        P.paste(scr, img, 22 - m, by + b.height + 30 - m + (1 - cin) * 24 + cout * 70)
    p = back_out(prog(t, 3.6, 4.1))
    if p > 0:
        w, h = 200, 60
        img = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
        dd = ImageDraw.Draw(img)
        dd.rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), 60, fill=(229, 245, 236, 255), outline=GREEN + (255,), width=4)
        img = img.resize((w, h), Image.LANCZOS)
        ck, cs = P.check_sprite(32, GREEN)
        img.alpha_composite(cs, (18, 14))
        ImageDraw.Draw(img).text((60, 30), "proved", font=P.font("semi", 24), fill=GREEN + (255,), anchor="lm")
        img = img.rotate(-6, resample=Image.BICUBIC, expand=True)
        z = max(0.05, p)
        img = img.resize((max(1, int(img.width * z)), max(1, int(img.height * z))), Image.LANCZOS)
        P.paste(scr, P.with_alpha(f"stamp7{z:.2f}", img, clamp(p * 2)), 22 + b.width - img.width / 2 - 30, by + b.height + 50 - img.height / 2)
    _header(scr)
    return scr


def beat_e(t):
    c = P.bg_light(t, 1300, 560, 70)
    line(c, "Every number is checked", TEXT_CX, 500, t, 0.2, 3.2, 62)
    line(c, "before you see it.", TEXT_CX, 500, t, 3.5, 7.1, 72, INK, ("see",))
    draw_phone(c, lean_screen(t), B["e"] + t)
    return c


def beat_pill(t):
    c = P.bg_light(t, W / 2, H / 2, 70)
    words = ["Asked.", "Answered.", "Proved."]
    i = min(2, int(t / 0.56))
    p = back_out(prog(t - i * 0.56, 0, 0.3))
    P.pill(c, words[i], W / 2, H / 2, ACCENT, WHITE, 92, "semi", clamp(p * 2), max(0.05, p), 64, 180, anchor="cc")
    return c


FILE_TAP = 6.0


def _filing_card(t):
    w, h = SW - 44, 400
    k, base, m = P.rrect_sprite(w, h, 28, WHITE, 0.10, P.BORDER)
    f = prog(t, FILE_TAP + 0.2, FILE_TAP + 0.7)
    img = base.copy()
    if f < 0.5:
        P.text(img, "Quarterly update", m + 26, m + 24, "semi", 28, INK)
        for i, label in enumerate(("Rent", "Expenses", "Profit")):
            at = 2.9 + i * 0.6
            p = ease_out(prog(t, at, at + 0.3))
            y = m + 84 + i * 52
            P.text(img, label, m + 26, y + (1 - p) * 10, "reg", 26, INK, p)
            cp = back_out(prog(t, at + 0.15, at + 0.5))
            if cp > 0:
                ck, cs = P.check_sprite(30, GREEN)
                P.put(img, ck, cs, m + w - 44, y + 18, clamp(cp * 2), max(0.05, cp), "cc")
        bp = back_out(prog(t, 4.8, 5.2))
        if bp > 0:
            P.pill(img, "All proved", m + 26, m + 246, (229, 245, 236), GREEN, 22, "semi", clamp(bp * 2), 1.0, 18, 44)
        ap = ease_out(prog(t, 5.0, 5.4))
        if ap > 0:
            press = 1 - 0.06 * math.sin(math.pi * prog(t, FILE_TAP - 0.1, FILE_TAP + 0.2))
            P.card(img, m + 26, m + 310, w - 52, 66, 33, ACCENT, 0, None, ap, press if press < 0.995 else 1.0)
            P.text(img, "Approve", m + w / 2, m + 343, "semi", 28, WHITE, ap, "cc")
        sx = math.cos(f * math.pi)
    else:
        cp = back_out(prog(f, 0.5, 1.0))
        ck, cs = P.check_sprite(76, GREEN)
        P.put(img, ck, cs, m + w / 2, m + 120, 1.0, max(0.05, cp), "cc")
        P.text(img, "Approved", m + w / 2, m + 205, "semi", 36, INK, 1.0, "cc")
        P.text(img, "ready to send when", m + w / 2, m + 258, "reg", 24, SOFT_INK, 1.0, "cc")
        P.text(img, "the quarter ends", m + w / 2, m + 292, "reg", 24, SOFT_INK, 1.0, "cc")
        sx = -math.cos(f * math.pi)
    if sx < 0.999:
        img = img.resize((max(2, int(img.width * max(0.02, sx))), img.height), Image.BILINEAR)
    return img, m


def filing_screen(t):
    scr = Image.new("RGBA", (SW, SH), (255, 255, 255, 255))
    b1 = _bubble("File my quarterly update", True)
    p1 = ease_out(prog(t, 0.3, 0.65))
    if p1 > 0:
        P.paste(scr, P.with_alpha("fb1", b1, p1), SW - b1.width - 22, 156 + (1 - p1) * 20)
    y2 = 156 + b1.height + 14
    if 0.9 <= t < 1.8:
        P.paste(scr, _typing(t), 22, y2)
    b2 = _bubble("On it.", False)
    p2 = ease_out(prog(t, 1.8, 2.15))
    if p2 > 0:
        P.paste(scr, P.with_alpha("fb2", b2, p2), 22, y2 + (1 - p2) * 20)
    pc = ease_out(prog(t, 2.5, 2.9))
    if pc > 0:
        card, m = _filing_card(t)
        cy = y2 + b2.height + 18
        full_w = SW - 44 + 2 * m
        if pc < 1:
            card.putalpha(card.getchannel("A").point(lambda v: int(v * pc)))
        P.paste(scr, card, 22 - m + (full_w - card.width) / 2, cy - m + (1 - pc) * 20)
        bx, by = SW / 2, cy + 343
        fp = prog(t, FILE_TAP - 0.8, FILE_TAP)
        if fp > 0 and t < FILE_TAP + 0.3:
            fy = lerp(by + 230, by, ease_out(fp))
            k, dot = P.circle_sprite(56, (20, 23, 31, 70))
            P.paste(scr, dot, bx - 28, fy - 28)
        rp = prog(t, FILE_TAP, FILE_TAP + 0.5)
        if 0 < rp < 1:
            r = 20 + 70 * ease_out(rp)
            ov = Image.new("RGBA", scr.size, (0, 0, 0, 0))
            ImageDraw.Draw(ov).ellipse((bx - r, by - r, bx + r, by + r), outline=(255, 255, 255, int(220 * (1 - rp))), width=5)
            scr.alpha_composite(ov)
    _header(scr)
    return scr


def beat_f(t):
    c = P.bg_light(t, 1300, 560, 70)
    line(c, "Ask it to file.", TEXT_CX, 500, t, 0.2, 2.3, 68, INK, ("file.",))
    line(c, "It prepares everything.", TEXT_CX, 500, t, 2.6, 5.3, 68, INK, ("prepares",))
    line(c, "You just approve.", TEXT_CX, 500, t, 5.6, 8.5, 72, INK, ("approve.",))
    draw_phone(c, filing_screen(t), B["f"] + t, extra=buzz(t, [1.8, FILE_TAP + 0.25], 6))
    return c


def beat_end(t):
    c = P.bg_light(t, W / 2, 470, 70)
    line(c, "Alfie", W / 2, 300, t, 0.2, None, 168, INK, face="semi")
    line(c, "Your finance team, in a message.", W / 2, 560, t, 1.0, None, 54, INK, ("message.",))
    line(c, "Text +1 (628) 290-8766", W / 2, 680, t, 1.9, None, 46, ACCENT, face="semi")
    return c


SCENES = [(B["a"], B["b"], beat_a), (B["b"], B["c"], beat_b), (B["c"], B["w"], beat_c), (B["w"], B["d"], beat_w), (B["d"], B["e"], beat_d),
          (B["e"], B["pill"], beat_e), (B["pill"], B["f"], beat_pill), (B["f"], B["end"], beat_f), (B["end"], DURATION, beat_end)]
XF = 0.3


def render_frame(t, i_frame=0):
    for i, (a, b, fn) in enumerate(SCENES):
        if a <= t < b or i == len(SCENES) - 1:
            break
    img = fn(clamp(t - a, 0, b - a))
    if i + 1 < len(SCENES) and t > b - XF:
        na, nb, nfn = SCENES[i + 1]
        img = Image.blend(img, nfn(0.0), ease_in_out(prog(t, b - XF, b)))
    if t < 0.16:
        img = Image.blend(Image.new("RGBA", (W, H), BG + (255,)), img, t / 0.16)
    if t > DURATION - 1.0:
        img = Image.blend(img, Image.new("RGBA", (W, H), BG + (255,)), prog(t, DURATION - 1.0, DURATION))
    return P.post(img, t, i_frame)


def render_segment(f0, f1, out):
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(f0, f1):
        proc.stdin.write(render_frame(i / FPS, i).tobytes())
    proc.stdin.close()
    sys.exit(proc.wait())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stills", default="")
    ap.add_argument("--seg", nargs=3, default=None)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--out", default=str(OUT / "proven_promo_v7.mp4"))
    a = ap.parse_args()
    if a.seg:
        render_segment(int(a.seg[0]), int(a.seg[1]), a.seg[2])
    print({k: round(v, 2) for k, v in B.items()}, "duration", round(DURATION, 2), "lines at", [round(x, 2) for x in LINE_AT], flush=True)
    ensure_frames()
    audio = build_audio()
    if a.stills:
        (OUT / "frames").mkdir(exist_ok=True)
        for s_ in a.stills.split(","):
            t = float(s_)
            p = OUT / "frames" / f"v7_t{t:05.1f}.png"
            render_frame(t, int(t * FPS)).save(p)
            print(p)
        return
    n = int(round(DURATION * FPS))
    bounds = [round(n * k / a.jobs) for k in range(a.jobs + 1)]
    t0 = time.time()
    segs = [V3 / f"seg{k:02d}.mp4" for k in range(a.jobs)]
    procs = [subprocess.Popen([sys.executable, __file__, "--seg", str(bounds[k]), str(bounds[k + 1]), str(segs[k])]) for k in range(a.jobs)]
    rc = [p.wait() for p in procs]
    if any(rc):
        raise SystemExit(f"segment render failed: {rc}")
    lst = V3 / "segs.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in segs))
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(audio),
                    "-map", "0:v", "-map", "1:a", "-c", "copy", "-movflags", "+faststart", "-t", f"{DURATION:.2f}", a.out], check=True)
    print(f"done in {time.time() - t0:.1f}s -> {a.out}")


if __name__ == "__main__":
    main()
