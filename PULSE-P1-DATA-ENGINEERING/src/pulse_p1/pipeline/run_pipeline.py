"""PULSE P1 pipeline stages and command-line interface.

    pulse-p1 generate        # 1. six-month synthetic dataset (raw + metadata + scenario truth)
    pulse-p1 validate        # 2. data-quality validation of raw data (reports only)
    pulse-p1 preprocess      # 3. validation + cleaning -> processed tables, quarantine, purchase ledger
    pulse-p1 features        # 4. customer features + RFM
    pulse-p1 segment         # 6. eligibility + segments + segment summaries
    pulse-p1 merchant-metrics# 5. merchant metrics + daily/weekly/monthly summaries
    pulse-p1 evidence        # 7. repeat-purchase metrics + traceable evidence
    pulse-p1 export          # 8. CustomerFeaturePack, MerchantEvidencePack, DataQualityReport
    pulse-p1 all             # 9. everything above, in order
(10. tests: ``pytest``)

Every stage reads its inputs from disk, so any stage can be re-run on its own.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from ..analytics.customer_features import attach_excluded_counts, compute_customer_features
from ..analytics.merchant_metrics import merchant_core_metrics, period_summaries
from ..analytics.repeat_purchase import repeat_purchase_for_merchant
from ..analytics.rfm import rfm_merchant_summary
from ..evidence.evidence_builder import build_evidence_refs, data_freshness, signal_evidence
from ..exports.customer_feature_pack import export_customer_feature_pack
from ..exports.data_quality_pack import export_data_quality
from ..exports.merchant_evidence_pack import build_merchant_pack, export_merchant_packs
from ..generator import generate_dataset
from ..ingestion.loader import load_raw
from ..preprocessing.cleaning import build_processed
from ..schemas import SCHEMA_VERSION, Transaction, write_data_dictionary
from ..segmentation.eligibility import compute_eligibility
from ..segmentation.segment_customers import assign_segments, segment_summaries
from ..settings import PROJECT_ROOT, Settings, load_settings
from ..utils import get_logger, read_table, setup_logging, sha256_dataframe, to_jsonable, write_json, write_table
from ..validation.data_quality import run_validation
from ..validation.quality_report import build_quality_report
from ..validation.validation_rules import RULES

log = get_logger("pulse_p1.pipeline")
TZ = ZoneInfo("Asia/Kolkata")


# --------------------------------------------------------------------------- context
def load_context(s: Settings) -> dict[str, Any]:
    p = s.metadata_dir / "generator_metadata.json"
    if not p.exists():
        raise FileNotFoundError(f"{p} missing — run `pulse-p1 generate` first.")
    meta = json.loads(p.read_text())
    hs = date.fromisoformat(meta["history_start_date"])
    he = date.fromisoformat(meta["history_end_date"])
    ad = date.fromisoformat(s.analytics["analysis_date"]) if s.analytics.get("analysis_date") else he
    if not hs <= ad <= he:
        raise ValueError(f"analysis_date {ad} outside history {hs}..{he}")
    return {"meta": meta, "history_start": hs, "history_end": he, "analysis_date": ad,
            "analysis_days": (ad - hs).days + 1, "as_of": pd.Timestamp(meta["as_of_timestamp"]),
            "dataset_id": meta["dataset_id"], "calc_ts": datetime.now(TZ).replace(microsecond=0)}


def _to_date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.date


def load_processed(s: Settings, ctx: dict[str, Any]) -> dict[str, pd.DataFrame]:
    d = s.processed_dir
    clean = read_table(d / "transactions_clean")
    clean["transaction_date"] = _to_date(clean["transaction_date"])
    ledger = read_table(d / "purchase_ledger")
    ledger["purchase_date"] = _to_date(ledger["purchase_date"])
    ad = ctx["analysis_date"]
    clean, ledger = clean[clean["transaction_date"] <= ad], ledger[ledger["purchase_date"] <= ad]
    return {"clean": clean.reset_index(drop=True), "ledger": ledger.reset_index(drop=True),
            "customers": read_table(d / "customers_clean"),
            "quarantine": read_table(d / "quarantine_transactions"),
            "merchants": read_table(d / "merchants_clean")}


# --------------------------------------------------------------------------- stages
def stage_generate(s: Settings) -> dict[str, Any]:
    return generate_dataset(s)


def _validate(s: Settings, write_processed: bool) -> dict[str, Any]:
    ctx = load_context(s)
    tables, manifest = load_raw(s.raw_dir)
    vr = run_validation(tables, s.analytics, ctx["as_of"])
    processed = build_processed(vr)
    # schema check of every cleaned transaction against the pydantic model
    sample = processed["transactions_clean"]
    for row in sample[[c for c in Transaction.model_fields if c in sample.columns]].to_dict("records"):
        Transaction.model_validate({k: (None if isinstance(v, float) and pd.isna(v) else v) for k, v in row.items()})
    files = {"issues": "reports/dq_issues.csv", "quarantine_transactions": "processed/quarantine_transactions.csv",
             "quarantine_customers": "processed/quarantine_customers.csv",
             "quarantine_consent_events": "processed/quarantine_consent_events.csv"}
    report = build_quality_report(vr, processed, s.analytics, ctx["dataset_id"], SCHEMA_VERSION, files)
    report["raw_inputs"] = manifest
    export_data_quality(report, vr.issues, s.reports_dir)
    if write_processed:
        for name, df in processed.items():
            write_table(df, s.processed_dir / name)
        out_manifest = {"generated_at": ctx["calc_ts"], "raw_inputs": manifest,
                        "outputs": {n: {"rows": len(df), "content_sha256": sha256_dataframe(df)}
                                    for n, df in processed.items()}}
        write_json(to_jsonable(out_manifest), s.processed_dir / "processing_manifest.json")
    log.info("DQ: %s", {k: v["dq_status"] for k, v in report["by_merchant"].items()})
    return report


def stage_validate(s: Settings) -> dict[str, Any]:
    return _validate(s, write_processed=False)


def stage_preprocess(s: Settings) -> dict[str, Any]:
    return _validate(s, write_processed=True)


def stage_features(s: Settings) -> pd.DataFrame:
    ctx = load_context(s)
    p = load_processed(s, ctx)
    issues = pd.read_csv(s.reports_dir / "dq_issues.csv")
    f = compute_customer_features(p["ledger"], p["clean"], p["customers"], issues, ctx["analysis_date"],
                                  s.analytics, ctx["calc_ts"])
    f = attach_excluded_counts(f, p["quarantine"])
    write_table(f, s.features_dir / "customer_features_base")
    write_json(to_jsonable({"analysis_date": ctx["analysis_date"], "lookback_days": s.analytics["windows"]["rfm_lookback_days"],
                            "merchants": rfm_merchant_summary(f)}), s.features_dir / "rfm_summary.json")
    log.info("Features: %d customer rows", len(f))
    return f


def stage_segment(s: Settings) -> list[dict]:
    ctx = load_context(s)
    p = load_processed(s, ctx)
    f = read_table(s.features_dir / "customer_features_base")
    el = compute_eligibility(p["customers"])
    seg = assign_segments(f, s.analytics["segments"])
    sums = segment_summaries(seg, el, s.analytics["segments"], ctx["analysis_date"])
    write_table(el, s.segments_dir / "customer_eligibility")
    write_table(seg, s.segments_dir / "customer_segments")
    write_json(to_jsonable({"analysis_date": ctx["analysis_date"], "segments": sums}), s.segments_dir / "segment_summaries.json")
    log.info("Segments: %s", seg.groupby(["merchant_id", "segment_key"]).size().to_dict())
    return sums


def stage_merchant_metrics(s: Settings) -> dict[str, Any]:
    ctx = load_context(s)
    p = load_processed(s, ctx)
    f = read_table(s.features_dir / "customer_features_base")
    el = read_table(s.segments_dir / "customer_eligibility")
    seg = read_table(s.segments_dir / "customer_segments")
    core = {mid: merchant_core_metrics(mid, p["customers"], p["clean"], p["ledger"], f, el, seg,
                                       ctx["analysis_date"], s.analytics)
            for mid in sorted(p["merchants"]["merchant_id"])}
    per = period_summaries(p["clean"], p["ledger"], p["customers"], ctx["history_start"], ctx["analysis_days"],
                           int(s.analytics["windows"]["monthly_period_days"]))
    for name, df in per.items():
        write_table(df, s.features_dir / f"merchant_{name}_summary")
    write_json(to_jsonable({"analysis_date": ctx["analysis_date"], "metric_version": s.analytics["versions"]["metric_version"],
                            "merchants": core}), s.features_dir / "merchant_metrics.json")
    return core


def stage_evidence(s: Settings) -> dict[str, Any]:
    ctx = load_context(s)
    p = load_processed(s, ctx)
    el = read_table(s.segments_dir / "customer_eligibility")
    eligible = set(el.loc[el["eligibility_status"] == "ELIGIBLE", "customer_id"])
    snapshot = sha256_dataframe(p["ledger"])
    out, evs = {}, []
    for mid in sorted(p["merchants"]["merchant_id"]):
        rp, ev = repeat_purchase_for_merchant(p["ledger"], p["customers"], mid, ctx["analysis_date"],
                                              ctx["history_start"], ctx["analysis_days"], s.analytics, eligible,
                                              s.analytics["versions"]["rule_version"], snapshot)
        out[mid] = rp
        evs.append(ev)
        pr = rp["primary"]
        log.info("%s repeat rate (%dd): prev=%s cur=%s change=%s pp", mid, pr["window_days"], pr["previous"]["rate"],
                 pr["current"]["rate"], pr["absolute_change_pp"])
    evidence = pd.concat(evs, ignore_index=True)
    write_table(evidence, s.evidence_dir / "repeat_purchase_evidence")
    write_json(to_jsonable({"analysis_date": ctx["analysis_date"], "snapshot_sha256": snapshot, "merchants": out}),
               s.evidence_dir / "repeat_purchase_metrics.json")
    return out


def stage_export(s: Settings) -> dict[str, Any]:
    ctx = load_context(s)
    p = load_processed(s, ctx)
    cfg = s.analytics
    f = read_table(s.features_dir / "customer_features_base")
    el = read_table(s.segments_dir / "customer_eligibility")
    seg = read_table(s.segments_dir / "customer_segments")
    sums = json.loads((s.segments_dir / "segment_summaries.json").read_text())["segments"]
    for x in sums:
        x["analysis_date"] = date.fromisoformat(x["analysis_date"])
    core = json.loads((s.features_dir / "merchant_metrics.json").read_text())["merchants"]
    rpj = json.loads((s.evidence_dir / "repeat_purchase_metrics.json").read_text())
    dq = json.loads((s.reports_dir / "data_quality_report.json").read_text())
    snapshot = rpj["snapshot_sha256"]
    for col in ("first_purchase_date", "last_purchase_date", "analysis_date"):
        f[col] = pd.to_datetime(f[col]).dt.date.where(f[col].notna(), None)

    exp = s.exports_dir
    cfp = export_customer_feature_pack(f, seg, el, sums, exp / "customer_feature_pack", ctx["dataset_id"],
                                       ctx["analysis_date"], cfg, ctx["calc_ts"], dq)
    aliases = dict(zip(p["merchants"]["merchant_id"], p["merchants"]["merchant_name_or_alias"]))
    history = {"history_start": ctx["history_start"], "history_end": ctx["history_end"],
               "analysis_date": ctx["analysis_date"], "history_days_used": ctx["analysis_days"]}
    packs = []
    for mid in sorted(core):
        rp = rpj["merchants"][mid]
        fresh = data_freshness(p["clean"], mid, ctx["as_of"], float(cfg["signal_evidence"]["max_data_staleness_hours"]))
        sig = signal_evidence(rp["primary"], fresh["is_fresh"], cfg["signal_evidence"])
        refs = build_evidence_refs(mid, rp, ctx["analysis_date"], ctx["history_start"],
                                   core[mid]["transaction_metrics"], core[mid]["customer_counts"],
                                   cfg["versions"]["rule_version"], cfg["versions"]["metric_version"], snapshot)
        dq_m = {"merchant": dq["by_merchant"][mid], "rules": [r.to_dict() for r in RULES.values()]}
        packs.append(build_merchant_pack(mid, aliases.get(mid, mid), ctx["analysis_date"], ctx["as_of"], ctx["calc_ts"],
                                         ctx["dataset_id"], history, core[mid], rp, sig, fresh, sums, dq_m, refs, cfg))
    export_merchant_packs(packs, exp / "merchant_evidence_pack")
    # copy the DQ report into the exports folder as the third handoff
    (exp / "data_quality_report").mkdir(parents=True, exist_ok=True)
    (exp / "data_quality_report" / "data_quality_report.json").write_text(
        (s.reports_dir / "data_quality_report.json").read_text())
    log.info("Exports written to %s", exp)
    return {"customer_feature_pack": cfp["record_count"], "merchant_packs": len(packs)}


def write_docs_dictionary() -> None:
    write_data_dictionary(PROJECT_ROOT / "docs" / "data_dictionary.json", PROJECT_ROOT / "docs" / "data_dictionary.md")


STAGES = {
    "generate": stage_generate, "validate": stage_validate, "preprocess": stage_preprocess,
    "features": stage_features, "segment": stage_segment, "merchant-metrics": stage_merchant_metrics,
    "evidence": stage_evidence, "export": stage_export,
}
ALL_ORDER = ["generate", "preprocess", "features", "segment", "merchant-metrics", "evidence", "export"]


def run_all(s: Settings, skip_generate: bool = False) -> dict[str, Any]:
    timings = {}
    for name in ALL_ORDER:
        if skip_generate and name == "generate":
            continue
        t0 = time.time()
        STAGES[name](s)
        timings[name] = round(time.time() - t0, 2)
        log.info("stage %-16s done in %.2fs", name, timings[name])
    ctx = load_context(s)
    run = {"dataset_id": ctx["dataset_id"], "seed": ctx["meta"]["seed"], "analysis_date": ctx["analysis_date"],
           "finished_at": datetime.now(TZ).isoformat(timespec="seconds"), "stage_seconds": timings,
           "data_dir": str(s.data_dir)}
    write_json(to_jsonable(run), s.reports_dir / "pipeline_run.json")
    return run


# --------------------------------------------------------------------------- CLI
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="pulse-p1", description="PULSE P1 data engineering pipeline")
    ap.add_argument("stage", choices=list(STAGES) + ["all", "dictionary"], help="pipeline stage to run")
    ap.add_argument("--seed", type=int, help="random seed (default from config)")
    ap.add_argument("--start-date", help="history start date YYYY-MM-DD")
    ap.add_argument("--days", type=int, help="history length in days (default 180)")
    ap.add_argument("--customers", type=int, help="customers per merchant (default 1400)")
    ap.add_argument("--scenarios", nargs="+", help="merchant scenarios to generate, e.g. A B C")
    ap.add_argument("--data-dir", help="output root (default ./data)")
    ap.add_argument("--analysis-date", help="analysis date YYYY-MM-DD (default last history day)")
    ap.add_argument("--no-faults", action="store_true", help="generate without injected data-quality faults")
    ap.add_argument("--skip-generate", action="store_true", help="with 'all': reuse existing raw data")
    ap.add_argument("--log-level", default="INFO")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.log_level)
    s = load_settings(data_dir=args.data_dir, seed=args.seed, start_date=args.start_date, customers=args.customers,
                      scenarios=args.scenarios, history_days=args.days, analysis_date=args.analysis_date,
                      faults_enabled=False if args.no_faults else None)
    s.ensure_dirs()
    if args.stage == "dictionary":
        write_docs_dictionary()
    elif args.stage == "all":
        write_docs_dictionary()
        run_all(s, skip_generate=args.skip_generate)
    else:
        STAGES[args.stage](s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
