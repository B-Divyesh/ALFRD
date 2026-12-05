# Where ALFRD's customers actually hurt (4 Dec, evening)

Evidence for problems **adjacent to ALFRD** that could plug into their flow. The test for every item: does this pain end in a missing fact that a person holds, and would ALFRD's provenance layer be the natural place to record the answer?

Confidence is graded, because a judge will ask where a number came from:

- **A. Regulator** — published by a regulator or standard-setter. Hard to argue with.
- **B. Peer-reviewed** — journal or conference paper.
- **C. Industry survey** — named sample size, usually sponsored. Direction is useful, absolute numbers are soft.
- **D. Vendor survey** — the vendor sells the cure. Use for shape, not proof.
- **E. Secondary compilation** — a page quoting someone else's research. Check the original before putting it on a slide.

Where a number reached me through E, it says so.

---

## 1. The close stalls on information, not arithmetic

The work that delays a close is not the journals, it is the fact that nobody can say what a line was for.

| Finding | Number | Source | Grade |
|---|---|---|---|
| Finance teams naming "chasing information from other departments" as a top close challenge | 34% | Vena, Closing the Books, 624 US finance professionals, Aug 2026 | C |
| Restatements caused by late or missing information from another department | 27% | Vena, same | C |
| Finance professionals spending 6+ hours a week searching documents before analysis | 50% | Hebbia, financial documentation survey, Aug 2026 | D |
| Saying important insights or risks get missed at least monthly under time pressure | 40% | Hebbia, same | D |
| Average time to close the books | 7 working days | Sage, automation research, 2023 | C |

**Why it fits ALFRD.** Their pitch is "answers with provenance, and it says when it is unsure". The unsure case is exactly this one: the ledger has a number, the documents do not explain it, and the person who knows is in another department. ALFRD today can show you what is in the systems. It cannot go and get what is not.

**What to build.** The register. One row per line that cannot post, the fact that is missing, the person who holds it, and the channel tried.

---

## 2. The exception is the unit of work in AP

Nearly one invoice in five needs a human before it can be paid, and exceptions are the named reason AP benchmarks are not better.

| Finding | Number | Source | Grade |
|---|---|---|---|
| Invoices needing manual exception handling | 19.9% (2026), 18.4% (2025) | Ardent Partners, AP Metrics That Matter 2026 and State of ePayables 2025 | C |
| Invoices processed straight through with no human touch | 38.3% | Ardent 2026 | C/E |
| Best-in-Class exception rate vs everyone else | 11.1% vs 20.9% | Ardent 2025 | C/E |
| All-in cost per invoice, average vs Best-in-Class | $9.84 vs $2.65 | Ardent 2025, n=204 | C/E |
| Invoice cycle time, average vs Best-in-Class | 8.2 days vs 2.9 days | Ardent 2025 | C/E |
| AP leaders naming high exception rates a top challenge | 48%, tied with slow approvals | Ardent, State of AP 2026, n=194 | C/E |
| AP staff time spent on supplier inquiries | 21.9% | Ardent 2025 | C/E |
| Share of disbursements that are duplicate or erroneous | 1.5% median (0.8% top, 2.0% bottom) | APQC Open Standards, 1,686 organisations | C |

**Why it fits ALFRD.** An exception is a row with a missing fact. "Missing PO", "who ordered this", "which project" are the same question the register asks, and the answer usually arrives as a message or a call, not a document. ALFRD already ingests bills and drafts entries; the exception state machine is the missing half.

**What to build.** Same queue, sourced from bills rather than journals, with states: open, waiting, answered, parked, ruled.

---

## 3. Reconciliation and cash validation eat a quarter of the function

| Finding | Number | Source | Grade |
|---|---|---|---|
| Organisations spending more than a quarter of finance operations time on manual reconciliation, exception handling and workarounds | Over two-thirds (UK 64%, US 70%) | Bottomline with NTN Research, UK/US, Oct 2026 | C |
| Organisations spending more than 40% of that time | 41% | Bottomline, same | C |
| Finance teams' weekly time gathering, reconciling or validating cash data | 17.3 hours | FIS, cash management report, Oct 2026 | C |
| Teams that can produce a trusted cash view instantly | 5% | FIS, same | C |
| Median time to reconcile one bank account | 4 hours (top 2.6, bottom 5+) | APQC via CFO.com, May 2026 | C/E |
| Finance leaders naming reconciliation as AI's greatest value | 64% | Bottomline, same | C |
| Naming fragmented or poor-quality data as the barrier to AI | 61% | Bottomline, same | C |
| Naming risk of inaccurate outputs as the barrier | 60% | Bottomline, same | C |

**Why it fits ALFRD.** A reconciliation break is an unanswered question with an amount attached: what is this £4,312 receipt, who is this payee, why does the total differ by £180. The same register handles it with a different source table.

**What to build.** Only if the data pack contains bank transactions. Otherwise mention it as the second queue and do not build it.

---

## 4. Restatements come from accruals and estimates, not addition

| Finding | Number | Source | Grade |
|---|---|---|---|
| Restatements driven by expenses | More than 50% of restatements announced annually | Center for Audit Quality, 2024, US 2013–2022 | A/B |
| Causes within that | Errors in accruals, reserves and estimates, cost of sales, depreciation, contingencies, leases | CAQ, same | A/B |

**Why it fits ALFRD.** An accrual is a number nobody can check against a document, because the invoice has not arrived. The only evidence is a person saying "we used them for about 40 hours in March". That is the register's native case, and it is what makes the answer worth recording: next month, the same question returns.

**What to build.** The "recurring?" field in the schema, and a rule that reuses last month's answer with a flag that it was reused.

---

## 5. Audits fail on missing evidence, and journals are the weak spot

| Finding | Number | Source | Grade |
|---|---|---|---|
| FRC key finding: insufficient evidence over the risk of management override, due to inadequate journal entry testing and insufficient procedures over consolidation and elimination journals | Named key finding, not a rate | FRC, Annual Review of Audit Quality 2026 | A |
| Auditors must verify the completeness and accuracy of the journal entry population | Requirement | FRC, Audit Quality Review key findings | A |
| Journal entry testing deficiencies: not testing completeness of the population, insufficient basis for fraud risk, insufficient testing of selected entries | Listed across inspections | Accounting and Financial Reporting Council (HK), 2024-25 inspection report | A |
| PCAOB deficiencies predicting future misstatements; failure to understand the client's accounting procedures the most damaging type | Statistically significant association | Contemporary Accounting Research, 2025 | B |

**Why it fits ALFRD.** This is the strongest strategic fit in the whole document. ALFRD's differentiator is provenance, and the regulator is now asking for exactly that: which population, which entries, which evidence, who reviewed, why the conclusion. If an AI drafts a journal entry, the FRC's 2026 guidance says the firm must be able to explain the tool, its use, and the human review. ALFRD is one audit request away from being asked for an evidence pack it cannot produce.

**What to build.** An **Export evidence pack** button on the entry: source documents, the four fields, who said what and when, model and prompt version, reviewer, timestamp. Output a PDF or a JSON. Two hours, and it is the most "grown-up" thing in the demo.

---

## 6. Automation without monitoring makes failures bigger, not smaller

| Finding | Number | Source | Grade |
|---|---|---|---|
| Automation in financial reporting associated with fewer internal control material weaknesses | Yes, across levels, changes and matched difference-in-differences designs | Review of Accounting Studies, 2024 | B |
| But monitoring falls after automation, and when control failures do happen they are **more material**, proxied by stronger negative market reactions | Yes | RAST, same | B |

**Why it fits ALFRD.** It is the academic case for the two human gates and the audit log. Automation that removes the human also removes the person who would have noticed. Say this out loud in the pitch: you are not automating the judgement, you are automating the chase.

**What to build.** Nothing extra. This is the justification for the design you already have.

---

## 7. UK tax error is mostly carelessness, not evasion

| Finding | Number | Source | Grade |
|---|---|---|---|
| UK tax gap, 2024-25 provisional | 6.4%, £59.2 billion | HMRC, June 2026 | A |
| Share of the gap from failure to take reasonable care | 35% | HMRC, tax gap by behaviour | A |
| Share from error | 16% | HMRC, same | A |
| Share of the gap from small businesses | 62% | HMRC, same | A |
| VAT gap | 6.6% of theoretical liability, £12.1 billion (2024-25) | HMRC, VAT tax gap | A |
| Businesses saying Making Tax Digital reduced the potential for error in at least one area | 76% | HMRC, MTD final evaluation, 2025 | A |

**Why it fits ALFRD.** "Reasonable care" is an evidence question: can you show what you checked and why you concluded it was right? That is the same provenance layer, pointed at a VAT return instead of a journal.

**What to build.** Not tomorrow. It is a strong second act, and a good line in the pitch: the regulator's own numbers say the problem is carelessness, and carelessness is a missing evidence trail.

---

## 8. What is already solved, so do not rebuild it

Honest prior art, because a judge in this room may know it.

- **Journal entry anomaly detection is an active research field.** A 2026 IEEE paper reports an explainable autoencoder pipeline over 532,789 SAP-format journal entries, catching all 120 injected anomalies at a false positive rate of 3.9 × 10⁻⁴, with SHAP attributions for root cause. *Accounting Horizons* (2025) has a framework for outlier detection in audit analytics; *AJPT* (2026) applies graph neural networks to journal entries. Detection is not the novel part.
- **Duplicate payment detection** ships in every AP suite. APQC puts the median at 1.5% of disbursements, which is why.
- **Reconciliation matching** is the most crowded category in the evidence above: 64% of finance leaders already name it as AI's biggest value, which means every vendor is building it.
- **Categorisation and coding** is table stakes for Xero, QuickBooks and Dext.

The gap is not detection. It is **what happens after the flag**: who is asked, what they said, whether it was recorded, whether it became a rule, and whether the auditor can see it. That is the register.

---

## 9. Three wedges that plug into ALFRD, ranked

| | Wedge | What it is | ALFRD layer | Evidence | Demo-ability | Verdict |
|---|---|---|---|---|---|---|
| W1 | **Close exception register** | Every line that cannot post, the missing fact, the owner, the channel, the rule | Ontology + Treatment + Learning | Strong (1, 2, 3, 5) | High: a queue that shrinks | **Build this** |
| W2 | **Evidence pack per entry** | One click exports the audit file for an AI-drafted entry | Ledger + Learning | Strongest strategic (5) | Medium: a document, not a story | Build as an output, not a product |
| W3 | **Accrual gap finder** | Compare post-close invoices to accruals, flag what was missed | Treatment | Strong (4) | Low: a list of numbers | Only if the pack has two months |

**Recommendation.** W1 is the product. W2 is a button inside it, and the thing that makes a finance judge trust it. W3 is a second queue you mention, not build.

The reason is arithmetic, not taste. The exception rate is 19.9% and the close is 7 days. If a register cuts the exceptions that need a person by a third and shortens the chase by two days, that is a number a controller can take to their CFO. An anomaly detector that finds the same line faster does not change either number.

---

## 10. The numbers to put on screen

Pick three, not eight.

1. **19.9% of invoices need a human before they can be paid** (Ardent, 2026).
2. **34% of finance teams name chasing other departments as a top close challenge, and 27% of restatements trace to late or missing information from another department** (Vena, 2026).
3. **Two-thirds of finance teams spend more than a quarter of their time on manual reconciliation, exception handling and workarounds** (Bottomline, 2026).

Then the turn: "every one of those exceptions is a question nobody wrote down. We wrote it down, asked it, and turned the answer into a rule."

---

## 11. What this changes tomorrow

- **Call the queue "close exceptions"** when talking to finance judges. Keep "unanswered questions" as the mechanism, not the label.
- **Put the three numbers on the first slide** and nowhere else. The rest of this file is for the Q&A, not the pitch.
- **Add the evidence pack button.** Even if it exports a plain PDF, it answers the question an audit-minded judge will ask: "what does the auditor see?"
- **Do not claim anomaly detection as novel.** Say detection is solved, resolution is not, and point at the IEEE work if pushed. That answer is stronger than pretending.
- **The founder's own claim is provenance.** The register is the other half of that claim: provenance for facts that are not in any document. That is the sentence to say to Sammi.

---

## Sources

Regulators and standard-setters
- FRC, Annual Review of Audit Quality 2026: https://www.frc.org.uk/documents/9772/Annual_Review_of_Audit_Quality_2026_2eSTaw8P.pdf
- FRC, Audit Quality Review key findings: https://www.frc.org.uk/docs/8844/html/
- FRC, Generative and Agentic AI Guidance: https://www.frc.org.uk/docs/9256/html
- FRC, AI in audit: illustrative example and documentation guidance (June 2025): https://www.frc.org.uk/docs/8384/html
- IAASB, quality management guide for AI-enabled tools (Nov 2026): https://www.iaasb.org/news-events/2026-11/iaasb-publishes-first-guide-quality-management-ai-enabled-technological-tools
- AFRC Hong Kong, 2024-25 Annual Inspection Report: https://www.afrc.org.hk/f/otherpublication/52/afrc-2024-25-annual-inspection-report-eng.pdf
- HMRC, tax gap 2024-25: https://www.gov.uk/government/news/tax-gap-2024-25-estimated-at-64
- HMRC, tax gap by behaviour: https://www.gov.uk/government/statistics/measuring-tax-gaps/7-tax-gaps-illustrative-tax-gap-by-behaviour
- HMRC, VAT tax gap: https://www.gov.uk/government/statistics/measuring-tax-gaps/2-tax-gaps-vat
- HMRC, Making Tax Digital for VAT final evaluation: https://www.gov.uk/government/publications/making-tax-digital-for-vat-final-evaluation/making-tax-digital-for-vat-final-evaluation

Peer-reviewed
- "Does automation improve financial reporting? Evidence from internal controls", Review of Accounting Studies, 2024: https://link.springer.com/article/10.1007/s11142-024-09822-y
- "PCAOB inspection deficiencies and future financial reporting quality", Contemporary Accounting Research, 2025: https://onlinelibrary.wiley.com/doi/10.1111/1911-3846.13000
- "Explainable Anomaly Detection in Accounting Journal Entries", IEEE, 2026: https://ieeexplore.ieee.org/abstract/document/11664374
- "Application of Outlier Detection Methods in Audit Analytics", Accounting Horizons, 2025: https://publications.aaahq.org/accounting-horizons/article/39/3/143/13263
- "Connecting the Dots: Graph Neural Networks for Auditing Accounting Journal Entries", AJPT, 2026: https://publications.aaahq.org/ajpt/article/doi/10.2308/AJPT-2024-058/23197
- "Audit evidence, technology, and judgement: a review in response to ED-500", JIFMA, 2024: https://onlinelibrary.wiley.com/doi/full/10.1111/jifm.12192
- "Challenges and opportunities for artificial intelligence in auditing: evidence from the field", 2025: https://www.sciencedirect.com/science/article/pii/S1467089525000107

Industry and vendor research
- Vena, Closing the Books 2026 (624 US finance professionals): via prior capture, `research/14-idea-brief-who-knows.md`
- Ardent Partners, AP Metrics That Matter 2026 and State of ePayables 2025: https://www.nexusap.com/research/invoice-exception-rate-benchmark
- APQC via CFO.com, bank reconciliation cycle time (May 2026): https://www.cfo.com/news/what-bank-reconciliation-cycle-time-really-tells-you-metric-of-the-month/819241
- APQC Open Standards, duplicate and erroneous payments: https://www.cfo.com/news/metric-of-the-month-detect-and-prevent-duplicate-or-erroneous-payments/656852/
- Bottomline with NTN Research, The connected finance function (Oct 2026): https://www.bottomline.com/cdn/3317/9258/5038/NTN-Research-Report-UK102026LM.pdf
- FIS, cash management report (Oct 2026): https://www.fisglobal.com/-/media/fisglobal/files/pdf/report/cash-management-report.pdf
- Hebbia, financial documentation survey (Aug 2026): https://www.hebbia.com/resources/financial-documentation-survey
- Sage, automation research report (2023): https://www.sage.com/en-us/-/media/files/sagedotcom/master/gated-assets/marketing-automation/fy23/us/success-ctb-report-buse-digital.pdf
- Center for Audit Quality, restatement trends (2024): https://www.nacdonline.org/all-governance/governance-resources/directorship-magazine/online-exclusives/2024/q4-2024/restatement-trends-what-audit-committees-should-know

Raw captures: `research/raw/fintech-pain/` (search result JSON as returned, plus a source index).
