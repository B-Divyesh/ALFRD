"""Generate the promo soundtrack once with ElevenLabs Music (cached in data/promo/)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "promo" / "music.mp3"
PROMPT = ("modern uplifting tech product launch track, warm analog synth pads, punchy but tasteful drums, "
          "driving bassline, builds to a confident chorus, clean ending, instrumental, no vocals, 85 seconds")


def generate(length_ms: int = 92000, model: str | None = None) -> Path:
    if OUT.exists() and OUT.stat().st_size > 50_000:
        return OUT
    key = dotenv_values(ROOT / ".env").get("ELEVENLABS_API_KEY", "")
    if not key:
        raise SystemExit("no ELEVENLABS_API_KEY")
    body = {"prompt": PROMPT, "music_length_ms": length_ms, "force_instrumental": True}
    if model:
        body["model_id"] = model
    t = time.time()
    r = httpx.post("https://api.elevenlabs.io/v1/music", headers={"xi-api-key": key}, json=body, timeout=300)
    if r.status_code >= 300:
        raise SystemExit(f"music API {r.status_code}: {r.text[:400]}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(r.content)
    print(f"music: {len(r.content)} bytes in {time.time() - t:.1f}s, headers: "
          f"{ {k: v for k, v in r.headers.items() if 'character' in k.lower() or 'cost' in k.lower() or 'credit' in k.lower()} }")
    return OUT


if __name__ == "__main__":
    print(generate(model=sys.argv[1] if len(sys.argv) > 1 else None))
