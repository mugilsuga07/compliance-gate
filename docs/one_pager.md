# Subcontractor Compliance Gate: one-page summary

## The problem

Before paying a subcontractor, a general contractor needs three things in order: current insurance, a signed W-9 and a
correct lien waiver. Checking them by hand is slow, and one missed expiry date or wrong waiver can leave the contractor
exposed after the money has gone.

## How it works

1. The AI reads each document and records every value with its page, the words it came from and how sure it is.
2. Fixed rules, written by finance in one settings file, decide **READY**, **WARN** or **HOLD**. The AI never decides.
3. If a value can't be read clearly, the bill goes on HOLD. The agent does not guess.
4. A person reviews the evidence and approves each payment and each email. Everything is logged.

## Results

<!-- results:start -->
| Result | Value |
|---|---|
| Decisions correct | 20 of 20 |
| False READY (would have paid a bill that should be held) | 0 |
| Exact list of reasons correct | 20 of 20 |
| Fields read correctly: insurance certificate | 260 of 260 |
| Fields read correctly: W-9 | 95 of 95 |
| Fields read correctly: lien waiver | 133 of 133 |

Latest run: gpt-6-luna, prompt v1, fictional documents.
<!-- results:end -->

## Estimated time saved

<!-- hours:start -->
| Per month | Hours |
|---|---|
| Checking documents by hand | 10.0 |
| Writing chase emails by hand | 2.2 |
| Less: reviewing the agent's work | -1.7 |
| Estimated hours saved | 10.5 |

An estimate, not a measurement: every input is an assumption in `config/hours.yaml`.
<!-- hours:end -->

## What is real and what is simulated

The rules, decisions, review app, tracker and audit log work today. The companies and documents are fictional. Emails are
drafted but never sent, the Teams alert is only saved as a file, and QuickBooks bills are written to files instead of
being sent.
