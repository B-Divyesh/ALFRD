# ALFRD — company breakdown

The host of tomorrow's hackathon, and the source of the data your team will be handed. Everything here is from ALFRD's own published pages (site, `site.md`, privacy notice, careers), Companies House, LinkedIn, Wellfound and press, captured 4 December 2026.

---

## 1. The one-paragraph version

ALFRD LTD is a **nine-month-old, pre-seed, founder-funded London company** building AI accounting software for UK finance teams. It connects to a business's ledger, bank and documents, works out what happened, drafts the journal entry with the source document attached, and stops to ask a human when the evidence will not carry the entry. It is incorporated (12 March 2026), has a sole director, roughly two to four people, no disclosed funding, no published customers, and one live product surface in invite-only beta. Its competitor set is a well-funded American cohort (Numeric $89M, Basis $138M at $1.15B, Rillet $100M at $1B, Campfire $104M) — none of which is designed around Xero-first UK SMEs, which is the gap ALFRD has picked.

Its headline is "Superintelligence for finance." Its actual product promise is narrower and better: *the accounting system that can explain itself.*

---

## 2. Corporate facts

| Fact | Value | Source |
|---|---|---|
| Legal entity | ALFRD LTD | Companies House 17087334 |
| Incorporated | **12 March 2026** | Companies House |
| Status | Active, private limited | Companies House |
| SIC | 58290 — Other software publishing | Companies House |
| Registered office | 10, 162 Randolph Avenue, London W9 1PG (a residential-style address, typical of an early UK startup) | Companies House |
| Officers / PSC | **1 officer, 1 shareholder, 1 controller: Sammi Munewer Teki**, appointed March 2026, age 23 | Companies House via Endole |
| First accounts | Due 12 December 2027 (period to 31 March 2027) | Companies House |
| Employees | LinkedIn says 2–10; 4 associated members; 3 in London, 1 in New York | LinkedIn |
| LinkedIn followers | 77 | LinkedIn, 4 Dec 2026 |
| Funding | **None disclosed.** Founder-funded, pre-revenue per their own Wellfound listing | Wellfound |
| Revenue | Pre-revenue (own statement, date of listing); no customers named publicly | Wellfound |

**Read on the corporate shape:** a single-shareholder company with no disclosed round and no advisory-board filings. The Wellfound ads confirm it: *"2 team members (1 joining). Me (founder, non-technical) and a part-time engineer. Plus advisor (ex-CFO/COO, PE/M&A). Pre-revenue. Founder-funded."* They are simultaneously advertising for a **technical co-founder (15–30% equity)**, a **CTO (30–45%)** and a **CPA co-founder ($10k–90k, 25–35%)**. That is a company still assembling its founding team in public.

**Why that matters tomorrow:** they are hiring, visibly, for exactly the skills a hackathon room contains. The prize ladder is built out of access, and the founder is the person who would hire you.

---

## 3. The people

### Sammi Teki — Founder & CEO

- Non-technical founder. Queen Mary University of London, BSc Business.
- Career: founded a property deal-sourcing business (MSO Developments, 2021); founder at TTM Capital (2022, crypto/community, "raised £40k, grew community to 1,800"); GTM at Gerai; founder of **L3NS.ai** (Feb–May 2025, AI agents and automations in n8n/Zapier); founder of **Badr Studios** (Jul 2025 – Nov 2026, a design/IT studio); ALFRD from 2026.
- Origin story in his own words: started a company at 18, "the company did not survive, and not knowing where the money was is part of why." Years later, building with AI agents, he hit the same wall from the other side: "The agents were fine. What I was handing them was scattered across systems, inconsistent between them, and months out of date." That is the founding thesis: *the bottleneck was never the model, it was the ground underneath it.*
- Public footprint: ~2,700 LinkedIn followers, posts in a plain, direct register. Runs the demo calendar himself (`cal.com/sammi-alfrd`). The hackathon is his event; the framing is his.
- **UNVERIFIED:** any previous exit funding or accelerator. Nothing in the public record suggests one.

### Darshan Chheda — AI Engineer (and the reason this brief is not generic)

- LinkedIn headline: **"AI Engineer | 11x hackathon winner."** His CV says: *"Won 9 of 14 London hackathons over three months in 2026."*
- Education: BCom Finance, University of Mumbai (2020–23), then MSc Software Development, Queen's University Belfast (2024–25). Finance first, then software — the same ordering he cites as why ALFRD is built the way it is.
- Prior work: QA tester on a live payments gateway (UPI, dynamic QR, POS) at Xsilica; contract software developer at Native Design building an enterprise AI assistant for a Fortune 150 client, where he ran models locally to keep client data off hosted LLMs and dropped any generated line its sources did not support. **That instinct — citation or nothing — is now ALFRD's core product claim.**
- **His wins, verbatim from his CV:**
  - **Ylookup × Encode, Product track — 1st.** "AI accounting software for finance teams."
  - **Cursor Hands Off London — 1st.** "Cue, an autonomous software agency that turns a brief into working software."
  - **Hermes Buildathon — 1st.** "Cordial, an AI concierge for letting agencies."
  - Plus a track win at **Imperial BioHack x Anthropic** (Gecko Labs, Adaptyv Bio track, 28–29 Nov 2026).
- He built ALFRD's website, including the `site.md` agent view you can read today.
- **Implication:** the person who will be mentoring on the floor tomorrow has personally won the exact format, and won it with an accounting product. Anything you demo will be measured against a bar he has already cleared.

### Istiaq Abdullah — Member of Technical Staff

- LinkedIn: *"cs @ uow | 3x hackathon winner | member of technical staff @ alfrd."*
- **A University of Westminster computer science student.** That is the bridge between ALFRD and the venue: the host's engineer is a Westminster student, and the IEEE student branch and CSS society are the room.
- Also a Luma host of tomorrow's event.

### The rest of the room

- **Peter Hubshman** — associated member on LinkedIn: "Corporate Finance and Strategy for Startups and Turnarounds. Co-founder in blockchain and AI." Likely the ex-CFO/COO advisor referenced in the Wellfound ad.
- **Louis Le** — The Hack Collective, co-host. **Bulut Yazgan** — The Hack Collective, listed as an ALFRD event host. **Gabriel** — Luma host (no public detail). **"Devin"** on Luma resolves to `x.com/devindevelopers`, Cognition's Devin community account, not a person.
- Open roles right now (Careers page): **Ontology** (distributed, full time) and **Accounts** (qualified, practising or recently so). Both are hard, specific hires — encoding accounting judgement, not building CRUD.

---

## 4. The product, in detail

### What it does

> "AI accounting software for UK finance teams. Alfrd connects your ledger, bank and documents to answer questions and prepare work for your review."

Three promises on the home page:

1. **Ask it anything about your numbers.** "Run the flux analysis on last month. Show the cash position across every account." It answers from your records and shows where every figure came from.
2. **Journals, already written.** It finds the source document, works out the month and the accounts, and writes the entry with the reason on it in one line.
3. **The paperwork is already attached.** The invoice, the bank line, the email — kept exactly as found, so "where is the support for this" is one click, three years later.
4. **It says when it is not sure.** And it says what it could not work out.

The example on their home page: an August service invoiced 3 September, accrued to August — Dr 6420 Cloud hosting £4,820, Cr 2110 Accruals £4,820, with invoice and bank line attached, and a "Needs you: 1 item" flag.

### The five-layer model (this is the intellectual core, and the best thing they have)

They describe accounting as a chain that cannot be short-circuited: *"A number needs a decision, a decision needs an event, and an event needs a document."*

1. **Data** — invoices, bank lines, mail, kept exactly as the source sent them. Nothing cleaned or rewritten.
2. **Ontology** — who the counterparty is, which contract, which project. "This is where an annual payment stops being a bank credit and becomes revenue you have not earned yet."
3. **Treatment** — how it gets booked and under which rule. "If the evidence will not carry the treatment, this is the layer that stops instead of guessing."
4. **Ledger** — accounts, periods, journals. "Your books as they already are, in Xero or QuickBooks, rather than a second copy we keep over here."
5. **Learning** — treatments you confirm and corrections you make, accumulating month by month. "Your company's judgement, not a model trained on everybody else's."

**Use this vocabulary tomorrow.** If your demo maps to these five layers and shows one of them *refusing*, you are speaking the host's language back to them.

### Who it is for

Four personas, named on the site: the **finance lead** (controller, sole finance hire), the **founder** (wants the answer, not the working), the **external accountant** (signing off work they did not do), and the **fractional CFO** (five clients, one of them). The fractional CFO is the commercially sharpest wedge: they carry context between clients and their clients' data stays put.

### Connected sources

Xero, QuickBooks, Salt Edge, Stripe, Gmail, Outlook, Google Drive, SharePoint, Slack, Notion, **Granola** (meeting notes). That list is unusually broad for a company this young, and it tells you what they think the evidence problem is: the invoice is in the inbox, the decision is in Slack, and the contract terms were said out loud on a call.

### What has changed (product history, useful for reading the brief)

| When | What | Evidence |
|---|---|---|
| ~May 2026 | **ALFRD Checks** — a *diagnostic* layer: upload a client export, get a findings report. 185 calculations, "trained on 18 years of fCFO experience across dozens of companies up to Series C". Aimed at fractional CFOs and CAS firms before onboarding a client | LinkedIn company post, 13 May 2026 (archived in search index); `alfrdhq.com/beta` still live: "One upload. Ten checks." |
| Nov 2026 | Website rewritten around **ledger-connected journal drafting**, evidence chain, human approval. Privacy notice and terms updated **19 November 2026** | alfrdhq.com, privacy/terms timestamps |
| Dec 2026 | **ALFRD 100** — invite-only beta for the first 100 finance teams; "founding-member cards" given as prizes on 11 Dec | `site.md`, finance-leaders event page |

So the company moved from *"tell you what is wrong with your data"* to *"write the entry, with the evidence, and stop when it cannot".* The hackathon brief sits on top of the second version. If you build a diagnostics dashboard tomorrow, you are building last year's product.

### Security and data posture (worth knowing, and a good demo detail)

- Application and database hosted on **AWS London**; product files and backups on **Cloudflare storage in the EU**; product analytics **PostHog Cloud EU** (Frankfurt).
- **AI processing goes to Anthropic** and "may take place in the United States". So: Claude under the hood, not their own model.
- **HMRC Check a UK VAT number API v2** for supplier due diligence, with application credentials, no customer HMRC login. They are explicit that it "does not submit a VAT return".
- Website: Vercel + Cloudflare + Cloudflare Turnstile + Umami analytics; demo requests stored in **Supabase** (UK, encrypted); newsletter via **Resend**.
- They publish a `security.txt` and invite vulnerability reports. Human approves every entry before it posts. Data export and a 30-day export window on workspace closure.

**Read:** the stack is unremarkable and modern (Next.js/Vercel, Supabase, PostHog, Resend, Anthropic, AWS London). The interesting part is what it says about their ambitions — HMRC API access and a five-layer ontology are not weekend-project moves.

---

## 5. Positioning and the competitive hole

ALFRD's own framing of the gap, from their company page, is a conversation with practitioners rather than a market map:

- A partner in a 60-person firm, on Xero since 2009, told them the gap is "real and close to unserved" and that "in sixteen years nobody had ever asked him for a second ledger."
- An FCCA and fractional CFO pushed back hardest: she had already automated the easy half with general-purpose tools and **deliberately stopped where sensitive data began**. Her argument: "the half a capable person can assemble alone is not the half worth paying for."

That second note is the strategic constraint on your hackathon build. **The easy half is already automated by anyone with Claude and a CSV.** The valuable half is the part that touches sensitive data, needs an audit trail, and has to be right.

Against the funded cohort (see `07-prior-art-and-gaps.md`): Numeric and Campfire want to *be* the ledger; Basis and Fieldguide sell to accounting firms; Truewind and Mesh are US bookkeeping-shaped; Pennylane is France-first; Sage Copilot is an assistant inside one ledger. **Nobody sells evidence-per-entry to a UK SME sitting on Xero.** That is ALFRD's claim, and it is defensible enough that a judge will test whether you understand it.

---

## 6. Latest activity (as of 4 December 2026)

- **2 Dec:** Sammi posts that the hackathon has **350 registrations**, a **£35k prize pool**, and lists partners including Cognition, Solana, Superteam UK, ElevenLabs, n8n, Google, Hey Frank! and Kickstart Global. Same post still describes **three tracks** (finance ops / markets & trading / payments) — the two-track version on Luma is newer.
- **2 Dec:** The Hack Collective announces the Best Overall prize as "a guaranteed Kickstart fellowship interview" for the whole team.
- **1 Dec & 3 Dec:** organiser blasts chasing the confirmation form and reminding attendees to bring photo ID.
- **Nov 2026:** privacy and terms updated (19 Nov); careers page live with two roles; site rewritten around journal drafting.
- **11 Dec:** the second event, **"From Spreadsheets to Agents: A Finance Leaders' Hackathon"**, with Airwallex, SeedLegals and FINTECH Circle, a panel with Francesca Richards (Head of Finance Technology, Chanel), Anthony Rose (CEO, SeedLegals) and Airwallex, plus "Cognition credits to keep building with Devin" and priority access to ALFRD 100. That event is the real commercial prize behind tomorrow: the winners present to CFOs there.
- **No press coverage found.** No TechCrunch, Sifted, UKTN or Finextra mention. No funding announcement. No podcast appearance by Sammi found (searched 4 Dec 2026). The company's entire public voice is its website, its LinkedIn and this hackathon.

---

## 7. Honest read: strengths and soft spots

**Strengths**

- A genuinely differentiated thesis, stated in better prose than most funded competitors manage: *the ledger stays the system of record, the evidence stays attached, the human approves.*
- The five-layer ontology is a real product architecture, not a wrapper. Encoding "treatment" and "refusal" is hard and they know it.
- A founding engineer who has won this exact circuit nine times, with an accounting product.
- Distribution instinct: they are buying attention with hackathons and a CFO event rather than ads, and the prizes are access to their own funnel.
- UK-specific compliance surface (HMRC VAT API, UK GAAP, Xero/QuickBooks) that US competitors treat as an afterthought.

**Soft spots — worth knowing so you do not accidentally pitch into them or repeat them on stage**

- **Solo shareholder, non-technical CEO, still recruiting a CTO and a CPA co-founder.** Execution risk is the main risk. The product is nine months old with no named customers.
- **The story has moved twice in nine months** (Checks → ledger drafting → ALFRD 100). That is normal for a pre-seed, but it means the "data on the day" may be shaped around whichever version they are selling this week.
- **They are competing with companies that have $100M+ and, in Basis's case, 40% of the top 100 US accounting firms.** Their answer is the UK SME niche and the evidence chain. A judge from McKinsey will know this.
- **"Superintelligence for finance" oversells a product whose best feature is refusing to guess.** The gap between the headline and the substance is the most obvious thing to probe in a Q&A — and the most obvious thing not to repeat back to them.

---

## 8. What to say to them

- To **Sammi**: ask about the fractional CFO wedge and the ALFRD 100 cohort. He is selling access to 100 finance teams; anything that helps him serve them is a build bounty candidate worth up to $1,000.
- To **Darshan**: ask what he learned at Ylookup x Encode about judging accounting software. He will tell you more in three minutes than the brief does.
- To **Istiaq**: he is a Westminster CS student who won three hackathons and now works there. He is the most direct proof that the prize ladder is real.
- Do not open with "we replace the accountant." Their whole positioning is the opposite, and the room is full of accountants.
