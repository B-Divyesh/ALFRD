# Prior art: who has built in this niche, and where the gap is

Everything in this file answers one question: **if you build an AI agent for finance work tomorrow, what already exists, what has already won, and what is still missing?**

---

## 1. The competitive map

### The close / journal-entry / flux cohort (your direct comparison set)

| Company | What it actually does | Funding / stage | Gap it leaves |
|---|---|---|---|
| **Numeric** (SF, London office) | Close checklists, auto-reconciliation, "agentic flux", recurring JE elimination, intercompany booking back to NetSuite; now a "Financial Data Platform" with MCP and Agent Builder | **$89M** ($51M Series B Nov 2025, IVP) | Priced and shaped for mid-market on a real ERP. UK VAT/MTD and Xero-only SMEs are not the design centre. Derives entries from objects, not from a messy inbox |
| **Basis** (US) | AI agents for **accounting firms**: tax workbooks, journal entries, reconciliations, financial statements | **$138M; $1.15B valuation** ($100M Series B, Feb 2026, Accel) | Sells to the firm, not the business. Needs a qualified reviewer by construction |
| **Fieldguide** (US) | AI **audit** and advisory engagement platform: workpapers, testing, review notes | **$125M; $700M valuation** ($75M Series C, Feb 2026, Goldman) | Audit workflow, not bookkeeping. It audits someone else's entries; no bank-line-to-JE path |
| **Truewind** (US, YC S23) | AI accounting workspace for startups and the firms serving them | **$13M Series A** (Dec 2024) | QBO-first, US-centric, no published UK VAT story |
| **Rillet** (US) | AI-native general ledger / ERP for mid-market | **$100M Series C at $1B** (Aug 2026, ICONIQ) | Replaces the ledger. A one-day build cannot, and neither can a business already on Xero |
| **Campfire** (US) | AI-native ERP: multi-entity, multi-currency GL, AP/AR, bank rec, "Ember" agents | **$104M** ($65M Series B Oct 2025) | Same ledger-replacement problem, plus 4–8 week implementation |
| **Mesh** (US, YC W25) | "Connective tissue" between ERP, reviewers and agents: **accruals automation** from the AP inbox and historical journals; AI bank rec | **$2.1M seed** | Narrow by design; US SOX framing; no VAT. **Closest philosophical competitor to an evidence-backed entry agent** |
| **Finally** (US) | AI bookkeeping + tax for SMBs | Acquired Sep 2026; bookkeeping division sold to Inkle Oct 2026 | The cautionary tale: "AI bookkeeping as a service" was hard enough that the arm was sold. Do not pitch a services model |
| **Vic.ai** (NYC) | Autonomous AP: invoice capture, coding, approval | $115M total | Upstream of the close. Processes the bill, does not decide the accrual |

### UK / Europe

| Company | What it does | Note |
|---|---|---|
| **Pennylane** (France) | Accounting production shared between firm and client; e-invoicing | €175M Jan 2026, ~$4.25B reported. France-first: PCG chart of accounts, French e-invoicing. No UK GAAP/VAT positioning |
| **Light** (Denmark) | "Agentic ERP": immutable ledger, continuous consolidation, agents that match/reconcile/chase/post inside approval controls | $30M Series A, Balderton. **Runs a finance hackathon series across Europe** — the best public benchmark for what wins (see §4) |
| **Silverfin** (Belgium/UK, Visma) | Post-accounting compliance: working papers, statutory accounts, corporation tax | Firm-side compliance layer. Explains why it flagged an issue; does not draft the entry |
| **Dext** (UK, IRIS) | Receipt/invoice capture and coding | Capture only. Their own research is the source of the loudest UK complaint statistic below |
| **Sage Copilot** | Assistant inside Sage Active and Intacct | The judge question you must be ready for: "why isn't this just Sage Copilot?" |
| **AccountsIQ / iplicit** | Mid-market cloud ledgers adding AI workflows and consolidation | Consolidation-led, no agentic entry drafting story |

### Incumbents to name-check so you are not caught out

FloQast ($1.6B, Apr 2024), BlackLine, Trintech, NetSuite, Oracle EPM, Copilot in Dynamics 365 Finance. Of 34 close/reconciliation tools surveyed in late 2026, 22 claim SOC 2 Type II and 14 publish a "we don't train on your data" policy.

### The gap the whole field leaves

1. **Nobody sells evidence-per-entry to a UK SME on Xero.** Numeric and Campfire want the ledger; Basis and Fieldguide want the firm; Truewind and Mesh want the US bookkeeping team; Pennylane is France-first.
2. **Refusal is undocumented.** Every vendor says "human in the loop"; almost none ships a calibrated *"I cannot book this, here is the one thing to go and check"* state. **That is the demo.**
3. **VAT and MTD are treated as a filing appendage**, not as a constraint on how a transaction is read. A reverse-charge invoice from a French supplier is exactly where a generic categoriser books the wrong thing confidently.

---

## 2. What finance teams actually complain about

There is no credible public dataset of UK AI-accounting failure rates. What exists is survey data plus named anecdotes. Treat the anecdotes as a **failure-mode taxonomy**, not prevalence.

- **Hallucinated numbers and invented causes.** A HaysMac partner, quoted by AccountingWEB: a client "connected AI directly to their Xero software… Several profit and loss items were misclassified, the commentary was invented, and a variance was explained by a cause that did not exist." A Chorley firm's client used Claude to convert PDF bank statements to a cash book and "numerous transactions were missing." Dext's research in the same piece: **77% of accountants say growing numbers of clients use public AI for financial tasks; half have seen financial losses** from wrong output. (AccountingWEB, 3 Aug 2026)
- **Debit/credit direction inferred from sign.** A vendor refund read as revenue because the number was negative. A documented case of AI reporting a $47,000 balance that existed in no export. (winniejayne.substack.com, 21 Apr 2026)
- **Silent omission and duplicates.** r/Accounting's most-cited thread: "about as accurate as a first year graduate… it can make astoundingly bad leaps in logic on more novel transactions", plus duplicate entries, misapplied payments and missing invoices. (Jul 2025)
- **Reconciliation that disagrees with itself.** MYOB's AI bank rec: one screen says unmatched, another matched; the April reconciliation no longer matches the April printout; the matcher resurfaces 2023 dates. Lesson: **deterministic reconciliation state must be queryable and stable**, not regenerated by an LLM each render.
- **The saved time is spent checking.** Datarails (Oct 2026, 270 US finance leaders): finance teams spend **26% of the working week verifying or correcting AI output**; 96% spend at least 10% on clean-up. Accounting Today: **97% of firms using AI have people check at least some output**; 26% say internal audit has caught AI errors that reached the board.
- **Sign-off and liability.** A practitioner account of 14 AI entries each off by $5–20, cascading to a $130k net-income difference and a restatement, ends: *"I personally sign off on entries I didn't create and don't fully understand."* ICAEW's Audit Registration Committee now expects firms to have AI policies with explicit human-in-the-loop requirements. IESBA's chair names the problem as "opaque outcomes… professionals are still accountable for outputs they may struggle to fully explain."

### The eight failure modes to design against

1. Fabricated figure presented with the same confidence as a real one.
2. Debit/credit direction inferred from sign.
3. Duplicate accrual where the invoice was already in AP.
4. Omitted transaction (the PDF conversion problem).
5. Nondeterministic reconciliation state between screens.
6. Split transactions collapsed to one account.
7. Commentary explaining a variance with a cause that does not exist.
8. No attributable reviewer, no immutable trail.

Each of these is a demo beat. Showing two of them, and how your agent handles them, is worth more than any accuracy claim.

---

## 3. APIs you can stand up the same day

Every sandbox below can be live in under an hour with an email address. The friction is never signup — it is region, plan caps, and production approval (which is never same-day and must not be on your critical path).

| API | What you get | Same day? | Gotcha |
|---|---|---|---|
| **Xero** | Accounting API: invoices, bank transactions, **manual journals**, contacts, attachments | Yes | Free developer account, OAuth 2.0 only. **1,000 calls/day on the free tier**, 60/min, 5 concurrent. Manual journals endpoint available on all tiers; the general Journals endpoint is gated |
| **QuickBooks Online** | Full Accounting API incl. journal entries, bills, attachments | Yes | Sandbox auto-created; **country is fixed at creation** — pick **UK** or your VAT codes are wrong for the demo |
| **Companies House** | Company search, officers, filing history | Yes | Free API key instantly. Search returns live data even in sandbox |
| **HMRC MTD VAT** | VAT obligations, retrieve, submit | Sandbox yes; production no | Use the Create Test User API to mint a test org with a test VRN. Do not promise "we file your VAT" |
| **Stripe** | Test-mode charges, payouts, balance transactions, invoices | Yes | Best source of "money in" detail: fees, refunds, payout timing explain "where did the money go" |
| **TrueLayer** | UK/EU bank data via a mock bank | Yes | Sandbox base URL `api.truelayer-sandbox.com` |
| **GoCardless** | Direct Debit + Bank Account Data (ex-Nordigen) | Yes | Sandbox accounts cannot be reset — new account if you corrupt state |
| **Plaid** | UK/EU/US bank transactions | Yes | UK Payment Initiation may need special enablement |
| **Salt Edge** | Bank aggregation incl. UK — **the aggregator ALFRD itself uses** | Likely yes; UNVERIFIED | Commercial aggregator: good for the "5,000 banks" slide, bad for a 6-hour build |

**Recommended one-day stack (highest demo value per hour of setup):**
1. **Xero demo company** for the ledger (rich pre-built data, manual journals writable, attachments supported).
2. **QuickBooks UK sandbox** as the second ledger, to prove the agent is not Xero-shaped.
3. **Companies House live API** to enrich the counterparty — free, instant, and makes it feel like a product.
4. **Stripe test mode** for payout and fee detail.
5. **Gmail/Drive** for the evidence documents.

Do not build OAuth consent screens for four providers. Build one, fake the rest behind an interface, and say so.

---

## 4. What has actually won, 2024–2026

| Project | Event | What it did | Why it won |
|---|---|---|---|
| **TrueUp** | **HackMIT 2026** | Agentic accrual engine across four obligation types; checks AP for an existing invoice to prevent duplicate accrual; gathers evidence, identifies missing/conflicting evidence, sends targeted outreach; applies materiality policy; proposes a replay-tested rule improvement. Demo: 25 laptops ordered, 20 received → accrues $32,000 not $40,000 | **Cognition "Best Use of Devin" winner.** The number was derivable from evidence, and the agent could say what it did not know |
| **AssetFlow Agent** | Light Finance Hackathon #13, Berlin, Oct 2026 | Invoice → PO → down-payment matching → clearing → capitalise as a fixed asset on receipt; clean matches auto-clear, exceptions go to finance with the reason attached | End-to-end process scope plus exception handling: "routine work moving automatically and the exceptions clearly surfaced" |
| **Xellia Key Account Cockpit** | Light #9, Copenhagen, Jun 2026 | One view of a company's biggest accounts across pricing, negotiation and collections, built on **live ERP data** by a non-coder CFO | Clarity of the problem, breadth of what it pulled together, readiness to use |
| **Luyten** | Cal Hacks 13.0, Nov 2026 | "Close your books at the end of the month" assistant where **every ledger change passes through a review gate** | "Agents propose, the gate decides" |
| **Pacioli** | Cal Hacks 13.0 | Pulls bank, Stripe and QuickBooks into one store, reconciles; each match explained; uncertain items surfaced; live money-flow graph | Explanation plus a visualisation readable in three seconds |
| **Avalara (internal team)** | Vista Equity Agentic AI Hackathon, Sep 2026 | Eight coordinated agents compile, validate, reconcile and file **VAT returns** across dozens of countries; deterministic tax logic, human sign-off | 1st. Judged on coordination, determinism and a hard human gate on the irreversible action |
| **NovaMind (Deutsche Bank)** | DTCC Industry-Powered AI Hackathon, Mar 2026 | Post-trade exception handling via "an auditable, multi-agent pipeline" | Silver ($75k). **Auditability was the pitch**, not accuracy |
| **Team Tau** | FINOS Fall 2026 | Pre-registered VaR service with backtests and Kupiec results | "Genuine statistical rigour and highly verifiable testing methodology" |
| **Ledgerly** | AI Tinkerers NYC | "Close October": imports bank/card CSVs, reads receipts, matches payments to invoices, drafts invoices, produces a books package, human in control | The auditable close-in-a-command framing |
| **SME agentic finance apps** (Queen's) | Chengdu 80 Global FinTech, Oct 2026 | Lets SMEs build their own agentic finance apps: one sends invoices, one pays them, one predicts cash flow | Judges rewarded time spent **on a specific problem for a specific demographic** rather than breadth |

**Pattern:** a named finance process, an evidence trail, an explicit exception path, and a human gate on the irreversible step. Not one won for model choice or UI polish. The two that lost marks were the ones that could not show where a number came from.

---

## 5. The accounting cases a judge may ask you to book

| Case | One-line definition | Entry | The trap |
|---|---|---|---|
| **Accrual** | Expense recognised in the period incurred, before the invoice arrives; reverse when it does | Dr expense / Cr accruals; on invoice Dr accruals / Cr AP | Duplicate accrual when the invoice is already in AP |
| **Prepayment** | Payment covers future periods; only the elapsed portion is an expense | Dr prepayments / Cr bank; then Dr expense / Cr prepayments monthly | The renewal email is the evidence. Annual SaaS paid in December is the canonical case |
| **Deferred revenue** | Cash received before the obligation is satisfied | Dr bank/AR / Cr deferred revenue; release over the term | Contract start date vs invoice date. **ALFRD uses this exact example on its own site** |
| **FX revaluation** | Period-end restatement of monetary balances at closing rate | Dr/Cr monetary account / Dr/Cr FX gain-loss | Rate source and date must be attached; do not revalue non-monetary items |
| **Intercompany** | Same-group transactions, recorded both sides, eliminated on consolidation | Dr receivable B / Cr revenue A; mirror in B; eliminate | Unmatched intercompany is the classic close-breaker |
| **VAT reverse charge** | Customer accounts for VAT on a cross-border B2B service; no VAT on the invoice | Dr expense net / Cr AP; Dr VAT receivable / Cr VAT payable (net zero cash, both boxes populated) | **The invoice shows no VAT, so a naive categoriser books it as zero-rated and the return is understated. Best single test of whether your agent understands UK tax** |
| **Depreciation** | Allocate cost over useful life from the date available for use | Dr depreciation / Cr accumulated depreciation | Start date is receipt, not invoice date |
| **Cut-off** | Transactions recorded in the correct period | Accrual at period end, reverse next period | "Where did the money go this month" is a cut-off question nine times in ten |
| **Credit note / refund** | Reduces the original expense; it is not income | Dr AP or bank / Cr expense | The documented AI failure: a negative number read as revenue |

**Minimum viable coverage for one day: accrual, prepayment, deferred revenue, reverse charge, cut-off.** Those five cover the brief and give you a refusal case in each.
