# Alfie

**Your finance team, in a message - an agent in the middle whose numbers come with proofs.**

(The code package is still called `proven`.)

Team: _[team name]_ · Track: **Agents in the Middle (Alfrd × Cognition)** · Side challenges: **Money Talks (ElevenLabs)**
Client: **Helen Carter** (`carter`), a landlord with three flats, Making Tax Digital from April 2026
Routes: **Advise** (lead, Level 3) · **Close** (Level 2) · **Chase** (Level 2)

Helen asks on WhatsApp, iMessage or Telegram: *"How much should I put aside for tax this year?"*
Alfie reads her raw files, works out the answer, and shows where every figure came from. Every
calculation is proved by the Lean 4 kernel before anyone sees it. It spots what Helen didn't ask about,
and when something could cost a lot it **phones** Fiona, her accountant, through Twilio and ElevenLabs.
Smaller things arrive as a message with a link. Housekeeping it just does.

Demo video: _[link]_ · Pack credit: **Keane & Keith synthetic data, Alfrd** (CC BY 4.0) ·
Hackathon handbook, data pack notes and research: [docs/hackathon](docs/hackathon/README.md)

## Check one result yourself

| Start from | Expected result | Exact source |
| --- | --- | --- |
| `firm/last-year/carter-2025-26-sa-summary.pdf` + Helen's question (`this-week/carter/whatsapp/.../_chat.txt`, 04/12 08:05) | **£6,979.11 by 31 Jan 2027 = £3,489.56 a month for Dec and Jan**, then £6,126.37 by 31 Jul 2027 | Balancing £852.74 + 1st payment on account £6,126.37 (page 1). The payment on account is (£16,938.74 − £4,686.00 PAYE) ÷ 2, and Lean re-derives it from the rules |
| `clients/carter/agent-statements/Hollybush_Statement_2026-10.pdf` | **£2,480.77 "Tenant funds released" is a deposit, not rent**. It equals exactly 5 weeks' rent on £2,150 (Lean). It had to be protected by **31 Oct 2026** (Lean), and Marcus could claim up to **£7,442.31**, so Alfie **calls Fiona** | page 1, line 17; `this-week/carter/transcripts/00000001-AUDIO-…txt`; bank 28/10 £2,500 to savings |
| `clients/carter/repairs/PLA-2611_PlumbLineArchitects_2026-11-09.pdf` | **£1,800 architect's fee is capital** (a new loft conversion), not a repair. Booked as a repair it would understate tax by **£720.00** (two Lean-checked tax computations) | "planning application drawings for rear dormer loft conversion" |
| `this-week/carter/Hollybush_Statement_2026-11.pdf` (arrived late) | Without a code change, the £5,260.80 bank credit on 26 Nov splits into rent, fees and repairs, and the figures reconcile (Lean) | bank `2026-11.pdf` line "BGC HOLLYBUSH LETTINGS STMT 2610-2511" |
| Oct statement, Flat 1 management fee | Hollybush charged £331.20, but 12% + VAT of £2,050 is £295.20 (Lean). The £36.00 was refunded in November, so it is logged quietly (LOW) | Oct p1 l12, Nov p1 l12 |

The first incomplete case handed to a person: **the deposit**. The signed tenancy summary is a scanned image
with no text layer, so Alfie says it can't read it and asks Fiona instead of guessing.

## How it tells people (deterministic policy, `proven/core/dispatch.py`)

| Situation | What happens |
| --- | --- |
| Money at risk ≥ the person's call threshold (default £1,000), or CRITICAL | **Phone call** (ElevenLabs agent on Twilio): it reads the verified facts and the amount back, and asks one yes/no question. A follow-up message with the evidence link is sent too |
| Something to read, answer or approve | **Message with a plain explanation and a link** on the person's channel (Telegram / WhatsApp / iMessage), with buttons or `YES CODE` / `NO CODE` |
| Housekeeping with no outside effect (documents, research, refreshing figures, a refunded overcharge) | **Just done**, and logged in the dashboard |
| Anything that changes something outside (messages to clients, filings, payments) | **Never without a YES**, given by button, text reply or on the call |

Advice to a client goes to the accountant first ("a qualified person approves it before it counts"). The
client gets it when Fiona taps Approve. Scans are idempotent, so the same issue never calls twice.

## How we know the numbers are right

"100% sure" means four separate guarantees. Each is enforced in code and tested:

1. **The inputs are what the files say.** Readers keep every line's file + page + line. Built-in integrity
   checks:
   - every bank line must continue the running balance to the penny (any break becomes a review item);
   - every agent statement's lines must add up to the remitted payout, and that payout must match the bank credit;
   - every mortgage payment must equal interest + capital.

   Money is integer pence end to end, with no floats.
2. **The arithmetic and the tax rules are machine-checked.**
   - Python computes each figure, then restates it as a theorem. For example `propertyTax 2026-27 36000_00 50674_10 23784_46 = …` is checked by the **Lean 4 kernel** (`by decide` / `rfl`) in `lean/Proven/Basic.lean`.
   - A certificate counts as verified only if Lean exits cleanly, `#print axioms` shows nothing beyond `propext / Classical.choice / Quot.sound` (no `sorryAx`, no `Lean.ofReduceBool`), and the source has no `sorry`, `admit` or `native_decide`.
   - Each certificate file also proves Lean's tax table equals the Python table, so tampering with one breaks every proof.
   - Every advice answer shows "12 of 12 calculations proved", and every certificate opens with its Lean source (`GET /api/certificates/{id}`).
3. **The rules themselves have proven properties, for all inputs** (24 theorems, `lean/Proven/Theorems.lean`). Examples:
   - more income never means less tax;
   - the mortgage-interest credit never exceeds 20% of finance costs, property profit or income above the allowance;
   - payments on account never exceed the bill;
   - instalments always cover the total;
   - 12% + VAT is at most 14.4% of rent.
4. **It stays true over time.**
   - A scheduler re-verifies every stored certificate.
   - It runs a **differential test** (2,000 random and band-edge cases: Python against Lean, 0 mismatches).
   - It watches the GOV.UK Content API for the 7 pages the rules come from (`proven/monitor/`).
   - A change marks the affected Lean rules *needs review* and sends a **rule-change news message** to subscribed users. Enacted changes are announced in advance, for example 22/42/47% property rates and the 22% finance credit from 6 April 2027, which are already encoded in the 2027-28 table.

### The strict pipeline (`proven/engine/pipeline.py`, `GET /api/agent/clients/carter/pipeline`)

Finance work here isn't a matter of opinion. Every run goes through fixed stages, and Devin's job is to run and read this pipeline, not to replace it:

| Stage | Invariant | Proved by |
| --- | --- | --- |
| 1 Ingest | every file pinned by sha256 | — |
| 2 Integrity | bank opening + every line = closing; agent statement lines = payout; mortgage interest + capital = payment | Lean (15 claims) |
| 3 Classify | every line gets exactly one treatment from a named rule (R-RENT, R-DEPOSIT, R-CAPITAL, R-S24, …); 0 unclassified | code |
| 4 Conserve | each treatment bucket = its lines, and the buckets add back to the statement's movement, so no penny is lost or counted twice | Lean (28) |
| 5 Reconcile | each agent payout in the bank = its statement | Lean (2) |
| 6 Compute | Close + Advise figures | Lean (22) |
| 7 Review | treatments marked *judgement* (R-DEPOSIT, R-CAPITAL) count only after Fiona approves | person |
| 8 Deliver | **the figure gate**: any £ amount in any message must match a verified certificate | code (`proven/engine/gate.py`) |

On Helen's files the run is **clean: 67/67 claims proved**, with 92/92 lines classified. If Devin posts an answer
containing a figure no certificate backs, the API rejects it with HTTP 422 and lists the figures. After two
failed tries the answer goes to Fiona, never to the client.

What Lean cannot prove, and how we cover it:
- **Whether our rule table matches the law.** It is transcribed from the cited GOV.UK pages and monitored for changes.
- **Whether a document is genuine.** Every figure is traced back to its document, so anyone can check.
- **Judgement calls**, such as capital versus repair, or what "tenant funds" means. Fiona approves those, and the agent says what it can't tell.

## Devin is the main agent

Any open-ended request ("what's this £1,800?", "build me a cash-flow sheet", "research whether a boiler
replacement is allowable") starts a **Devin session** (`proven/agent/devin.py`, v3 API, or v1 when no org id
is set). Devin works only through our tool API (`proven/api/agent_routes.py`):
- it reads verified figures and issues, and requests Lean certificates;
- it creates xlsx, docx, pptx or pdf files in shared storage;
- it notifies people (routed by the same severity policy);
- it posts its result back.

Its playbook (`proven/agent/devin_prompt.py`) forbids stating any money figure that didn't come from a
certified endpoint, and makes anything with an outside effect `requires_confirmation`. The common questions
also have a deterministic fast path, so answers arrive in seconds. See [DEVIN.md](DEVIN.md).

## Architecture

```
 Telegram / WhatsApp (Twilio) / iMessage (Linq) / web ──► webhooks ──► dispatch.handle_inbound
                                                                         │
            ┌──────────── orchestrator: fast path (advise/close/chase/docs) or Devin session
            ▼
   carter readers ─► ledger ─► engines (Advise · Close · Chase · issues) ─► Lean certificates
                                                │
                                   dispatch.publish (severity policy)
                    ┌───────────────────────────┼──────────────────────────┐
          phone call (ElevenLabs+Twilio)   message + link + YES/NO    auto + audit log
                                                │
         shared storage (/s/<token> links, share-with-org) · dashboard (/app) · rule monitor + re-verification
```

## Explains itself: animated, voiced explainers

When Helen doesn't understand something, she gets a ~40 s vertical video voiced by **ElevenLabs** (George,
British), with captions burned in so it works on mute. Below it comes an Excel workbook with every line.
Every £ amount in the narration is proved in Lean and passes the figure gate before rendering
(`proven/media/explainers.py`).

| Explainer | What it shows | Proofs |
| --- | --- | --- |
| `october_payout` | Rent £6,300.00, less fees £943.20, less set-up £360.00, less repairs £3,603.00 (the boiler is £3,150.00), plus the £2,480.77 deposit (flagged: not hers to keep), giving the £3,874.57 payout, which matches the bank on 26 Oct | 8/8 |
| `chancellor_2027` | The Budget change from 6 April 2027: property rates 20/40/45% become 22/42/47%, and the finance credit goes from 20% to 22%. Helen's tax on the flats goes from £12,658.75 to £13,196.54 (+£537.79 a year, so £44.82 more a month), with a before/after Excel | 6/6 |

`scripts/prerender_demo.py` renders both once and prints their share links. Renders are cached, so a
repeat costs no ElevenLabs characters.

## Voice: a call in the browser (no phone number needed)

`scripts/elevenlabs_browser_demo.py --open` loads the ElevenLabs agent with the latest open critical case and
opens `elevenlabs.io/app/talk-to?agent_id=…`:
- The agent reads the verified facts and the amount back, and asks the one question.
- It records the decision through Alfie's `get_case` and `record_decision` tools.
- Saying yes sends Helen the "protect the deposit today" message.

With a Twilio number, the same agent places real outbound calls (`proven/channels/voice.py`).

## "File my quarterly update"

Ask in a message and Alfie prepares the Making Tax Digital update end to end (`proven/engine/filing.py`): the Close
figures, each proved in Lean, laid out in the shape HMRC's property API takes, plus the workbook behind every box.
Fiona gives one approval. Alfie knows an update can't be sent before its period ends (5 January; due 7 February), so
an approved filing is held as *ready to send* and refreshed when December's statement arrives.

## Voice in and out, and what works on a Twilio trial

- **Voice notes in:** ElevenLabs Scribe (`proven/media/stt.py`) transcribes inbound voice notes, which are then handled
  like typed messages. On the pack's five real voice notes it matches the supplied transcripts 92-96% word for word.
- **Calls out:** on a Twilio trial the call plays the ElevenLabs voice (the verified facts and the one question) and takes
  the answer by speech or keypad (1 = yes, 2 = no). Twilio fetches the call script from a single-use URL.
- **After every call** the person gets one wrap-up message: what they decided, what was done, and the evidence link. If
  they never answered, it stays open with a `YES code` / `NO code` reply (`dispatch.handle_call_result`).
- **Live status on 5 Dec:** calls to a verified number work. Twilio's trial only allows template WhatsApp messages, so
  WhatsApp is inbound-only there; the Linq iMessage line can reply only after the person texts it first. Every outbound
  message is still generated, logged and visible in the dashboard.

## Run it

```bash
bash scripts/codespace_up.sh                # fresh Codespace/VM: deps, ffmpeg, Lean, pack, then serves :8000
# or step by step:
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
scripts/fetch_pack.sh                       # Keane & Keith pack -> data/pack (needs gh)
cp .env.example .env                        # blank keys = dry-run: everything goes to the outbox table
scripts/run_local.sh                        # seeds Fiona + Helen, serves http://localhost:8000/app
.venv/bin/python scripts/walkthrough.py     # 18 live scenario checks against the running server
.venv/bin/python -m pytest -q               # 147 tests
```

Lean: Lean 4.36 via elan (`lean/lean-toolchain`). The bridge runs `lake build` on first use.

Going live:
1. Put the keys in `.env`.
2. Expose port 8000 with `ngrok http 8000` and set `PUBLIC_BASE_URL` to the tunnel URL.
3. Run `scripts/setup_telegram_webhook.py`, or `python -m proven.channels.telegram_poll` with no public URL.
4. Run `scripts/setup_elevenlabs_agent.py --create-webhook`.
5. Point the Twilio WhatsApp sandbox at `/webhooks/twilio/whatsapp`.
6. Subscribe Linq to `/webhooks/linq`.

Details and the verified API shapes are in [docs/integrations.md](docs/integrations.md).

## Built today, reused, mocked

- **Built today (5 Dec 2026, from 10:30):** everything in this repository.
- **Reused:**
  - the Keane & Keith pack (CC BY 4.0);
  - open-source libraries: FastAPI, pdfplumber, python-docx, openpyxl, python-pptx, reportlab, httpx, twilio;
  - Lean 4 core (no Mathlib).
- **Mocked / not yet live:**
  - Until keys are added, Telegram, WhatsApp, iMessage, the phone calls and Devin run in **dry-run**: the exact outbound requests are built and stored in the `outbox` table, but not sent. Tests check the request shapes against each provider's documented API with a mock transport.
  - "Wait for Fiona's YES on the call" relies on ElevenLabs data collection returning `decision`.
  - Only `carter` is wired end to end. Other clients answer "not wired up yet".
  - Filing: preparing, proving and approving the quarterly update is real; **sending it to HMRC's API is not connected**, so an approved filing is marked ready to send.
- **Known limits:**
  - The deposit check can't read the scanned tenancy summary (no OCR), and says so.
  - The projection assumes December to March look like November.

## Team contributions

- _[name]_: _[what they built / checked]_
- _[name]_: _[…]_
- _[name]_: _[…]_

Showcase: _[yes/no]_
