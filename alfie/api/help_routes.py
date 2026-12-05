"""Setup help for the website: a small guide that answers "how do I…" questions about using Alfie.

Deliberately not a language model: the answers are written by us and matched by keywords, so the
guide is instant and can't make things up about how the product works. Public, no sign-in needed.
"""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel

from alfie.agent import onboarding

router = APIRouter()

# (id, title, keywords, answer, optional action)  - {number} is the chat number, when there is one
TOPICS: list[dict[str, Any]] = [
    {"id": "signup", "title": "How do I sign up?",
     "keys": "sign up signup register start begin account create join get started set up setup install onboard",
     "answer": "Type your name in the box at the top of the home page and press Start the demo. That's it: your private chat "
               "page opens with the demo steps waiting. Nothing to install, no password.{text_line}",
     "action": {"label": "Go to sign-up", "href": "./#signup"}},
    {"id": "message", "title": "How do I message Alfie?",
     "keys": "message text talk chat ask contact reach write send imessage whatsapp sms number invoke use",
     "answer": "Three ways, all the same Alfie:\n1. This site: sign up and type in your chat page.\n"
               "2. iMessage: {number_line}\n3. Email: sign up with your email address and Alfie's answers and documents arrive there.\n"
               "Start with the word hi and Alfie sends the list of things to try."},
    {"id": "replies", "title": "How do I get answers back?",
     "keys": "reply replies response responses answer answers back get receive where see result",
     "answer": "Alfie answers in the same place you asked: your chat page, your iMessage thread or your inbox. Videos play right "
               "in the chat, and spreadsheets, decks and PDFs arrive as links you can open or download. Quick questions come back in "
               "about a second; for bigger ones Alfie tells you it's working and keeps you posted every 20 seconds."},
    {"id": "call_me", "title": "How do I get a call from Alfie?",
     "keys": "call calls phone ring called calling urgent trigger callback call back voice alert",
     "answer": "Alfie phones you when something could cost more than your call threshold (£1,000 unless you change it). To try it "
               "now, open your chat page and press Trigger urgent call in the demo controls. Say yes or press 1 and Alfie sends the "
               "message with the document it created. To be phoned, add your mobile number when you sign up; if your number can't "
               "be called, the same alert arrives as a voice note with an Approve button."},
    {"id": "call_alfie", "title": "Can I call Alfie?",
     "keys": "call alfie ring alfie phone alfie dial speak talk to it voice call in callin",
     "answer": "Yes. On your chat page press Call Alfie and speak: it treats a call as urgent, answers out loud and sends the "
               "details to your messages. You can also approve something by saying yes."},
    {"id": "try", "title": "What can I ask it?",
     "keys": "what can ask try do things examples example demo steps options menu features help me",
     "answer": "Reply with a number or ask in your own words:\n1 Where did October's money go? (video)\n2 How much should I put "
               "aside for tax?\n3 What do the April 2027 tax changes mean for me? (video)\n5 Is anything wrong in my books?\n"
               "8 File my quarterly update\n9 What's due, and when?\nOr: \"show me my financials\", \"make me a PowerPoint\", "
               "\"send me a video about my tax bill\"."},
    {"id": "approve", "title": "How do approvals work?",
     "keys": "approve approval approvals yes no code confirm decline accountant fiona permission",
     "answer": "Anything that affects the outside world waits for a yes. In the chat page it shows as a card with Approve and "
               "Decline. In messages, reply YES and the short code shown (for example YES 7F2K9A). On a call, say yes or press 1. "
               "In the demo you play both the client and her accountant, so the approvals come to you."},
    {"id": "video", "title": "How do I get a video?",
     "keys": "video videos explainer animation animated watch explain show",
     "answer": "Ask for one: \"send me a video about October\", \"…about my tax bill\", \"…about how my year is going\" or "
               "\"…about the 2027 tax changes\". It arrives in about a second with the spreadsheet behind it, and every amount in "
               "it has been checked."},
    {"id": "docs", "title": "How do I get a spreadsheet or a deck?",
     "keys": "excel spreadsheet powerpoint ppt deck pdf word document documents file files download report",
     "answer": "Ask: \"send me an Excel of the quarter\", \"make me a PowerPoint of my tax answer\" or \"give me a PDF report\". "
               "Alfie creates it and sends a link you can open or share. To send Alfie a document, attach a PDF in iMessage, WhatsApp "
               "or email and it files and checks it."},
    {"id": "proof", "title": "How do I know the numbers are right?",
     "keys": "right correct trust accurate proof proved prove lean check checked verify verified wrong mistake hallucinate",
     "answer": "Every figure is recalculated and proved by a proof checker (Lean 4) before you see it, and each one links back to "
               "the statement, page and line it came from. If a figure can't be proved, Alfie won't send it: it asks the accountant "
               "instead."},
    {"id": "data", "title": "Whose books am I looking at?",
     "keys": "data whose books helen carter client real my own records privacy private safe security secure",
     "answer": "The demo runs on a made-up client: Helen Carter, a landlord with three flats (the Keane & Keith practice data from "
               "the hackathon). Nothing here is real customer data, and your own records are not needed to try it."},
    {"id": "channels", "title": "How do I connect WhatsApp, Telegram or email?",
     "keys": "connect whatsapp telegram email channel channels link add more options integrate integration",
     "answer": "On the sign-up card open More options and add your WhatsApp number or email. Email works straight away. For "
               "Telegram, sign up and send the 6-letter code to the bot. iMessage needs no setup: just text the number."},
    {"id": "reset", "title": "How do I start the demo again?",
     "keys": "reset restart again clear start over fresh wipe",
     "answer": "On your chat page press Reset my demo. It clears your thread and decisions and sends the welcome again."},
    {"id": "operator", "title": "How do I run Alfie myself?",
     "keys": "run host deploy install server keys api key env operator developer github repo code self",
     "answer": "Clone the repository and run bash scripts/codespace_up.sh: it installs everything and serves the site on port "
               "8000. Add provider keys to .env, or paste them to Alfie from an admin number and it saves them and checks the "
               "login. The README has the full guide.",
     "action": {"label": "Open the README", "href": "https://github.com/B-Divyesh/ALFRD#readme"}},
]

STOP = set("how do i can the a an to is it what my me of and for with on in get you your does this that are be".split())


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9']+", (text or "").lower()) if w not in STOP]


def _fill(text: str) -> str:
    number = onboarding.chat_number()
    pretty = number
    m = re.fullmatch(r"\+1(\d{3})(\d{3})(\d{4})", number or "")
    if m:
        pretty = f"+1 ({m.group(1)}) {m.group(2)}-{m.group(3)}"
    return (text.replace("{number_line}", f"text hi to {pretty}." if number else "sign up first and your chat page shows the number to text.")
                .replace("{text_line}", f" Prefer your phone? Text hi to {pretty} and Alfie signs you up there." if number else ""))


def answer(question: str) -> dict[str, Any]:
    words = _words(question)
    best, best_score = None, 0.0
    for t in TOPICS:
        keys = set(t["keys"].split())
        title_words = set(_words(t["title"]))
        score = sum(1.0 for w in words if w in keys) + sum(0.5 for w in words if w in title_words)
        phrase = " ".join(words)
        ql = (question or "").lower()
        being_called = re.search(r"\b(call me|calls? me|get (a|the) call|call from|trigger|phone me|ring me|call ?back|be called)\b", ql)
        if t["id"] == "call_me" and being_called:
            score += 5
        if t["id"] == "call_alfie" and not being_called and re.search(r"\b(call|ring|phone|dial) (alfie|it|the number|in)\b|\bcan i call\b", ql):
            score += 5
        if score > best_score or (score == best_score and best is None and phrase):
            best, best_score = t, score
    suggestions = [{"id": t["id"], "title": t["title"]} for t in TOPICS[:6]]
    if not best or best_score < 1:
        return {"matched": False, "title": "",
                "answer": "I'm the setup guide, so I can help with getting started: signing up, messaging Alfie, getting answers, "
                          "calls, approvals, videos and documents. Pick one below, or sign up and ask Alfie itself about the finances.",
                "suggestions": suggestions, "action": {"label": "Go to sign-up", "href": "./#signup"}}
    related = [{"id": t["id"], "title": t["title"]} for t in TOPICS if t["id"] != best["id"]][:4]
    return {"matched": True, "id": best["id"], "title": best["title"], "answer": _fill(best["answer"]),
            "action": best.get("action"), "suggestions": related}


class HelpIn(BaseModel):
    question: str = ""


@router.post("/api/public/help")
def help_answer(body: HelpIn) -> dict[str, Any]:
    return answer(body.question[:500])


@router.get("/api/public/help")
def help_topics() -> dict[str, Any]:
    return {"greeting": "Hi, I'm the Alfie setup guide. Ask me how to get started, or pick a question.",
            "topics": [{"id": t["id"], "title": t["title"]} for t in TOPICS]}
