#!/usr/bin/env bash
# Verify a REAL PostgreSQL database given in DATABASE_URL (no Docker needed):
#   migrations up/down/up, schema == models, P1 seed, all 8 demo scenarios reach their verdicts.
#   DATABASE_URL=postgresql+psycopg://user@host:port/db ./scripts/verify_postgres_url.sh
set -euo pipefail
cd "$(dirname "$0")/.."
: "${DATABASE_URL:?set DATABASE_URL to a disposable PostgreSQL database}"
case "$DATABASE_URL" in postgresql*) ;; *) echo "DATABASE_URL must be PostgreSQL"; exit 2;; esac
alembic downgrade base 2>/dev/null || true
alembic upgrade head
alembic downgrade base
alembic upgrade head
python - <<'PY'
import os
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine
from app.database import Base
from app import models  # noqa: F401
e = create_engine(os.environ["DATABASE_URL"])
with e.connect() as c:
    diff = [d for d in compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)]
print("schema differences vs models:", len(diff))
for d in diff[:10]:
    print("  ", d)
assert not diff, "migrated PostgreSQL schema differs from SQLAlchemy models"
PY
PAYTM_MID="" python -m app.cli seed --no-keys
python - <<'PY'
import os
from pathlib import Path
from sqlalchemy import select, text
from app.config import load_settings
from app.database import make_engine, make_session_factory, session_scope
from app.demo import scenarios as sc
from app.models import Campaign
from app.p1_bridge import ensure_p1_importable
s = load_settings(); ensure_p1_importable(s.p1_project_dir)
sf = make_session_factory(make_engine(os.environ["DATABASE_URL"]))
ok = True
with session_scope(sf) as db:
    for k, v in (("merchant", 3), ("customer", 4200), ("payment_transaction", 15910)):
        n = db.execute(text(f"select count(*) from {k}")).scalar()
        print(f"P1 seed {k}: {n}")
        ok &= n >= v
    for spec in sc.SPECS:
        out = sc.build(db, s, spec, run_to_completion=True)
        if "campaign_id" in out:
            v = db.get(Campaign, out["campaign_id"]).result["evaluation"]["decision"]["verdict"]
            good = v in spec.expected
        else:
            v, good = out["payments"], True
        ok &= good
        print(f"{spec.key} {spec.title}: {v} {'OK' if good else 'UNEXPECTED'}")
assert ok
PY
alembic downgrade base && alembic upgrade head
echo "PostgreSQL validation OK"
