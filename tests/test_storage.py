"""Shared storage: save/list/share/download/expiry, traversal rejected, routes need the token."""
from __future__ import annotations

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from proven import config
from proven.core import store

TOKEN = "test-token"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://test.local")
    monkeypatch.setenv("API_TOKEN", TOKEN)
    config.reload_settings()
    from proven.storage import files  # registers tables

    store.init_db()
    yield files
    config.reload_settings()


@pytest.fixture()
def client(env):
    from proven.api import files_routes

    app = FastAPI()
    app.include_router(files_routes.router)
    return TestClient(app)


H = {"Authorization": f"Bearer {TOKEN}"}


def test_save_list_read(env):
    files = env
    row = files.save_file("org_1", "notes.txt", b"hello", client="carter", folder="a/b")
    assert row["size"] == 5 and row["mime"].startswith("text/")
    assert row["path"].startswith(str(config.settings.storage_dir.resolve()))
    assert "/org_1/a/b/" in row["path"]
    assert files.read_file(row["id"]) == b"hello"
    assert [r["id"] for r in files.list_files("org_1")] == [row["id"]]
    assert files.list_files("org_1", "hughes") == []
    assert files.list_files("org_2") == []


@pytest.mark.parametrize("name", ["../../etc/passwd", "..", "/", "a/../../x"])
def test_name_traversal_is_neutralised(env, name):
    files = env
    try:
        row = files.save_file("org_1", name, b"x")
    except files.StorageError:
        return
    root = config.settings.storage_dir.resolve()
    assert root in __import__("pathlib").Path(row["path"]).resolve().parents
    assert "/" not in row["name"] and ".." != row["name"]


@pytest.mark.parametrize("folder", ["../x", "a/../../b", "a/./b"])
def test_folder_traversal_rejected(env, folder):
    files = env
    with pytest.raises(files.StorageError):
        files.save_file("org_1", "f.txt", b"x", folder=folder)


@pytest.mark.parametrize("org", ["../org", "org/x", ""])
def test_bad_org_rejected(env, org):
    files = env
    with pytest.raises(files.StorageError):
        files.save_file(org, "f.txt", b"x")


def test_share_link_and_expiry(env, client):
    files = env
    row = files.save_file("org_1", "report.pdf", b"%PDF-1.4 test")
    url = files.share_url(row["id"], hours=1)
    token = url.rsplit("/", 1)[1]
    assert url.startswith("http://test.local/s/")
    r = client.get(f"/s/{token}")
    assert r.status_code == 200 and r.content == b"%PDF-1.4 test"
    assert r.headers["content-type"].startswith("application/pdf")
    # expire it
    with store.db() as conn:
        conn.execute("UPDATE shares SET expires=? WHERE token=?", (store.now() - 1, token))
    assert client.get(f"/s/{token}").status_code == 404
    assert client.get("/s/not-a-real-token").status_code == 404


def test_routes_require_token(client):
    assert client.get("/api/files").status_code == 401
    assert client.get("/api/files", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/files", headers=H).status_code == 200
    assert client.get(f"/api/files?token={TOKEN}").status_code == 200


def test_upload_download_share_routes(env, client):
    r = client.post(
        "/api/files",
        headers=H,
        data={"org_id": "org_1", "folder": "uploads", "client": "carter"},
        files={"file": ("../../evil name.txt", b"payload", "text/plain")},
    )
    assert r.status_code == 200, r.text
    row = r.json()
    assert "path" not in row
    assert row["name"] == "evil name.txt"
    d = client.get(f"/api/files/{row['id']}/download", headers=H)
    assert d.status_code == 200 and d.content == b"payload"
    assert client.get("/api/files/file_missing/download", headers=H).status_code == 404
    s = client.post(f"/api/files/{row['id']}/share", headers=H, json={"hours": 2})
    assert s.status_code == 200 and "/s/" in s.json()["share_url"]
    listed = client.get("/api/files?org_id=org_1&client=carter", headers=H).json()
    assert [f["id"] for f in listed] == [row["id"]]
    bad = client.post(
        "/api/files", headers=H, data={"org_id": "org_1", "folder": "../up"}, files={"file": ("a.txt", b"x")}
    )
    assert bad.status_code == 400


def test_documents_route(env, client):
    spec = {
        "title": "Quarter summary",
        "sections": [
            {"heading": "Totals", "table": {"columns": ["Item", "Amount"], "rows": [["A", 100], ["Total", 100]], "money_cols": [1]}}
        ],
    }
    for kind in ("xlsx", "docx", "pptx", "pdf", "md"):
        r = client.post("/api/documents", headers=H, json={"org_id": "org_1", "client": "carter", "kind": kind, "spec": spec})
        assert r.status_code == 200, r.text
        assert r.json()["name"] == f"quarter-summary.{kind}"
        assert r.json()["share_url"].startswith("http://test.local/s/")
    assert client.post("/api/documents", headers=H, json={"org_id": "org_1", "kind": "exe", "spec": spec}).status_code == 400


def test_share_with_org_messages_every_member(env, client, monkeypatch):
    files = env
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('org_1','K&K',0)")
        conn.execute(
            "INSERT INTO users (id, org_id, name, role, telegram_chat_id, preferred_channel, created)"
            " VALUES ('usr_a','org_1','Fiona','accountant','111','telegram',0)"
        )
        conn.execute(
            "INSERT INTO users (id, org_id, name, role, whatsapp, preferred_channel, created)"
            " VALUES ('usr_b','org_1','Tom','accountant','+447700900001','whatsapp',0)"
        )
        conn.execute(
            "INSERT INTO users (id, org_id, name, role, created) VALUES ('usr_c','org_2','Other','client',0)"
        )
    sent = []

    import sys
    import types

    fake = types.ModuleType("proven.channels.base")

    async def send(channel, to, text, links=None, buttons=None, attachments=None, event_id=""):
        sent.append((channel, to, text, [l.url for l in links or []]))
        return types.SimpleNamespace(ok=True)

    fake.send = send
    monkeypatch.setitem(sys.modules, "proven.channels.base", fake)
    import proven.channels as channels_pkg

    monkeypatch.setattr(channels_pkg, "base", fake, raising=False)

    row = files.save_file("org_1", "advice.pdf", b"%PDF")
    r = client.post(f"/api/files/{row['id']}/share-with-org", headers=H, json={"note": "For Monday"})
    assert r.status_code == 200
    assert sorted(r.json()["sent_to"]) == ["usr_a", "usr_b"]
    assert {(c, t) for c, t, _, _ in sent} == {("telegram", "111"), ("whatsapp", "+447700900001")}
    assert all("For Monday" in text and links[0].startswith("http://test.local/s/") for _, _, text, links in sent)
    with pytest.raises(FileNotFoundError):
        asyncio.run(files.share_with_org("file_nope"))
