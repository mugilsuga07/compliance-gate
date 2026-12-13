# BUILD_PLAN.md — Subcontractor Compliance Gate

> **How to use this file (for Claude Code):** Read this whole file first. Then execute
> Phases 0 → 8 in order, without waiting for approval between phases. After each phase:
> run its tests, fix anything failing, check every item under "Done when", then `git commit`
> with the message given. Only stop and ask the user when a step is marked **[USER]**.
> At the end, print the "Your testing checklist" section for the user.

---

## 1. What we are building

An AI agent that checks a subcontractor's paperwork **before** a general contractor pays the
subcontractor's monthly bill (a "pay application").

For each pay application it checks three documents:

| Document | Plain meaning | What must be true |
|---|---|---|
| Certificate of insurance (COI) | Proof the subcontractor is insured | Limits high enough, not expired, contractor is certificate holder and additional insured |
| W-9 | US tax form | On file, signed, legal name matches the vendor record, tax ID present |
| Lien waiver | "I've been paid; I won't claim the building" | Signed, right project, right billing period, amount = payment due, **conditional** type |

Output per pay application: **READY** (OK to pay), **WARN** (OK to pay, follow up), or
**HOLD** (do not pay), with *every* reason. A person approves every payment and every email.

### Core design principles (do not violate)
1. **The AI reads; plain code decides.** The LLM only extracts facts from documents. The
   pay/hold decision is made by deterministic Python rules from `config/rules.yaml`.
2. **When unsure, HOLD.** If a field a rule depends on is missing or below the confidence
   threshold, the decision is HOLD with reason `LOW_CONFIDENCE_FIELD`. Never guess.
3. **Nothing happens automatically.** No email is sent, no payment released. The agent drafts;
   a person approves in the review app.
4. **Every extracted value shows its source** (page + the words it was read from).
5. **Every action is logged** in the append-only `audit_log` table.
6. **Fictional data only.** The contractor is "Harborline Construction Group, Inc." (fictional).
   Never add real company names, people, addresses or tax IDs anywhere.

---

## 2. What already exists (do NOT rewrite these)

```
compliance-gate/
├── config/rules.yaml          # the contractor's rules (limits, expiry windows, thresholds)
├── db/schema.sql              # SQLite schema: 9 tables + append-only audit_log triggers
├── scripts/make_data.py       # generates all synthetic data + answer key (deterministic, seed 42)
├── scripts/init_db.py         # rebuilds data/compliance.db and loads vendors, pay apps, documents
└── data/
    ├── subcontractors.csv     # vendor master, 20 rows (vendor_id V-S01..V-S20)
    ├── pay_apps_nov2026.csv   # Forma-style pay-app export, 20 rows
    ├── pay_apps/S01.json ...  # same, one JSON each
    ├── documents/<SXX_name>/coi.pdf, w9.pdf, lien_waiver.pdf   # 58 PDFs (2 intentionally missing)
    ├── answer_key.json        # ground truth: expected decision + reasons + true field values
    └── compliance.db          # built by init_db.py
```

**Rules for existing data**
- Never hand-edit anything in `data/`. Regenerate with `python scripts/make_data.py` then
  `python scripts/init_db.py`.
- **Never change `answer_key.json` or the rules to make results match.** If the agent disagrees
  with the answer key, the agent is wrong (or report it to the user as a possible data bug).
- Never special-case subcontractor IDs (S01…S20) in code.

### The 20 test cases (from `answer_key.json`)
Run date ("as of") for every evaluation: **2026-12-15**. Billing period: 2026-11-01 → 2026-11-30.

| Sub | Case | Expected | Expected reasons | What's special |
|---|---|---|---|---|
| S01, S02, S04, S06, S07 | C1–C5 | READY | – | Clean |
| S03 | H1 | READY | – | COI is a tilted, noisy **scan** (image only, no text layer) |
| S05 | H2 | READY | – | COI in a **different layout** ("Evidence of Liability Coverage", long-form dates, no ADDL INSD column; additional insured stated in the description) |
| S08 | H3 | HOLD | LOW_CONFIDENCE_FIELD | Scanned COI with an **ink smudge over the GL expiry date**. Other policies' dates are visible — the agent must NOT copy them |
| S09 | W1 | WARN | COI_EXPIRING_SOON | Expires in 20 days |
| S10 | W2 | WARN | COI_EXPIRING_URGENT | Expires in 5 days |
| S11 | W3 | WARN | W9_NAME_MISMATCH | W-9 says "Volunteer St. Electric, LLC"; vendor record says "Volunteer State Electric" |
| S12 | P1 | HOLD | COI_EXPIRED | Expired 2026-12-01 |
| S13 | P2 | HOLD | GL_LIMIT_LOW | GL $500K / $1M aggregate |
| S14 | P3 | HOLD | ADDL_INSURED_MISSING | ADDL INSD = N, description says no additional insured |
| S15 | P4 | HOLD | W9_MISSING | No w9.pdf |
| S16 | P5 | HOLD | W9_UNSIGNED | Signature line and date empty |
| S17 | P6 | HOLD | WAIVER_AMOUNT_MISMATCH | Waiver $27,650 vs due $32,400 |
| S18 | P7 | HOLD | WAIVER_PERIOD_MISMATCH | Through 10/31/2026 instead of 11/30/2026 |
| S19 | P8 | HOLD | WAIVER_WRONG_TYPE | Unconditional waiver before payment |
| S20 | P9 | HOLD | COI_EXPIRED, WAIVER_MISSING | Two problems — both must be reported |

Answer-key structure (per case): `sub_id, case, scenario, expected_decision, expected_reasons,
pay_app_id, amount_due, documents.{coi,w9,lien_waiver}` where each document is `null` (missing)
or `{file, truth, ...}`; `coi` also has `layout`, `scanned`, `unreadable_fields` (e.g. `["gl.exp"]`).

---

## 3. Tech stack and conventions

- Python 3.11+. Package code lives in `gate/`. CLI entry: `python -m gate <command>`.
- Dependencies (pin in `requirements.txt`): `pymupdf`, `pyyaml`, `pydantic>=2`, `openpyxl`,
  `python-dotenv`, `anthropic`, `openai`, `streamlit`, `pandas`, `pytest`;
  plus data-generator deps `reportlab`, `opencv-python-headless`, `numpy`.
- Secrets only in `.env` (create `.env.example`; add `.env`, `outputs/`, `*.db`, `.cache/` to `.gitignore`). Never print keys.
- `.env` keys:
  ```
  LLM_PROVIDER=mock            # mock | openai | anthropic   (the user's real key is OpenAI)
  OPENAI_API_KEY=
  OPENAI_MODEL=                # a current vision-capable model (see "OpenAI is the primary provider")
  ANTHROPIC_API_KEY=           # optional, for later
  ANTHROPIC_MODEL=claude-sonnet-5-5
  AS_OF_DATE=2026-12-15
  ```
- **OpenAI is the primary provider** (the user only has an OpenAI key). Build, test and tune the
  `openai` provider first; it must be complete and production-quality. The `anthropic` provider is
  secondary: implement it behind the same interface so switching is one line in `.env`, but it may stay
  untested until a key exists. Never let provider-specific code leak outside `gate/providers/`.
- Before writing LLM calls, check the current official OpenAI Python SDK docs for the exact syntax of
  image input (base64 data URLs) and structured output (strict JSON schema). Prefer the Responses API if
  the docs recommend it. Don't guess syntax.
- Picking `OPENAI_MODEL`: if it is empty, call `client.models.list()`, show the user the vision-capable
  candidates, recommend a current low-cost one for development and a stronger one for the final run,
  and write the choice to `.env`. Record the model name in every `extraction_runs` row.
- Cost control: one call per document, pages at 150 dpi, cache by file hash (Phase 2). Log total tokens
  per run in `extraction_runs` (add columns if useful) and print an estimated cost at the end of `make demo`.
- Type hints everywhere; Pydantic models for all extracted data; small functions; docstrings in plain English.
- Money is compared in cents (integers). Dates are parsed into `datetime.date` (accept `MM/DD/YYYY`, `Month D, YYYY`, ISO).

---

## 4. Target structure (what you will add)

```
compliance-gate/
├── BUILD_PLAN.md, README.md, requirements.txt, .env.example, .gitignore, Makefile
├── gate/
│   ├── __main__.py        # CLI: init | extract | decide | report | eval | all | qbo
│   ├── settings.py        # loads .env + rules.yaml; rules_version = sha256 of rules.yaml (first 12 chars)
│   ├── db.py              # sqlite helpers + audit(actor, action, entity, entity_id, details)
│   ├── pdf.py             # render page → PNG (150 dpi); get text layer if any
│   ├── schemas.py         # Pydantic: Field(value, confidence, source_page, source_text) + per-doc models
│   ├── providers/
│   │   ├── base.py        # interface: extract(doc_type, images, text) -> dict
│   │   ├── mock.py        # reads answer_key truth (see Phase 2)
│   │   ├── anthropic_provider.py
│   │   └── openai_provider.py
│   ├── prompts/           # extraction prompts per doc type, versioned (prompt_version = "v1")
│   ├── extract.py         # loops documents → provider → extraction_runs + extracted_fields (cached)
│   ├── names.py           # name normalisation + similarity
│   ├── rules.py           # pure functions: (pay_app, fields, vendor, rules, as_of) -> list[Reason]
│   ├── decide.py          # writes decisions; HOLD > WARN > READY
│   ├── messages.py        # reason code -> plain-English text + "how to fix" for the subcontractor
│   ├── report.py          # Excel tracker, email drafts, weekly summary, Teams card, audit CSV
│   ├── evaluate.py        # compares to answer key -> outputs/eval_report.md
│   ├── hours.py           # hours-saved model from config/hours.yaml
│   └── qbo.py             # QuickBooks mock adapter (writes would-be bills to outputs/qbo_mock/)
├── app/app.py             # Streamlit review app
├── config/hours.yaml      # assumptions for the hours-saved estimate (clearly labelled)
├── tests/                 # pytest
├── docs/                  # write-ups (Phase 8)
└── outputs/               # generated (gitignored)
```

---

## 5. The phases (9)

### Phase 0 — Project setup
- `git init` (if needed), `.gitignore`, `requirements.txt`, `.env.example`, `Makefile`
  (`make setup`, `make data`, `make demo`, `make run`, `make test`, `make app`), a short `README.md` stub.
- Create `gate/` package skeleton, `tests/`, `outputs/`.
- Run `python scripts/make_data.py && python scripts/init_db.py` to confirm the data rebuilds.

- Confirm the data is deterministic (so the extraction cache survives regeneration): run `make data`
  twice and check all 58 PDF sha256 hashes are identical. (`make_data.py` already uses reportlab
  `invariant=1` and saves scans without dates or new IDs — just verify, don't edit.)

**Done when:** `make setup` installs everything; `make data` prints 20 / 20 / 58 / 60 rows; two
`make data` runs give identical PDF hashes; `make data` keeps a backup of the previous database.
**Commit:** `phase 0: project setup`

### Phase 1 — Core library (settings, database, audit)
- `settings.py`: load `.env` and `config/rules.yaml`; expose `rules_version`; `AS_OF_DATE` default `2026-12-15`.
- `db.py`: `connect()` with `PRAGMA foreign_keys=ON`; helpers to read vendors, pay apps, documents; `audit()` writes to `audit_log`.
- `pdf.py`: render each page to PNG at 150 dpi (pymupdf); return text layer (may be empty for scans).
- `names.py`: `normalise(name)` = lowercase → replace non-letters with spaces → drop tokens
  `llc, inc, co, corp, corporation, company, ltd` → collapse spaces. `similarity(a,b)` =
  `difflib.SequenceMatcher` ratio of normalised strings.
  (Check: "Volunteer St. Electric, LLC" vs "Volunteer State Electric" ≈ 0.93.)

**Tests:** settings load; audit row written; update/delete on audit_log raises; normalise/similarity values above.
**Commit:** `phase 1: core library`

### Phase 2 — Extraction (AI reads the documents)
- `schemas.py`: every extracted field is `{value, confidence (0–1), source_page, source_text}`;
  `value=None` means "could not read".
- Fields to extract (names used in `extracted_fields.field_name`):
  - **COI:** `insured_name`, `certificate_holder_name`, `gl.each_occurrence`, `gl.general_aggregate`,
    `gl.addl_insd` (true/false/null if no such column), `gl.eff`, `gl.exp`, `auto.combined_single_limit`,
    `auto.exp`, `wc.statutory` (bool), `wc.el_each_accident`, `wc.exp`,
    `description_names_contractor_as_additional_insured` (bool).
  - **W-9:** `legal_name`, `tin_present` (bool), `tin_last4`, `signed` (bool — a visible handwritten
    signature on the signature line), `signed_date`.
    **Never store the full TIN** — only `tin_last4`. This is a privacy rule.
  - **Lien waiver:** `waiver_type` (`conditional_progress | unconditional_progress | conditional_final | unconditional_final`),
    `claimant`, `customer`, `project_name`, `through_date`, `amount`, `signed` (bool).
- Providers (`LLM_PROVIDER`):
  - `mock`: returns the answer-key `truth` values mapped to the field names above, confidence 0.99,
    source_text "mock". For any field listed in `unreadable_fields`, return `value=None, confidence=0.0`.
    (Lets the whole pipeline run offline. Its extraction accuracy is meaningless by design — say so in reports.)
  - `openai` (primary) / `anthropic` (secondary): send **every page image** (+ text layer when present)
    and ask for the JSON schema. Use the SDK's structured-output feature (strict schema). One call per document.
    Build and verify `openai` first with a single document (S01 COI) before running all 58.
- Extraction prompt rules (put in `gate/prompts/*.md`, version `v1`):
  - "Extract only what is printed on this document. If characters are obscured, smudged, cut off or
    illegible, return null with low confidence. **Never infer a value from other fields** (e.g. do not
    assume one policy's expiry equals another's). Copy the exact words you read into source_text."
  - Dates as printed; amounts as printed. Normalisation happens in code.
- `extract.py`: for each document → create `extraction_runs` row (model, prompt_version, timings, status)
  → insert `extracted_fields` → set `documents.status`. **Cache** results in `.cache/` keyed by
  `sha256 + provider + model + prompt_version` so re-runs cost nothing. Log to audit.
- Errors (API failure, bad JSON): retry twice with backoff, then mark run `error` and continue;
  any pay app whose document failed gets HOLD `EXTRACTION_FAILED` in Phase 3.
- **[USER]** if `LLM_PROVIDER` is not `mock` and the key is missing: stop and ask the user to put their
  key in `.env`. Otherwise continue with `mock`.

**Tests:** mock extraction fills all 58 documents; unreadable field stored as NULL; cache hit on second run;
W-9 TIN never stored in full (assert no 9-digit TIN in `extracted_fields`).
**Commit:** `phase 2: extraction with mock, anthropic and openai providers`

### Phase 3 — Rules engine and decisions (plain code decides)
- `rules.py`: pure functions returning a list of `Reason(code, severity, message, detail)`.
  Apply to each pay app with its vendor's latest extracted fields, `rules.yaml`, and `AS_OF_DATE`.
- **Confidence gate first:** for every field a rule needs, if value is null or confidence <
  `extraction.min_confidence_for_decision` (0.80) → add **one** `LOW_CONFIDENCE_FIELD` (HOLD) listing the
  fields, and **skip the rules that depend on those fields** (don't also fire e.g. COI_EXPIRED).
- Reason codes (dedupe: each code at most once per pay app, details list every field involved):

| Code | Severity | Rule |
|---|---|---|
| COI_MISSING | HOLD | no coi.pdf |
| COI_EXPIRED | HOLD | any of gl/auto/wc `exp` < as_of |
| COI_EXPIRING_URGENT | WARN | not expired, and earliest exp is within `urgent_if_expires_within_days` (7) |
| COI_EXPIRING_SOON | WARN | not expired, earliest exp within `warn_if_expires_within_days` (30), and not urgent |
| GL_LIMIT_LOW | HOLD | `gl.each_occurrence` < min **or** `gl.general_aggregate` < min (one code covers both) |
| AUTO_LIMIT_LOW | HOLD | auto CSL < min |
| WC_MISSING | HOLD | `wc.statutory` false, or EL each accident < min |
| ADDL_INSURED_MISSING | HOLD | NOT (`gl.addl_insd` is true OR `description_names_contractor_as_additional_insured` is true) |
| CERT_HOLDER_WRONG | HOLD | certificate holder similarity to every contractor alias < `name_matching.min_similarity` |
| INSURED_NAME_MISMATCH | HOLD | COI insured similarity to vendor < `name_matching.min_similarity` |
| CERT_HOLDER_NAME_CLOSE | WARN | `min_similarity` ≤ best similarity(certificate holder, contractor aliases) < 1.0 |
| INSURED_NAME_CLOSE | WARN | `min_similarity` ≤ similarity(COI insured, vendor name) < 1.0 |
| W9_MISSING | HOLD | no w9.pdf |
| W9_UNSIGNED | HOLD | `signed` false |
| W9_TIN_MISSING | HOLD | `tin_present` false |
| W9_NAME_MISMATCH | WARN | `min_similarity` ≤ similarity(W-9 legal name, vendor name) < 1.0 |
| W9_NAME_DIFFERENT | HOLD | similarity < `name_matching.min_similarity` |
| WAIVER_MISSING | HOLD | no lien_waiver.pdf |
| WAIVER_UNSIGNED | HOLD | `signed` false |
| WAIVER_WRONG_TYPE | HOLD | type not in `allowed_types_before_payment` |
| WAIVER_AMOUNT_MISMATCH | HOLD | |amount − amount_due_this_period| > tolerance (compare in cents) |
| WAIVER_PERIOD_MISMATCH | HOLD | through_date ≠ billing_period_end |
| WAIVER_PROJECT_MISMATCH | HOLD | waiver project name not matching the pay app's project |
| EXTRACTION_FAILED | HOLD | a needed document's extraction errored |

- `decide.py`: decision = HOLD if any HOLD reason, else WARN if any WARN reason, else READY.
  Insert into `decisions` with `reasons_json` (all reasons) and `rules_version`. Audit every decision.
- All thresholds come from `rules.yaml` — no numbers hard-coded in rules.

**Tests:** one unit test per reason code using small hand-built inputs; full mock run gives
**20/20 decisions and exact reason sets** vs the answer key.
**Commit:** `phase 3: rules engine and decisions`

### Phase 4 — Outputs (what finance and subcontractors see)
All files go to `outputs/` (create on each run). Nothing is sent anywhere.
- `messages.py`: for each reason code, (a) a one-line plain-English explanation for finance and
  (b) a friendly "how to fix" sentence for the subcontractor (e.g. COI_EXPIRED → "Please ask your
  insurance agent to send a renewed certificate of insurance showing current policy dates.").
  Write for small businesses: short, specific, no jargon, no blame.
- `tracker.xlsx` (openpyxl): sheets **Summary** (count and $ by decision), **Pay Apps** (vendor, trade,
  pay app id, amount due, decision, reasons in plain English, earliest COI expiry, days left, W-9 status,
  waiver status), **Expiring Soon** (next 30 days), **Documents** (each field, value, confidence).
  Green/amber/red fills for READY/WARN/HOLD; frozen header; filters; currency formats.
- `emails/<vendor_id>.eml` + a row in `email_drafts` (status `draft`) for every vendor with a WARN or
  HOLD reason. One email listing **all** issues. To = vendor contact; Cc = insurance agent when any COI
  reason. Subject like "Action needed before your November payment – Maplewood Middle School Gymnasium".
- `weekly_summary.md` and `.html` for the finance lead: totals; **$ on hold** and why; warnings;
  certificates expiring in 30 days; list of email drafts awaiting approval.
- `teams_alert.json`: a Microsoft Teams Adaptive Card payload (simulated; not posted) with the counts and $ on hold.
- `audit_log.csv`: export of the audit log.

**Tests:** files exist; tracker has 20 pay-app rows; 13 email drafts (7 READY vendors get none);
S20 email mentions both problems; no email contains a full TIN.
**Commit:** `phase 4: tracker, email drafts, weekly summary, Teams card`

### Phase 5 — Evaluation (prove it works)
- `evaluate.py` → `outputs/eval_report.md` and `outputs/eval_report.json`:
  - Decision accuracy (x/20) and **false READY count** (agent READY/WARN but expected HOLD) — headline number.
  - Reason exact-match per case.
  - Field-level accuracy per document type (compare normalised values: money in cents, dates as dates,
    names by normalise() equality, booleans). For `unreadable_fields`, correct = value is null.
  - Table of every mismatch with document, field, expected, got, confidence.
  - States which provider/model/prompt_version produced the run. If provider is `mock`, add a bold note:
    "Extraction accuracy is not meaningful in mock mode."
- `make eval` runs it.
- **Two run commands — never lose approvals or the audit log by accident:**
  - `make demo` = **clean reset** for a fresh demo: `init_db.py` (which first backs up the old database to
    `data/backups/`) → extract → decide → report → eval.
  - `make run` = **re-run without wiping**: extract → decide → report → eval on the existing database.
    New decisions are appended (a new row per run, never overwritten); approvals, email drafts and the
    audit log are kept. The review app and reports always use the **latest** decision per pay app and show
    any earlier approval for the same pay app.
  - An earlier approval **lapses** if a later run changes the pay app to HOLD, or adds a HOLD reason the reviewer
    had not seen when they overrode it. A lapsed approval never produces a QuickBooks bill; a person must decide again.

**Done when:** mock run shows 20/20, false READY = 0.
**[USER]** Then ask the user to put their OpenAI key in `.env` (if not already there) and run
`LLM_PROVIDER=openai make demo`. Report the real numbers. If false READY > 0 or a
decision is wrong, investigate: improve the prompt (bump `prompt_version` to v2), never the answer key
or rules. Re-run and report before/after. Stop after 3 prompt iterations and summarise for the user.
**Commit:** `phase 5: evaluation report`

### Phase 6 — Review app (human in the loop)
Streamlit app `app/app.py` (`make app`). Clean, professional, neutral colours; no logos.
- **Dashboard:** counts and $ by decision; table of pay apps with coloured decision badges; filters.
- **Pay app detail:** decision + every reason in plain English; for each document: the page image
  side by side with the extracted fields (value, confidence bar, source_text); low-confidence fields highlighted.
- **Actions:** `Approve payment` (READY/WARN only) · `Keep on hold` · `Override and release` (HOLD only,
  **requires a written reason** — enforced by the DB too). Each writes `approvals` + `audit_log`.
- **Email drafts:** view/edit subject and body, `Approve` / `Reject` (status changes; nothing is sent).
- **Audit log:** read-only table, newest first.
- Reviewer name from a text box in the sidebar (default "Finance reviewer").

**Tests:** app imports without error; action functions (kept in `gate/review.py`, not in the UI file)
are unit-tested: approve, hold, override-without-note rejected, email approve.
**Commit:** `phase 6: review app`

### Phase 7 — QuickBooks (simulated only; real connection skipped for now)
- `qbo.py` with a **mock adapter only**: for each pay app **approved** in the review app, write the
  vendor record and the Bill that *would* be sent to `outputs/qbo_mock/<payment_app_id>.json`
  (fields shaped like a QuickBooks Online Bill: vendor ref, line amount, due date, memo
  `Compliance: <decision> – <pay app id>`). HOLD pay apps never produce a bill. Audit every write.
- Keep the adapter behind an interface (`QboAdapter`) so a real sandbox adapter can be added later
  without touching the rest of the code. Do **not** implement OAuth or install QuickBooks libraries now,
  and do not ask the user to log in to anything.
- README: one short "Next step: real QuickBooks sandbox" note (free Intuit developer account,
  OAuth login, swap the adapter) — marked as future work.

**Tests:** mock output only for approved pay apps; HOLD never produces a bill; override-with-reason does.
**Commit:** `phase 7: QuickBooks mock adapter`

### Phase 8 — Documentation, hours saved, demo script
- `config/hours.yaml` + `gate/hours.py`: hours saved per month = (manual minutes per document check ×
  documents per month + manual minutes per chase email × emails per month) − (review minutes per pay app ×
  pay apps per month). **All inputs are assumptions with comments; the user will edit them.** Don't use
  vendor marketing numbers as facts. Output a small table in the weekly summary and README.
- `docs/one_pager.md`: problem, how it works, results (pull numbers from `eval_report.json` — never type them),
  hours-saved estimate (with assumptions), what's real vs simulated.
- `docs/automation_card.md`: what it does · inputs · outputs · **who reviews its output** ·
  **what happens when it fails** (API down, unreadable scan, wrong document uploaded, rules file changed) ·
  how to turn it off.
- `docs/build_vs_buy.md`: commercial tools already exist (e.g. GCPay, Billy, Agave, Adaptive, and
  compliance indicators inside Autodesk's construction software). Describe in general terms only; no prices,
  no claims you can't verify; mark "verify before sharing". Then: when a custom Claude-based agent makes sense
  and when buying is better.
- `docs/assumptions.md`: every assumption (limits, retainage 10%, conditional waiver policy, 30/7-day windows,
  0.80 confidence, what's simulated) phrased as questions to confirm with the business.
- `docs/architecture.md`: Mermaid diagram — inputs (vendor list, pay-app export, PDFs) → extraction (LLM) →
  SQLite → rules engine → decisions → review app → outputs (Excel, email drafts, summary, Teams card, QuickBooks mock).
  Mark real vs simulated parts.
- `docs/demo_script.md`: a 3-minute screen-recording script with timestamps:
  0:00 problem · 0:25 run `make demo` · 0:50 dashboard · 1:15 a HOLD with source evidence (S20) ·
  1:45 the smudge case (S08) — agent refuses to guess · 2:10 approve an email draft · 2:30 eval report
  (20/20, 0 false READY) · 2:50 what I'd do next.
- `README.md`: one-paragraph summary, quickstart (`make setup`, `make demo`, `make app`), how to switch
  provider (OpenAI today; Claude is a one-line change in `.env` — state this clearly, since the target
  team's main AI tool is Claude), real vs simulated table, folder map, screenshots placeholder.

**Done when:** all docs exist, numbers in docs match `eval_report.json`, `make test` passes, `make demo` runs clean.
**Commit:** `phase 8: docs, hours saved, demo script`

---

## 6. Definition of done (whole project)
- [ ] `make setup && make demo` works from a fresh clone in mock mode with no keys.
- [ ] Mock: 20/20 decisions, exact reasons, false READY = 0.
- [ ] Real LLM run attempted and reported (if the user provided a key).
- [ ] Review app works: approve, hold, override-with-reason, email approve/reject, audit log.
- [ ] No full tax ID stored or shown anywhere; no real company names; `.env` not committed.
- [ ] `make run` keeps approvals and the audit log; `make demo` backs up before resetting.
- [ ] `make test` green. All phases committed.

---

## 7. Your testing checklist (print this for the user at the end)

1. `make setup` then `make demo` — expect "20/20 correct, 0 false READY" (mock).
2. Put your OpenAI key in `.env`, set `LLM_PROVIDER=openai`, run `make demo` again —
   read `outputs/eval_report.md`. Check S03 (scan), S05 (other layout), S08 (smudge → must be HOLD).
3. Open `outputs/tracker.xlsx` — colours, totals, expiring-soon sheet.
4. Open 2–3 files in `outputs/emails/` — are they friendly and correct? S20 lists both problems?
5. Read `outputs/weekly_summary.html` — would a finance lead understand it in 30 seconds?
6. `make app` — approve a READY payment; try to override a HOLD **without** a reason (must be refused),
   then with a reason; approve an email draft; check the audit log shows all of it.
   Then run `make run` (NOT `make demo`) and confirm your approvals and audit log are still there.
7. Try breaking it: delete a lien waiver PDF, re-run `python scripts/init_db.py` and `make demo` → that
   vendor must go to HOLD `WAIVER_MISSING`. (Then `make data` to restore.)
8. Read `docs/one_pager.md`, `automation_card.md`, `assumptions.md` — edit the wording into your own voice.
9. Edit `config/hours.yaml` with realistic numbers and re-run `make run`.
10. Record the 3-minute video using `docs/demo_script.md`.
