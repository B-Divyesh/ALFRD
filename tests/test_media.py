"""Voice (ElevenLabs TTS, mocked) and animated explainers on the real pack."""
from __future__ import annotations

import subprocess
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "data" / "pack"
pytestmark = pytest.mark.skipif(not (PACK / "clients" / "carter").exists(), reason="pack not downloaded")


def _silent_mp3(path: Path, seconds: float = 3.0) -> Path:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", str(seconds),
                    "-c:a", "libmp3lame", "-b:a", "32k", str(path)], check=True)
    return path


def _duration(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PACK_DIR", str(PACK))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "")
    from alfie import config

    config.reload_settings()
    from alfie.core import store
    import alfie.docs.generate  # noqa: F401  (registers tables)
    import alfie.storage.files  # noqa: F401

    store.init_db()
    from alfie.media import tts, video

    silent = _silent_mp3(tmp_path / "silent.mp3")
    monkeypatch.setattr(tts, "synthesize", lambda text, voice_id=None: silent)
    real_render = video.render
    monkeypatch.setattr(video, "render", lambda scenes, audio, out, size=(720, 1280), fps=24: real_render(scenes, audio, out, size=(180, 320), fps=8))
    yield tmp_path


def _lean():
    from alfie.verify import lean_bridge

    return lean_bridge.lean_available()


def test_available_lists_both():
    from alfie.media import explainers

    kinds = {k["kind"] for k in explainers.available()}
    assert {"october_payout", "chancellor_2027", "tax_bill", "year_so_far", "november_payout", "september_payout"} <= kinds


@pytest.mark.parametrize("kind", ["october_payout", "chancellor_2027"])
def test_build_renders_verified_video_and_excel(env, kind):
    if not _lean():
        pytest.skip("lean not installed")
    from alfie.media import explainers

    res = explainers.build(kind)
    assert res["gate"]["ok"] and res["proofs"]["all_verified"]
    assert res["video_url"].startswith("https://alfie.example/s/") and res["excel_url"].startswith("https://alfie.example/s/")
    assert Path(res["video_path"]).exists() and _duration(Path(res["video_path"])) > 2
    assert len(res["script"]) <= 650 and res["voice"] is True
    again = explainers.build(kind)
    assert again["cached"] is True and again["video_url"] == res["video_url"]


def test_october_figures_come_from_the_statement(env):
    from alfie.engine.proofs import Proofs
    from alfie.media import explainers

    spec = explainers.BUILDERS["october_payout"](Proofs())
    steps = spec["scenes"][1]["steps"]
    assert [s["amount_p"] for s in steps] == [630000, -94320, -36000, -360300, 248077, 387457]
    assert sum(s["amount_p"] for s in steps[:-1]) == steps[-1]["amount_p"]


def test_gate_failure_refuses_to_render(env, monkeypatch):
    if not _lean():
        pytest.skip("lean not installed")
    from alfie.media import explainers

    def bad(proofs):
        proofs.add("x", "sum", {"label": "x", "items_p": [100, 200]}, {"total_p": 300})
        return {"script": "You owe £4,321.09 that nobody proved.", "captions": ["x"], "scenes": [{"type": "title", "title": "x"}],
                "excel": {"title": "x", "sections": []}}

    monkeypatch.setitem(explainers.BUILDERS, "october_payout", bad)
    with pytest.raises(ValueError, match="4,321.09"):
        explainers.build("october_payout")


def test_silent_video_when_tts_unavailable(env, monkeypatch):
    if not _lean():
        pytest.skip("lean not installed")
    from alfie.media import explainers, tts

    def unavailable(text, voice_id=None):
        raise tts.TTSUnavailable("no key")

    monkeypatch.setattr(tts, "synthesize", unavailable)
    res = explainers.build("chancellor_2027")
    assert res["voice"] is False and _duration(Path(res["video_path"])) > 2


def test_tts_calls_elevenlabs_once_and_caches(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "voice123")
    from alfie import config

    config.reload_settings()
    from alfie.media import tts

    mp3 = _silent_mp3(tmp_path / "s.mp3", 1).read_bytes()
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        assert req.headers["xi-api-key"] == "test-key"
        assert req.url.path == "/v1/text-to-speech/voice123"
        return httpx.Response(200, content=mp3, headers={"content-type": "audio/mpeg"})

    monkeypatch.setattr(tts, "_transport", httpx.MockTransport(handler))
    a = tts.synthesize("Hello Helen.")
    b = tts.synthesize("Hello Helen.")
    assert a == b and a.exists() and len(calls) == 1
    ogg = tts.voice_note("Hello Helen.")
    assert ogg.suffix == ".ogg" and ogg.stat().st_size > 0 and len(calls) == 1


def test_tts_unavailable_without_key(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")
    monkeypatch.setenv("ELEVENLABS_VOICE_ID", "v")
    from alfie import config

    config.reload_settings()
    from alfie.media import tts

    with pytest.raises(tts.TTSUnavailable):
        tts.synthesize("hi")
