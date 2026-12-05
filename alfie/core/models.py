"""Shared data shapes. Every module imports these; keep them stable.

Money is always an `int` number of pence. Never use floats for money.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    """How loudly the system tells a person.

    CRITICAL  money or legal exposure at or above the call threshold -> phone call
              (Twilio + ElevenLabs), then a follow-up message with the link.
    NORMAL    something the person should read or answer -> message with a link
              and a plain explanation (Telegram / WhatsApp / iMessage).
    LOW       housekeeping the agent can do itself (create a document, research,
              refresh a figure) -> done silently, shown in the dashboard log.
    """

    CRITICAL = "critical"
    NORMAL = "normal"
    LOW = "low"


@dataclass
class Evidence:
    """One checkable source for a figure: file + exact locator."""

    file: str  # path relative to the pack root, e.g. clients/carter/bank/2026-10.pdf
    locator: str  # "page 1, line 14" | "row 9" | "message 2026-12-03 19:12"
    excerpt: str = ""
    amount_p: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Link:
    title: str
    url: str


@dataclass
class Event:
    """Something the agent noticed or produced that may need a person."""

    kind: str  # anomaly | advice | rule_change | chase | close | task_result | info
    title: str
    body: str  # plain-English explanation, ready to send
    severity: Severity
    client: str = ""  # pack client folder, e.g. "carter"
    audience: str = "client"  # client | accountant
    exposure_p: int = 0  # money at risk, in pence (drives CRITICAL)
    evidence: list[Evidence] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    requires_confirmation: bool = False  # True if acting would change something outside the agent
    proposed_action: str = ""  # what happens if the person says yes
    certificate_ids: list[str] = field(default_factory=list)  # Lean certificates behind the numbers
    data: dict[str, Any] = field(default_factory=dict)
    id: str = ""  # assigned by the store

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["severity"] = self.severity.value
        return d


@dataclass
class InboundMessage:
    channel: str  # telegram | whatsapp | imessage | voice | web
    sender: str  # channel-specific address (chat id, whatsapp:+44..., +44...)
    text: str
    media: list[str] = field(default_factory=list)  # local file paths or URLs
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class SendResult:
    ok: bool
    channel: str
    to: str
    provider_id: str = ""
    dry_run: bool = False
    error: str = ""


@dataclass
class CallBrief:
    """What the voice agent needs to run one outbound call."""

    to_number: str
    person_name: str
    reason: str  # one sentence: why we are calling
    details: str  # the facts, already verified, with amounts written out
    question: str  # the one decision we need from them
    amount_p: int = 0  # the amount to read back and confirm
    event_id: str = ""
    script: str = ""  # optional: the exact words to say (short calls); otherwise built from the fields above
