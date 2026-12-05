"""Voice notes are transcribed and then handled exactly like typed messages."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest


@pytest.fixture()
def env(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(root / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("MISTRAL_API_KEY", "")
    from proven import config

    config.reload_settings()
    import proven.agent.demo  # noqa: F401  (registers its tables)
    import proven.agent.intake  # noqa: F401
    import proven.storage.files  # noqa: F401
    from proven.core import store

    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, whatsapp, preferred_channel, created) "
                     "VALUES ('h','o','Helen Carter','client','carter','+447700900318','whatsapp',0)")
    return tmp_path


def test_is_audio():
    from proven.media import stt

    assert stt.is_audio("x/PTT-1.opus") and stt.is_audio("https://h/x", "audio/ogg") and not stt.is_audio("a.pdf")


def test_no_provider_raises(env):
    from proven.media import stt

    with pytest.raises(stt.STTUnavailable):
        stt.transcribe(b"\x00" * 2000, "a.ogg")


def test_voice_note_becomes_a_question(env, monkeypatch):
    from proven.core import dispatch, store
    from proven.core.models import InboundMessage
    from proven.media import stt

    monkeypatch.setattr(stt, "transcribe", lambda data, name="", language="en": {"text": "menu", "provider": "fake", "language": "en", "cached": False})
    note = env / "note.ogg"
    note.write_bytes(b"OggS" + b"\x00" * 500)
    asyncio.run(dispatch.handle_inbound(InboundMessage("whatsapp", "whatsapp:+447700900318", "", [str(note)], {"MediaContentType0": "audio/ogg"})))
    bodies = [r["body"] for r in store.rows("SELECT body FROM outbox ORDER BY created")]
    assert any(b.startswith('I heard: "menu"') for b in bodies)
    assert any("Pick something to try" in b for b in bodies)  # the transcript drove the demo menu
