"""Create (or update) the ElevenLabs agent people talk to when they call Alfie from the chat page.

    .venv/bin/python scripts/setup_callin_agent.py            # create the tool + agent, save the id to .env
    .venv/bin/python scripts/setup_callin_agent.py --update   # re-point an existing agent (e.g. after a new tunnel URL)

The agent has one tool, `ask_alfie`, which posts the caller's words to
{PUBLIC_BASE_URL}/api/voice/tools/ask. Alfie handles the request as urgent and returns one or two
sentences to read back; the full answer goes to the caller's messages. The chat page passes the
caller's private key as the `user_key` dynamic variable, so the agent itself knows nothing about
anyone's finances and can state no figure of its own.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from alfie import config  # noqa: E402
from setup_elevenlabs_agent import API, headers  # noqa: E402

VOICE_GEORGE = "JBFqnCBsd6RMkjVDRZzb"
FIRST_MESSAGE = "Hi, it's Alfie. What do you need?"
PROMPT = """You are Alfie, the finance assistant for Keane & Keith, a small accounting practice. You are on a live call.

How to work:
- For EVERY request the caller makes, call the ask_alfie tool with their words, exactly as they said them. Do not answer from
  your own knowledge.
- Read the tool's reply back naturally and briefly, in British English. One or two sentences.
- Never state an amount, a date or a tax fact that did not come from the tool. If the tool gives no figure, say you'll send
  it by message.
- If the tool says details were sent to their messages, tell them that.
- Approvals: if the caller says yes, no, go ahead or similar, pass exactly that to the tool and read back what it says.
- A call means it is urgent. Don't make small talk or ask them to repeat things you understood.
- After answering, ask "Anything else?" once. When they are done, say goodbye and end the call.
- Never take card details, passwords or bank details over the call.
"""


def tool_config(with_conversation_id: bool = True) -> dict:
    s = config.settings
    props: dict = {
        "user_key": {"type": "string", "dynamic_variable": "user_key"},
        "text": {"type": "string", "description": "The caller's request, in their own words"},
    }
    if with_conversation_id:
        props["conversation_id"] = {"type": "string", "dynamic_variable": "system__conversation_id"}
    return {"tool_config": {
        "type": "webhook",
        "name": "ask_alfie",
        "description": "Send the caller's request to Alfie. Returns a short reply to read back to the caller.",
        "response_timeout_secs": 20,
        "api_schema": {
            "url": f"{s.public_base_url}/api/voice/tools/ask",
            "method": "POST",
            "request_headers": {"Authorization": f"Bearer {s.api_token}"},
            "request_body_schema": {"type": "object", "required": ["user_key", "text"], "properties": props},
        },
    }}


def agent_body(tool_id: str) -> dict:
    return {
        "name": "Alfie - call in",
        "tags": ["alfie", "call-in"],
        "conversation_config": {
            "agent": {
                "first_message": FIRST_MESSAGE,
                "language": "en",
                "prompt": {"prompt": PROMPT, "tool_ids": [tool_id]},
                "dynamic_variables": {"dynamic_variable_placeholders": {"user_key": ""}},
            },
            "tts": {"model_id": "eleven_turbo_v2", "voice_id": VOICE_GEORGE},
        },
        "platform_settings": {"auth": {"enable_auth": False}},
    }


def save_env(key: str, value: str) -> None:
    p = ROOT / ".env"
    s = p.read_text() if p.exists() else ""
    s = re.sub(rf"^{key}=.*$", f"{key}={value}", s, flags=re.M) if re.search(rf"^{key}=", s, flags=re.M) else s.rstrip("\n") + f"\n{key}={value}\n"
    p.write_text(s)


def main() -> None:
    import os

    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true", help="PATCH the agent in ELEVENLABS_CALLIN_AGENT_ID instead of creating one")
    a = ap.parse_args()
    s = config.settings
    if not s.elevenlabs_api_key or not s.public_base_url.startswith("https://"):
        raise SystemExit("Needs ELEVENLABS_API_KEY and a public https PUBLIC_BASE_URL in .env")
    notes = []
    with httpx.Client(timeout=30) as client:
        r = client.post(f"{API}/convai/tools", headers=headers(), json=tool_config(True))
        if r.status_code >= 300:
            notes.append(f"tool with system__conversation_id rejected ({r.status_code}): {r.text[:160]}; created without it")
            r = client.post(f"{API}/convai/tools", headers=headers(), json=tool_config(False))
        if r.status_code >= 300:
            raise SystemExit(f"create tool failed: {r.status_code} {r.text[:400]}")
        tool_id = r.json()["id"]
        body = agent_body(tool_id)
        existing = os.environ.get("ELEVENLABS_CALLIN_AGENT_ID", "").strip()
        if a.update and existing:
            r = client.patch(f"{API}/convai/agents/{existing}", headers=headers(), json=body)
            agent_id = existing
        else:
            r = client.post(f"{API}/convai/agents/create", headers=headers(), json=body)
            agent_id = r.json().get("agent_id", "") if r.status_code < 300 else ""
        if r.status_code >= 300:
            raise SystemExit(f"agent request failed: {r.status_code} {r.text[:600]}")
        check = client.get(f"{API}/convai/agents/{agent_id}", headers=headers())
    save_env("ELEVENLABS_CALLIN_AGENT_ID", agent_id)
    print(f"tool ask_alfie: {tool_id}")
    print(f"ELEVENLABS_CALLIN_AGENT_ID={agent_id}  (agent exists: {check.status_code == 200})")
    for n in notes:
        print("note:", n)
    print("Restart the server so the chat page's Call Alfie button picks it up.")


if __name__ == "__main__":
    main()
