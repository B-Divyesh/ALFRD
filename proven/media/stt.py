"""Speech to text for voice notes and call audio.

Primary: ElevenLabs Scribe (POST /v1/speech-to-text, model scribe_v3, numbers as digits so
"two thousand four hundred and eighty" arrives as 2480). Fallback: Mistral Voxtral
(POST https://api.mistral.ai/v1/audio/transcriptions) when MISTRAL_API_KEY is set.
Results are cached by audio hash, so the same voice note is never paid for twice.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import httpx

from proven import config

AUDIO_EXT = {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".wav", ".amr", ".aac", ".webm", ".caf"}


class STTUnavailable(Exception):
    pass


def is_audio(name_or_url: str, content_type: str = "") -> bool:
    if content_type.startswith("audio/"):
        return True
    return Path(name_or_url.split("?")[0]).suffix.lower() in AUDIO_EXT


def _cache() -> Path:
    d = config.settings.data_dir / "media" / "stt"
    d.mkdir(parents=True, exist_ok=True)
    return d


def transcribe(data: bytes, filename: str = "audio.ogg", language: str = "en") -> dict[str, Any]:
    """{"text", "provider", "language", "cached"}; raises STTUnavailable if no provider works."""
    key = hashlib.sha256(data).hexdigest()[:24]
    hit = _cache() / f"{key}.json"
    if hit.exists():
        return {**json.loads(hit.read_text()), "cached": True}
    errors = []
    s = config.settings
    if s.elevenlabs_api_key:
        try:
            r = httpx.post("https://api.elevenlabs.io/v1/speech-to-text", timeout=120,
                           headers={"xi-api-key": s.elevenlabs_api_key},
                           data={"model_id": os.environ.get("ELEVENLABS_STT_MODEL", "scribe_v3"), "language_code": language,
                                 "numbers_format": "digits", "tag_audio_events": "false"},
                           files={"file": (filename, data)})
            if r.status_code < 300:
                out = {"text": (r.json().get("text") or "").strip(), "provider": "elevenlabs-scribe",
                       "language": r.json().get("language_code", language)}
                hit.write_text(json.dumps(out))
                return {**out, "cached": False}
            errors.append(f"elevenlabs {r.status_code}: {r.text[:200]}")
        except httpx.HTTPError as e:
            errors.append(f"elevenlabs {type(e).__name__}")
    mk = os.environ.get("MISTRAL_API_KEY", "")
    if mk:
        try:
            r = httpx.post("https://api.mistral.ai/v1/audio/transcriptions", timeout=120,
                           headers={"Authorization": f"Bearer {mk}"},
                           data={"model": os.environ.get("MISTRAL_STT_MODEL", "voxtral-mini-latest"), "language": language},
                           files={"file": (filename, data)})
            if r.status_code < 300:
                out = {"text": (r.json().get("text") or "").strip(), "provider": "mistral-voxtral", "language": language}
                hit.write_text(json.dumps(out))
                return {**out, "cached": False}
            errors.append(f"mistral {r.status_code}: {r.text[:200]}")
        except httpx.HTTPError as e:
            errors.append(f"mistral {type(e).__name__}")
    raise STTUnavailable("; ".join(errors) or "no speech-to-text provider configured (ELEVENLABS_API_KEY or MISTRAL_API_KEY)")
