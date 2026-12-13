-- Subcontractor Compliance Gate: SQLite schema
-- Source systems (project software, accounting) stay the source of truth for
-- bills and vendors; this database stores the AGENT'S OWN WORK: what it read,
-- what it decided, who approved, and an append-only audit trail.

PRAGMA foreign_keys = ON;

-- Vendor master, loaded from the contractor's vendor list
CREATE TABLE subcontractors (
    vendor_id             TEXT PRIMARY KEY,
    vendor_name           TEXT NOT NULL,
    trade                 TEXT,
    csi_code              TEXT,
    contact_name          TEXT,
    contact_email         TEXT,
    contact_phone         TEXT,
    address               TEXT,
    contract_sum          REAL,
    insurance_agent_email TEXT,
    insurance_agent_phone TEXT
);

-- Monthly bills, loaded from the project software's pay-app export
CREATE TABLE pay_apps (
    payment_app_id             TEXT PRIMARY KEY,
    vendor_id                  TEXT NOT NULL REFERENCES subcontractors(vendor_id),
    application_number         INTEGER,
    project_id                 TEXT,
    project_name               TEXT,
    contract_number            TEXT,
    billing_period_start       TEXT NOT NULL,          -- ISO date
    billing_period_end         TEXT NOT NULL,
    contract_sum_to_date       REAL,
    work_completed_previous    REAL,
    work_completed_this_period REAL,
    retainage_percent          REAL,
    retainage_this_period      REAL,
    amount_due_this_period     REAL NOT NULL,
    status                     TEXT,
    submitted_at               TEXT,
    raw_json                   TEXT                    -- the record exactly as received
);

-- Every PDF received (certificate, W-9, lien waiver)
CREATE TABLE documents (
    document_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_id    TEXT NOT NULL REFERENCES subcontractors(vendor_id),
    doc_type     TEXT NOT NULL CHECK (doc_type IN ('coi', 'w9', 'lien_waiver')),
    file_path    TEXT NOT NULL,
    sha256       TEXT NOT NULL UNIQUE,                 -- same file twice = caught
    received_at  TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'received'
                 CHECK (status IN ('received', 'extracted', 'failed'))
);

-- One row each time the AI reads a document
CREATE TABLE extraction_runs (
    run_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id     INTEGER NOT NULL REFERENCES documents(document_id),
    model           TEXT NOT NULL,                     -- e.g. which AI model / "mock"
    prompt_version  TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    status          TEXT NOT NULL CHECK (status IN ('running', 'ok', 'error')),
    error           TEXT,
    from_cache      INTEGER NOT NULL DEFAULT 0,        -- 1 = reused an earlier reading, cost nothing
    input_tokens    INTEGER NOT NULL DEFAULT 0,        -- billed on this run (0 when cached)
    output_tokens   INTEGER NOT NULL DEFAULT 0
);

-- Each value the AI read, with how sure it was and where it found it
CREATE TABLE extracted_fields (
    field_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER NOT NULL REFERENCES extraction_runs(run_id),
    document_id  INTEGER NOT NULL REFERENCES documents(document_id),
    field_name   TEXT NOT NULL,                        -- e.g. gl.exp, waiver.amount
    value        TEXT,                                 -- NULL = could not read
    confidence   REAL CHECK (confidence BETWEEN 0 AND 1),
    source_page  INTEGER,
    source_text  TEXT                                  -- the words it was read from
);

-- The gate's decision for each bill
CREATE TABLE decisions (
    decision_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    payment_app_id  TEXT NOT NULL REFERENCES pay_apps(payment_app_id),
    decision        TEXT NOT NULL CHECK (decision IN ('READY', 'WARN', 'HOLD')),
    reasons_json    TEXT NOT NULL,                     -- every reason, not just the first
    rules_version   TEXT NOT NULL,                     -- which rules file was used
    decided_at      TEXT NOT NULL
);

-- What a person did with each decision
CREATE TABLE approvals (
    approval_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    decision_id  INTEGER NOT NULL REFERENCES decisions(decision_id),
    action       TEXT NOT NULL CHECK (action IN
                 ('approve_payment', 'keep_on_hold', 'override_release')),
    actor        TEXT NOT NULL,
    note         TEXT,
    acted_at     TEXT NOT NULL,
    -- releasing a HOLD by hand always needs a written reason
    CHECK (action != 'override_release' OR (note IS NOT NULL AND length(trim(note)) > 0))
);

-- Reminder emails to subcontractors: drafted by the agent, approved by a person
CREATE TABLE email_drafts (
    draft_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    vendor_id    TEXT NOT NULL REFERENCES subcontractors(vendor_id),
    decision_id  INTEGER REFERENCES decisions(decision_id),
    to_addr      TEXT NOT NULL,
    cc_addr      TEXT,                                 -- insurance agent, for certificate problems
    subject      TEXT NOT NULL,
    body         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'draft'
                 CHECK (status IN ('draft', 'approved', 'rejected', 'sent')),
    created_at   TEXT NOT NULL,
    reviewed_by  TEXT,
    reviewed_at  TEXT
);

-- Append-only history of everything that happened
CREATE TABLE audit_log (
    log_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    at            TEXT NOT NULL,
    actor         TEXT NOT NULL,                       -- 'agent' or a person's name
    action        TEXT NOT NULL,
    entity        TEXT NOT NULL,
    entity_id     TEXT,
    details_json  TEXT
);

-- Lock the audit log: rows can be added, never changed or removed
CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;

CREATE INDEX idx_docs_vendor     ON documents(vendor_id, doc_type);
CREATE INDEX idx_fields_doc      ON extracted_fields(document_id, field_name);
CREATE INDEX idx_decisions_payapp ON decisions(payment_app_id);
