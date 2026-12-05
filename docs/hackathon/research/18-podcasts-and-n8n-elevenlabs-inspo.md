# Podcasts, and n8n + ElevenLabs in finance

Researched 4 December 2026, the night before the ALFRD x Cognition hackathon.

**Three findings up front:**

1. **No judge names are published.** The Luma page, the ALFRD event page and ALFRD's LinkedIn all still say "judges from McKinsey, Wise, Kickstart, Solana and Meta". Nothing naming a person. So the useful version of "what did the judges say" is *what their employers publish*, which is listed below.
2. **ElevenLabs and n8n are the two side-challenge sponsors**, and both are cheap prizes: 3 months of ElevenLabs Scale each ($897) and a year of n8n Cloud Pro each ($600). One build can enter both, because n8n publishes an ElevenLabs integration.
3. **The discourse is thin; the vendor case studies are rich.** Reddit and Hacker News have almost nothing on n8n + ElevenLabs in finance. ElevenLabs' own customer stories have the numbers, and that is where the demo ideas are.

---

## 1. Sponsor podcasts

### ElevenLabs — Mati Staniszewski (CEO)

| Episode | When | Length | Why it is worth the time |
|---|---|---|---|
| **[Cheeky Pint #32](https://cheekypint.transistor.fm/32/transcript)** (Stripe, John Collison) | 14 Apr 2026 | 60 min, **full transcript** | The most technical of the set: how an audio model works, cascaded pipelines versus fused real-time models, latency, and where voice agents actually hold up. Read the transcript rather than listening; it is searchable and fast. |
| **[David Senra](https://www.davidsenra.com/episode/mati-staniszewski)** | 9 Sep 2026 | 71 min | The company-building one. Palantir-inspired operating model: small autonomous teams, forward-deployed engineers who sit with customers and feed back into the product. Explains why ElevenLabs ships vertical case studies at all. |
| **[20VC](https://www.youtube.com/watch?v=whVdDLtkiKs)** | 2025 | 82 min | Origin story, the dubbing-in-Poland insight, turning down acquisitions. Least relevant to tomorrow. |
| **[WTF Online, Nikhil Kamath](https://www.youtube.com/watch?v=ef3D5Ak1HP4)** | 2026 | 60 min | "The $11B bet that voice will replace everything." Consumer-facing framing, useful for how to talk about voice to a non-technical judge. |
| **[CS 153, Anjney Midha](https://www.buzzsprout.com/2609240/episodes/18992201-mati-staniszewski-from-elevenlabs-on-the-future-of-voice-systems)** | 2026 | 66 min, transcript | Growth to $430M revenue, ~450 people, pricing from customer value. The numbers are the useful part. |
| **[Silicon Valley Girl](https://marinamogilko.co/episode/EUrkIpq838c)** | 4 Oct 2025 | 44 min | The commercial playbook: **ElevenLabs runs its own voice agent to qualify and convert leads straight to its business tier.** Also the "sell voice-agent setup to local businesses" thesis. |
| **[Top Of The Ops EP02](https://www.youtube.com/watch?v=bC7Mya-xBCA)** | 2026 | 35 min | Alejandra Otero, Chief of Staff. Operational detail, not vision. |

### n8n — Jan Oberhauser (CEO)

| Episode | When | Length | Why it is worth the time |
|---|---|---|---|
| **[Dev Interrupted (LinearB)](https://devinterrupted.buzzsprout.com/1422892/episodes/20172942-deterministic-logic-and-humans-belong-in-your-ai-stack-n8n-s-jan-oberhauser)** | 24 Nov 2026 | 36 min | **The single most useful episode for tomorrow.** His argument: not every step needs a model; mix deterministic logic with AI; keep a human on decisions that are high risk or cannot be reversed, and that person does not have to stay there forever. That is a design brief for any finance agent. |
| **[The Product Podcast (Product School)](https://theproductpodcast.buzzsprout.com/90361/episodes/19566905-how-to-know-your-ai-feature-actually-works-n8n-s-founder-s-metric-jan-oberhauser)** | 29 Jul 2026 | 46 min | "How to know your AI feature actually works." Guardrails as a procurement accelerant, chaining agents so one's output is the next's input, why "sprinkling AI on top" kills products. Live build of a personal agent. |
| **[Accel Spotlight On, S3 E19](https://www.accel.com/podcast-episodes/bonus-n8ns-jan-oberhauser-on-building-the-excel-of-ai)** | 2026 | ~30 min | "The Excel of AI." Why the people with the problem should build the automation, not a central team. |
| **[Product Growth Podcast](https://pod.wave.co/podcast/product-growth-podcast/n8n-ceo-why-we-arent-dead-how-to-build-great-ai-products-and-what-i-look-for-in-an-ai-pm)** | 5 Oct 2026 | ~45 min | $100M ARR, 1.5M users. The shift from personal automations to business-critical workflows. |
| **[Sequoia Training Data](https://sequoiacap.com/podcast/training-data-jan-oberhauser)** | 26 Aug 2025 | ~40 min | "Connect everything to anything", fair-code, avoiding vendor lock-in. Background only. |

### The judges' employers, since the judges are unnamed

**McKinsey** (three episodes, all with named partners, all 2026):

- **[Move first or fall behind: how AI is rewriting the rules of banking](https://www.mckinsey.com/industries/financial-services/our-insights/move-first-or-fall-behind-how-ai-is-rewriting-the-rules-of-banking)** — The McKinsey Podcast, 28 May 2026, with Ido Segev. The number to know: their scenario has **20 to 30 agents per bank employee** and a **25% reduction in overall bank cost**, most of it from the middle and back office. Also: your own data and context is the only defensible multiplier over agents "you can buy off the street".
- **[The paradigm shift: how agentic AI is redefining banking operations](https://www.mckinsey.com/capabilities/operations/our-insights/the-paradigm-shift-how-agentic-ai-is-redefining-banking-operations)** — McKinsey Talks Operations, 27 Feb 2026. Names **"pilot purgatory"**, and draws the line that matters: agentic AI is for "analysis and tasks that are less structured, more personalised, and that effectively **happen only once**." A one-off anomaly is exactly that.
- **[Trust in the age of agents](https://mckinsey.com/capabilities/risk-and-resilience/our-insights/trust-in-the-age-of-agents)** — The McKinsey Podcast, 5 Mar 2026. Governance, accountability, where a human must stay.

**Solana** — covered in `06-podcasts-and-interviews.md` (The Peel, CoinDesk Spotlight, Lightspeed, Bankless).

**Cognition** — covered in `06-podcasts-and-interviews.md` (No Priors, 20VC, Every, Latent Space, TBPN).

**Wise, Kickstart, Meta** — **not verified.** I could not find a founder or AI podcast episode for these three in the time available, and I would rather leave the gap than guess. Wise's public voice is its product and engineering blog; Kickstart's is its fellowship content.

### The fireside pair
Enzo (HawkFi) — The Index Podcast, 22 Oct 2026, "How to Earn Yield 24/7 on Solana". Erica Katsambis (Hey Frank!) — panel at FinTech Connect, 1–2 Dec 2026, "Can Financial Brands Still Feel Human with the Proliferation of AI Tools?". Neither has a solo podcast episode I could verify. Detail in `06-podcasts-and-interviews.md`.

---

## 2. n8n + ElevenLabs in finance: what is actually being built

### The case studies (this is the real inspo)

All ElevenLabs, all with numbers, all financial services:

| Customer | What the agent does | Result |
|---|---|---|
| **[Valiant Finance](https://elevenlabs.io/blog/valiant-finance)** (Jul 2026) | "Sophia", an out-of-hours voice agent for SME lenders. Opens the customer's file and books a broker callback. Wired through Genesys, Zapier, Salesforce. | **29% of all after-hours calls** handled; **$1.5M in commercial loan intent** identified. |
| **[Razorpay](https://elevenlabs.io/blog/razorpay)** (Apr 2026) | Outbound agents in Hinglish for churn recovery, feature adoption, incident management. | **35,000+ calls**, **~28% connection rate**, on par with human call centres. First campaign live with no dedicated engineering. |
| **[Revolut](https://elevenlabs.io/blog/revolut)** (Jan 2026) | Support agent that switches language mid-call, reads live customer data, handles disputes and chargebacks end to end. | **99.7% success** on support calls, **31+ languages**, 8x faster resolution. |
| **[Klarna](https://elevenlabs.io/blog/klarna)** (Feb 2026) | First line of phone support for 35M US customers. | **10x faster resolution.** |
| **[Funding Societies](https://www.elevenlabs.io/blog/funding-societies)** (Jun 2025) | SME lending outreach, then **payment reminders, collections and post-loan engagement**. Includes voicemail detection via silence heuristics, routing to a human. | Scaled first contact without adding headcount. |
| **[Customers Bank](https://elevenlabs.io/blog/customers-bank-partnership)** (Apr 2026) | 24/7 voice and chat support, onboarding agent, real-time coaching for contact-centre staff. | Every agent built with **human escalation paths**. |
| **[Tobica, via Black Dog Labs](https://blackdoglabs.co/case-studies/tobica)** (Sep 2026) | ElevenLabs agents on Twilio **phone leads to confirm contact details before handoff to a financial adviser**. Prompts tested with PromptFoo. | Cleaner data, human gets a verified handoff. |
| **[Better](https://elevenlabs.io/financial-services)** (mortgage) | End-to-end mortgage calls, 100K+ per month. | **41% lower cost to originate.** |
| **Admiral** (insurance) | Settlement calls. | **5 minutes down to 2.5.** |

**Read the Tobica one twice.** It is the closest thing that exists to "who knows": an agent that phones someone to confirm a fact, then hands a clean record to a human. That is your product, already sold as a service by a small studio.

### X, where the practitioners are

- **[Ben Callow, 26 Nov 2026](https://x.com/ben_callow/status/2125862590198726931)** — a supplier invoice lands at 06:12; a Gmail filter labels it, n8n picks it up, sends the PDF to a model, and the useful work starts before anyone opens the inbox. The single best articulation of "automate the arrival, not the meeting".
- **[Borjan, 19 Nov 2026](https://x.com/borjanbuilds/status/2123308290507461062)** — someone built a **duplicate invoice checker** in n8n after a company was billed twice for a subscription and paid both; it took weeks of emails to get the money back. That is an anomaly register with a £ number attached.
- **[Genvice, 23 Jul 2026](https://x.com/Genvice_ai/status/2080160238117048808)** — an ex-bookkeeper asking how BAS agents, bookkeepers and tax agents actually use AI in their firms. The replies are the audience for your product.
- **[Joyingeth, 7 Nov 2026](https://x.com/Joyingeth/status/2119174835662106811)** — "a whole finance back office in 10 repos", n8n as the trigger layer. Useful architecture pattern, not a product idea.
- **[Jason Goldberg, 20 Nov 2026](https://x.com/betashop/status/2123893765727248440)** — "it's kind of wild how little attention agentic finance gets. I think it's the next arms race." Good framing sentence for a pitch.

### Reddit and Hacker News: honest verdict

- **Hacker News has nothing useful.** 442 stories mention ElevenLabs; the big ones are about the *model* (StyleTTS2 at 725 points, "ElevenLabs, TwelveLabs, ThirteenLabs" at 497) not about finance workflows. The n8n + ElevenLabs intersection is 15 stories, all Show HN side projects, none finance. Do not spend tomorrow's morning here.
- **Reddit** is mostly YouTube-automation content: r/n8n's top n8n + ElevenLabs posts are AI sleep-meditation channels and faceless YouTube factories. r/ElevenLabs is product announcements. The one useful thread shape is **["Built my own YouTube automation with human-in-the-loop since AI can't be trusted"](https://www.reddit.com/r/n8n/comments/1ri9047/built_my_own_youtube_automation_with/)** — same instinct as your approval gate, different domain.
- **n8n community forum and the n8n template library** are where finance workflows actually live, if you want a starting graph rather than inspiration.

### YouTube: the canonical build shape

The tutorials are almost all the same build, and that shape is worth knowing because judges will have seen it:

- [Build a Personal AI Voice Agent with ElevenLabs (n8n Tutorial)](https://www.youtube.com/watch?v=x5q02lmUhVM) — Brendan Jowett, 22 min.
- [Turn Your AI Agent Into a Voice Assistant in Minutes (n8n & ElevenLabs)](https://www.youtube.com/watch?v=qJRFu88HUio) — Nate Herk, 21 min. The most-watched version of this pattern.
- [I Built an AI Receptionist for Dentists in 1 Hour (n8n + ElevenLabs)](https://www.youtube.com/watch?v=rEFDJhMm4XQ) — 69 min. The vertical-agent business case.
- [Build Your First Finance Automation in Minutes With n8n](https://www.youtube.com/watch?v=UJfe6cy9Fxc) and [I Automated My Entire Finance Workflow With n8n](https://www.youtube.com/watch?v=xufCirSzOxQ) — Mike Dion, AI For Finance.
- [I Built a Bookkeeping Agent in 30 Minutes (n8n, no code)](https://www.youtube.com/watch?v=Hk0pqhw1AQs) — Motion, 34 min.
- Debt-collection demos, for the call choreography: [Fluid AI](https://www.youtube.com/watch?v=9G7BLejmbQU) (78s), [EXL](https://www.youtube.com/watch?v=JkD4L0rz1hY), [DROS](https://www.youtube.com/watch?v=7jRTeJGfls8).

---

## 3. Five patterns worth stealing

1. **Catch what nobody catches.** Valiant's agent exists because a call at 19:40 otherwise becomes a voicemail and dies. Your agent exists because the person who knows is not in the room. Same argument, different asset.
2. **Verify, then hand off.** Tobica's agents phone to confirm a detail and pass a clean record to a human. That is a live product doing your demo's middle beat.
3. **The escalation path is the feature, not the fallback.** Customers Bank advertises "a person is always one step away". Say that out loud in the demo; it is what makes a judge trust an agent with money.
4. **Deterministic where it must be, model where it must think.** Jan Oberhauser's line. In your build: n8n owns the triggers, the ledger writes and the timers; the model only drafts the question and reads the answer.
5. **The number is the story.** Every case study above leads with a percentage. Yours is 14 lines to 3, £86,240 to £5,800.

---

## 4. How to spend tonight (30 minutes, not three hours)

1. **12 min** — Jan Oberhauser on Dev Interrupted, the human-in-the-loop segment. It is the fastest way to sound like someone who has thought about risk.
2. **10 min** — skim the Cheeky Pint transcript for how Mati talks about latency and turn-taking. If you demo a call, you will be asked why it feels fast.
3. **8 min** — read the Valiant Finance case study. It is the closest analogue to "an agent that reaches a person and captures what they know".

Skip: Reddit, Hacker News, the 82-minute 20VC, and anything about making money with ElevenLabs.

---

## 5. Gaps I did not close

- **Judge names.** Not published as of 23:10 on 4 December. The keynote at 10:00 is where they surface; if a name appears, search it on YouTube and Spotify before 10:30.
- **Wise, Kickstart and Meta podcasts.** Not verified, so not claimed.
- **Erica Katsambis and Enzo solo episodes.** Not found.
- **Whether the n8n Cloud Pro prize requires the cloud product specifically** (it says Cloud Pro, so a self-hosted build may not qualify for that side challenge even if it uses n8n). Worth one question to the n8n mentor in the morning.
