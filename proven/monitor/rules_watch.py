"""Rule-change news channel.

1. Watches every GOV.UK page our rules cite, through the GOV.UK Content API.
   A change in `public_updated_at` or in the page body (normalised, hashed)
   versus the stored snapshot marks the source "needs review" and messages
   every subscribed user which of our Lean rules it feeds.
2. Announces enacted changes that are coming (e.g. 2027-28 property rates)
   once per user, saying which Lean rules they affect and whether our rule
   tables already encode them.

First sight of a page only stores a snapshot; it never alerts.
"""
from __future__ import annotations

import hashlib
import html
import logging
import re
from datetime import date
from typing import Any, Awaitable, Callable
from urllib.parse import urlparse

import httpx

from proven.core import store
from proven.core.models import Event, Link, Severity
from proven.rules import uk_tax

log = logging.getLogger("proven.monitor")

store.register_schema(
    """
CREATE TABLE IF NOT EXISTS rule_snapshots (
  url TEXT PRIMARY KEY, title TEXT, public_updated_at TEXT, sha256 TEXT,
  first_seen REAL, checked_at REAL, changed_at REAL, needs_review INTEGER NOT NULL DEFAULT 0,
  ok INTEGER, error TEXT, history TEXT
);
"""
)

#: Which of our rules each watched source feeds (shown to users when it changes).
SOURCE_AFFECTS: dict[str, list[str]] = {
    uk_tax.URL_INCOME_TAX_RATES: ["Proven.personalAllowance", "Proven.incomeTax", "Proven.propertyTax",
                                  "tables y2026_27 / y2027_28"],
    uk_tax.URL_RATES_ALLOWANCES: ["Proven.personalAllowance", "Proven.incomeTax", "Proven.propertyTax",
                                  "tables y2026_27 / y2027_28"],
    uk_tax.URL_PROPERTY_RATES_NOTE: ["Proven.propertyTax", "table y2027_28 (property rates, credit)"],
    uk_tax.URL_FINANCE_COSTS: ["Proven.financeCredit", "Proven.propertyTax"],
    uk_tax.URL_MTD_QUARTERLY: ["uk_tax.mtd_quarter (quarterly update dates)"],
    uk_tax.URL_PAYMENTS_ON_ACCOUNT: ["Proven.paymentsOnAccount"],
    uk_tax.URL_DEPOSIT_PROTECTION: ["Proven.depositDeadline", "Proven.depositPenalty"],
}

FetchFn = Callable[[str], Awaitable[dict[str, Any]]]


def content_api_url(url: str) -> str:
    path = urlparse(url).path
    return f"https://www.gov.uk/api/content{path}"


def _collect_text(node: Any, out: list[str]) -> None:
    if isinstance(node, str):
        out.append(node)
    elif isinstance(node, dict):
        for k in sorted(node):
            if k in ("body", "content", "title", "parts", "headers", "summary", "change_history",
                     "documents", "description"):
                _collect_text(node[k], out)
            elif isinstance(node[k], (dict, list)):
                _collect_text(node[k], out)
    elif isinstance(node, list):
        for x in node:
            _collect_text(x, out)


def normalize(details: Any) -> str:
    parts: list[str] = []
    _collect_text(details, parts)
    text = " ".join(parts)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


async def fetch_content(url: str) -> dict[str, Any]:
    """Fetch one page from the GOV.UK Content API. Returns title, public_updated_at, body_text."""
    async with httpx.AsyncClient(timeout=10, follow_redirects=True,
                                 headers={"User-Agent": "proven-rules-monitor/0.1"}) as client:
        r = await client.get(content_api_url(url))
        r.raise_for_status()
        data = r.json()
    return {
        "title": data.get("title", ""),
        "public_updated_at": data.get("public_updated_at", ""),
        "body_text": normalize({"details": data.get("details", {}), "description": data.get("description", "")}),
    }


def _subscribers() -> list[str]:
    return [r["id"] for r in store.rows("SELECT id FROM users WHERE subscribed_rules=1")]


async def _publish(event: Event) -> list[dict]:
    from proven.core import dispatch

    users = _subscribers()
    if not users:
        return []
    return await dispatch.publish(event, user_ids=users)


async def check_sources(sources: tuple[str, ...] | list[str] | None = None,
                        fetch: FetchFn | None = None) -> dict[str, Any]:
    fetch = fetch or fetch_content
    sources = list(sources or uk_tax.WATCHED_SOURCES)
    summary: dict[str, Any] = {"checked": 0, "first_seen": 0, "unchanged": 0, "changed": [], "errors": []}
    for url in sources:
        now = store.now()
        prev = store.one("SELECT * FROM rule_snapshots WHERE url=?", (url,))
        try:
            page = await fetch(url)
        except Exception as e:  # offline, 404, timeout: record and carry on
            summary["errors"].append({"url": url, "error": str(e)[:300]})
            with store.db() as conn:
                if prev:
                    conn.execute("UPDATE rule_snapshots SET checked_at=?, ok=0, error=? WHERE url=?",
                                 (now, str(e)[:500], url))
                else:
                    conn.execute("INSERT INTO rule_snapshots (url, first_seen, checked_at, ok, error, history)"
                                 " VALUES (?,?,?,?,?,?)", (url, now, now, 0, str(e)[:500], "[]"))
            continue
        summary["checked"] += 1
        sha = hashlib.sha256(page.get("body_text", "").encode()).hexdigest()
        updated = page.get("public_updated_at", "")
        title = page.get("title", "") or url
        if not prev or not prev.get("sha256"):
            summary["first_seen"] += 1
            with store.db() as conn:
                conn.execute(
                    "INSERT OR REPLACE INTO rule_snapshots (url, title, public_updated_at, sha256, first_seen, checked_at,"
                    " changed_at, needs_review, ok, error, history) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (url, title, updated, sha, (prev or {}).get("first_seen") or now, now, None, 0, 1, "", "[]"),
                )
            continue
        if prev["sha256"] == sha and (prev.get("public_updated_at") or "") == updated:
            summary["unchanged"] += 1
            with store.db() as conn:
                conn.execute("UPDATE rule_snapshots SET checked_at=?, ok=1, error='' WHERE url=?", (now, url))
            continue
        history = store.loads(prev.get("history")) or []
        history.append({"at": now, "old_sha": prev["sha256"], "new_sha": sha,
                        "old_updated": prev.get("public_updated_at"), "new_updated": updated})
        with store.db() as conn:
            conn.execute(
                "UPDATE rule_snapshots SET title=?, public_updated_at=?, sha256=?, checked_at=?, changed_at=?,"
                " needs_review=1, ok=1, error='', history=? WHERE url=?",
                (title, updated, sha, now, now, store.dumps(history[-20:]), url),
            )
        affects = SOURCE_AFFECTS.get(url, [])
        event = Event(
            kind="rule_change",
            title=f"Tax rule source updated: {title}",
            body=(
                f"GOV.UK updated \"{title}\" (last updated {updated or 'unknown'}). "
                f"Our rules that rely on it: {', '.join(affects) or 'none listed'}. "
                "I've marked those rules for review. Figures already issued stay checked by Lean against the "
                "rules as they were; anything new that uses these rules will say \"rules under review\" "
                "until a person confirms nothing changed for you."
            ),
            severity=Severity.NORMAL,
            audience="any",
            links=[Link("GOV.UK page", url)],
            data={"dedupe_key": f"rule-change:{url}:{sha[:16]}", "url": url, "affects": affects},
        )
        delivered = await _publish(event)
        summary["changed"].append({"url": url, "title": title, "public_updated_at": updated,
                                   "notified": len(delivered)})
    return summary


async def announce_upcoming(today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    changes = uk_tax.upcoming_rule_changes(today)
    announced: list[dict] = []
    for ch in changes:
        if ch["encoded_in_lean"]:
            tail = (
                f"It affects these Lean rules: {', '.join(ch['lean_rules'])}. Our 2027-28 rule table already "
                "encodes the new rates, so any figure for that year already uses them and the Lean kernel checks it."
            )
        else:
            tail = "This doesn't change any calculation in our Lean rules; it changes who has to file and when."
        event = Event(
            kind="rule_change",
            title=ch["title"],
            body=f"{ch['summary']} Takes effect {date.fromisoformat(ch['effective']).strftime('%-d %B %Y')}. {tail}",
            severity=Severity.NORMAL,
            audience="any",
            links=[Link("GOV.UK source", ch["source_url"])],
            data={"dedupe_key": f"rule-upcoming:{ch['id']}", "change_id": ch["id"],
                  "lean_rules": ch["lean_rules"], "effective": ch["effective"]},
        )
        delivered = await _publish(event)
        announced.append({"id": ch["id"], "results": [d.get("route") for d in delivered]})
    return {"upcoming": len(changes), "announced": announced}


async def run_watch(fetch: FetchFn | None = None, today: date | None = None) -> dict[str, Any]:
    return {"sources": await check_sources(fetch=fetch), "upcoming": await announce_upcoming(today)}


def review_status() -> list[dict[str, Any]]:
    out = []
    for r in store.rows("SELECT * FROM rule_snapshots ORDER BY url"):
        r = dict(r)
        r["history"] = store.loads(r.get("history")) or []
        r["needs_review"] = bool(r.get("needs_review"))
        r["affects"] = SOURCE_AFFECTS.get(r["url"], [])
        out.append(r)
    return out


def mark_reviewed(url: str, by: str = "user") -> bool:
    with store.db() as conn:
        cur = conn.execute("UPDATE rule_snapshots SET needs_review=0 WHERE url=?", (url,))
        changed = cur.rowcount > 0
    if changed:
        store.audit(by, "rule_source_reviewed", url)
    return changed


def sources_needing_review() -> list[str]:
    return [r["url"] for r in store.rows("SELECT url FROM rule_snapshots WHERE needs_review=1")]
