"""Shared fixtures. Tests work on a temporary copy and never touch the real database or outputs."""
from __future__ import annotations

import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from gate import db
from gate.settings import ROOT, Settings, load_settings


def build_project(target: Path) -> Settings:
    """Copy the inputs to a temporary folder and build a fresh database there, in mock mode."""
    for name in ("config", "db", "scripts", "docs"):
        if (ROOT / name).exists():
            shutil.copytree(ROOT / name, target / name)
    shutil.copytree(ROOT / "data", target / "data", ignore=shutil.ignore_patterns("*.db", "backups"))
    subprocess.run([sys.executable, str(target / "scripts" / "init_db.py")], check=True, capture_output=True)
    return load_settings(target, provider="mock", as_of=date(2026, 12, 15))


@pytest.fixture
def project(tmp_path: Path) -> Settings:
    return build_project(tmp_path)


@pytest.fixture
def con(project: Settings):
    connection = db.connect(project.db_path)
    yield connection
    connection.close()
