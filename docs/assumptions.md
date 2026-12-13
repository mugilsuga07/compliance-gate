# Assumptions to confirm with the business

Each of these is a guess until someone in finance, risk or legal confirms it.

## Insurance

- Are the minimums right: general liability $1M per incident and $2M total, auto $1M, employer's liability $500K?
- Do some trades or larger contracts need higher limits, or umbrella cover? Umbrella is not checked today.
- Is it enough for the certificate to say we are an additional insured, or do you need the endorsement itself?
- Is it right to pay when insurance expires within 30 days, and treat 7 days as urgent?
- Should expiry be judged on the payment date (used today) or also against the dates the work was done?

## W-9

- Can we pay when the W-9 name is slightly different from our vendor record, with a follow-up?
- Is 85% similarity the right line between "slightly different" and "a different company"?
- Does a W-9 ever become too old to accept? Its age is not checked today.

## Lien waivers

- Must every waiver be conditional until payment is made?
- Must the amount match the payment due to the cent, after 10% retainage?
- Must the waiver date always equal the end of the billing period?
- Does your state require a specific form? The wording is not checked today.
- The claimant and customer names on the waiver are read but **not checked**. Should a waiver from a different company
  put the bill on hold?
- Should waivers from lower-tier suppliers also be collected?

## The AI

- Is 80% confidence the right point to ask a person? This is the AI's own estimate and should be tested on real documents.
- Are you comfortable sending these documents to an outside AI provider? Tax IDs are masked first when the PDF has a text
  layer, but **a scanned W-9 is sent as it is**.

## Process

- Who may approve payments, and who may override a HOLD? Today anyone can type any name; there is no login.
- Should large payments need two approvers?
- Is a bill due on the payment run date? The simulated QuickBooks bill assumes so.

## Simulated today

- All companies, people, documents and bills are fictional.
- Emails and the Teams alert are never sent. QuickBooks is never contacted.
- The hours-saved figures come from assumptions in `config/hours.yaml`.
