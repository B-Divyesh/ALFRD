#!/usr/bin/env python
"""Create (or update) the ElevenLabs voice agent that phones people about critical issues.

    .venv/bin/python scripts/setup_elevenlabs_agent.py                    # create tools + agent, print ids
    .venv/bin/python scripts/setup_elevenlabs_agent.py --update           # PATCH the agent in ELEVENLABS_AGENT_ID
    .venv/bin/python scripts/setup_elevenlabs_agent.py --create-webhook   # also create the post-call workspace webhook

Needs ELEVENLABS_API_KEY, PUBLIC_BASE_URL (https, reachable by ElevenLabs) and API_TOKEN.
Then, in the ElevenLabs dashboard: import or buy a Twilio number (Phone Numbers -> Import from Twilio),
assign it to this agent, and put its id in ELEVENLABS_PHONE_NUMBER_ID.

API shapes used (https://elevenlabs.io/docs/eleven-agents/api-reference):
  POST /v1/convai/tools                       {"tool_config": {"type": "webhook", "name", "description", "api_schema": {...}}}
  POST /v1/convai/agents/create               {"name", "conversation_config": {...}, "platform_settings": {...}}
  PATCH /v1/convai/agents/{agent_id}
  POST /v1/workspace/webhooks                 {"settings": {"auth_type": "hmac", "name", "webhook_url"}}   (shape from the SDK example)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from proven import config  # noqa: E402

API = "https://api.elevenlabs.io/v1"

SYSTEM_PROMPT = """You are the phone assistant for Keane & Keith, a small accounting practice in Clapham, London.
You are calling {{person_name}} because something in their records needs them today.

Why you are calling: {{reason}}
The verified facts: {{details}}
The amount involved: {{amount}}
The one decision you need: {{question}}
Case reference (never read it out): {{event_id}}

How to behave:
- Speak British English, warmly and briefly. You are calling a busy person; get to the point in two sentences.
- First confirm you are speaking to {{person_name}}. If not, ask them to pass on that Keane & Keith called, and end the call. Share no details with anyone else.
- Only state facts and figures that are in the case. Call the get_case tool if you need the full facts or the evidence list.
  Never calculate, estimate or round a figure. If asked something the case doesn't cover, say Fiona will follow up in writing.
- Read the amount back clearly and ask the person to confirm it, or to correct it if they believe it is different.
  If they give a different amount, repeat it back to check you heard it right, record it as confirmed_amount_gbp, and say Fiona will check it against the records.
- Ask the one decision question. Then call record_decision with decision approve, decline or callback (callback if they want to think or talk to Fiona).
- Never take payments, card details, passwords or bank details. Never promise a tax outcome.
- Before ending, tell them you'll send the details and the evidence by message straight after the call.
"""

FIRST_MESSAGE = ("Hello, this is the Keane and Keith assistant calling for {{person_name}}. "
                 "Is now a good moment? It's about {{reason}}.")


def headers() -> dict[str, str]:
    return {"xi-api-key": config.settings.elevenlabs_api_key, "Content-Type": "application/json"}


def tool_configs() -> list[dict]:
    s = config.settings
    auth = {"Authorization": f"Bearer {s.api_token}"}
    return [
        {"tool_config": {
            "type": "webhook",
            "name": "get_case",
            "description": "Fetch the verified facts, amount and evidence for the case this call is about.",
            "api_schema": {
                "url": f"{s.public_base_url}/api/voice/tools/get_case",
                "method": "POST",
                "request_headers": auth,
                "request_body_schema": {
                    "type": "object",
                    "required": ["event_id"],
                    "properties": {"event_id": {"type": "string", "dynamic_variable": "event_id"}},
                },
            },
        }},
        {"tool_config": {
            "type": "webhook",
            "name": "record_decision",
            "description": "Record the person's decision on the case, and the amount they confirmed or corrected.",
            "api_schema": {
                "url": f"{s.public_base_url}/api/voice/tools/record_decision",
                "method": "POST",
                "request_headers": auth,
                "request_body_schema": {
                    "type": "object",
                    "required": ["event_id", "decision"],
                    "properties": {
                        "event_id": {"type": "string", "dynamic_variable": "event_id"},
                        "decision": {"type": "string", "description": "approve, decline or callback"},
                        "confirmed_amount_gbp": {"type": "string",
                                                 "description": "The amount the person confirmed or corrected, in pounds, e.g. 2480.77. Empty if not discussed."},
                        "note": {"type": "string", "description": "Anything else the person said that Fiona should know."},
                    },
                },
            },
        }},
    ]


def agent_body(tool_ids: list[str], post_call_webhook_id: str = "") -> dict:
    s = config.settings
    tts: dict = {"model_id": "eleven_flash_v2_5"}
    if s.elevenlabs_voice_id:
        tts["voice_id"] = s.elevenlabs_voice_id
    platform: dict = {
        "data_collection": {
            "decision": {"type": "string", "description": "The person's decision: approve, decline or callback."},
            "confirmed_amount_gbp": {"type": "string", "description": "Amount in pounds the person confirmed or corrected, e.g. 2480.77."},
            "note": {"type": "string", "description": "Anything the person said that the accountant should know."},
        },
    }
    if post_call_webhook_id:
        platform["workspace_overrides"] = {"webhooks": {"post_call_webhook_id": post_call_webhook_id, "events": ["transcript"]}}
    return {
        "name": "Keane & Keith - Proven caller",
        "tags": ["proven", "hackathon"],
        "conversation_config": {
            "agent": {
                "first_message": FIRST_MESSAGE,
                "language": "en",
                "prompt": {"prompt": SYSTEM_PROMPT, "tool_ids": tool_ids},
            },
            "tts": tts,
        },
        "platform_settings": platform,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--update", action="store_true", help="PATCH ELEVENLABS_AGENT_ID instead of creating a new agent")
    ap.add_argument("--create-webhook", action="store_true", help="create the post-call workspace webhook")
    ap.add_argument("--dry-run", action="store_true", help="print the request bodies only")
    args = ap.parse_args()
    s = config.settings
    if args.dry_run:
        print(json.dumps({"tools": tool_configs(), "agent": agent_body(["<tool ids>"])}, indent=2))
        return
    if not s.elevenlabs_api_key:
        raise SystemExit("Set ELEVENLABS_API_KEY in .env first.")
    if not s.public_base_url.startswith("https://"):
        raise SystemExit("PUBLIC_BASE_URL must be a public https URL (ngrok) so ElevenLabs can reach the tools.")

    with httpx.Client(timeout=30) as client:
        webhook_id = os.environ.get("ELEVENLABS_POST_CALL_WEBHOOK_ID", "").strip()
        if args.create_webhook:
            r = client.post(f"{API}/workspace/webhooks", headers=headers(), json={"settings": {
                "auth_type": "hmac", "name": "Proven post-call",
                "webhook_url": f"{s.public_base_url}/webhooks/elevenlabs/post-call"}})
            print("workspace webhook:", r.status_code, r.text)
            r.raise_for_status()
            data = r.json()
            webhook_id = data.get("webhook_id") or data.get("id") or webhook_id
            print("-> put ELEVENLABS_POST_CALL_WEBHOOK_ID and ELEVENLABS_WEBHOOK_SECRET (the signing secret above) in .env")

        tool_ids = []
        for cfg in tool_configs():
            r = client.post(f"{API}/convai/tools", headers=headers(), json=cfg)
            if r.status_code >= 300:
                raise SystemExit(f"create tool {cfg['tool_config']['name']} failed: {r.status_code} {r.text}")
            tool_ids.append(r.json()["id"])
            print(f"tool {cfg['tool_config']['name']}: {tool_ids[-1]}")

        body = agent_body(tool_ids, webhook_id)
        if args.update:
            if not s.elevenlabs_agent_id:
                raise SystemExit("ELEVENLABS_AGENT_ID is empty; run without --update to create one.")
            r = client.patch(f"{API}/convai/agents/{s.elevenlabs_agent_id}", headers=headers(), json=body)
            agent_id = s.elevenlabs_agent_id
        else:
            r = client.post(f"{API}/convai/agents/create", headers=headers(), json=body)
            agent_id = r.json().get("agent_id", "") if r.status_code < 300 else ""
        if r.status_code >= 300:
            raise SystemExit(f"agent request failed: {r.status_code} {r.text}")
        print(f"\nELEVENLABS_AGENT_ID={agent_id}")
        print("Next: assign your Twilio number to this agent in the dashboard and set ELEVENLABS_PHONE_NUMBER_ID.")
        if not webhook_id:
            print(f"Post-call webhook: set {s.public_base_url}/webhooks/elevenlabs/post-call in the agent's "
                  "Post-call webhook settings (or rerun with --create-webhook), and put its HMAC secret in ELEVENLABS_WEBHOOK_SECRET.")


if __name__ == "__main__":
    main()
