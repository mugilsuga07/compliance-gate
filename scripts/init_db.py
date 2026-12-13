"""
init_db.py - creates data/compliance.db from db/schema.sql and loads:
  - the vendor list         (data/subcontractors.csv)
  - the pay-app export      (data/pay_apps_nov2026.csv)
  - every received document (data/documents/*/*.pdf), with a fingerprint (sha256)
Every load step is written to the append-only audit log.

Run:  python scripts/init_db.py          (rebuilds the database from scratch)
The previous database, with its approvals and audit log, is copied to data/backups/ first.
"""

import csv, hashlib, json, shutil, sqlite3
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "compliance.db"
SCHEMA = ROOT / "db" / "schema.sql"
DATA = ROOT / "data"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def audit(con, action, entity, entity_id=None, details=None, actor="agent"):
    con.execute("INSERT INTO audit_log (at, actor, action, entity, entity_id, details_json) VALUES (?,?,?,?,?,?)",
                (now(), actor, action, entity, entity_id, json.dumps(details) if details else None))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if DB.exists():                                   # keep history: back up, never just delete
        backups = DB.parent / "backups"
        backups.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        shutil.copy2(DB, backups / f"compliance-{stamp}.db")
        print(f"previous database backed up to data/backups/compliance-{stamp}.db")
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA.read_text())

    with open(DATA / "subcontractors.csv") as f:
        rows = list(csv.DictReader(f))
    con.executemany("""INSERT INTO subcontractors VALUES
        (:vendor_id,:vendor_name,:trade,:csi_code,:contact_name,:contact_email,:contact_phone,
         :address,:contract_sum,:insurance_agent_email,:insurance_agent_phone)""", rows)
    audit(con, "load_vendors", "subcontractors", details={"rows": len(rows)})

    with open(DATA / "pay_apps_nov2026.csv") as f:
        pas = list(csv.DictReader(f))
    for p in pas:
        con.execute("""INSERT INTO pay_apps VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
            p["payment_app_id"], p["vendor_id"], int(p["application_number"]), p["project_id"],
            p["project_name"], p["contract_number"], p["billing_period_start"], p["billing_period_end"],
            float(p["contract_sum_to_date"]), float(p["work_completed_previous"]),
            float(p["work_completed_this_period"]), float(p["retainage_percent"]),
            float(p["retainage_this_period"]), float(p["amount_due_this_period"]),
            p["status"], p["submitted_at"], json.dumps(p)))
    audit(con, "load_pay_apps", "pay_apps", details={"rows": len(pas), "source": "pay_apps_nov2026.csv"})

    n = 0
    for pdf in sorted((DATA / "documents").glob("*/*.pdf")):
        vendor_id = "V-" + pdf.parent.name.split("_")[0]
        doc_type = pdf.stem                        # coi / w9 / lien_waiver
        cur = con.execute("""INSERT INTO documents (vendor_id, doc_type, file_path, sha256, received_at)
                             VALUES (?,?,?,?,?)""",
                          (vendor_id, doc_type, str(pdf.relative_to(DATA)), sha256(pdf), now()))
        audit(con, "receive_document", "documents", str(cur.lastrowid),
              {"vendor_id": vendor_id, "doc_type": doc_type})
        n += 1
    con.commit()

    print(f"database: {DB.relative_to(ROOT)}")
    for t in ["subcontractors", "pay_apps", "documents", "audit_log"]:
        print(f"  {t:15} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>3} rows")
    con.close()


if __name__ == "__main__":
    main()
