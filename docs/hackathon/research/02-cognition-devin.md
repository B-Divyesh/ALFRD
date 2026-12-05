# Cognition / Devin — sponsor breakdown

Track sponsor for "Agents in the Middle", and the source of every attendee's credits. All facts captured 4 December 2026 from Cognition's own blog and docs, pricing pages, press coverage and podcast transcripts.

---

## 1. Why this sponsor changes the brief

Cognition is not a generic AI sponsor handing out API keys. They are the most valuable private AI-coding company in the world as of yesterday, and they have a very specific idea of what "good agent work" looks like: **an agent that owns an outcome and ends in a reviewed, merged artefact — not a chat window.**

They ran a finance hackathon themselves **seven days ago** (Oxford FinHack, 29 Nov). They have a published track record of what wins their prizes. And the prize tomorrow is Devin Max subscriptions, not cash — which tells you they are buying *habit*, not attention.

---

## 2. Company, in numbers

| Fact | Value | Source |
|---|---|---|
| Founders | **Scott Wu** (CEO), **Steven Hao**, **Walden Yan**; all IOI gold medallists; Russell Kaplan (President) joined Jan 2024 | cognition.com/about |
| Founded | Late 2023, emerged from stealth **12 March 2024** with Devin | cognition.ai/blog |
| HQ | San Francisco; London office opened **January 2026** | cognition.ai/blog/cognition-london |
| Valuation | **$78B**, round announced **3 December 2026** — one day before this brief | cognition.ai/blog/cognition-at-78b |
| Round history | $21M A (Mar 2024, $350M) → $175M B ($2B) → $400M C (Sep 2025, $10.2B) → $1B+ D (May 2026, $26B post) → $2B+ E (Sep 2026, $48B) → **$3B+ (Dec 2026, $78B)** | Cognition blog; TechCrunch; Reuters |
| Revenue | Crossed **$1B annualised** 25 Sep 2026; "over $1.4B" run-rate at the December round (company-reported) | cognition.ai/blog/1b-run-rate |
| Total raised | "over $3.5B" (company) | cognition.com/about |
| Acquisitions | **Windsurf** (Jul 2025, absorbed and renamed **Devin Desktop** in Jun 2026), Poke, TierZero, Dioxus, Corridor | Cognition blog |

**Why the $78B round matters tomorrow:** a Cognition employee in the room has just had a very good week. The company is in "prove the category" mode, and a finance hackathon in London is a marketing surface for their London office. They want demos that make Devin look like an engineer, not a autocomplete.

---

## 3. Product: what Devin actually is in December 2026

A cloud agent with its own VM, repo checkout, browser, shell and desktop. Reachable from Slack, Linear, Jira (Enterprise), GitHub, CLI, IDE, API, iMessage and now **Devin Bots**.

**2026 release timeline (the ones that matter for tomorrow):**

- **Feb 2026** — Devin 2.2: computer-use testing, self-verification, Review Autofix.
- **Mar 2026** — Devin can **manage Devins** (parallel sub-agents on isolated VMs) and **schedule Devins** (recurring sessions with state).
- **Apr 2026** — Devin CLI: start local, hand off to cloud.
- **Jun 2026** — **Devin Desktop** (Windsurf rebranded), ACP-compatible "Switzerland of AI".
- **Sep 2026** — **SWE-2** model; Nov — **SWE-2.1**.
- **17 Nov 2026** — **Devin Bots**: persistent agent with its own identity, memory, tools and permissions; spawns parallel sessions; reports only decisions needing a human via a "Needs You" inbox; reachable in Slack, iMessage or by phone.

There is no "Devin 3.0". The 2026 story is surfaces plus in-house models.

### Devin Bots — the newest thing, and the most useful framing for a finance agent

The pitch is exactly the shape of a finance ops agent: a persistent worker that owns an outcome, spawns parallel work, and only surfaces decisions a human must make. Company claims (their own numbers, treat as marketing): beta testers merge **4.5x more PRs per message**; one engineer went from ~50 PRs/week to ~1,900; an internal "Android Bot" shipped Devin's Android app in 44 days with 1,134 merged PRs.

If you want to delight the Cognition judge, **build the "Needs You" inbox for accounting** — a queue of the six entries the agent refused to book, each with one question and the £ impact of each answer. That is Devin Bots' interaction model applied to a ledger.

### Pricing and what your credit is worth

| Plan | Price | What it includes |
|---|---|---|
| Free | $0 | Light quota, limited models |
| Pro | $20/mo | Daily + weekly quota, all models, Devin Cloud, API, 2 concurrent free-mode sessions |
| **Max** | **$200/mo** | Weekly quota, **no daily cap**, **Devin Bots access**, 4 concurrent free-mode sessions |
| Teams | $80/mo flat (up to 100 people) | Shared credits, Bots, multiplayer, SSO |
| Enterprise | Custom | ACUs per order form, VPC |

- **Max is a quota upgrade, not a feature tier.** The $200 buys a bigger weekly allowance and removes the daily cap; everything else is Pro.
- **Cognition does not publish quota sizes.** ACUs exist only on Enterprise. Third-party estimates: ~$2.25 per ACU ≈ 15 minutes of active work, with real consumption 2–3x vendor estimates, and **failed tasks still billed** (UNVERIFIED).
- **Sessions sleep after 5 minutes idle and do not bill while sleeping.** Windows sessions cost ~9% more than Linux.
- **Practical consequence for tomorrow:** your month of Devin Max is a *quota*, not unlimited compute. Split work into short, well-scoped parallel sessions rather than one long one. If you run out, you cannot buy more on the day.

### API

Current is **v3**, split into Organization (`api.devin.ai/v3/organizations/*`) and Enterprise scopes. Service-user keys with a `cog_` prefix. `create_as_user_id` lets you attribute a session to a human. **ACP WebSocket** at `wss://api.devin.ai/acp/live` for real-time bidirectional streaming. v1/v2 deprecated but live.

If your demo involves "an agent that books entries", the honest architecture is your own agent calling Claude (ALFRD already uses Anthropic) with Devin doing the engineering around it — not Devin deciding accounting treatment.

---

## 4. Honest assessment: where Devin wins and where it fails

You will be judged by people who know this. Do not oversell Devin in the room.

**The launch number, correctly stated.** 13.86% on SWE-bench, unassisted, on a random 25% subset, 45-minute cap, against a 1.96% baseline. Inverting it: **Devin failed ~86% of its tasks at launch.** Within weeks, open-source agents had matched it.

**The independent test that defines the sceptical case.** Answer.AI ran Devin on 20 real tasks over a month: **3 satisfactory, 3 inconclusive, 14 outright failures.** The failure mode matters more than the number — tasks that looked like hours took days, and Devin burrowed into dead ends rather than declaring itself blocked.

**2026 reality check.** On Cognition's own FrontierCode 2.0 leaderboard, their best model scores **41.3%**, ranked **9th**, behind Claude and Gemini variants. Independent replication found leading models still fail more than 40% of the time on FrontierCode 1.1.

**Where it genuinely wins:**
- Well-scoped, high-volume, verifiable work: migrations, framework upgrades, dependency bumps, test generation, vulnerability remediation.
- Data analysis and DevOps/environment setup — Scott Wu named both as early surprises.
- Parallelism: hundreds of concurrent agents coordinated across a codebase (Itaú's COBOL refactor, 20 field variations, zero production errors).
- Long-running async work nobody needs to watch.

**Where it fails:**
- **Ambiguity.** Wu's own line: Devin "is very much not the one who is going to be deciding what to do."
- **Knowing when to stop.** It pursues dead ends rather than declaring itself blocked.
- **Code quality at scale without review.** Walden Yan: fully auto-merged vibe coding holds up for "about two weeks" before duplication makes the codebase unworkable.
- **Cost predictability.** Opaque quotas; failed tasks billed.

**One-line verdict:** a very good supervised agent for high-volume, verifiable engineering work, and a poor autonomous decision-maker. It rewards people who can write a precise spec and review a diff.

**The irony worth noticing:** Devin's weakness — not knowing when to stop — is precisely the behaviour ALFRD's product is built to prevent in accounting. A demo that shows *your agent refusing to proceed* is both good accounting and good Devin practice. Say that out loud in the Q&A and you will sound like you understand both sponsors.

---

## 5. Every Cognition hackathon, and what won

### Cognition-run

**Unleashed Hackathon — 4–5 May 2024, San Francisco.** Their first Devin hackathon, with Mercor and Etched, 24h early access. Notable builds: **d3n** (orchestration framework spawning a fleet of Devin instances), **DevSim** (2nd — a MuJoCo simulation environment for Devin), **Devin @ Home** (lets Devin operate on your local machine). One team had Devin launch its own Solana token. Pattern: **Devin as a component in a larger system.**

**Applied AI Hackathon — 10 Aug 2025, San Francisco.** 12 hours, **$100,000 in prizes**, "build something that shouldn't exist yet". Judges included **Andrej Karpathy** and **swyx**. Winners:
1. **Overeasy** — a security agent that scans vibe-coded apps for vulnerabilities so non-engineers can tell if what they shipped is safe.
2. **Intuitive**.
3. **Voice of the People**.

**Devin Hackathon Budapest — 19 Sep 2026.** One day, 5 hours, ~82 participants, ~7 projects. Winners not published.

**Devin Oxford FinHack — 29 November 2026 (one week before your event).** Cognition-organised with Oxford Edge, ~84–87 attendees, teams of 2–4, **no coding experience required**. Stated challenge areas, verbatim: *"AI-powered financial agents, investment platforms and trading tools to digital banking, payments, lending and personal finance."* BuilderBase split these into **Financial agents / Trading & markets / Digital banking / Payments and lending / Personal finance**. Judging: 10 (later 5) finalists, 5-minute pitches, **Devin credits as prizes, no cash**. Winners not published.

**ALFRD Hackathon — 5 December 2026.** Tomorrow. Briefs unpublished until the 10:00 keynote.

### Cognition-sponsored (a prize track, not the host)

| Event | Date | Cognition's role | Winner |
|---|---|---|---|
| Inference-Time Compute Hackathon | Feb–Mar 2025, SF | Co-host, $60K prizes | UNVERIFIED |
| AI Agent & Infra Hackathon | Aug 2025, NYC | "Best Agent Hack, sponsored by Cognition" — any agent or MCP client/server | UNVERIFIED |
| Inference-Time Compute 2026 | Jun 2026, SF | "Agents (Cognition)" track, $10,000 | UNVERIFIED |
| **AppBuildersPH Devin Hackathon** | Oct 2026, Manila | Devin Award, "Strong use of Devin" | **GetcKo** (team Cuekoo) — demo + code public. Grand champion: **Guhit**, a solo build turning a child's drawing into an interactive character, fully on-device |
| **H x 42AI Hackathon** | Nov 2026, Paris | Cognition prize | **Player Two** — a QA tester that plays Doom from pixels; when it finds a bug, **Devin writes the fix**. Took 3rd overall |
| Collabute x TheBlock | Aug 2026, Dubai | Tech partner; teams must meaningfully integrate Devin | UNVERIFIED |
| LA Hacks AI Hackathon 2026 | 2026, UCLA | "Cognition — Best Use of Devin" prize | UNVERIFIED |
| **HackMIT 2026** | Sep 2026 | **"Best Use of Devin"** | **TrueUp** — "E2E Accrual Agent for CFOs" (see below) |

**TrueUp is the most important precedent in this entire folder.** It won Cognition's prize at HackMIT 2026 for an accrual agent that:
- handles four obligation types (fixed recurring, fixed one-time, dynamic recurring, dynamic one-time);
- **checks AP for an existing invoice to prevent duplicate accrual**;
- gathers evidence per obligation type and identifies missing or conflicting evidence;
- sends **targeted** outreach ("how many laptops arrived before month-end?");
- applies configurable materiality and approval policy;
- compares the accrual to the eventual invoice and proposes a **replay-tested rule improvement** for controller approval;
- demoed a PO for 25 laptops at $40k where only 20 arrived → accrued **$32,000, not $40,000**.

That is the bar. A Cognition judge has already seen a student build the accrual agent you might be planning. Build the next thing, or build a different process to the same standard.

### The five patterns across every Cognition win

1. **Devin as a component, not the product.** d3n, DevSim, Player Two, Devin @ Home all extend Devin's reach.
2. **A real, named problem with a verdict you can watch.** Overeasy answers "can a non-engineer tell if their app is safe?" — not "here is a security platform".
3. **Domain adjacency beats generic tooling.** Every themed event produced a domain-specific winner.
4. **Two-person teams dominate.** Overeasy (2), Intuitive (2), Voice of the People (2). One coder, one generalist.
5. **"Does it work in the room" beats architecture.** Every Cognition event is demo-first with live Q&A.

---

## 6. Podcasts: how Scott Wu talks about agent work

Full quotes and links in `06-podcasts-and-interviews.md`. The distilled version:

- **No Priors (May 2024):** *"Devin is very much not the one who is going to be deciding what to do."* And: *"The hottest new programming language is English"* — but the fundamentals still matter.
- **20VC (Jul 2025):** *"Everything you do is going to be about deciding what is the solution you are going to build… that's going to be the most important skill."*
- **Every / AI & I (Oct 2025):** on the workflow he wants built — *"you want to be able to go from sync to async, to sync to async"*: spec and decisions synchronous, implementation async, review synchronous again.
- **Latent Space with Walden Yan (May 2026):** the thing most agent builders get wrong is *"how do you manage what's actually on the box?"* — repo state, stale dependencies, credentials.
- **Fortune (Nov 2026):** *"Self-driving software is, I think, the direction that it's going."*

**Five tests Cognition applies to agent work**, inferred across all of the above:
1. Does it end in a merged PR, not a chat?
2. Is the spec precise? Ambition without specification is the failure mode they name most.
3. Does it hold up after week two?
4. Does it work on the box — environment, dependencies, credentials, testing?
5. Is the human doing judgement, not labour?

---

## 7. Who has built with Devin in fintech (and the one gap)

All Cognition case studies; treat the outcome numbers as vendor-reported.

- **Citi** — deployed across 14,000 engineers; 30% reduction in tech vendor spend, ROI >20x, cited in Citi's Q3 2026 earnings call.
- **Goldman Sachs** — piloting Devin as its "first autonomous coder" for migrations and routine developer tasks.
- **Itaú Unibanco** — 59 services migrated .NET→Java 6x faster at 5x lower cost; 800 SQL Server objects 5x faster; ~70% of vulnerabilities auto-remediated.
- **Nubank** — multi-million-line ETL monolith refactor: 12x engineering-hours efficiency, 20x cost savings.
- **EBANX** (cross-border payments) — **92% of merged PRs authored by Devin**; a six-week workstream done in 12 hours.
- **Común** (remittances) — backend PRs 50→170/week; Devin's share 18%→82%.
- **Ramp** — tens of thousands of engineering hours of tech debt removed.
- **Fiserv** — strategic partnership (May 2026) to modernise core banking.
- **Basis** (AI agents for accounting firms, used by 40%+ of the top 100 US firms) — its engineering team uses Devin for long-running tasks; co-founder Mitchell Troyanovsky: *"It's by far the best infrastructure for cloud agents… Devin is able to fully run stuff end-to-end, test stuff end-to-end."*

**The gap:** there is **no documented case of a chartered accountancy or audit practice using Devin for audit work itself.** The accounting evidence is accounting-*software* companies and banks' finance-adjacent engineering. If you claim "Devin does audit", you are on your own.

---

## 8. What this means for tomorrow

- **Use Devin visibly, but for the right work.** Scaffolding, auth, CRUD, integration glue, test generation, data parsing. Not for deciding treatment.
- **Write the spec before you prompt.** A one-paragraph spec per session, with acceptance criteria, is the single highest-leverage thing you can do in the first 30 minutes.
- **Give it the box.** A repo with a working dev environment, seeded data and a test suite is what makes Devin look good. Walden Yan's point about "what's actually on the box" is the difference between a 20-minute task and a 2-hour one.
- **Parallelise.** Devin Max gives 4 concurrent free-mode sessions. Run the frontend, the parser and the tests at once.
- **Say the words "Needs You"** when you show the refusal queue. It is their newest product and their favourite idea.
