"""Give Proven a phone number people can call (and that can call them), in one step.

    .venv/bin/python scripts/setup_phone.py            # show what would happen (no purchase)
    .venv/bin/python scripts/setup_phone.py --buy      # buy a Twilio number (needs an upgraded account),
                                                       # import it into ElevenLabs and attach the voice agent

Uses an existing Twilio number if the account already has one. Writes TWILIO_VOICE_FROM and
ELEVENLABS_PHONE_NUMBER_ID to .env. Inbound calls are then answered by the ElevenLabs agent
(ELEVENLABS_AGENT_ID), and Proven's critical alerts place outbound calls from the same number.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent


def save_env(key: str, value: str) -> None:
    p = ROOT / ".env"
    s = p.read_text()
    s = re.sub(rf"^{key}=.*$", f"{key}={value}", s, flags=re.M) if re.search(rf"^{key}=", s, flags=re.M) else s + f"\n{key}={value}\n"
    p.write_text(s)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buy", action="store_true", help="actually purchase a number if the account has none")
    ap.add_argument("--country", default="GB")
    a = ap.parse_args()
    env = dotenv_values(ROOT / ".env")
    sid, tok = env.get("TWILIO_ACCOUNT_SID", ""), env.get("TWILIO_AUTH_TOKEN", "")
    agent = env.get("ELEVENLABS_AGENT_ID", "")
    if not (sid and tok and env.get("ELEVENLABS_API_KEY") and agent):
        sys.exit("Needs TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, ELEVENLABS_API_KEY and ELEVENLABS_AGENT_ID in .env")
    A = f"https://api.twilio.com/2010-04-01/Accounts/{sid}"
    c = httpx.Client(auth=(sid, tok), timeout=30)
    owned = c.get(f"{A}/IncomingPhoneNumbers.json").json().get("incoming_phone_numbers", [])
    if owned:
        number = owned[0]["phone_number"]
        print(f"using the account's number {number}")
    else:
        kinds = ["Mobile", "Local"] if a.country == "GB" else ["Local"]
        candidate = ""
        for kind in kinds:
            r = c.get(f"{A}/AvailablePhoneNumbers/{a.country}/{kind}.json", params={"VoiceEnabled": "true", "SmsEnabled": "true", "PageSize": 1})
            nums = r.json().get("available_phone_numbers", [])
            if nums:
                candidate = nums[0]["phone_number"]
                break
        if not candidate:
            sys.exit(f"no {a.country} numbers with voice+SMS available")
        if not a.buy:
            print(f"would buy {candidate} (run with --buy; needs an upgraded Twilio account)")
            return
        r = c.post(f"{A}/IncomingPhoneNumbers.json", data={"PhoneNumber": candidate, "FriendlyName": "Proven"})
        if r.status_code >= 300:
            sys.exit(f"Twilio would not sell a number: {r.status_code} {r.json().get('message')}")
        number = r.json()["phone_number"]
        print(f"bought {number}")
    r = httpx.post("https://api.elevenlabs.io/v1/convai/phone-numbers", timeout=30,
                   headers={"xi-api-key": env["ELEVENLABS_API_KEY"]},
                   json={"provider": "twilio", "label": "Proven", "phone_number": number, "sid": sid, "token": tok, "agent_id": agent})
    if r.status_code >= 300:
        sys.exit(f"ElevenLabs import failed: {r.status_code} {r.text[:300]}")
    pid = r.json().get("phone_number_id", "")
    save_env("TWILIO_VOICE_FROM", number)
    save_env("ELEVENLABS_PHONE_NUMBER_ID", pid)
    print(f"ElevenLabs phone number id {pid}; agent {agent} now answers {number}")
    print(f"\nCall Proven: {number}   (restart the server so outbound alert calls use it)")


if __name__ == "__main__":
    main()
