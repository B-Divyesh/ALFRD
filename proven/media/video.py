"""Animated explainer videos: Pillow frames piped into ffmpeg.

    render(scenes, audio, out, size=(720, 1280), fps=24) -> Path

Vertical MP4 (H.264 yuv420p + AAC, faststart) sized for a phone. If `audio` is
given the video lasts exactly as long as the narration; scene durations are
scaled to fit. Each scene may carry a "caption" (burned in at the bottom so the
video works muted) and a relative "weight".

Scene types:
  title     {title, subtitle}
  waterfall {title, steps: [{label, amount_p, kind: start|minus|plus|end|flag, note?}]}
  compare   {title, rows: [{label, before, after}], unit: "%"|"£"}   (£ rows in pence)
  bullets   {title, items: [str]}
  end       {title, lines: [str]}
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BG = (247, 245, 240)
INK = (31, 41, 51)
MUTED = (110, 120, 132)
GREEN = (46, 125, 79)
RED = (192, 57, 43)
AMBER = (214, 137, 16)
BLUE = (37, 77, 140)
GREY = (196, 201, 207)
CAPTION_BG = (31, 41, 51)
WHITE = (255, 255, 255)

FONT_DIRS = ["/usr/share/fonts/noto", "/usr/share/fonts/TTF", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/dejavu"]
FONT_FILES = {"regular": ["NotoSans-Regular.ttf", "DejaVuSans.ttf"], "bold": ["NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf"]}
_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}

DEFAULT_WEIGHTS = {"title": 1.0, "waterfall": 2.4, "compare": 2.0, "bullets": 1.6, "end": 1.0}


def font(size: int, weight: str = "regular") -> ImageFont.FreeTypeFont:
    key = (weight, size)
    if key not in _font_cache:
        for d in FONT_DIRS:
            for name in FONT_FILES[weight]:
                p = Path(d) / name
                if p.exists():
                    _font_cache[key] = ImageFont.truetype(str(p), size)
                    break
            if key in _font_cache:
                break
        else:
            _font_cache[key] = ImageFont.load_default(size=size)
    return _font_cache[key]


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return 1 - (1 - t) ** 3


def money(p: int, signed: bool = False) -> str:
    sign = "-" if p < 0 else ("+" if signed and p > 0 else "")
    p = abs(int(p))
    return f"{sign}£{p // 100:,}.{p % 100:02d}"


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, width: int) -> list[str]:
    lines: list[str] = []
    for para in str(text).split("\n"):
        words, cur = para.split(), ""
        for w in words:
            trial = f"{cur} {w}".strip()
            if draw.textlength(trial, font=fnt) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


class Canvas:
    def __init__(self, size: tuple[int, int]):
        self.w, self.h = size
        self.s = self.w / 720  # scale factor for all measurements

    def px(self, v: float) -> int:
        return int(round(v * self.s))

    def new(self) -> tuple[Image.Image, ImageDraw.ImageDraw]:
        img = Image.new("RGB", (self.w, self.h), BG)
        d = ImageDraw.Draw(img)
        d.text((self.px(40), self.px(36)), "Keane & Keith  ·  Proven", font=font(self.px(22), "bold"), fill=MUTED)
        d.line([(self.px(40), self.px(74)), (self.w - self.px(40), self.px(74))], fill=GREY, width=max(1, self.px(2)))
        return img, d

    def heading(self, d, text: str, t: float, y: int = 110) -> int:
        a = ease(t * 3)
        f = font(self.px(44), "bold")
        lines = wrap(d, text, f, self.w - self.px(80))
        yy = self.px(y) + int((1 - a) * self.px(30))
        col = tuple(int(BG[i] + (INK[i] - BG[i]) * a) for i in range(3))
        for ln in lines:
            d.text((self.px(40), yy), ln, font=f, fill=col)
            yy += self.px(56)
        return yy + self.px(16)

    def caption(self, d, text: str) -> None:
        if not text:
            return
        f = font(self.px(28))
        lines = wrap(d, text, f, self.w - self.px(120))[:4]
        lh = self.px(38)
        box_h = lh * len(lines) + self.px(32)
        y0 = self.h - box_h - self.px(48)
        d.rounded_rectangle([self.px(30), y0, self.w - self.px(30), y0 + box_h], radius=self.px(18), fill=CAPTION_BG)
        y = y0 + self.px(16)
        for ln in lines:
            tw = d.textlength(ln, font=f)
            d.text(((self.w - tw) / 2, y), ln, font=f, fill=WHITE)
            y += lh


# ----------------------------------------------------------------------------- scenes


def scene_title(cv: Canvas, d, sc: dict, t: float) -> None:
    a = ease(t * 2.5)
    f1, f2 = font(cv.px(58), "bold"), font(cv.px(32))
    lines = wrap(d, sc.get("title", ""), f1, cv.w - cv.px(100))
    y = cv.h * 0.30 + (1 - a) * cv.px(40)
    for ln in lines:
        d.text((cv.px(50), y), ln, font=f1, fill=INK)
        y += cv.px(72)
    d.rectangle([cv.px(50), y + cv.px(10), cv.px(50) + int(a * cv.px(160)), y + cv.px(18)], fill=GREEN)
    y += cv.px(44)
    for ln in wrap(d, sc.get("subtitle", ""), f2, cv.w - cv.px(100)):
        d.text((cv.px(50), y), ln, font=f2, fill=MUTED)
        y += cv.px(44)


def scene_waterfall(cv: Canvas, d, sc: dict, t: float) -> None:
    top = cv.heading(d, sc.get("title", ""), t)
    steps = sc.get("steps", [])
    if not steps:
        return
    # running totals
    run, spans = 0, []
    for s in steps:
        amt, kind = int(s["amount_p"]), s.get("kind", "minus")
        if kind in ("start", "end"):
            a0, a1 = 0, amt
            run = amt
        else:
            a0, a1 = run, run + amt
            run = a1
        spans.append((min(a0, a1), max(a0, a1), kind, amt))
    lo = min(0, min(s[0] for s in spans))
    hi = max(s[1] for s in spans) or 1
    x0, x1 = cv.px(40), cv.w - cv.px(40)
    scale = lambda v: x0 + (v - lo) / (hi - lo) * (x1 - x0)  # noqa: E731
    n = len(steps)
    avail = cv.h - top - cv.px(260)
    row = min(cv.px(150), avail // max(1, n))
    bar_h = int(row * 0.36)
    f_lab, f_amt, f_note = font(cv.px(26)), font(cv.px(28), "bold"), font(cv.px(21))
    colours = {"start": GREEN, "plus": GREEN, "minus": RED, "flag": AMBER, "end": BLUE}
    for i, (s, (a, b, kind, amt)) in enumerate(zip(steps, spans)):
        local = ease((t * 1.15 - i / n) * n * 0.9)
        if local <= 0:
            continue
        y = top + i * row
        col = colours.get(kind, INK)
        d.text((x0, y), s.get("label", ""), font=f_lab, fill=INK)
        label = money(amt, signed=kind in ("plus", "flag")) if kind not in ("start", "end") else money(amt)
        tw = d.textlength(label, font=f_amt)
        d.text((x1 - tw, y - cv.px(2)), label, font=f_amt, fill=col)
        by = y + cv.px(38)
        if kind == "minus":  # grows leftwards from the running total
            right = scale(b)
            left = right - (right - scale(a)) * local
        else:
            left = scale(a)
            right = left + (scale(b) - left) * local
        d.rounded_rectangle([left, by, max(left + 2, right), by + bar_h], radius=cv.px(6), fill=col)
        if i < n - 1 and local >= 1 and kind not in ("end",):
            edge = scale(b) if kind != "minus" else scale(a)
            d.line([(edge, by + bar_h), (edge, y + row + cv.px(36))], fill=GREY, width=max(1, cv.px(2)))
        if s.get("note"):
            ny = by + bar_h + cv.px(4)
            tw = d.textlength(s["note"], font=f_note)
            d.rectangle([x0, ny, x0 + tw + cv.px(6), ny + cv.px(26)], fill=BG)
            d.text((x0, ny), s["note"], font=f_note, fill=AMBER if kind == "flag" else MUTED)


def _fmt(v: float, unit: str) -> str:
    if unit == "%":
        return f"{v:g}%"
    return money(int(v))


def scene_compare(cv: Canvas, d, sc: dict, t: float) -> None:
    top = cv.heading(d, sc.get("title", ""), t)
    rows, unit = sc.get("rows", []), sc.get("unit", "%")
    if not rows:
        return
    vmax = max(max(float(r["before"]), float(r["after"])) for r in rows) or 1
    x0, x1 = cv.px(40), cv.w - cv.px(40)
    avail = cv.h - top - cv.px(260)
    row = min(cv.px(190), avail // len(rows))
    f_lab, f_val = font(cv.px(27)), font(cv.px(30), "bold")
    for i, r in enumerate(rows):
        local = ease((t * 1.2 - i / len(rows) * 0.5) * 1.6)
        y = top + i * row
        b, a = float(r["before"]), float(r["after"])
        cur = b + (a - b) * local
        d.text((x0, y), r["label"], font=f_lab, fill=INK)
        by = y + cv.px(40)
        bh = cv.px(26)
        wb = (x1 - x0) * b / vmax
        d.rounded_rectangle([x0, by, x0 + max(2, wb), by + bh], radius=cv.px(5), fill=GREY)
        wa = (x1 - x0) * cur / vmax
        good_up = r.get("good") == "up"
        col = (GREEN if a > b else RED) if good_up else (RED if a > b else GREEN)
        d.rounded_rectangle([x0, by + bh + cv.px(8), x0 + max(2, wa), by + 2 * bh + cv.px(8)], radius=cv.px(5), fill=col)
        txt = f"{_fmt(b, unit)}  to  {_fmt(a, unit)}"  # final, proven figure - never an in-between value
        d.text((x0, by + 2 * bh + cv.px(18)), txt, font=f_val, fill=col if local > 0.05 else INK)


def scene_bullets(cv: Canvas, d, sc: dict, t: float) -> None:
    y = cv.heading(d, sc.get("title", ""), t)
    items = sc.get("items", [])
    f = font(cv.px(31))
    for i, it in enumerate(items):
        a = ease((t * 1.2 - i / max(1, len(items)) * 0.8) * 3)
        if a <= 0:
            continue
        x = cv.px(40) + int((1 - a) * cv.px(40))
        d.ellipse([x, y + cv.px(14), x + cv.px(14), y + cv.px(28)], fill=GREEN)
        for ln in wrap(d, it, f, cv.w - cv.px(130)):
            d.text((x + cv.px(30), y), ln, font=f, fill=INK)
            y += cv.px(42)
        y += cv.px(22)


def scene_end(cv: Canvas, d, sc: dict, t: float) -> None:
    a = ease(t * 2.5)
    f1, f2 = font(cv.px(50), "bold"), font(cv.px(30))
    y = cv.h * 0.30
    for ln in wrap(d, sc.get("title", ""), f1, cv.w - cv.px(100)):
        d.text((cv.px(50), y + (1 - a) * cv.px(30)), ln, font=f1, fill=INK)
        y += cv.px(64)
    y += cv.px(20)
    for i, line in enumerate(sc.get("lines", [])):
        if a * len(sc["lines"]) + 0.5 < i:
            continue
        for ln in wrap(d, line, f2, cv.w - cv.px(100)):
            d.text((cv.px(50), y), ln, font=f2, fill=MUTED)
            y += cv.px(42)
        y += cv.px(12)


def _caption_at(text: str, t: float) -> str:
    """Show one sentence at a time, each for a share of the scene proportional to its length."""
    import re as _re

    parts = [p for p in _re.split(r"(?<=[.!?])\s+", (text or "").strip()) if p]
    if len(parts) <= 1:
        return text or ""
    total = sum(len(p) for p in parts)
    acc = 0
    for p in parts:
        acc += len(p)
        if t <= acc / total:
            return p
    return parts[-1]


RENDERERS = {"title": scene_title, "waterfall": scene_waterfall, "compare": scene_compare, "bullets": scene_bullets, "end": scene_end}


def _audio_seconds(audio: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def render(scenes: list[dict], audio: Path | None, out: Path, size: tuple[int, int] = (720, 1280), fps: int = 24) -> Path:
    if not scenes:
        raise ValueError("no scenes")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    weights = [float(s.get("weight", DEFAULT_WEIGHTS.get(s.get("type", ""), 1.5))) for s in scenes]
    total = _audio_seconds(audio) + 0.8 if audio else sum(4.0 * w for w in weights)
    total = max(total, 2.0)
    durs = [total * w / sum(weights) for w in weights]
    cv = Canvas(size)
    w, h = size
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "-"]
    if audio:
        cmd += ["-i", str(audio)]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p", "-r", str(fps)]
    if audio:
        cmd += ["-c:a", "aac", "-b:a", "96k", "-shortest"]
    cmd += ["-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for sc, dur in zip(scenes, durs):
            frames = max(1, int(math.ceil(dur * fps)))
            fn = RENDERERS.get(sc.get("type", ""), scene_bullets)
            for f in range(frames):
                t = f / max(1, frames - 1)
                img, d = cv.new()
                fn(cv, d, sc, t)
                cv.caption(d, _caption_at(sc.get("caption", ""), t))
                proc.stdin.write(img.tobytes())
        proc.stdin.close()
    except BrokenPipeError:
        pass
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        raise RuntimeError(f"ffmpeg failed: {err[:400]}")
    return out
