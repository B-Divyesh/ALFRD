# Alfie

**Your finance team, in a message.**

Text Alfie a question and it reads your bank statements, agent statements, invoices and voice notes, then answers with the
working, the spreadsheet and a short explainer video. Every number is proved by the Lean 4 kernel before anyone sees it. When
something could cost you money, Alfie phones. Nothing is sent or filed without a yes from a person.

<!-- Add before submitting: demo video link, team name, third teammate -->

| | |
| --- | --- |
| **Hackathon** | ALFRD Hackathon, 5 December 2026 · Alfrd × Cognition · **Agents in the Middle** |
| **Routes** | **Advise** (lead, Level 3) · **Close** (Level 2) · **Chase** (Level 2) |
| **Clients** | All five Keane & Keith clients. Helen Carter (`carter`, a landlord with three flats) is the lead case; Maya, Sam, Ellie and Jordan are one message away ("I'm Maya") |
| **Side challenge** | Money Talks (ElevenLabs) |
| **Data** | Keane & Keith synthetic data, Alfrd (CC BY 4.0) · [hackathon notes](docs/hackathon/README.md) |

## Try it in two minutes

1. **Sign up** on the site's home page (`/app`) with just your name and pick a client, or **text "hi"** to **+1 (628) 290-8766** on iMessage.
   Either way Alfie creates your demo account on Helen Carter's books and sends the demo steps.
2. **Tap or reply with a number**: 1 for the October video, 2 for the tax answer,
   3 for the April 2027 changes, 5 to check the books, 8 to file the quarterly update, 9 for what is due.
3. **Ask in your own words**: "show me my financials", "make me a PowerPoint", "send me a video about my tax bill",
   "what if my salary goes up to £45,000?", or "I'm Sam" to become another client.
4. **Trigger urgent call** in the chat page's demo controls: Alfie phones about the costly problem it found; say yes or
   press 1 and the client gets the message with a freshly created document.

## One conversation

```mermaid
sequenceDiagram
  participant H as Helen
  participant A as Alfie
  participant L as Lean 4
  participant F as Fiona
  H->>A: How much should I put aside for tax this year?
  A->>A: Reads statements, bank, mortgage printouts and last year's return
  A->>L: 12 calculations, stated as theorems
  L-->>A: 12 of 12 proved
  A->>H: Put aside £6,979.11 by 31 January - about £3,489.56 a month, with the working
  A->>F: Phone call - a tenant's deposit is unprotected, up to £7,442.31 at risk. Send Helen the steps?
  F-->>A: Yes
  A->>H: Protect Marcus's deposit today - the steps, with a document
```

Helen asked one question. Alfie answered it straight away, and on the way it found two things she had not asked about.
The costly one went to her accountant as a phone call.

## What Alfie does

| | What happens | Where |
| --- | --- | --- |
| **Advise** | Answers "how much should I put aside for tax?" with the amount, the dates, the assumptions and what the records can't tell | `alfie/engine/carter_engine.py` |
| **Notices** | Finds what nobody asked about: a tenant's deposit sitting in savings, an architect's fee booked as a repair, an agent overcharge | `find_issues` |
| **Close** | Drafts the quarterly update with every box traced to file, page and line; picks up late statements with no code change | `close` |
| **Chase** | Tracks open questions, reads email and voice-note replies, and writes one message for what is still missing | `chase` |
| **File** | "File my quarterly update" prepares the Making Tax Digital update against HMRC's own obligations record and asks for one approval | `alfie/engine/filing.py` |
| **Explains** | Sends a 40-second animated video, voiced by ElevenLabs, with a before/after Excel underneath | `alfie/media/` |
| **Calls** | Phones when money at risk passes your threshold, reads the verified facts, takes yes or no by voice or keypad, then sends a wrap-up | `alfie/channels/voice.py` |
| **Listens** | Transcribes voice notes with ElevenLabs Scribe and treats them like typed messages | `alfie/media/stt.py` |
| **Makes documents** | Excel with live formulas, PowerPoint, Word and PDF, saved to shared storage with share links | `alfie/docs/`, `alfie/storage/` |
| **Watches the rules** | Monitors the GOV.UK pages the tax rules come from and sends rule-change news, such as the April 2027 property rates | `alfie/monitor/` |
| **Takes work off you** | Paste a key or a link into the chat and Alfie stores it, connects the service and confirms the login | `alfie/agent/intake.py` |
| **Thinks** | Devin handles every open question through a tool API, and cannot state a number that has not been proved | `alfie/agent/devin.py` |

It lives where people already talk: iMessage, WhatsApp, Telegram, email and the phone. There is nothing to install.

## Check one result yourself

| Start from | Result | Exact source |
| --- | --- | --- |
| `firm/last-year/carter-2025-26-sa-summary.pdf` and Helen's question in her WhatsApp export (4 Dec, 08:05) | **£6,979.11 by 31 Jan 2027, about £3,489.56 a month**, then £6,126.37 by 31 Jul 2027 | Balancing payment £852.74 + first payment on account £6,126.37, page 1. Lean re-derives the payment on account from the rules |
| `clients/carter/agent-statements/Hollybush_Statement_2026-10.pdf` | **£2,480.77 "Tenant funds released" is a deposit, not rent.** It is exactly five weeks' rent on £2,150, it had to be protected by 31 Oct 2026, and the tenant could claim up to £7,442.31, so Alfie **calls Fiona** | Page 1, line 17 · Helen's voice note of 3 Dec · bank, 28 Oct, £2,500 to savings |
| `clients/carter/repairs/PLA-2611_PlumbLineArchitects_2026-11-09.pdf` | **£1,800 architect's fee is capital**, not a repair. Booked as a repair it would understate tax by £720.00 | "planning application drawings for rear dormer loft conversion" |
| `this-week/carter/Hollybush_Statement_2026-11.pdf` (arrived a week late) | With no code change, the £5,260.80 bank credit of 26 Nov splits into rent, fees and repairs and matches the bank | Bank `2026-11.pdf`, "BGC HOLLYBUSH LETTINGS STMT 2610-2511" |
| October statement, Flat 1 management fee | Charged £331.20 where 12% + VAT of £2,050 is £295.20. The £36.00 came back in November, so it is logged quietly | October page 1 line 12 · November page 1 line 12 |

The first case Alfie hands to a person is the deposit: the signed tenancy summary is a scan with no text, so Alfie says it
cannot read it and asks Fiona instead of guessing.

## How loudly it tells you

```mermaid
flowchart TD
  E["Alfie notices or produces something"] --> Q{"Money at risk above<br/>your call threshold?"}
  Q -- yes --> CALL["Phone call with the verified facts<br/>then a wrap-up message with the evidence"]
  Q -- no --> A{"Needs an answer, or changes<br/>anything outside Alfie?"}
  A -- yes --> MSG["Message with a plain explanation,<br/>a link, and YES / NO"]
  A -- no --> AUTO["Just done<br/>logged in the dashboard"]
```

The policy is deterministic (`alfie/core/dispatch.py`). The default call threshold is £1,000 and each person can set
their own. Re-checking the books never sends the same alert twice.

**When it asks, and when it just does.** Alfie asks for a yes only when something is costly or leaves the firm: the
deposit alert, sending a filing, a message to a third party. Everything else it does and reports: answers built from
proved figures, documents, videos, and internal treatments such as keeping a capital cost out of repairs. A practice
that wants to approve advice first sets `ADVICE_REVIEW=1`; `APPROVALS=strict` makes every proposed action wait.

## How we know the numbers are right

Every run goes through the same eight stages. Devin runs and reads this pipeline. It does not replace it.

```mermaid
flowchart LR
  I["1 Ingest<br/>files pinned by hash"] --> N["2 Integrity<br/>balances continue"]
  N --> C["3 Classify<br/>one named rule per line"]
  C --> V["4 Conserve<br/>no penny lost or doubled"]
  V --> R["5 Reconcile<br/>payout = statement"]
  R --> P["6 Compute<br/>Close and Advise"]
  P --> W["7 Review<br/>Fiona approves judgement calls"]
  W --> D["8 Deliver<br/>the figure gate"]
```

On Helen's files the run is clean: **67 of 67 money checks proved, 92 of 92 lines classified**
(`GET /api/agent/clients/carter/pipeline`).

1. **The inputs are what the files say.** Every line keeps its file, page and line. Bank lines must continue the running
   balance to the penny, agent statements must add up to their payout, and mortgage payments must equal interest plus
   capital. Money is integer pence from end to end.
2. **The arithmetic and tax rules are machine-checked.** Each figure is restated as a theorem and checked by the Lean 4
   kernel against `lean/Alfie/Basic.lean`. A certificate counts only if Lean exits cleanly, uses no unproved axiom, and
   the source contains no `sorry`. Every certificate opens with its Lean source at `GET /api/certificates/{id}`.
3. **The rules hold for all inputs.** 24 theorems in `lean/Alfie/Theorems.lean`: more income never means less tax, the
   mortgage-interest credit never exceeds its three caps, payments on account never exceed the bill, instalments always
   cover the total.
4. **It stays true.** A scheduler re-verifies stored certificates, runs a differential test of Python against Lean
   (2,000 random and band-edge cases, 0 mismatches), and watches seven GOV.UK source pages for changes.
5. **The figure gate.** Any £ amount in any message, including Devin's, must match a verified certificate. An answer
   with an unproved figure is rejected, and after two tries it goes to Fiona instead of the client (`alfie/engine/gate.py`).

Lean cannot prove that our rule table matches the law, that a document is genuine, or that a judgement call is right.
The rule table is transcribed from cited GOV.UK pages and monitored, every figure links back to its document, and
Fiona approves the judgement calls.

## The tax layer: scenario, rules, planner

The tax logic is not written for one client. It is a separate layer (`alfie/tax/`) in three parts:

```mermaid
flowchart LR
  F["A client's own files<br/>profile, bank, filings, HMRC record"] --> S["Scenario<br/>landlord, sole trader or company<br/>VAT, construction scheme, other income"]
  S --> P["Planner<br/>picks the rules that apply"]
  C["Rule catalogue<br/>each rule formalised in Lean"] --> P
  P --> L["Lean 4<br/>proves every step"]
  L --> A["The answer<br/>what to put aside, by when,<br/>what was assumed, what it can't tell"]
  W["What if...?<br/>one fact changed"] --> S
```

- **Scenario** (`scenario.py`): what kind of taxpayer this is, read from their profile, bank lines, last year's filing and HMRC's record.
- **Rules** (`catalogue.py`, `alfie/rules/uk_tax.py`, `lean/Alfie/Basic.lean`): income tax, the landlord's mortgage-interest
  credit, payments on account, National Insurance for the self-employed, Corporation Tax with marginal relief, VAT,
  construction-scheme deductions and the VAT registration threshold. Each is written once, in Python and in Lean, and
  knows nothing about any particular client.
- **Planner** (`planner.py`): picks the rules that apply, runs them, has Lean prove every step and builds the answer.

| Client | What they are | The plan today |
| --- | --- | --- |
| Helen Carter | Landlord | £6,979.11 by 31 January; this year's tax about £12,658.75 |
| Sam Hughes | Sole trader, VAT, construction scheme | £3,810.50 by 31 January; this year's tax about £9,113.15 before £1,346.00 already deducted on site |
| Jordan Lee | Sole trader, not VAT-registered | £20,322.60 by 31 January; sales are running above the VAT registration threshold, and Alfie says so |
| Larkhall Coffee Roasters | Limited company, VAT | VAT guide £1,532.17 by 7 January; Corporation Tax estimate £2,845.30 |
| Marram & Moth | Limited company, VAT | VAT guide £6,025.20 by 7 January; Corporation Tax estimate £15,316.45 |

**What if?** "What if my salary goes up to £45,000?" re-runs the plan with that one fact changed and proves the
difference: Helen's estimated tax goes from £12,658.75 to £14,458.75, which is £1,800.00 more. Devin has the catalogue
as tools (`/api/agent/tax/rules`, `/plan`, `/whatif`), so for an unusual situation it can combine rules itself and still
cannot state a figure Lean has not proved.

For the two companies the profit is estimated from three months of bank movements, which is not accounting profit; the
answer says so and lists what it could not classify. This quarter's VAT is shown as last quarter's bill as a guide.

## It explains itself

When something is hard to follow, Alfie sends a short vertical video with captions and an ElevenLabs voice, and the
Excel behind it. Every amount spoken in the video passes the figure gate before rendering.

Videos are made on demand. Ask for one in your own words and Alfie picks the right one: any month's statement, the tax
bill, the year so far, or the Budget change.

| Explainer | What it shows |
| --- | --- |
| **Where your October money went** | Rent £6,300.00, less fees £943.20, set-up £360.00 and repairs £3,603.00, plus the £2,480.77 deposit that is not hers to keep, equals the £3,874.57 that reached the bank |
| **The April 2027 Budget change** | Property rates move from 20/40/45% to 22/42/47%. Tax on Helen's flats goes from £12,658.75 to £13,196.54, which is £537.79 more a year |

## Filing

Ask "file my quarterly update" and Alfie prepares it end to end: the Close figures, each proved, laid out in the shape
HMRC's property API takes, with the workbook behind every box. It reads HMRC's obligations record for the client, so it
knows the last update was received on 6 November and the next is open until 7 February. Fiona gives one approval.
Because an update cannot be sent before its period ends on 5 January, the approved filing is held ready and refreshed
when December's statement arrives. "What's due?" lists every obligation and the Self Assessment payments.

## Architecture

```mermaid
flowchart LR
  subgraph People
    H["Helen<br/>client"]
    F["Fiona<br/>accountant"]
  end
  subgraph Channels
    T["iMessage · WhatsApp · Telegram · email"]
    V["Phone<br/>Twilio + ElevenLabs"]
  end
  subgraph Alfie
    D["Dispatcher<br/>severity policy and approvals"]
    O["Agent<br/>fast paths and Devin"]
    E["Engine<br/>Advise · Close · Chase · File"]
    L["Lean 4<br/>certificates"]
    G["Figure gate"]
    M["Explainers<br/>video, voice, Excel"]
    S["Shared storage<br/>documents and links"]
  end
  R["Raw files<br/>bank PDFs, statements,<br/>invoices, voice notes"]
  GOV["GOV.UK rules and<br/>HMRC obligations"]
  H <--> T
  F <--> T
  F <--> V
  T <--> D
  V <--> D
  D <--> O
  O --> E
  R --> E
  GOV --> E
  E --> L
  L --> G
  G --> D
  O --> M
  O --> S
```

## Devin

Devin is Alfie's agent for everything without a fixed path. Each open question starts a Devin session with a small
tool API (`alfie/api/agent_routes.py`): read the client's verified figures and pipeline, ask Lean to prove a new
calculation, create documents, and request approvals. The routine answers run on the deterministic engine, which Devin
uses as its tools. Today Devin explained why Helen's October payout was lower than September's, with all 11 figures
proved and a PDF breakdown attached. Sessions, guardrails and how we checked them are in [DEVIN.md](DEVIN.md).

## Channels

| Channel | How it is used |
| --- | --- |
| **iMessage** (Linq) | The main chat line: text, video, voice notes and documents |
| **Email** (Resend) | Answers, approvals and attachments from `alfie@`; inbound by webhook |
| **Phone** (Twilio + ElevenLabs) | Urgent calls with a yes or no by voice or keypad, and a wrap-up message after every call |
| **Voice notes** (ElevenLabs Scribe) | Transcribed and handled like typed messages; 92-96% word match on the pack's five voice notes |
| **WhatsApp** (Twilio) | Messages in, guided demo menu, uploads |
| **Telegram** | Chat with approve and decline buttons |
| **Web** | Sign-up and a private chat page at `/app` with inline video, documents and approval cards; operator dashboard with timeline, decisions and proofs |

## Run it

```bash
bash scripts/codespace_up.sh            # fresh machine: dependencies, ffmpeg, Lean, the data pack, then serves :8000
# or step by step
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
scripts/fetch_pack.sh                   # Keane & Keith pack into data/pack
cp .env.example .env                    # blank keys run in dry-run: every message goes to the outbox table
scripts/run_local.sh                    # seeds Fiona and Helen, serves http://localhost:8000/app
.venv/bin/python -m pytest -q           # 246 tests
.venv/bin/python scripts/walkthrough.py # 18 live scenario checks against the running server
```

Lean 4.36 comes through elan (`lean/lean-toolchain`). Keys, webhooks and the verified provider API shapes are in
[docs/integrations.md](docs/integrations.md).

## Built today, reused, and limits

- **Built today**, 5 December 2026, from 10:30: everything in this repository, written with Claude Code as the
  coding assistant and tested by the team.
- **Reused:** the Keane & Keith pack (CC BY 4.0), Lean 4 core, and open-source libraries: FastAPI, pdfplumber,
  python-docx, openpyxl, python-pptx, reportlab, Pillow, httpx, twilio.
- **Limits:**
  - Helen Carter has the full depth: every statement line traced, the eight-stage pipeline, filing preparation and nine
    explainers. The other four clients have the money summary, the firm's questions, deadlines, documents, a cash video
    and a tax plan, but not line-by-line readers for their platform exports (Stripe, Shopify, Etsy) or VAT returns.
  - Company tax figures are estimates from bank movements. This quarter's VAT is not calculated; last quarter's is the guide.
  - The filing is prepared, proved and approved. Sending it to HMRC's API is not connected.
  - On a Twilio trial, calls reach verified numbers only and WhatsApp replies are limited to templates.
  - Replying to Alfie's emails needs the provider's inbound hook to be pointed at `/webhooks/email`.
  - The deposit check cannot read the scanned tenancy summary, and says so.

## Team

- **Divyesh** ([B-Divyesh](https://github.com/B-Divyesh)): the product end to end.
  That covers the idea and demo design; the engine for Advise, Close, Chase and filing; the Lean proofs, the eight-stage
  pipeline and the figure gate; the Devin agent and its tool API; ElevenLabs voice, voice-note transcription and the
  animated explainer videos; email, documents and shared storage; the website, sign-up, chat page and dashboard; the
  launch video; and end-to-end testing on real phones and inboxes.
- **Lewis** ([SimpsonLWH](https://github.com/SimpsonLWH)): the event and research material in `docs/hackathon`: the event
  handbook, the Keane & Keith pack handbook, seven research notes, the ideas shortlist checked against the released
  pack, the opening and closing ceremony deck, and `connectors.md`, which records the Linq, ElevenLabs, n8n and
  Twilio accounts, plans and limits the demo runs on.

Showcase: yes
