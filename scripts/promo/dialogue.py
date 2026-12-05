"""Generate the v3 call dialogue with ElevenLabs TTS (cached) and print each line's duration."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "promo" / "v3"
GEORGE, LILY = "JBFqnCBsd6RMkjVDRZzb", "pFZP5JQG7iQjIQuC4Bku"
LINES = [
    ("agent", GEORGE, "Hi Fiona, it's the Keane and Keith assistant. Helen's new tenant paid a two thousand four hundred and eighty pound deposit, and it isn't protected yet. Shall I message her to sort it today?"),
    ("fiona", LILY, "Yes please, do it now."),
    ("agent", GEORGE, "Done. I've sent Helen the steps and copied you in."),
]


def duration(p: Path) -> float:
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).decode())


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    key = dotenv_values(ROOT / ".env")["ELEVENLABS_API_KEY"]
    meta = []
    for i, (who, voice, text) in enumerate(LINES):
        p = OUT / f"line{i}.mp3"
        if not p.exists() or p.stat().st_size < 2000:
            for model in ("eleven_v4", "eleven_multilingual_v2"):
                r = httpx.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}", params={"output_format": "mp3_44100_128"},
                               headers={"xi-api-key": key}, json={"text": text, "model_id": model}, timeout=120)
                if r.status_code < 300:
                    p.write_bytes(r.content)
                    print(f"line{i} {who} via {model}: {len(text)} chars")
                    break
                print(f"line{i} {model} failed {r.status_code}: {r.text[:200]}")
        meta.append({"who": who, "file": str(p), "duration": duration(p), "text": text})
    (OUT / "dialogue.json").write_text(json.dumps(meta, indent=2))
    for m in meta:
        print(m["who"], round(m["duration"], 2))


if __name__ == "__main__":
    main()
