"""Small SQLite helpers and the append-only audit trail."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def now() -> str:
    """Current UTC time as ISO text."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: Path) -> sqlite3.Connection:
    """Open the database with foreign keys on and rows readable by column name."""
    if not path.exists():
        raise FileNotFoundError(f"{path} does not exist. Run 'make demo' (or 'python -m gate init') first.")
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def audit(con: sqlite3.Connection, actor: str, action: str, entity: str,
          entity_id: str | int | None = None, details: dict[str, Any] | None = None) -> None:
    """Record something that happened. Rows can never be changed or removed."""
    con.execute(
        "INSERT INTO audit_log (at, actor, action, entity, entity_id, details_json) VALUES (?,?,?,?,?,?)",
        (now(), actor, action, entity, None if entity_id is None else str(entity_id),
         json.dumps(details) if details else None))


def vendors(con: sqlite3.Connection) -> dict[str, sqlite3.Row]:
    """All subcontractors, keyed by vendor_id."""
    return {r["vendor_id"]: r for r in con.execute("SELECT * FROM subcontractors ORDER BY vendor_id")}


def pay_apps(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """All monthly bills."""
    return con.execute("SELECT * FROM pay_apps ORDER BY payment_app_id").fetchall()


def documents(con: sqlite3.Connection, vendor_id: str | None = None) -> list[sqlite3.Row]:
    """Received documents, optionally for one vendor."""
    if vendor_id is None:
        return con.execute("SELECT * FROM documents ORDER BY document_id").fetchall()
    return con.execute("SELECT * FROM documents WHERE vendor_id=? ORDER BY document_id", (vendor_id,)).fetchall()


def latest_decisions(con: sqlite3.Connection) -> list[sqlite3.Row]:
    """The most recent decision for each pay app, joined with the bill and the vendor."""
    return con.execute("""
        SELECT d.*, p.vendor_id, p.project_id, p.project_name, p.amount_due_this_period,
               p.billing_period_start, p.billing_period_end, p.application_number,
               s.vendor_name, s.trade, s.contact_name, s.contact_email, s.insurance_agent_email
        FROM decisions d
        JOIN pay_apps p USING (payment_app_id)
        JOIN subcontractors s USING (vendor_id)
        WHERE d.decision_id = (SELECT MAX(decision_id) FROM decisions x WHERE x.payment_app_id = d.payment_app_id)
        ORDER BY p.payment_app_id""").fetchall()


def latest_run(con: sqlite3.Connection, document_id: int) -> sqlite3.Row | None:
    """The most recent attempt at reading a document, whether or not it worked."""
    return con.execute("SELECT * FROM extraction_runs WHERE document_id=? ORDER BY run_id DESC LIMIT 1",
                       (document_id,)).fetchone()


def run_fields(con: sqlite3.Connection, run_id: int) -> list[sqlite3.Row]:
    """Every value read in one extraction run."""
    return con.execute("SELECT * FROM extracted_fields WHERE run_id=? ORDER BY field_id", (run_id,)).fetchall()
