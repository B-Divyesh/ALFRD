"""Give Alfie a phone number people can call (and that can call them), in one step.

    .venv/bin/python scripts/setup_phone.py            # show what would happen (no purchase)
    .venv/bin/python scripts/setup_phone.py --buy      # buy a Twilio number (needs an upgraded account)
                                                       # and point it at Alfie's call-in handler
    .venv/bin/python scripts/setup_phone.py --elevenlabs-agent   # also import the number into ElevenLabs
                                                                 # (for outbound calls run by the ElevenLabs agent)

Uses the account's existing Twilio number if it has one. Sets the number's voice webhook to
{PUBLIC_BASE_URL}/webhooks/twilio/voice-inbound, so ringing it reaches Alfie: every call is
treated as urgent, answered by voice, and followed up in the caller's messages. Writes
TWILIO_VOICE_FROM to .env; Alfie's own urgent calls then go out from the same number.
Re-run it whenever PUBLIC_BASE_URL changes (a new tunnel) to update the webhook.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def save_env(key: str, value: str) -> None:
    p = ROOT / ".env"
    s = p.read_text()
    s = re.sub(rf"^{key}=.*$", f"{key}={value}", s, flags=re.M) if re.search(rf"^{key}=", s, flags=re.M) else s + f"\n{key}={value}\n"
    p.write_text(s)


def inbound_url(base: str) -> str:
    from alfie.channels import voice

    return f"{base.rstrip('/')}/webhooks/twilio/voice-inbound?k={voice.gather_key('inbound')}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buy", action="store_true", help="actually purchase a number if the account has none")
    ap.add_argument("--country", default="GB")
    ap.add_argument("--elevenlabs-agent", action="store_true",
                    help="also import the number into ElevenLabs and attach ELEVENLABS_AGENT_ID (outbound agent calls)")
    a = ap.parse_args()
    env = dotenv_values(ROOT / ".env")
    sid, tok = env.get("TWILIO_ACCOUNT_SID", ""), env.get("TWILIO_AUTH_TOKEN", "")
    base = env.get("PUBLIC_BASE_URL", "")
    if not (sid and tok):
        sys.exit("Needs TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN in .env")
    if not base.startswith("https://"):
        sys.exit("PUBLIC_BASE_URL must be a public https URL so Twilio can reach the call-in handler")
    A = f"https://api.twilio.com/2010-04-01/Accounts/{sid}"
    c = httpx.Client(auth=(sid, tok), timeout=30)
    owned = c.get(f"{A}/IncomingPhoneNumbers.json").json().get("incoming_phone_numbers", [])
    if owned:
        number, number_sid = owned[0]["phone_number"], owned[0]["sid"]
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
            print(f"would buy {candidate} and point it at {inbound_url(base).split('?')[0]} (run with --buy; needs an upgraded Twilio account)")
            return
        r = c.post(f"{A}/IncomingPhoneNumbers.json", data={"PhoneNumber": candidate, "FriendlyName": "Alfie"})
        if r.status_code >= 300:
            sys.exit(f"Twilio would not sell a number: {r.status_code} {r.json().get('message')}")
        number, number_sid = r.json()["phone_number"], r.json()["sid"]
        print(f"bought {number}")
    r = c.post(f"{A}/IncomingPhoneNumbers/{number_sid}.json", data={"VoiceUrl": inbound_url(base), "VoiceMethod": "POST"})
    if r.status_code >= 300:
        sys.exit(f"could not set the voice webhook: {r.status_code} {r.json().get('message')}")
    save_env("TWILIO_VOICE_FROM", number)
    print(f"calls to {number} now reach Alfie at {inbound_url(base).split('?')[0]}")
    if a.elevenlabs_agent:
        agent = env.get("ELEVENLABS_AGENT_ID", "")
        if not (env.get("ELEVENLABS_API_KEY") and agent):
            sys.exit("--elevenlabs-agent needs ELEVENLABS_API_KEY and ELEVENLABS_AGENT_ID in .env")
        r = httpx.post("https://api.elevenlabs.io/v1/convai/phone-numbers", timeout=30,
                       headers={"xi-api-key": env["ELEVENLABS_API_KEY"]},
                       json={"provider": "twilio", "label": "Alfie", "phone_number": number, "sid": sid, "token": tok, "agent_id": agent})
        if r.status_code >= 300:
            sys.exit(f"ElevenLabs import failed: {r.status_code} {r.text[:300]}")
        pid = r.json().get("phone_number_id", "")
        save_env("ELEVENLABS_PHONE_NUMBER_ID", pid)
        print(f"ElevenLabs phone number id {pid}; note: importing hands inbound calls on this number to that agent")
    print(f"\nCall Alfie: {number}   (restart the server so its own urgent calls go out from this number)")


if __name__ == "__main__":
    main()
