"""Command line: python -m gate <command>."""
from __future__ import annotations

import argparse
import subprocess
import sys

from gate import db
from gate.decide import decide_all
from gate.docs import update_docs
from gate.evaluate import evaluate, headline
from gate.extract import cost_line, extract_all
from gate.providers import ProviderConfigError
from gate.qbo import send_approved_bills
from gate.report import build_all
from gate.settings import Settings, load_settings


def cmd_init(settings: Settings) -> None:
    """Back up and rebuild the database."""
    subprocess.run([sys.executable, str(settings.root / "scripts" / "init_db.py")], check=True)


def cmd_extract(settings: Settings) -> None:
    """Have the AI read every document."""
    con = db.connect(settings.db_path)
    s = extract_all(settings, con)
    print(f"extract: {s.documents} documents, {s.from_cache} from cache, {s.errors} errors ({settings.model})")
    print(f"         {cost_line(settings, s)}")


def cmd_decide(settings: Settings) -> None:
    """Apply the rules to every pay app."""
    counts = decide_all(settings, db.connect(settings.db_path))
    print("decide:  " + ", ".join(f"{counts[d]} {d}" for d in ("READY", "WARN", "HOLD")))


def cmd_report(settings: Settings) -> None:
    """Write the tracker, email drafts, summary, Teams card and audit export."""
    paths = build_all(settings, db.connect(settings.db_path))
    emails = sum(p.suffix == ".eml" for p in paths)
    print(f"report:  {len(paths)} files in outputs/, including {emails} email drafts (nothing was sent)")


def cmd_eval(settings: Settings) -> None:
    """Compare with the answer key."""
    result = evaluate(settings, db.connect(settings.db_path))
    print(f"eval:    {headline(result)} ({', '.join(result['models'])}). See outputs/eval_report.md")


def cmd_docs(settings: Settings) -> None:
    """Copy the latest results into the README and one-pager."""
    print(f"docs:    results updated in {', '.join(update_docs(settings))}")


def cmd_all(settings: Settings) -> None:
    """Everything except rebuilding the database."""
    for step in (cmd_extract, cmd_decide, cmd_report, cmd_eval, cmd_docs):
        step(settings)


def cmd_qbo(settings: Settings) -> None:
    """Write simulated QuickBooks bills for approved pay apps."""
    sent = send_approved_bills(settings, db.connect(settings.db_path))
    print(f"qbo:     {len(sent)} simulated bills in outputs/qbo_mock/ (nothing was sent to QuickBooks)")


def cmd_models(settings: Settings) -> None:
    """List the OpenAI models this key can use."""
    from gate.providers.openai_provider import list_models
    print("\n".join(list_models(settings)))


COMMANDS = {"init": cmd_init, "extract": cmd_extract, "decide": cmd_decide, "report": cmd_report, "eval": cmd_eval, "docs": cmd_docs,
            "all": cmd_all, "qbo": cmd_qbo, "models": cmd_models}


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m gate", description="Subcontractor Compliance Gate")
    parser.add_argument("command", choices=COMMANDS)
    args = parser.parse_args()
    try:
        COMMANDS[args.command](load_settings())
    except (ProviderConfigError, FileNotFoundError, ValueError) as exc:
        print(f"Cannot continue: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
