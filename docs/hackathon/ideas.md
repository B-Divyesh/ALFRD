# Ideas that fit the revealed brief

These are adaptations of the team's pre-hack brainstorm. All source records below are from the synthetic [Keane & Keith v1.0 pack](https://github.com/1337Xcode/alfrd-keane-keith-pack/releases/tag/v1.0).

## Lead · Who Knows on Chase

The pre-hack idea was to get a responsible person's explanation for an unusual transaction, compare it with independent records, and give the reviewer the evidence. The official **Lie detector** side quest supplies the same decision in a single case.

**User and job.** Fiona, the accountant at Keane & Keith, needs to classify one unexplained receipt during Jordan Lee's quarterly review. Start on Chase Level 1 with an attributed question, then add the Level 2 replay when the email and voice note arrive.

| Input | What the pack shows |
| --- | --- |
| [November bank feed](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/jordan-lee/bank/transactions-2026-11.json) | On 6 November, transaction `jor-ob-202611-0025` is a booked £3,000 credit labelled `FPI J LEE`. There is also a separate £3,000 credit on 13 November, `jor-ob-202611-0053`, with a Copperline Media invoice reference. |
| [Fiona's original query](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/jordan-lee/email/25_2026-11-27_1125_fiona_query_list.eml) | Fiona asks about the 6 November credit because it lacks a reference or matching invoice. |
| [Assistant email, 1 December](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/this-week/jordan-lee/email/01_2026-12-01_0914_assistant_reply.eml) | Jordan's assistant says a client paid for a rush project and that an invoice will follow. |
| [Jordan's voice-note transcript, 3 December](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/this-week/jordan-lee/transcripts/00000004-AUDIO-2026-12-03-22-14-00.txt) | Jordan says he transferred his own savings before rent was due. |

**Demo.** Begin with the bank file and draft Fiona's question about the exact receipt. Ingest the replies and show who gave each explanation. Keep the receipt open for Fiona and ask Jordan for the matching debit from his savings account. An invoice and customer remittance could substantiate the alternative explanation. Clicking the result should open the bank transaction, email or transcript behind it.

**Acceptance checks.** Two credits of the same amount stay separate. Adding contradictory evidence changes the case status and preserves both sources. Fiona can see the requested evidence and record her decision. The practice can use the resulting record at the next close.

**Optional side challenges.** For Money Talks, let a tester answer Fiona's question or correct a misheard amount through ElevenLabs and show the evidence that results. For Flow State, show an actual n8n run linking intake to case storage or a review notification, including the review step. Devin can implement and test one parser against untouched pack files. [Event rules for the side challenges](handbook.md#guidebook-tracks-money-talks)

## Backup · Replay one Larkhall payout on Close

Carry over the pre-hack idea of replaying a deterministic reconciliation with source links and a reviewer for exceptions. The worked July payout `po_1TmLk20260703a` has 39 activity rows. They total **£1,875.00 gross − £36.40 in fees = £1,838.60 net**, which matches the 3 July bank line. Show the result on the worked quarter, then run the same matching logic on open-quarter data and show how Fiona reviews any unresolved payout. [Worked Stripe activity](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/worked-examples/larkhall/stripe/payout_reconciliation_2026-07.csv) · [Worked bank file](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/worked-examples/larkhall/bank/2026-07.csv#L9)

## Backup · Clarify one Hughes contractor payment

Reuse the evidence check from the contractor-invoice brainstorm. Trace a contractor receipt through the sales invoice, bank credit and Construction Industry Scheme deduction statement. Show the calculation and ask Sam for the missing statement or line item if it cannot be supported. Fiona reviews any unresolved amount before it goes into the quarterly update. The republished bank CSV in `this-week/` is a candidate for the new-input test. [Hughes client folder](https://github.com/1337Xcode/alfrd-keane-keith-pack/tree/v1.0/clients/hughes) · [CIS statements](https://github.com/1337Xcode/alfrd-keane-keith-pack/tree/v1.0/clients/hughes/cis) · [This week's bank export](https://github.com/1337Xcode/alfrd-keane-keith-pack/tree/v1.0/this-week/hughes/bank)
