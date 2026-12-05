# Solana and Superteam UK — track sponsor brief

For the **"Money That Moves"** track: payments and stablecoins on Solana, built on devnet with test funds, with Superteam UK mentors on the floor. Captured 4 December 2026.

---

## 1. What the track is actually asking for

The Luma copy: *"Solana: Money That Moves. Payments and stablecoins on Solana. You'll build on devnet with test funds, so no real money moves. Superteam UK mentors help you set up a wallet and get test SOL and USDC."*

Prizes are small — **$500 / $300 / $200 in stablecoins**, paid to a Solana wallet. That is a deliberate signal: this track is a **funnel into the Superteam ecosystem**, not a payday. The reward that matters is the mentor relationship, and the fact that the Solana Foundation's UK arm will know your name.

**The one thing to understand before you pick this track:** the Solana Foundation's 2026 thesis is **distribution and settlement**, not "another DeFi primitive". Lily Liu's September op-ed is the canonical text: *"The internet capital market it produces will become the largest capital market."* Underneath that, four concrete bets: payments as a first-class org function (they appointed a GM of Payments in September), **agent payments via x402** (Solana processed 76% of all x402 transactions in the four weeks to late September, per Foundation figures), tokenized funds and equities, and privacy/confidential compute.

A novel AMM loses. An agent that pays for something, or a rail that moves money for real users at a visibly lower fee, is on-narrative.

---

## 2. The ecosystem in numbers (late 2026)

Definitions disagree; use ranges, never a single figure as fact.

| Metric | Figure | As of |
|---|---|---|
| Non-vote TPS | ~1,790 average (Q3), up from 1,250 in Q2 | Q3 2026, Messari |
| Slot time | 200 ms target, live 9 Oct 2026 (down from 400 ms) | Oct 2026 |
| Finality | ~150 ms target; **Alpenglow live on mainnet 21 Oct 2026** | Oct 2026 |
| Stablecoin supply | **~$13B (DefiLlama) to ~$17.5B (issuer-basis)** — say "~$13–17B depending on methodology" | Sep–Dec 2026 |
| Stablecoin *payment* volume | **$7.5B/month, ~10% share** (Tron 65%) — the strictest definition and the one a fintech judge trusts | Sep 2026, Allium |
| RWA value | $5B record; $1.22B tokenized equities | Oct–Nov 2026 |
| App revenue | $85M in November | Nov 2026 |
| Breakpoint London | 6,000+ attendees, 250 institutions, Olympia, 15–17 Nov 2026 | Nov 2026 |

**Protocol changes that break things for builders:**
- **Alpenglow** replaced TowerBFT. Vote transactions no longer appear in blocks, and "confirmed" and "finalized" now describe the same state. If your code counts transactions or assumes one block per slot, it will misbehave.
- **Firedancer** mainnet-ready release v26.10.2 (Oct 2026). Mainnet 1.0 announced at Breakpoint: Agave (Rust) and Firedancer (C) both live as independent clients.

**The 2026 payments timeline worth knowing** (all from Solana's own monthly roundups): Zelle demonstrated a $1.25M confidential transfer of ZelleUSD on Solana; Samsung Wallet's stablecoin account went live across ~82M Galaxy devices; **Stripe Global Payouts added Solana** for USDC payouts to 160+ markets; **Visa + Anchorage added Western Union's USDPT** as a native settlement asset; Solflare × MoneyGram ramps in 170+ countries; J.P. Morgan brought tokenized money market funds to Solana; DTCC will connect its Tokenization Service in H2 2027.

**Two things people will say that are not true:** Shopify × Solana in 2026 (the story is from 2024 via Helio) and a PayPal-native Solana announcement in 2026 (PYUSD is live on Solana at ~$700M, but there is no 2026 integration headline). Don't repeat either on stage.

---

## 3. Colosseum: what a Solana hackathon rewards, and who won

Colosseum runs two hackathons a year plus a perpetual "Eternal" track. Winners get non-dilutive prizes; selected teams get **$250,000** and a 12-week SF accelerator.

| Edition | Dates | Tracks | Grand Champion |
|---|---|---|---|
| **Radar** | Sep–Oct 2024 | DePIN, DeFi, DAOs, **Payments**, Consumer, Gaming, Infra | **Reflect** ($50k) |
| **Breakout** | to Jul 2025 | Consumer, DeFi, **AI**, Infra, Gaming, **Stablecoins**, DePIN | **TapeDrive** ($50k) |
| **Cypherpunk** | to Dec 2025 | Consumer, DeFi, Infra, **RWA**, **Stablecoin**, Undefined | **Unruggable** ($30k) |
| **Frontier** | Apr–May 2026 | No tracks — single pool, **2,857 projects** | **CrowdBrain** ($30k) |
| **Crypto World's Fair** | Sep–Oct 2026 | Tracks are chains, not verticals; Solana track = $100k across top 10 | Announced ~5 Dec 2026 |

### Payments winners (Radar 2024 — the only dedicated Payments track ever run)

1st **FXSwap** — protocol for efficient swaps between **forex and stablecoins**. 2nd **Hylo** — dual-token stablecoin backed by LSTs (later a real product). 3rd **Split Finance** — "buy now, pay never". 4th **Ribh Finance** — payments and inventory restocking for SMEs. 5th **Quartz** — tax-efficient offramp.

### Stablecoin winners (Cypherpunk 2025 — the strongest signal)

1st **MCPay** — open payment infrastructure connecting **MCP and x402** (agent payments, a year before the Foundation made x402 a flagship). 2nd **Credible** — remittance rails to India, later >$1B settled. 3rd **Cloak** — private payments OS. 4th **Mercantill** — **enterprise banking infrastructure for AI agents**. 5th **Sp3nd** — stablecoin payments for Amazon.

### AI-agent winners

- Breakout 2025 AI track: 1st **Latinum** — "payment middleware that enables MCP builders to get paid".
- Frontier 2026: **Flovia** (analytics for machine-paid APIs), **Clawpump** (agentic finance), **Sudont** (agent security), **Peaks** (agent-run portfolios).

### Judging criteria (published, verbatim from the World's Fair rules)

> (a) **Functionality**: how well does it work, what is the quality of the code? (b) **Potential Impact**: how big is the addressable market, what is the impact on the broader ecosystem? (c) **Novelty**. (d) **UX**: how well does it use blockchain to create great UX for downstream users? (e) **Open-source**: is it open source, how well does it compose? (f) **Business Plan**: is there a viable business, can this team execute?

Colosseum's standing FAQ adds: **founder + market fit**, **insight**, **product + execution**. And a process detail that changes how you build: **the pitch video is usually the first item judges review and can determine shortlisting**, under 3 minutes, with a separate 2–3 minute technical demo.

**Pattern across five editions:** the winners that became companies were **narrow rails with a named corridor or counterparty** — FXSwap (forex↔stablecoin), Credible (India), CargoBill (supply chain), DashX (cross-border), KinnectFi (Philippine diaspora). Unruggable is the counter-example: it competed in **four** hackathons before winning the grand prize.

---

## 4. Superteam UK

**Who runs it:** **Stephen "Cap" Newnham** (`@CapinUK`), founder/lead since June 2023, previously growth/marketing at Zebu Digital, and a Solana hackathon winner himself. He sits on **Colosseum judging panels** (listed as a judge for Frontier 2026). Named team around him on LinkedIn: JB Benjamin, Emma Bevan, Krisztian Lukacs, Abhishek Tripathi (UNVERIFIED whether all current).

**What they claim:** $40M+ raised by founders, 200+ startups supported, $530K+ in bounties and grants, 7+ co-working hubs (Glasgow, Newcastle, Manchester, Birmingham, Oxford, London, Exeter). Hub: Somerset House, London.

**Their past UK events, with winners where published:**

| Event | Date | Result |
|---|---|---|
| Hyperdrive (global) | Nov 2023 | 6 track winners and the Grand Champion were all UK teams |
| AI3 Hackathon (× NFT.SOHO) | 23 Mar 2025 | One day, 3 tracks, $5K prizes |
| UK Demo Day | 17 May 2025 | $20K; 1st Unruggable, 2nd PrimeSkillX, 3rd HomeHarvest |
| App Szn | 14–15 Jun 2025 | 24-hour mobile build, 17 teams |
| Colosseum Breakout | Jul 2025 | 11 UK wins and honourable mentions |
| Colosseum Cypherpunk | Dec 2025 | Grand prize (Unruggable) + 1st Infrastructure (Seer) |
| Imperial AI Agent Hackathon ("Build the Agent Economy", "agents that earn") | Jun–Jul 2026 | 65 submissions; 1st Oliver Stevenson ($3,000) |
| Cambridge vs Oxford AI Hackathon | 25 Oct 2026 | $2,000; Build + Policy tracks; Cambridge won; open to non-technical students |

**What they reward, inferred from their portfolio:** Agant (regulated GBP stablecoin infrastructure), Zynta (stablecoin infra for Africa), Unruggable (hardware wallet), Vanish (compliant private trading), Raiku (edge compute for transaction landing), Agridex (RWA for agriculture). **Through-line: regulated, corridor-specific, UK-or-Africa-facing money movement, plus hard infrastructure.** Not memecoins, not generic "AI + crypto" wrappers.

Their bounties reinforce it: "Institutional Competitor Analysis", "Write a Pre-Seed Fundraising Guide for UK Solana Startups", "Investor-Style Review of a Superteam UK Startup". They pay for **investor-grade thinking and UK-specific context**.

**Contacts:** `@SuperteamUK` on X, Telegram `t.me/+HhJPAx2O2NtkZTZk`, `superteamuk.org`, `superteam.fun/earn/s/superteamuk`. Recurring **Co-Working Fridays at The Exchange, London, 10:00** (11 and 18 Dec listed) and a Christmas Party 18 Dec. No public email found — DM or Telegram is the documented route.

---

## 5. Devnet: the traps that will cost you an hour

This is the most practically valuable section in the folder if you touch the Solana track.

1. **`solana airdrop` is dead.** Public devnet and testnet RPC no longer serve airdrops: `requestAirdrop` returns **HTTP 410, "The RPC faucet is closed on this cluster"**. The CLI reports it as "rate limit reached", so teams wait for a limit that will never reset. Every tutorial using `solana airdrop` or `solfaucet.com` is broken.
2. **Use [faucet.solana.com](https://faucet.solana.com)** (0.5/1/2.5/5 SOL, 2 requests per 8 hours, GitHub sign-in raises the cap). It **funds a wallet once** and refuses a wallet that already has SOL or history — generate **fresh keypairs** for the day. It also explicitly asks AI agents and scripts not to use it, so a human has to click.
3. **Devnet USDC:** [faucet.circle.com](https://faucet.circle.com), Solana Devnet, 20 USDC per request, one request per asset per network every 2 hours (Circle's own docs say 10 USDC/24h — the figures conflict). Devnet USDC mint: `4zMMC9srt5Ri5X14GAgXhaHii3GnPAEERYPJgZJDncDU`. You need SOL first to pay fees.
4. **Public RPC throttles.** Get a free Helius or QuickNode devnet endpoint and put it in `.env` on day zero. Never demo on `api.devnet.solana.com`.
5. **Iterate on `solana-test-validator` locally** (instant, unlimited, `solana airdrop 100 <ADDR> --url localhost`), and hit devnet only for the final demo. Pre-fund two or three wallets **the night before**, not on the day.
6. **Wallet-standard churn:** pick `@solana/kit` or legacy `@solana/web3.js` and do not mix.
7. **Share your wallet address, not your USDC token account** — the sender derives the ATA.

**What to ship with, ranked for one day:**

| Tool | Use it when |
|---|---|
| **Solana Pay / Commerce Kit** (`@solana-commerce/solana-pay`, or `@solana/pay@beta` + `@solana/kit`) | You need a checkout, QR or payment link in three hours |
| **`pay-kit`** (solana-foundation/pay-kit, MIT) | Your demo is **an agent paying for something** — one package, x402 and MPP, "add a stablecoin paywall to any HTTP route". Fastest route to the Foundation's current narrative |
| **Anchor** | Only if the idea genuinely needs a custom program. Escrow or split payment is the realistic ceiling |
| **Token-2022** | Transfer fees, confidential balances, non-transferable receipts. High footgun density — test in the exact wallet you demo with |
| **Privy / Turnkey** | You want **no wallet extension** in the demo. This decision dictates your whole frontend, so make it first |

**Honest recommendation:** Solana Pay or `pay-kit` + Privy + one real devnet USDC transfer you can show on Solscan. Skip the custom program unless the idea is worthless without it. Colosseum's own guidance is that a working devnet demo beats a video of what should happen.

---

## 6. The strategic read

- **If you pick Solana, pick a corridor.** "Remittances to X" beats "payments platform". The winners that became companies all did this.
- **The strongest 2026 idea in this lane is agent payments** — an agent that pays a fraction of a cent for a data call, settled on Solana, with a policy limit a human set. It is on-narrative for both the Foundation (x402) and Cognition (agents that own outcomes). It is also the one idea that could plausibly satisfy both tracks in a single build.
- **The weak version is a wallet or a swap UI.** The Solana judge has seen a thousand.
- **Fees are the metric.** Toly's stated success condition is lower costs for users. Show a number next to the incumbent's 2% card fee.
- **The real prize is the Superteam introduction**, not the $500. Say hello to the mentor at 10:30, not at 16:00.
