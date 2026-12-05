"""FastAPI entry point: `uvicorn proven.app:app --port 8000`.

Routers live in proven/api/*. Each is optional at import so a missing
integration never stops the server from starting.
"""
from __future__ import annotations

import importlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from proven import config
from proven.core import store

log = logging.getLogger("proven")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

ROUTERS = [
    "proven.api.agent_routes",
    "proven.api.webhooks",
    "proven.api.verify_routes",
    "proven.api.monitor_routes",
    "proven.api.files_routes",
    "proven.api.connect_routes",
]

_loaded: dict[str, str] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init_db()
    try:
        from proven.monitor import scheduler

        scheduler.start()
    except Exception as e:  # pragma: no cover
        log.warning("monitor scheduler not started: %s", e)
    try:
        from proven.agent import orchestrator

        orchestrator.start_scanner()
    except Exception as e:  # pragma: no cover
        log.warning("client scanner not started: %s", e)
    poller = None
    s = config.settings
    if s.twilio_account_sid and s.twilio_auth_token and s.whatsapp_inbound.lower() != "webhook":
        try:
            import asyncio

            from proven.channels import whatsapp_poll

            poller = asyncio.create_task(whatsapp_poll.run())
            log.info("whatsapp inbound: polling the Messages API")
        except Exception as e:  # pragma: no cover
            log.warning("whatsapp poller not started: %s", e)
    yield
    if poller:
        poller.cancel()


app = FastAPI(title="Proven", version="0.1.0", lifespan=lifespan)

for mod_name in ROUTERS:
    try:
        mod = importlib.import_module(mod_name)
        app.include_router(mod.router)
        _loaded[mod_name] = "ok"
    except Exception as e:  # keep the server up; report on /health
        _loaded[mod_name] = f"error: {e}"
        log.exception("router %s failed to load", mod_name)

web_dir = config.ROOT / "web"
web_dir.mkdir(exist_ok=True)
app.mount("/app", StaticFiles(directory=web_dir, html=True), name="web")

# TwiML <Play> points at /assets/voice/*.mp3, so the call greeting is served by the same app.
assets_dir = config.ROOT / "assets"
assets_dir.mkdir(exist_ok=True)
app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")


@app.get("/")
def root():
    return RedirectResponse("/app/")


@app.get("/health")
def health():
    return {"ok": True, "routers": _loaded, "public_base_url": config.settings.public_base_url}
