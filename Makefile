# Prefers Homebrew's native Python on Apple Silicon; override with: make setup PYTHON=python3.12
PYTHON ?= $(shell command -v /opt/homebrew/bin/python3 || command -v python3)
PY := .venv/bin/python

.PHONY: setup data demo run eval test app qbo models

setup:            ## create .venv and install pinned dependencies
	$(PYTHON) -c 'import sys; sys.exit("Python 3.11+ is required") if sys.version_info < (3, 11) else None'
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q --disable-pip-version-check --prefer-binary -r requirements.txt
	@test -f .env || cp .env.example .env
	@echo "Setup complete. Next: make demo"

data:             ## regenerate the fictional documents and rebuild the database (old one is backed up)
	$(PY) scripts/make_data.py
	$(PY) scripts/init_db.py

demo:             ## CLEAN RESET: back up + rebuild the database, then run everything
	$(PY) -m gate init
	$(PY) -m gate all

run:              ## re-run everything WITHOUT wiping approvals or the audit log
	$(PY) -m gate all

eval:             ## compare the latest decisions with the answer key
	$(PY) -m gate eval

test:
	$(PY) -m pytest -q

app:              ## open the review app
	$(PY) -m streamlit run app/app.py

qbo:              ## write simulated QuickBooks bills for approved pay apps
	$(PY) -m gate qbo

models:           ## list the OpenAI models your key can use
	$(PY) -m gate models
