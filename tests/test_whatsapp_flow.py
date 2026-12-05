"""WhatsApp experience, fully mocked (no Twilio/ElevenLabs credit is spent):
guided demo menu, shared personas, credential paste, info requests, uploads,
credit guard and the voice-note fallback for critical events."""
from __future__ import annotations

import asyncio
import shutil
import sys
import types
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "data" / "pack"
PHONE = "+447485054351"
FAKE_SID = "AC" + "0" * 32
pytestmark = pytest.mark.skipif(not (PACK / "clients" / "carter").exists(), reason="pack not downloaded")


def run(coro):
    return asyncio.get_event_loop().run_until_complete(coro) if False else asyncio.run(coro)


def _copy_pack(dst: Path) -> Path:
    for rel in ("clients/carter", "this-week/carter"):
        shutil.copytree(PACK / rel, dst / rel)
    for rel in ("firm/quarterly-updates/carter-mtd-q2-2026-27-summary.pdf", "firm/last-year/carter-2025-26-sa-summary.pdf"):
        (dst / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(PACK / rel, dst / rel)
    return dst


@pytest.fixture()
def wa(tmp_path, monkeypatch):
    pack = _copy_pack(tmp_path / "pack")
    envfile = tmp_path / ".env"
    envfile.write_text("# test env\nTWILIO_AUTH_TOKEN=old\n")
    for k, v in {
        "DATA_DIR": str(tmp_path / "data"), "PACK_DIR": str(pack), "API_TOKEN": "t", "PUBLIC_BASE_URL": "https://proven.example",
        "TWILIO_ACCOUNT_SID": FAKE_SID, "TWILIO_AUTH_TOKEN": "testtoken", "TWILIO_WHATSAPP_FROM": "whatsapp:+447723317807",
        "TWILIO_VOICE_FROM": "", "ELEVENLABS_API_KEY": "", "ELEVENLABS_AGENT_ID": "", "ELEVENLABS_PHONE_NUMBER_ID": "",
        "DEVIN_API_KEY": "", "TELEGRAM_BOT_TOKEN": "", "LINQ_API_KEY": "", "ADMIN_NUMBERS": PHONE,
        "PROVEN_ENV_FILE": str(envfile), "PROVEN_SYNC_BACKGROUND": "1", "SCANNER_DISABLED": "1", "MONITOR_DISABLED": "1",
        "LIVE_ALLOWLIST": "", "PROVEN_GUARD_WITH_MOCK": "", "TWILIO_MAX_SENDS_PER_HOUR": "40", "ADVICE_REVIEW": "1",
    }.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("DRY_RUN", raising=False)
    from proven import config

    config.reload_settings()
    from proven.core import store

    store.init_db()
    from proven.agent import intake, orchestrator

    intake.ensure_tables()
    orchestrator.clear_cache()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('org_kk','Keane & Keith',?)", (store.now(),))
        for uid, name, role, client in (("usr_helen", "Helen Carter", "client", "carter"), ("usr_fiona", "Fiona Keane", "accountant", "")):
            conn.execute("INSERT INTO users (id, org_id, name, role, client, phone, whatsapp, preferred_channel, connect_code, created)"
                         " VALUES (?,?,?,?,?,?,?,?,?,?)", (uid, "org_kk", name, role, client, "", PHONE, "whatsapp", uid[-4:].upper(), store.now()))
    calls: list[httpx.Request] = []
    pdf_bytes: dict[str, bytes] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req)
        u = str(req.url)
        if u.endswith("/Messages.json") and req.method == "POST":
            return httpx.Response(201, json={"sid": f"SM{len(calls)}", "status": "queued"})
        if "/Media/" in u:
            return httpx.Response(200, content=pdf_bytes.get("pdf", b"%PDF-1.4"), headers={"content-type": "application/pdf"})
        if "elevenlabs" in u or "devin" in u or u.endswith(f"{FAKE_SID}.json"):
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(404, json={})

    from proven.channels import base

    base.set_transport(httpx.MockTransport(handler))
    ns = types.SimpleNamespace(calls=calls, pack=pack, envfile=envfile, pdf=pdf_bytes, store=store)
    yield ns
    base.set_transport(None)
    for mod in ("proven.media.explainers", "proven.media.tts"):
        sys.modules.pop(mod + "_fake", None)


def inbound(text: str = "", media: list[str] | None = None, raw: dict | None = None):
    from proven.core import dispatch
    from proven.core.models import InboundMessage

    return run(dispatch.handle_inbound(InboundMessage("whatsapp", f"whatsapp:{PHONE}", text, media=media or [], raw=raw or {})))


def bodies(ns) -> list[str]:
    from urllib.parse import parse_qs

    return [parse_qs(c.content.decode()).get("Body", [""])[0] for c in ns.calls if c.method == "POST" and str(c.url).endswith("/Messages.json")]


def media_posts(ns) -> list[dict]:
    from urllib.parse import parse_qs

    out = []
    for c in ns.calls:
        if c.method == "POST" and str(c.url).endswith("/Messages.json"):
            q = parse_qs(c.content.decode())
            if "MediaUrl" in q:
                out.append(q)
    return out


def test_menu_then_option_1_sends_ack_video_and_excel(wa, tmp_path, monkeypatch):
    video = tmp_path / "october.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42fake")
    fake = types.ModuleType("proven.media.explainers")
    fake.build = lambda kind, user=None, org_id="": {"title": "Where October's money went", "summary": "October in 40 seconds.",
                                                     "video_path": str(video), "excel_url": "https://proven.example/s/xlsx123"}
    monkeypatch.setitem(sys.modules, "proven.media.explainers", fake)
    import proven.media

    monkeypatch.setattr(proven.media, "explainers", fake, raising=False)
    menu = inbound("hi")
    assert "1 Where did October's money go?" in menu and "7 Connect a document folder" in menu
    inbound("1")
    b = bodies(wa)
    assert any(x.startswith("Give me a sec") for x in b)
    assert any("October in 40 seconds." in x and "https://proven.example/s/xlsx123" in x for x in b)
    mp = media_posts(wa)
    assert mp and mp[0]["MediaUrl"][0].startswith("https://proven.example/s/") and mp[0]["Body"] == ["Video"]


def test_option_3_falls_back_to_text_when_video_fails(wa, monkeypatch):
    fake = types.ModuleType("proven.media.explainers")

    def boom(*a, **k):
        raise RuntimeError("no ffmpeg")

    fake.build = boom
    monkeypatch.setitem(sys.modules, "proven.media.explainers", fake)
    import proven.media

    monkeypatch.setattr(proven.media, "explainers", fake, raising=False)
    inbound("menu")
    inbound("3")
    assert any("22/42/47%" in x and "more a year" in x for x in bodies(wa))


def test_option_4_late_statement(wa):
    inbound("demo")
    inbound("4")
    assert any("HBL-2026-11-27CR" in x and "£5,260.80" in x and "matches the bank" in x for x in bodies(wa))


def test_yes_code_across_shared_personas(wa):
    from proven.core import dispatch
    from proven.core.models import Event, Severity

    done = []
    dispatch.register_action("test_noop", lambda payload: done.append(payload) or "noted")
    ev = Event(kind="info", title="Approve this?", body="b", severity=Severity.NORMAL, requires_confirmation=True,
               proposed_action="Do the thing.", data={"action": "test_noop"})
    res = run(dispatch.publish(ev, ["usr_fiona"]))
    assert bodies(wa)[-1].startswith("For Fiona (accountant):")
    code = dispatch.short_code(res[0]["task"])
    reply = inbound(f"yes {code}")  # sent from the shared phone, resolved to Fiona's task
    assert reply.startswith("Done.") and done


def test_admin_pastes_keys_into_env(wa):
    key = "sk_" + "a1" * 24
    reply = inbound(f"ELEVENLABS_API_KEY={key}\nTWILIO_AUTH_TOKEN=" + "b" * 32)
    env = wa.envfile.read_text()
    assert f"ELEVENLABS_API_KEY={key}" in env and "TWILIO_AUTH_TOKEN=" + "b" * 32 in env and "old" not in env
    assert key not in reply and "Saved ELEVENLABS_API_KEY (sk_a…a1)" in reply and "ElevenLabs login OK" in reply
    row = wa.store.one("SELECT text FROM inbox ORDER BY created DESC LIMIT 1")
    assert key not in row["text"]
    assert (wa.envfile.stat().st_mode & 0o777) == 0o600


def test_non_admin_cannot_paste_keys(wa, monkeypatch):
    monkeypatch.setenv("ADMIN_NUMBERS", "+440000000000")
    reply = inbound("DEVIN_API_KEY=cog_" + "x1" * 20)
    assert reply.startswith("I can only save keys from an admin number")
    assert "DEVIN_API_KEY" not in wa.envfile.read_text()


def test_info_request_round_trip_via_voice_tool(wa):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from proven.api import webhooks

    app = FastAPI()
    app.include_router(webhooks.router)
    c = TestClient(app)
    r = c.post("/api/voice/tools/request_info", json={"user_id": "usr_helen", "field": "SharePoint link"}, headers={"Authorization": "Bearer t"})
    assert r.status_code == 200 and "WhatsApp" in r.json()["say"]
    assert "SharePoint link" in bodies(wa)[-1]
    reply = inbound("https://contoso.sharepoint.com/sites/helen/Shared%20Documents/Statements")
    assert reply.startswith("Got it - saved your SharePoint link (contoso.sharepoint.com/…)")
    from proven.agent import intake

    assert intake.vault_get("org_kk", "SharePoint link").endswith("/Statements")
    assert c.post("/api/voice/tools/request_info", json={"field": "x"}).status_code == 401


def test_upload_is_ingested_once(wa):
    nov = wa.pack / "this-week/carter/Hollybush_Statement_2026-11.pdf"
    wa.pdf["pdf"] = nov.read_bytes()
    nov.unlink()
    (wa.pack / "this-week/carter/whatsapp").exists() and shutil.rmtree(wa.pack / "this-week/carter/whatsapp")
    url = f"https://api.twilio.com/2010-04-01/Accounts/{FAKE_SID}/Messages/MM1/Media/ME1"
    raw = {"MessageSid": "MM1abc", "MediaContentType0": "application/pdf"}
    reply = inbound("", media=[url], raw=raw)
    assert "HBL-2026-11-27CR" in reply and "add up to" in reply and "Lean" in reply
    get = [c for c in wa.calls if c.method == "GET" and "/Media/" in str(c.url)][0]
    assert get.headers["authorization"].startswith("Basic ")
    again = inbound("", media=[url], raw={**raw, "MessageSid": "MM2abc"})
    assert again.startswith("I already had this exact file")
    from proven.clients import carter

    books = carter.load(wa.pack)
    assert [s.number for s in books.statements].count("HBL-2026-11-27CR") == 1


def test_duplicate_pdf_in_pack_is_not_double_counted(wa):
    bank = wa.pack / "clients/carter/bank/2026-11.pdf"
    shutil.copy(bank, wa.pack / "this-week/carter/copy_of_nov_bank.pdf")
    from proven.clients import carter

    assert sum(1 for b in carter.load(wa.pack).bank if b.period_start.month == 11) == 1


def test_credit_guard_budget_and_allowlist(wa, monkeypatch):
    from proven.channels import base

    monkeypatch.setenv("PROVEN_GUARD_WITH_MOCK", "1")
    monkeypatch.setenv("TWILIO_MAX_SENDS_PER_HOUR", "2")
    r = [run(base.send("whatsapp", PHONE, f"m{i}")) for i in range(3)]
    assert not r[0].dry_run and not r[1].dry_run and r[2].dry_run and r[2].error == "budget"
    monkeypatch.setenv("TWILIO_MAX_SENDS_PER_HOUR", "40")
    monkeypatch.setenv("LIVE_ALLOWLIST", PHONE)
    assert run(base.send("whatsapp", "+447000000001", "x")).error == "not in LIVE_ALLOWLIST"
    assert not run(base.send("whatsapp", PHONE, "y")).dry_run


def test_critical_event_becomes_a_voice_note(wa, tmp_path, monkeypatch):
    ogg = tmp_path / "note.ogg"
    ogg.write_bytes(b"OggS fake")
    fake = types.ModuleType("proven.media.tts")
    fake.voice_note = lambda text: ogg
    fake.TTSUnavailable = RuntimeError
    monkeypatch.setitem(sys.modules, "proven.media.tts", fake)
    import proven.media

    monkeypatch.setattr(proven.media, "tts", fake, raising=False)
    from proven.core import dispatch
    from proven.core.models import Event, Severity

    ev = Event(kind="anomaly", title="Deposit at risk", body="b", severity=Severity.CRITICAL, exposure_p=744231,
               requires_confirmation=True, proposed_action="Message Helen.", data={"spoken_details": "d", "spoken_question": "Shall I?"})
    res = run(dispatch.publish(ev, ["usr_fiona"]))
    assert res[0]["route"] == "call" and res[0].get("voice_note", "").endswith(".ogg")
    mp = media_posts(wa)
    assert mp and mp[-1]["Body"] == ["Voice note"]
    assert any("Reply YES" in x for x in bodies(wa))
