"""The website's setup guide answers how-to questions from written answers (no model involved)."""
from __future__ import annotations

import pytest

CASES = [
    ("how do I sign up?", "signup"),
    ("How can I message the agent", "message"),
    ("how do i get responses from it", "replies"),
    ("how do I get the call back", "call_me"),
    ("trigger the urgent call", "call_me"),
    ("can I call Alfie on the phone?", "call_alfie"),
    ("what can I ask it", "try"),
    ("how do approvals work", "approve"),
    ("get me a video", "video"),
    ("can it make a powerpoint or excel", "docs"),
    ("how do I know the numbers are right", "proof"),
    ("is this real data? whose books", "data"),
    ("connect whatsapp", "channels"),
    ("reset the demo", "reset"),
    ("how do I run it on my own server with api keys", "operator"),
]


@pytest.mark.parametrize("question,expected", CASES)
def test_setup_questions_find_the_right_answer(question, expected, tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from alfie import config

    config.reload_settings()
    from alfie.api import help_routes

    out = help_routes.answer(question)
    assert out["matched"] and out["id"] == expected, out


def test_unknown_question_offers_topics_and_number_is_filled(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LINQ_FROM_NUMBER", "+16282908766")
    from alfie import config

    config.reload_settings()
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from alfie.api import help_routes

    app = FastAPI(); app.include_router(help_routes.router)
    c = TestClient(app)
    out = c.post("/api/public/help", json={"question": "zzz qqq"}).json()
    assert not out["matched"] and len(out["suggestions"]) >= 4
    msg = c.post("/api/public/help", json={"question": "how do I message Alfie?"}).json()
    assert "+1 (628) 290-8766" in msg["answer"] and "{" not in msg["answer"]
    assert len(c.get("/api/public/help").json()["topics"]) >= 12
