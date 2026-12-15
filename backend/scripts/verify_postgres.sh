#!/usr/bin/env bash
# Verifies migrations (up/down/up) and the P1 seed against a real PostgreSQL 16 (Docker required).
set -euo pipefail
cd "$(dirname "$0")/.."
docker compose up -d db
until docker compose exec -T db pg_isready -U pulse >/dev/null 2>&1; do sleep 1; done
export DATABASE_URL="postgresql+psycopg://pulse:pulse@localhost:5432/pulse"
alembic downgrade base 2>/dev/null || true
alembic upgrade head
PAYTM_MID="" python -m app.cli seed --no-keys
python - <<'PY'
import os
from sqlalchemy import create_engine, text
e = create_engine(os.environ["DATABASE_URL"])
with e.connect() as c:
    for t in ("merchant", "customer", "payment_transaction", "customer_payment_summary"):
        print(t, c.execute(text(f"select count(*) from {t}")).scalar())
PY
alembic downgrade base && alembic upgrade head
echo "PostgreSQL migration + seed OK"
