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

**Demo.** Begin with the raw bank file. Match the 13 November Copperline credit to invoice `JL-2026-075` using its reference, amount and customer. Draft Fiona's question about the 6 November credit. Ingest the two replies and keep that receipt open for Fiona. Ask Jordan for the matching debit from his savings account. The Foundry account list contains one current account, so those files establish that the credit arrived. An invoice and customer remittance could support the assistant's explanation. Clicking either result should open its source record. [Copperline billing email](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/jordan-lee/email/18_2026-11-01_1200_jordan_copperline_inv_nov.eml) · [Copperline invoice](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/jordan-lee/invoices/JL-2026-075.pdf) · [Foundry account list](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/jordan-lee/bank/accounts.json)

**Acceptance checks.** Two credits of the same amount stay separate. Adding contradictory evidence changes the case status and preserves both sources. Fiona can see the requested evidence and record her decision. The practice can use the resulting record at the next close.

**Keep the first build small.** Read the bank JSON, extract the plain-text part of the email, and ingest the supplied transcript. Keep the transaction ID, sender, date and source location on every result. Use an exact invoice reference and amount for the confirmed match. Show the proposed treatment and follow-up together in Fiona's queue. Start the recording with the two credits, replay the replies, then open the source panel and show what Fiona can decide.

**Optional side challenges.** For Money Talks, let a tester answer Fiona's question or correct a misheard amount through ElevenLabs and show the evidence that results. For Flow State, show an actual n8n run linking intake to case storage or a review notification, including the review step. Devin can implement and test one parser against untouched pack files. [Event rules for the side challenges](handbook.md#guidebook-tracks-money-talks)

## Backup · Replay one Larkhall payout on Close

Carry over the pre-hack idea of replaying a deterministic reconciliation with source links and a reviewer for exceptions. The worked July payout `po_1TmLk20260703a` has 39 activity rows. They total **£1,875.00 gross − £36.40 in fees = £1,838.60 net**, which matches the 3 July bank line. Show the result on the worked quarter, then run the same matching logic on open-quarter data and show how Fiona reviews any unresolved payout. [Worked Stripe activity](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/worked-examples/larkhall/stripe/payout_reconciliation_2026-07.csv) · [Worked bank file](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/worked-examples/larkhall/bank/2026-07.csv#L9)

In the open quarter, all four November Stripe payout groups match their same-day bank credits. The 27 November payout `po_1TmLk20261127a` is a good replay. **£2,160.00 gross − £41.00 in fees = £2,119.00 net** across 43 activity rows. These four matches make a dependable Close baseline. Use a documented missing-input test if you need to demonstrate the review path. [November Stripe activity](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/larkhall/stripe/payout_reconciliation_2026-11.csv) · [November bank file](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/larkhall/bank/2026-11.csv#L66)

## Backup · Clarify one Hughes contractor payment

Reuse the evidence check from the contractor-invoice brainstorm. The CSV received in `this-week/` provides a normal match and a discrepancy on the same contractor. Start with Brixmoor's 2 October payment of **£1,120**. Its deduction statement shows **£1,400 − £280 CIS**, matching the credit. Then try invoice `HB-0435` for the 13 November payment. At the invoice's stated 20% rate, **£1,560 − 20% × £1,480 labour = £1,264**. The bank credit is **£1,116**, a **£148 difference**. A 30% deduction would explain the arithmetic. Ask Sam for the November deduction statement so Fiona can verify the actual treatment. This case adds a new bank format and an explicit UK accounting calculation. [October deduction statement](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/hughes/cis/Brixmoor_CIS_2026-10-05.pdf) · [November invoice](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/clients/hughes/sales-invoices/HB-0435.pdf) · [Bank export](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/this-week/hughes/bank/Statement_2026-09-01_2026-11-30.csv)

## Conditional · Cash-flow decision on Larkhall's café order

The pre-hack meeting agent proposed answering one cash question from source records as the team discusses it. The **Deal or no deal** side quest gives Maya a concrete question. A chain wants about **1,400 kg a month**, at a fixed price for 12 months and on **60-day terms**. Show the upfront cash outlay and the change in peak cash requirement under shorter terms or a deposit. The email establishes order volume and payment terms. Confirm unit costs and spare capacity with Maya before making a recommendation. [Steamline email](https://github.com/1337Xcode/alfrd-keane-keith-pack/blob/v1.0/this-week/larkhall/email/2026-12-01_1830_fwd_steamline_supply.eml) · [Larkhall price lists](https://github.com/1337Xcode/alfrd-keane-keith-pack/tree/v1.0/clients/larkhall/price-lists)
