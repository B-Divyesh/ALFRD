"""ElevenLabs text-to-speech, cached by content hash so nothing is paid for twice.

    synthesize(text) -> mp3 path     (for video soundtracks)
    voice_note(text) -> ogg/opus path (a WhatsApp voice-note bubble)

Raises TTSUnavailable when there is no key or the API refuses; callers fall back
to text (or a silent captioned video).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

import httpx

from proven import config

API = "https://api.elevenlabs.io"
MODEL = os.environ.get("ELEVENLABS_TTS_MODEL", "eleven_multilingual_v2")
# Well-known British premade voices, used if the account's voice list can't be read.
FALLBACK_VOICES = ["JBFqnCBsd6RMkjVDRZzb", "Xb7hH8MSUJpSbSDYk0k2"]  # George, Alice

_transport: httpx.BaseTransport | None = None  # tests inject httpx.MockTransport


class TTSUnavailable(Exception):
    pass


def _key() -> str:
    return config.settings.elevenlabs_api_key or os.environ.get("ELEVENLABS_API_KEY", "").strip()


def _dir() -> Path:
    d = config.settings.data_dir / "media" / "tts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _client() -> httpx.Client:
    return httpx.Client(base_url=API, timeout=60, transport=_transport) if _transport else httpx.Client(base_url=API, timeout=60)


def pick_voice() -> str:
    """ELEVENLABS_VOICE_ID, else a British premade voice from the account (choice cached)."""
    env_voice = config.settings.elevenlabs_voice_id or os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
    if env_voice:
        return env_voice
    cache = config.settings.data_dir / "media" / "voice.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text())["voice_id"]
        except Exception:
            pass
    voice = FALLBACK_VOICES[0]
    key = _key()
    if key:
        try:
            with _client() as c:
                r = c.get("/v1/voices", headers={"xi-api-key": key})
            if r.status_code == 200:
                voices = r.json().get("voices", [])
                british = [v for v in voices if "brit" in json.dumps(v.get("labels", {})).lower()]
                ranked = sorted(british, key=lambda v: (v.get("category") != "premade", v.get("name", "") not in ("George", "Alice")))
                if ranked:
                    voice = ranked[0]["voice_id"]
        except Exception:
            pass
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"voice_id": voice}))
    return voice


def _hash(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:32]


def synthesize(text: str, voice_id: str | None = None) -> Path:
    text = (text or "").strip()
    if not text:
        raise TTSUnavailable("nothing to say")
    voice = voice_id or pick_voice()
    out = _dir() / f"{_hash(MODEL, voice, text)}.mp3"
    if out.exists() and out.stat().st_size > 0:
        return out
    key = _key()
    if not key:
        raise TTSUnavailable("ELEVENLABS_API_KEY is not set")
    try:
        with _client() as c:
            r = c.post(f"/v1/text-to-speech/{voice}", params={"output_format": "mp3_44100_128"},
                       headers={"xi-api-key": key, "accept": "audio/mpeg"},
                       json={"text": text, "model_id": MODEL,
                             "voice_settings": {"stability": 0.5, "similarity_boost": 0.75}})
    except httpx.HTTPError as e:
        raise TTSUnavailable(f"ElevenLabs request failed: {e}") from e
    if r.status_code != 200 or not r.content:
        raise TTSUnavailable(f"ElevenLabs returned {r.status_code}: {r.text[:200]}")
    tmp = out.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(out)
    _log_usage(len(text))
    return out


def voice_note(text: str, voice_id: str | None = None) -> Path:
    mp3 = synthesize(text, voice_id)
    ogg = mp3.with_suffix(".ogg")
    if ogg.exists() and ogg.stat().st_size > 0:
        return ogg
    proc = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-c:a", "libopus", "-b:a", "48k",
                           "-ac", "1", "-ar", "48000", str(ogg)], capture_output=True)
    if proc.returncode != 0:
        raise TTSUnavailable(f"ffmpeg opus conversion failed: {proc.stderr.decode()[:200]}")
    return ogg


def duration_s(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return 0.0


def _log_usage(chars: int) -> None:
    f = config.settings.data_dir / "media" / "tts_usage.json"
    try:
        d = json.loads(f.read_text()) if f.exists() else {"characters": 0, "requests": 0}
    except Exception:
        d = {"characters": 0, "requests": 0}
    d["characters"] += chars
    d["requests"] += 1
    f.write_text(json.dumps(d))
