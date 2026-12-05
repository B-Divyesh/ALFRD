"""Create (or update) the ElevenLabs voice agent and load it with the latest open critical case,
so you can talk to it in the browser with no phone number: the agent reads the verified facts,
asks the one question, and records the decision through Proven's tools (get_case / record_decision).

    .venv/bin/python scripts/elevenlabs_browser_demo.py [--open]

Prints the talk-to URL (and opens it with --open). Saves ELEVENLABS_AGENT_ID to .env.
"""
from __future__ import annotations

import argparse
import functools
import json
import re
import subprocess
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from proven import config  # noqa: E402
from proven.core import store  # noqa: E402
from setup_elevenlabs_agent import API, FIRST_MESSAGE, SYSTEM_PROMPT, agent_body, headers, tool_configs  # noqa: E402


def latest_case() -> dict:
    ev = store.one("SELECT * FROM events WHERE severity='critical' AND status IN ('open','notified') ORDER BY created DESC LIMIT 1")
    if not ev:
        raise SystemExit("No open critical case. Run a scan first: POST /api/agent/clients/carter/scan")
    payload = json.loads(ev["payload"])
    user = store.one("SELECT name FROM users WHERE id=?", (ev["user_id"],)) or {"name": "Fiona"}
    data = payload.get("data", {})
    amounts = re.findall(r"£[\d,]+\.\d{2}", payload.get("title", ""))
    return {
        "person_name": user["name"],
        "reason": payload["title"],
        "details": data.get("spoken_details", payload["body"])[:900],
        "question": data.get("spoken_question", payload.get("proposed_action", "")),
        "amount": (amounts[0] if amounts else "") + (f"; up to £{ev['exposure_p'] // 100:,}.{ev['exposure_p'] % 100:02d} at risk" if ev["exposure_p"] else ""),
        "event_id": ev["id"],
    }


def save_env(key: str, value: str) -> None:
    p = ROOT / ".env"
    s = p.read_text() if p.exists() else ""
    s = re.sub(rf"^{key}=.*$", f"{key}={value}", s, flags=re.M) if re.search(rf"^{key}=", s, flags=re.M) else s + f"\n{key}={value}\n"
    p.write_text(s)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--open", action="store_true")
    a = ap.parse_args()
    s = config.settings
    if not s.elevenlabs_api_key or not s.public_base_url.startswith("https://"):
        raise SystemExit("Needs ELEVENLABS_API_KEY and a public https PUBLIC_BASE_URL in .env")
    store.init_db()
    case = latest_case()
    with httpx.Client(timeout=30) as client:
        tool_ids = []
        cfgs = tool_configs()
        for cfg in cfgs:  # the browser page sends no dynamic variables: pin the case id as a constant
            props = cfg["tool_config"]["api_schema"]["request_body_schema"]["properties"]
            props["event_id"] = {"type": "string", "constant_value": case["event_id"]}
        for cfg in cfgs:
            r = client.post(f"{API}/convai/tools", headers=headers(), json=cfg)
            r.raise_for_status()
            tool_ids.append(r.json()["id"])
        body = agent_body(tool_ids)
        render = lambda t: functools.reduce(lambda acc, kv: acc.replace("{{" + kv[0] + "}}", kv[1]), case.items(), t)  # noqa: E731
        agent = body["conversation_config"]["agent"]
        agent["first_message"] = render(FIRST_MESSAGE)
        agent["prompt"]["prompt"] = render(SYSTEM_PROMPT)
        if s.elevenlabs_agent_id:
            r = client.patch(f"{API}/convai/agents/{s.elevenlabs_agent_id}", headers=headers(), json=body)
            agent_id = s.elevenlabs_agent_id
        else:
            r = client.post(f"{API}/convai/agents/create", headers=headers(), json=body)
            agent_id = r.json().get("agent_id", "") if r.status_code < 300 else ""
        if r.status_code >= 300:
            raise SystemExit(f"agent request failed: {r.status_code} {r.text[:500]}")
    save_env("ELEVENLABS_AGENT_ID", agent_id)
    url = f"https://elevenlabs.io/app/talk-to?agent_id={agent_id}"
    print(f"agent {agent_id} loaded with case {case['event_id']}: {case['reason']}")
    print(f"talk to it: {url}")
    if a.open:
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
