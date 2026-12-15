"""Operations CLI.   python -m app.cli <command>   (run from backend/)

  init-db            create tables directly (local dev only; production uses `alembic upgrade head`)
  seed               (schema must exist) load the P1 data foundation into the database + Paytm connection from env + API keys
  create-api-key     mint an API key for a merchant (printed once; only its hash is stored)
  reconcile          re-query unresolved Paytm orders (run from cron, e.g. every 5 minutes)
  refresh-summaries  re-age customer recency/segments (run daily)
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from sqlalchemy import inspect, select

from .config import load_settings
from .context import AppContext, default_client_factory
from .database import Base, make_engine, make_session_factory, session_scope
from .models import Merchant
from .p1_bridge import ensure_p1_importable
from .services.customers import recompute_all_summaries
from .services.reconcile import reconcile_unresolved
from .services.seed import create_api_key, ensure_paytm_connection, seed_from_p1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    sp = sub.add_parser("seed")
    sp.add_argument("--p1-dir", default=None)
    sp.add_argument("--no-keys", action="store_true", help="do not mint API keys for seeded merchants")
    sp.add_argument("--expanded-dataset", action="store_true",
                    help="seed the 12 synthetic shops of the user-supplied AI merchant dataset instead of P1's generator output")
    kp = sub.add_parser("create-api-key")
    kp.add_argument("merchant_id")
    kp.add_argument("--label", default="default")
    sub.add_parser("reconcile")
    sub.add_parser("refresh-summaries")
    ev = sub.add_parser("evaluate-ml", help="chronological ML/forecast evaluation on P1 data -> docs/ML_EVALUATION.md")
    ev.add_argument("--out", default=None)
    ev.add_argument("--legacy-p1", action="store_true", help="use the slower P1 recomputation evaluator instead of the installed expanded dataset")
    sub.add_parser("demo-reset", help="(re)build the eight DEMO scenario merchants")
    args = ap.parse_args(argv)

    settings = load_settings()
    ensure_p1_importable(settings.p1_project_dir)
    engine = make_engine(settings.database_url)
    sf = make_session_factory(engine)

    if args.cmd == "init-db":
        Base.metadata.create_all(engine)
        print("tables created")
    elif args.cmd == "seed":
        if not inspect(engine).has_table("merchant"):
            print("Database schema missing. Run `alembic upgrade head` (or `python -m app.cli init-db` for a throwaway "
                  "local database) first.", file=sys.stderr)
            return 2
        with session_scope(sf) as db:
            p1_dir = args.p1_dir
            if args.expanded_dataset:
                from pathlib import Path
                p1_dir = Path(__file__).resolve().parents[1] / "data" / "pulse_ai_merchant_p1_format"
            counts = seed_from_p1(db, settings, p1_dir=p1_dir)
            print("seeded:", counts)
            conn = ensure_paytm_connection(db, settings)
            print("paytm connection:", f"{conn.merchant_id} -> MID {conn.mid} ({conn.environment})" if conn
                  else "none (PAYTM_MID not set)")
            if not args.no_keys:
                for mid in db.scalars(select(Merchant.merchant_id).where(Merchant.is_synthetic.is_(True))):
                    print(f"API key for {mid}: {create_api_key(db, mid, 'seed')}")
                print("^ shown once; store them safely (only hashes are kept)")
    elif args.cmd == "create-api-key":
        with session_scope(sf) as db:
            if db.get(Merchant, args.merchant_id) is None:
                print("unknown merchant", file=sys.stderr)
                return 1
            print(create_api_key(db, args.merchant_id, args.label))
    elif args.cmd == "reconcile":
        ctx = AppContext(settings, sf, default_client_factory(settings))
        r = reconcile_unresolved(ctx)
        print(f"checked={r.checked} updated={r.updated} errors={r.errors} notes={r.notes}")
    elif args.cmd == "refresh-summaries":
        with session_scope(sf) as db:
            n = sum(recompute_all_summaries(db, settings, m) for m in db.scalars(select(Merchant.merchant_id)))
        print(f"refreshed {n} customers as of {date.today()}")
    elif args.cmd == "evaluate-ml":
        from pathlib import Path
        from .intelligence.evaluate import run
        out = Path(args.out) if args.out else Path(__file__).resolve().parents[2] / "docs"
        project_root = settings.p1_project_dir.resolve().parent
        expanded = project_root / "backend" / "data" / "pulse_ai_merchant_expanded" / "customer_behavior_snapshots.csv"
        if expanded.exists() and not args.legacy_p1:
            from .intelligence.dataset_evaluate import run_dataset
            r = run_dataset(project_root, out)
            p = r["propensity"]
            d = p["promotion_decision"]
            print(f"wrote {out / 'ML_EVALUATION.md'}; dataset={r['dataset']['name']} "
                  f"best={p['selected_model']} auc={p['selected_temporal_test']['roc_auc']} "
                  f"auc_gain={d['gate']['actual_auc_gain']} ece={d['gate']['actual_ece']} "
                  f"demo_eligible={d['demo_runtime_eligible']} production_eligible=False")
        else:
            r = run(settings.p1_project_dir, out)
            d = r["propensity"]["decision"]
            print(f"wrote {out / 'ML_EVALUATION.md'}; best={d['best_trained_model']} "
                  f"auc_gain={d['auc_gain_vs_deterministic']} ship={d['ship_trained_model']}")
    elif args.cmd == "demo-reset":
        from .demo.scenarios import build_all
        with session_scope(sf) as db:
            for r in build_all(db, settings):
                print(f"{r['merchant_id']}: {r['title']} (expected {', '.join(r['expected'])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
