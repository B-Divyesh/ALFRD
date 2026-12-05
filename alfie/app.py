"""FastAPI entry point: `uvicorn alfie.app:app --port 8000`.

Routers live in alfie/api/*. Each is optional at import so a missing
integration never stops the server from starting.
"""
from __future__ import annotations

import importlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from alfie import config
from alfie.core import store

log = logging.getLogger("alfie")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

ROUTERS = [
    "alfie.api.agent_routes",
    "alfie.api.webhooks",
    "alfie.api.verify_routes",
    "alfie.api.monitor_routes",
    "alfie.api.files_routes",
    "alfie.api.connect_routes",
    "alfie.api.twiml_routes",
    "alfie.api.me_routes",
    "alfie.api.help_routes",
]

_loaded: dict[str, str] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init_db()
    try:
        from alfie.monitor import scheduler

        scheduler.start()
    except Exception as e:  # pragma: no cover
        log.warning("monitor scheduler not started: %s", e)
    try:
        from alfie.agent import orchestrator

        orchestrator.start_scanner()
    except Exception as e:  # pragma: no cover
        log.warning("client scanner not started: %s", e)
    yield


app = FastAPI(title="Alfie", version="0.1.0", lifespan=lifespan)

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


@app.get("/")
def root():
    return RedirectResponse("/app/")


@app.get("/health")
def health():
    return {"ok": True, "routers": _loaded, "public_base_url": config.settings.public_base_url}
