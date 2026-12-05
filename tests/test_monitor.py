"""Rule-change news channel and the scheduler, with the network and channels faked."""
from __future__ import annotations

import sys
import types
from datetime import date

import pytest

from proven import config
from proven.core import store
from proven.core.models import SendResult
from proven.monitor import rules_watch, scheduler
from proven.rules import uk_tax


@pytest.fixture()
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MONITOR_DISABLED", "1")
    config.reload_settings()
    store.init_db()

    sent: list[dict] = []
    fake = types.ModuleType("proven.channels.base")

    async def send(channel, to, text, links=None, buttons=None, attachments=None, event_id=""):
        sent.append({"channel": channel, "to": to, "text": text, "event_id": event_id})
        return SendResult(ok=True, channel=channel, to=to, dry_run=True)

    async def place_call(brief):
        sent.append({"channel": "call", "to": brief.to_number})
        return SendResult(ok=True, channel="voice", to=brief.to_number, dry_run=True)

    fake.send, fake.place_call = send, place_call
    import proven.channels

    monkeypatch.setitem(sys.modules, "proven.channels.base", fake)
    monkeypatch.setattr(proven.channels, "base", fake, raising=False)

    with store.db() as conn:
        for uid, sub in (("u_helen", 1), ("u_quiet", 0)):
            conn.execute(
                "INSERT INTO users (id, org_id, name, role, client, telegram_chat_id, preferred_channel,"
                " subscribed_rules, created) VALUES (?,?,?,?,?,?,?,?,?)",
                (uid, "org1", uid, "client", "carter", f"chat-{uid}", "telegram", sub, store.now()),
            )
    yield sent
    config.reload_settings()


def make_fetch(pages: dict[str, dict]):
    async def fetch(url):
        if url not in pages:
            raise RuntimeError("offline")
        return pages[url]

    return fetch


URL = uk_tax.URL_FINANCE_COSTS


@pytest.mark.asyncio
async def test_first_sight_then_change_notifies_subscribers(env):
    sent = env
    pages = {URL: {"title": "Restricting finance cost relief", "public_updated_at": "2025-01-01", "body_text": "v1"}}
    s1 = await rules_watch.check_sources([URL], fetch=make_fetch(pages))
    assert s1["first_seen"] == 1 and s1["changed"] == [] and sent == []

    s2 = await rules_watch.check_sources([URL], fetch=make_fetch(pages))
    assert s2["unchanged"] == 1 and sent == []

    pages[URL] = {**pages[URL], "public_updated_at": "2026-12-04", "body_text": "v2: credit now 22%"}
    s3 = await rules_watch.check_sources([URL], fetch=make_fetch(pages))
    assert len(s3["changed"]) == 1 and s3["changed"][0]["notified"] == 1
    assert [m["to"] for m in sent] == ["chat-u_helen"]  # unsubscribed user not told
    assert "Proven.financeCredit" in sent[0]["text"]
    assert rules_watch.sources_needing_review() == [URL]
    ev = store.one("SELECT * FROM events WHERE kind='rule_change'")
    assert ev and ev["user_id"] == "u_helen"

    # the same change is not announced twice
    await rules_watch.check_sources([URL], fetch=make_fetch(pages))
    assert len(sent) == 1
    assert rules_watch.mark_reviewed(URL) and rules_watch.sources_needing_review() == []


@pytest.mark.asyncio
async def test_offline_is_recorded_not_raised(env):
    s = await rules_watch.check_sources([URL], fetch=make_fetch({}))
    assert s["errors"] and s["errors"][0]["url"] == URL
    assert rules_watch.review_status()[0]["ok"] == 0


@pytest.mark.asyncio
async def test_upcoming_changes_announced_once(env):
    sent = env
    r1 = await rules_watch.announce_upcoming(date(2026, 12, 5))
    assert r1["upcoming"] == 3
    texts = [m["text"] for m in sent]
    assert any("22%" in t and "already encodes" in t and "Proven.y2027_28.propBasicBp" in t for t in texts)
    n = len(sent)
    await rules_watch.announce_upcoming(date(2026, 12, 5))
    assert len(sent) == n  # deduplicated per user


@pytest.mark.asyncio
async def test_scheduler_run_once_and_status(env):
    pages = {u: {"title": u, "public_updated_at": "x", "body_text": "same"} for u in uk_tax.WATCHED_SOURCES}
    summary = await scheduler.run_once(differential_n=24, fetch=make_fetch(pages))
    assert summary["watch"]["sources"]["first_seen"] == len(uk_tax.WATCHED_SOURCES)
    assert summary["differential"]["mismatch_count"] == 0
    st = scheduler.status()
    assert st["recent_runs"] and st["last_run"]["finished"]
    assert len(st["sources"]) == len(uk_tax.WATCHED_SOURCES)


def test_scheduler_disabled(monkeypatch):
    monkeypatch.setenv("MONITOR_DISABLED", "1")
    assert scheduler.start() is False
