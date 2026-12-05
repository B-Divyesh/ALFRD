#!/usr/bin/env python
"""Send one test message or place one test call through the real channel code.

    .venv/bin/python scripts/send_test.py telegram 123456789 "Hello from Proven"
    .venv/bin/python scripts/send_test.py whatsapp +447700900000 "Hello"
    .venv/bin/python scripts/send_test.py imessage +447700900000 "Hello"
    .venv/bin/python scripts/send_test.py call +447700900000 --amount 2480.77

Without credentials in .env the send is a dry run and lands in the outbox table only.
Only send to numbers and chats you control.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from proven.channels import base as channels  # noqa: E402
from proven.core import store  # noqa: E402
from proven.core.models import CallBrief, Link  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("channel", choices=["telegram", "whatsapp", "imessage", "web", "call"])
    ap.add_argument("to")
    ap.add_argument("text", nargs="?", default="Test message from Proven (Keane & Keith). No action needed.")
    ap.add_argument("--amount", default="0", help="amount in pounds for a test call")
    ap.add_argument("--buttons", action="store_true", help="add test Yes/No buttons (Telegram)")
    args = ap.parse_args()
    store.init_db()
    if args.channel == "call":
        pence = int(Decimal(args.amount) * 100)
        brief = CallBrief(args.to, "there", "a test call from Proven", "This is only a test of the phone line.",
                          "Can you hear me clearly? Please say yes or no.", pence, "evt_test")
        res = await channels.place_call(brief)
    else:
        buttons = [("Yes", "confirm:tsk_test"), ("No", "decline:tsk_test")] if args.buttons else None
        res = await channels.send(args.channel, args.to, args.text,
                                  links=[Link("Proven", "https://github.com/B-Divyesh/ALFRD")], buttons=buttons)
    print(res)


if __name__ == "__main__":
    asyncio.run(main())
