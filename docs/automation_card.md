# Automation card: Subcontractor Compliance Gate

| | |
|---|---|
| **What it does** | Checks insurance, W-9 and lien waiver for each subcontractor bill, and recommends READY, WARN or HOLD |
| **Inputs** | Vendor list, monthly pay-app export, PDFs from subcontractors, `config/rules.yaml` |
| **Outputs** | Decision with reasons, Excel tracker, email drafts, weekly summary, Teams card (file only), simulated QuickBooks bills |
| **Who reviews its output** | A finance reviewer approves every payment and every email in the review app. Releasing a HOLD needs a written reason |
| **What it can't do** | Pay anyone, send an email, or change an entry in the audit log |

## What happens when it fails

| Problem | What happens | What to do |
|---|---|---|
| AI service is down | It retries twice, then those bills go on HOLD as "could not read" | Run `make run` later; documents already read are not paid for again |
| API key is missing or rejected | The run stops with a message. Earlier decisions are unchanged | Fix `.env` and run again |
| Scan can't be read clearly | HOLD, naming the exact fields | Check the document by hand, or ask for a cleaner copy |
| Wrong document uploaded | Fields are missing or names don't match, so it should go on HOLD | Ask for the right document |
| A PDF changes after it was received | HOLD as "could not read" | Rebuild with `make demo`, which backs up and resets approvals |
| Rules file is changed | The next run uses the new rules, and the rules version is saved with each decision | Review what changed before paying |
| A re-run finds a new problem after approval | The old approval lapses and no bill is produced | Review the bill again |

## How to turn it off

Stop running `make run` and close the review app. Nothing runs on a schedule, and nothing is connected to a bank, email
or accounting system. To stop AI calls but keep the rest working, set `LLM_PROVIDER=mock`. Mock mode only works with the
sample documents.
