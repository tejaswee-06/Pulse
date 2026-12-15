#!/usr/bin/env bash
# One command that installs dependencies and runs EVERYTHING locally testable.
#   ./scripts/run_all_checks.sh            (from backend/)   -> P1 suite, backend suite, Alembic on SQLite
#   WITH_POSTGRES=1 ./scripts/run_all_checks.sh              -> additionally PostgreSQL (needs Docker)
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(cd .. && pwd)"
PY="${PYTHON:-python3}"

if [ ! -d "$ROOT/.venv" ]; then "$PY" -m venv "$ROOT/.venv"; fi
# shellcheck disable=SC1091
source "$ROOT/.venv/bin/activate" 2>/dev/null || source "$ROOT/.venv/Scripts/activate"
python -m pip install -q --upgrade pip
python -m pip install -q -r requirements.txt
python -m pip install -q -r requirements-ml-extras.txt   # lightgbm is needed by the saved SKU-forecast model (test_copilot)
python -m pip install -q -r "$ROOT/PULSE-P1-DATA-ENGINEERING/requirements.txt"

echo "== 1/4  P1 data-engineering suite =="
( cd "$ROOT/PULSE-P1-DATA-ENGINEERING" && PYTHONPATH=src python -m pytest -q )

echo "== 2/4  Backend suite =="
python -m pytest -q

echo "== 3/4  Alembic upgrade / downgrade on a scratch SQLite file =="
T="$(mktemp -d)"; export DATABASE_URL="sqlite:///$T/check.db"
alembic upgrade head && alembic downgrade base && alembic upgrade head
python -m app.cli --help >/dev/null

if [ "${WITH_POSTGRES:-0}" = "1" ]; then
  echo "== 4/4  PostgreSQL =="
  bash scripts/verify_postgres.sh
else
  echo "== 4/4  PostgreSQL skipped (set WITH_POSTGRES=1; needs Docker) =="
fi
echo "ALL REQUESTED CHECKS PASSED"
