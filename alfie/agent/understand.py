"""Understand what someone just said, and answer straight away.

Three things happen here, in under a second, before any slower agent is involved:

  1. Small talk gets a short human reply ("thanks" is not a research task).
  2. "I don't understand" gets a plain-English explanation and a short video about whatever the
     conversation was just about (Alfie remembers the last topic for each person).
  3. Questions about the client's books (why / how much / when / what is / who / which) are answered
     from the verified facts: the same proved figures the rest of the product uses.

Only a question none of this recognises goes to the open-question agent, and even then the person
first gets the closest facts we already have, not a bare "give me a minute".
"""
from __future__ import annotations

import re
from typing import Any

from alfie.core import store
from alfie.core.models import InboundMessage, Link

store.register_schema("""
CREATE TABLE IF NOT EXISTS user_topics (user_id TEXT PRIMARY KEY, topic TEXT NOT NULL, at REAL NOT NULL);
""")

# ----------------------------------------------------------------------------- what kind of message is this?

CONFUSED = re.compile(
    r"(don'?t|do not|didn'?t|did not|can'?t|cannot|still don'?t) (really |quite |fully )?(understand|get (it|this|that|why|what)|follow)"
    r"|not sure (i |what |why |how )|confus|i'?m lost|lost me|makes? no sense|doesn'?t make sense|what do(es)? (you|that|this|it) mean"
    r"|what does (that|this|it) mean|too complicated|complicated|in plain english|plain english|simpl(er|y|ify)|like i'?m (five|5)|eli5"
    r"|break (it|that|this) down|explain (it|that|this|again|more|simply|properly|please)|can you explain|^\s*explain\s*[.!?]*$"
    r"|^\s*(huh|eh|what|why|how come|sorry)\s*\?+\s*$|^\s*\?+\s*$|come again|say that again|not following|no idea what",
    re.I)

SMALLTALK: list[tuple[re.Pattern, str]] = [
    (re.compile(r"^\s*(thanks|thank you|thx|ty|cheers|ta|great|perfect|brilliant|lovely|nice one|amazing|awesome|cool)\b[\s\w,!.]*$", re.I),
     "You're welcome. Anything else? Say menu to see what I can do."),
    (re.compile(r"^\s*(ok|okay|k|kk|got it|understood|sure|alright|all right|fine|noted|will do|sounds good|good)\s*[.!]*$", re.I),
     "Great. I'm here when you need me - say menu for ideas."),
    (re.compile(r"^\s*(bye|goodbye|see you|see ya|speak soon|later|good night|night)\b.*$", re.I),
     "Speak soon. I'll message you if anything needs you."),
    (re.compile(r"\b(who|what) are you\b|\bare you (a |an )?(bot|robot|ai|human|real|person)\b|\bwhat('s| is) alfie\b|\bwhat do you do\b", re.I),
     "I'm Alfie, the assistant at Keane & Keith. I read your statements, bank and invoices, work out the numbers, prove every one "
     "of them, and ask your accountant when a person should decide. Say menu to see what I can do."),
    (re.compile(r"^\s*(good )?(morning|afternoon|evening)\b[\s!.]*$", re.I),
     "Hello! Say menu to see what I can do, or just ask."),
]

ASK = [
    ("why", re.compile(r"\bwhy\b|\bhow come\b|\bwhat happened\b|\breason\b|\bso (low|high|much|little)\b|\b(lower|less|higher|more) than\b", re.I)),
    ("what_is", re.compile(r"\bwhat('s| is| are| does) (a |an |the )?[\w\s'-]{2,40}(mean|\?|$)|\bmeaning of\b|\bdefine\b|\bwhat does .* mean\b", re.I)),
    ("when", re.compile(r"\bwhen\b|\bdeadline\b|\bby what date\b|\bhow long\b", re.I)),
    ("who", re.compile(r"\bwho\b|\bwhich (tenant|flat|contractor|company)\b", re.I)),
    ("how_much", re.compile(r"\bhow much\b|\bwhat('s| is| was| were) (my|the|our)\b|\btotal\b|\bhow many\b|\bamount\b", re.I)),
    ("list", re.compile(r"\bwhat (repairs|costs|expenses|fees|payments)\b|\blist\b|\bbreak ?down\b|\bbiggest\b|\blargest\b", re.I)),
]

TOPICS: dict[str, dict[str, Any]] = {
    "tax_due": {"video": "tax_bill", "keys": "tax bill owe put aside set aside january july payment on account payments hmrc pay self assessment balancing"},
    "payout_oct": {"video": "october_payout", "keys": "october oct payout paid less lower dropped boiler hollybush statement received"},
    "payout_nov": {"video": "november_payout", "keys": "november nov payout statement late refund"},
    "payout_sep": {"video": "september_payout", "keys": "september sept sep payout statement"},
    "deposit": {"video": "deposit_explained", "keys": "deposit marcus bello tenant funds protect protected protection scheme dps tds mydeposits savings 2,480"},
    "architect": {"video": "architect_explained", "keys": "architect loft conversion plumb line capital planning drawings survey 1,800 improvement dormer"},
    "fees": {"video": "november_payout", "keys": "agent fee fees management commission hollybush charge overcharge overcharged refund 12% twelve percent"},
    "mortgage": {"video": "mortgage_explained", "keys": "mortgage mortgages interest thornmere finance cost costs section 24 credit repayment capital repaid loan"},
    "profit": {"video": "year_so_far", "keys": "profit rent income expenses costs spending making earning year quarter far overall doing money"},
    "repairs": {"video": "year_so_far", "keys": "repair repairs maintenance boiler plumber electrician decorator locksmith cleaning fix fixed"},
    "tenants": {"video": "year_so_far", "keys": "tenant tenants flat flats daniel okafor niamh gallagher chloe pritchard rents who lives"},
    "budget": {"video": "chancellor_2027", "keys": "2027 budget chancellor rates rise rising change changes april 22% 42%"},
    "deadlines": {"video": "tax_bill", "keys": "deadline deadlines due quarterly update mtd making tax digital obligation obligations file filing submit"},
}

MONTH_TOPIC = {"september": "payout_sep", "october": "payout_oct", "november": "payout_nov"}


# Questions that need working out (comparisons, what-ifs, rankings, advice): never answered by a topic lookup.
COMPLEX = re.compile(r"\b(compare|comparison|versus|vs\.?|which (one|flat|of)|rank|best|worst|most|least|what if|suppose|should i|"
                     r"would it|is it worth|forecast|predict|project(ion)?|plan|scenario|per flat|each flat|break ?even)\b", re.I)


def ask_type(text: str) -> str:
    for name, rx in ASK:
        if rx.search(text or ""):
            return name
    return ""


def topic_of(text: str) -> tuple[str, float]:
    """The topic a message is about and how sure we are (0 = no idea)."""
    t = " " + re.sub(r"[^a-z0-9%£,.' ]+", " ", (text or "").lower()) + " "
    best, best_score = "", 0.0
    for tid, spec in TOPICS.items():
        score = 0.0
        for key in spec["keys"].split():
            if f" {key} " in t or (len(key) > 4 and key in t):
                score += 1.5 if len(key) > 5 else 1.0
        if score > best_score:
            best, best_score = tid, score
    # "payout/paid/statement" + a month is about that month's statement, even if "tax" etc. also appears
    if re.search(r"payout|paid|statement|money|lower|less|received|hollybush", t):
        named = sorted((t.find(month[:3]), tid) for month, tid in MONTH_TOPIC.items() if month[:3] in t)
        if named:  # "why was October lower than September?" is about October: the month named first
            return named[0][1], max(best_score, 3.0)
    return best, best_score


def remember(user_id: str, topic: str) -> None:
    if not topic:
        return
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO user_topics (user_id, topic, at) VALUES (?,?,?) ON CONFLICT(user_id) DO UPDATE SET topic=excluded.topic, at=excluded.at",
                     (user_id, topic, store.now()))


def last_topic(user_id: str, within_s: float = 3600) -> str:
    store.init_db()
    row = store.one("SELECT topic, at FROM user_topics WHERE user_id=?", (user_id,))
    return row["topic"] if row and store.now() - float(row["at"]) < within_s else ""


# ----------------------------------------------------------------------------- answers from the verified facts


def _facts(client: str) -> dict[str, Any]:
    from alfie.agent import context

    return context.digest(client)


def _statement(d: dict[str, Any], month: str) -> dict[str, Any] | None:
    return next((s for s in d.get("statements", []) if s.get("month", "").lower().startswith(month)), None)


def _statement_summary(s: dict[str, Any]) -> str:
    kinds: dict[str, int] = {}
    for l in s.get("lines", []):
        kinds[l["kind"]] = kinds.get(l["kind"], 0) + int(l["amount_p"])
    from alfie.engine.pdftext import fmt_p

    parts = [f"rent {fmt_p(kinds.get('rent', 0))}"]
    fees = kinds.get("mgmt_fee", 0) + kinds.get("setup_fee", 0)
    if fees:
        parts.append(f"agent fees {fmt_p(fees)}")
    if kinds.get("repair"):
        parts.append(f"repairs {fmt_p(kinds['repair'])}")
    if kinds.get("fee_adjustment"):
        parts.append(f"a fee refund of {fmt_p(kinds['fee_adjustment'])}")
    if kinds.get("tenant_funds"):
        parts.append(f"a tenant's deposit of {fmt_p(kinds['tenant_funds'])} (not yours to keep)")
    return f"{s['month']}: Hollybush paid you {s['payout']} on {s['payout_date']}. That was " + ", ".join(parts) + "."


def answer_topic(topic: str, ask: str, client: str = "carter") -> str:
    """A direct, plain-English answer for a topic, from proved figures. '' if we have nothing useful."""
    d = _facts(client)
    pos, tax = d.get("position", {}), d.get("tax", {})
    if topic == "tax_due":
        if ask == "why":
            return (f"It's two things added together. {tax.get('balancing_payment_2025_26')} finishes off last year's bill. Then HMRC asks for half of "
                    f"last year's bill in advance, twice a year: that's {tax.get('payment_on_account_each')} on 31 January and the same again on 31 July. "
                    f"So {tax.get('due_31_jan_2027')} is due on 31 January.")
        if ask == "when":
            return (f"{tax.get('due_31_jan_2027')} is due on 31 January 2027, and {tax.get('due_31_jul_2027')} on 31 July 2027. "
                    f"Your quarterly update is due separately, on 7 February.")
        return (f"{tax.get('due_31_jan_2027')} by 31 January 2027, about {tax.get('per_month')} a month until then. That's "
                f"{tax.get('balancing_payment_2025_26')} to finish last year plus {tax.get('payment_on_account_each')} towards this year. "
                f"A second {tax.get('due_31_jul_2027')} is due on 31 July.")
    if topic in ("payout_oct", "payout_nov", "payout_sep"):
        month = {"payout_oct": "october", "payout_nov": "november", "payout_sep": "september"}[topic]
        s = _statement(d, month)
        if not s:
            return ""
        text = _statement_summary(s)
        if topic == "payout_oct":
            comp = next((c for c in d.get("comparisons", []) if "October" in c), "")
            lines = {l["text"]: l["amount"] for l in s.get("lines", [])}
            boiler = next((v for k, v in lines.items() if "Forest Gas" in k), "")
            text = ((comp + " " if comp else "") + f"The rent was the same. The difference is one-off costs: the Flat 1 boiler ({boiler.lstrip('-')}) "
                    "and the costs of changing tenants in Flat 2. " + text)
        return text
    if topic == "deposit":
        iss = next((i for i in d.get("issues", []) if "deposit" in i.get("title", "").lower()), None)
        return ("When Marcus moved into Flat 2 he paid a deposit of £2,480.77, five weeks' rent. Hollybush passed it to you and it went into your savings. "
                "By law a deposit must sit in a government-approved protection scheme within 30 days, so by 31 October. "
                + (f"If it isn't protected, Marcus could claim up to {iss['at_risk']}. " if iss else "")
                + "It isn't income, so it's not in your tax figures. Protect it today (DPS, mydeposits or TDS) and send us the certificate.")
    if topic == "architect":
        iss = next((i for i in d.get("issues", []) if "architect" in i.get("title", "").lower()), None)
        return ("The £1,800.00 to Plumb Line Architects was for a survey and planning drawings for a new loft above Flat 3. A repair puts something back "
                "the way it was, and repairs come off your rent. A new loft adds something, so it counts as capital and can't come off your rent. "
                + (f"Counted as a repair, your tax would have been understated by {iss['at_risk']}. " if iss else "")
                + "Keep the loft invoices together: they can reduce the tax when you sell.")
    if topic == "fees":
        return ("Hollybush charge 12% of the rent they collect, plus VAT: £295.20 a month on Flat 1's £2,050.00, for example. In October they charged "
                "Flat 1 £331.20, which was £36.00 too much, and they refunded the £36.00 on November's statement. "
                f"Agent and accountancy fees so far this year come to {pos.get('professional_fees')}.")
    if topic == "mortgage":
        return (f"You've paid {pos.get('mortgage_interest')} in mortgage interest so far this year. It doesn't come off your rent. Instead you get a tax "
                "credit worth 20% of it at the end of the year. The part of the Flat 3 payment that repays the loan itself doesn't count at all.")
    if topic == "profit":
        return (f"From 6 April to 30 November your flats brought in {pos.get('rent')} in rent. Costs were {pos.get('total_expenses')}: repairs "
                f"{pos.get('repairs')}, agent and accountancy fees {pos.get('professional_fees')}, running costs {pos.get('premises_running_costs')} "
                f"and bank charges {pos.get('bank_charges')}. That leaves a profit of {pos.get('profit')}.")
    if topic == "repairs":
        rows = [f"{l['flat']}: {l['text'].replace('Contractor invoice ', '')} {l['amount'].lstrip('-')}"
                for s in d.get("statements", []) for l in s.get("lines", []) if l.get("kind") == "repair"]
        return (f"Repairs so far this year come to {pos.get('repairs')}. Paid through Hollybush since September:\n- " + "\n- ".join(rows[:8])
                + "\nThe big one is the Flat 1 boiler. Repairs come off your rent, so they reduce your tax.") if rows else ""
    if topic == "tenants":
        latest = (d.get("statements") or [{}])[-1]
        rows = [f"{l['flat']}: {l['text'].replace('Rent received - ', '')}, {l['amount']} a month" for l in latest.get("lines", []) if l.get("kind") == "rent"]
        return ("Your three flats at 27 Coppermill Road:\n- " + "\n- ".join(rows) + "\nMarcus Bello moved into Flat 2 on 3 October, after Chloe Pritchard left.") if rows else ""
    if topic == "budget":
        return ("From 6 April 2027 the tax rates on rental income rise by two points: 20% becomes 22%, 40% becomes 42% and 45% becomes 47%. "
                "The credit for mortgage interest also rises from 20% to 22%. On your figures, the tax on your flats goes from £12,658.75 to £13,196.54 a year.")
    if topic == "deadlines":
        open_ = next((o for o in d.get("obligations", []) if o.get("status") == "open"), None)
        return ((f"Your next quarterly update covers the period to {open_['period_end']} and is due {open_['due']}. " if open_ else "")
                + f"For tax, {tax.get('due_31_jan_2027')} is due on 31 January 2027 and {tax.get('due_31_jul_2027')} on 31 July 2027.")
    return ""


def glossary_answer(text: str) -> str:
    """'What is a payment on account?' answered from the practice's own glossary."""
    from alfie import config

    path = config.settings.pack_dir / "GLOSSARY.md"
    if not path.exists():
        return ""

    def norm(s: str) -> str:  # lower case, no punctuation, singular words: "Payments on account" == "payment on account"
        words = re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split()
        return " ".join(w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words)

    q = f" {norm(text or '')} "
    best, best_len = "", 0
    for m in re.finditer(r"^- \*\*(.+?):\*\* (.+)$", path.read_text(), flags=re.M):
        term, definition = m.group(1), m.group(2)
        for name in re.split(r"[(),]| and ", term):
            n = norm(name)
            if len(n) >= 3 and f" {n} " in q and len(n) > best_len:
                best, best_len = f"{term}: {definition}", len(n)
    return best


PLAIN_INTRO = {
    "tax_due": "No problem. Here it is simply:",
    "payout_oct": "No problem. Here's October, simply:",
    "payout_nov": "No problem. Here's November, simply:",
    "payout_sep": "No problem. Here's September, simply:",
    "deposit": "No problem. Here's the deposit, simply:",
    "architect": "No problem. Here's the architect's bill, simply:",
    "fees": "No problem. Here's how the agent's fees work:",
    "mortgage": "No problem. Here's how the mortgage interest works:",
    "profit": "No problem. Here's your year, simply:",
    "repairs": "No problem. Here are the repairs, simply:",
    "tenants": "No problem. Here's who is in which flat:",
    "budget": "No problem. Here's the change, simply:",
    "deadlines": "No problem. Here's what's due, simply:",
}


# ----------------------------------------------------------------------------- the entry point


async def respond(user: dict[str, Any], msg: InboundMessage, stage: str = "early") -> str | None:
    """Reply now if we can. stage 'early' runs before the fixed commands (small talk, confusion, clear
    why/what/when questions); stage 'late' runs after them and answers any question about a known topic."""
    from alfie.agent import demo, orchestrator

    text = (msg.text or "").strip()
    if not text:
        return None
    client = user.get("client") or "carter"
    if client not in orchestrator.SUPPORTED:
        return None

    if stage == "early":
        for rx, reply in SMALLTALK:
            if rx.search(text):
                return await orchestrator._reply(user, msg, reply)
    if client != "carter":
        return None  # the topic answers below are about Helen's books; other clients use the generic handlers
    if stage == "early":

        topic, score = topic_of(text)
        if CONFUSED.search(text):
            topic = topic if score >= 1.5 else (last_topic(user["id"]) or topic or "profit")
            remember(user["id"], topic)
            plain = answer_topic(topic, "why" if topic.startswith("payout") or topic == "tax_due" else "", client)
            await orchestrator._reply(user, msg, f"{PLAIN_INTRO.get(topic, 'No problem. Here it is simply:')} {plain}\n\nI'm sending a short video that walks through it.")
            return await demo.send_video(TOPICS[topic]["video"], user, msg, quiet=True)

        if COMPLEX.search(text):
            if topic and score >= 1.5:
                remember(user["id"], topic)
            return None
        ask = ask_type(text)
        if ask == "what_is":
            g = glossary_answer(text)
            if g:
                mine = ""
                if topic and score >= 2:
                    remember(user["id"], topic)
                    mine = "\n\nFor you: " + answer_topic(topic, "", client) + "\n\nNot clear? Say \"explain\" and I'll send a short video."
                return await orchestrator._reply(user, msg, g + mine)
        if topic and score >= 2 and ask in ("why", "when", "who", "list", "what_is"):
            body = answer_topic(topic, ask, client)
            if body:
                remember(user["id"], topic)
                return await orchestrator._reply(user, msg, body + "\n\nNot clear? Say \"explain\" and I'll send a short video.")
        if topic and score >= 1.5:
            remember(user["id"], topic)  # so a later "I don't understand" knows what we were talking about
        return None

    topic, score = topic_of(text)
    if topic and score >= 2.5 and not COMPLEX.search(text):  # needs two clear signals, not one stray word
        body = answer_topic(topic, ask_type(text), client)
        if body:
            remember(user["id"], topic)
            return await orchestrator._reply(user, msg, body + "\n\nNot clear? Say \"explain\" and I'll send a short video.")
    return None


def quick_context(user: dict[str, Any], text: str) -> str:
    """For a question nothing above recognises: the closest facts we already have, to send while the agent works."""
    client = user.get("client") or "carter"
    if client != "carter":
        from alfie.agent import orchestrator
        from alfie.engine.pdftext import fmt_p

        o = orchestrator.cached("overview", client)
        return (f"For context: from September to November {fmt_p(o['in_p'])} came in and {fmt_p(o['out_p'])} went out of "
                f"{o['business']}'s account.")
    topic, score = topic_of(text)
    if topic and score >= 2.5 and not COMPLEX.search(text or ""):  # only when we are sure it is the same subject
        body = answer_topic(topic, ask_type(text), client)
        if body:
            remember(user["id"], topic)
            return body
    d = _facts(client)
    pos, tax = d.get("position", {}), d.get("tax", {})
    return f"For context: profit so far this year is {pos.get('profit')}, and {tax.get('due_31_jan_2027')} of tax is due on 31 January."
