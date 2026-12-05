"""Runtime configuration, read from the environment (and `.env` if present).

Every external integration is optional. When its credentials are blank the
integration runs in dry-run mode: outbound messages and calls are written to
the `outbox` table instead of being sent, so the whole system can be tested
locally without keys.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:  # optional
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:  # pragma: no cover
    pass

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Settings:
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"))
    api_token: str = field(default_factory=lambda: _env("API_TOKEN", "dev-token"))
    data_dir: Path = field(default_factory=lambda: Path(os.path.expanduser(_env("DATA_DIR", str(ROOT / "data")))).resolve())
    pack_dir: Path = field(default_factory=lambda: Path(os.path.expanduser(_env("PACK_DIR", str(ROOT / "data" / "pack")))).resolve())
    lean_bin: str = field(default_factory=lambda: os.path.expanduser(_env("LEAN_BIN", "~/.elan/bin/lean")))
    lean_project: Path = field(default_factory=lambda: ROOT / "lean")
    call_threshold_p: int = field(default_factory=lambda: int(float(_env("CALL_THRESHOLD_GBP", "1000")) * 100))

    telegram_bot_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))
    telegram_webhook_secret: str = field(default_factory=lambda: _env("TELEGRAM_WEBHOOK_SECRET"))

    twilio_account_sid: str = field(default_factory=lambda: _env("TWILIO_ACCOUNT_SID"))
    twilio_auth_token: str = field(default_factory=lambda: _env("TWILIO_AUTH_TOKEN"))
    twilio_whatsapp_from: str = field(default_factory=lambda: _env("TWILIO_WHATSAPP_FROM"))
    twilio_voice_from: str = field(default_factory=lambda: _env("TWILIO_VOICE_FROM"))
    # Outbound calls go to the operator (Lewis) only until he widens this list.
    twilio_voice_operator: str = field(default_factory=lambda: _env("TWILIO_VOICE_OPERATOR", "+447485054351"))
    twilio_voice_allowed_to: str = field(default_factory=lambda: _env("TWILIO_VOICE_ALLOWED_TO"))
    twilio_voice_audio: str = field(default_factory=lambda: _env("TWILIO_VOICE_AUDIO"))
    # webhook = Twilio pushes to /webhooks/twilio-whatsapp; poll = we read the Messages API
    whatsapp_inbound: str = field(default_factory=lambda: _env("WHATSAPP_INBOUND", "poll"))
    whatsapp_poll_seconds: str = field(default_factory=lambda: _env("WHATSAPP_POLL_SECONDS", "5"))

    elevenlabs_api_key: str = field(default_factory=lambda: _env("ELEVENLABS_API_KEY"))
    elevenlabs_agent_id: str = field(default_factory=lambda: _env("ELEVENLABS_AGENT_ID"))
    elevenlabs_phone_number_id: str = field(default_factory=lambda: _env("ELEVENLABS_PHONE_NUMBER_ID"))
    elevenlabs_voice_id: str = field(default_factory=lambda: _env("ELEVENLABS_VOICE_ID"))

    linq_api_key: str = field(default_factory=lambda: _env("LINQ_API_KEY"))
    linq_base_url: str = field(default_factory=lambda: _env("LINQ_BASE_URL").rstrip("/"))
    linq_from_number: str = field(default_factory=lambda: _env("LINQ_FROM_NUMBER"))

    devin_api_key: str = field(default_factory=lambda: _env("DEVIN_API_KEY"))
    devin_api_base: str = field(default_factory=lambda: _env("DEVIN_API_BASE", "https://api.devin.ai/v1").rstrip("/"))

    @property
    def voice_allowed_numbers(self) -> set[str]:
        """Numbers the agent is allowed to dial. Defaults to the operator alone."""
        raw = self.twilio_voice_allowed_to or self.twilio_voice_operator
        return {p.strip() for p in raw.replace(",", " ").split() if p.strip()}

    @property
    def db_path(self) -> Path:
        return self.data_dir / "proven.db"

    @property
    def storage_dir(self) -> Path:
        return self.data_dir / "storage"

    @property
    def certs_dir(self) -> Path:
        return self.data_dir / "certificates"


settings = Settings()


def reload_settings() -> Settings:
    """Re-read the environment (used by tests that monkeypatch env vars)."""
    global settings
    settings = Settings()
    return settings
