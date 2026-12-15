"""Orchestrates six-month synthetic data generation for the configured merchant scenarios.

Outputs
-------
data/raw/                     merchants, customers, transactions, consent_events (CSV, raw strings incl. faults)
data/metadata/                generator_metadata.json (seed, version, config hash, ranges, file hashes)
data/metadata/scenario_truth/ scenario_truth.json, customer_labels.csv, injected_faults.csv, late_arrivals.csv
                              -> ground truth for TESTING ONLY; never read by analytics or exports.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from ..settings import Settings
from ..utils import get_logger, sha256_file, write_json
from .customer_generator import DAY, generate_customers
from .faults import inject_customer_faults, inject_transaction_faults
from .merchant_scenarios import ScenarioParams, load_scenarios, merchant_record
from .transaction_generator import generate_transactions

log = get_logger(__name__)

RAW_COLUMNS_TXN = ["transaction_id", "merchant_id", "customer_id", "transaction_timestamp", "ingestion_timestamp",
                   "amount_paise", "currency", "transaction_status", "payment_status", "transaction_type",
                   "payment_method", "refund_reference", "reversal_reference", "source_event_id", "is_synthetic"]


def make_iso_converter(history_start: date, tz: str):
    base = pd.Timestamp(datetime.combine(history_start, datetime.min.time()), tz=ZoneInfo(tz))

    def to_iso(sec) -> np.ndarray:
        s = (base + pd.to_timedelta(np.asarray(sec, dtype="int64"), unit="s")).strftime("%Y-%m-%dT%H:%M:%S%z")
        s = pd.Series(s)
        return (s.str[:-2] + ":" + s.str[-2:]).to_numpy(dtype=object)

    return to_iso


def config_hash(settings: Settings) -> str:
    payload = json.dumps({"generator": settings.generator,
                          "scenarios": {k: settings.scenarios["merchants"][k] for k in settings.generator["scenarios"]},
                          "common": settings.scenarios.get("common", {})}, sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def history_bounds(gen: dict[str, Any]) -> tuple[date, date, int]:
    start = date.fromisoformat(str(gen["history_start_date"]))
    days = int(gen["history_days"])
    return start, start + timedelta(days=days - 1), days


def generate_dataset(settings: Settings) -> dict[str, Any]:
    gen = settings.generator
    settings.ensure_dirs()
    seed = int(gen["seed"])
    tz, currency = gen["timezone"], gen["currency"]
    start, end, D = history_bounds(gen)
    to_iso = make_iso_converter(start, tz)
    as_of_sec = D * DAY + 2 * 3600
    as_of_iso = to_iso([as_of_sec])[0]
    scenarios: list[ScenarioParams] = load_scenarios(settings.scenarios, gen["scenarios"])
    log.info("Generating %d scenario(s) %s, %d customers each, %s..%s (%d days), seed=%d",
             len(scenarios), gen["scenarios"], gen["customers_per_merchant"], start, end, D, seed)

    merchants, customers, events, txns, truths = [], [], [], [], []
    for p in scenarios:
        rng_c = np.random.default_rng([seed, p.index, 1])
        rng_t = np.random.default_rng([seed, p.index, 2])
        pop = generate_customers(p, gen, rng_c, D, to_iso)
        tx = generate_transactions(p, pop, gen, rng_t, D, start.weekday(), to_iso)
        merchants.append(merchant_record(p, start, tz, currency))
        customers.append(pop.customers)
        events.append(pop.consent_events)
        txns.append(tx)
        truths.append(pop.truth)
        log.info("  %s (%s): %d customers, %d transaction rows", p.merchant_id, p.scenario_id, len(pop.customers), len(tx))

    cust_df = pd.concat(customers, ignore_index=True)
    txn_df = pd.concat(txns, ignore_index=True)
    ev_df = pd.concat(events, ignore_index=True)
    truth_df = pd.concat(truths, ignore_index=True)
    late_truth = txn_df.loc[txn_df["_late_truth"], ["transaction_id", "merchant_id"]]

    # ---- controlled faults ----------------------------------------------------
    fault_log: list[dict[str, Any]] = []
    fcfg = gen.get("faults", {})
    if fcfg.get("enabled", False):
        all_mids = [p.merchant_id for p in scenarios]
        for p in scenarios:
            rng_f = np.random.default_rng([seed, p.index, 3])
            others = [m for m in all_mids if m != p.merchant_id]
            txn_df, fl = inject_transaction_faults(
                txn_df, p.merchant_id, others, fcfg["per_merchant"], rng_f, as_of_iso,
                unknown_customer_base=p.index * 100_000 + 99_000, new_txn_base=p.index * 10_000_000 + 9_000_000)
            cust_df, cl = inject_customer_faults(cust_df, p.merchant_id, fcfg["per_merchant"], rng_f)
            fault_log += fl + cl

    # raw arrival order = ingestion order
    txn_df = txn_df.sort_values(["_order_sec", "transaction_id"], kind="stable").reset_index(drop=True)
    txn_df = txn_df[RAW_COLUMNS_TXN]
    cust_df = cust_df.sort_values(["customer_id"], kind="stable").reset_index(drop=True)

    # ---- write raw ------------------------------------------------------------
    raw = settings.raw_dir
    files = {
        "merchants": raw / "merchants.csv",
        "customers": raw / "customers.csv",
        "transactions": raw / "transactions.csv",
        "consent_events": raw / "consent_events.csv",
    }
    pd.DataFrame(merchants).to_csv(files["merchants"], index=False)
    cust_df.to_csv(files["customers"], index=False)
    txn_df.to_csv(files["transactions"], index=False)
    ev_df.to_csv(files["consent_events"], index=False)

    # ---- scenario truth (separate layer) -------------------------------------
    tdir = settings.truth_dir
    truth_df.to_csv(tdir / "customer_labels.csv", index=False)
    pd.DataFrame(fault_log, columns=["merchant_id", "entity", "fault_type", "record_id", "detail"]).to_csv(
        tdir / "injected_faults.csv", index=False)
    late_truth.to_csv(tdir / "late_arrivals.csv", index=False)
    truth = {
        "WARNING": "Synthetic ground truth for generator verification and downstream measurement checks. "
                   "Must NOT be used as a model feature or joined into analytics exports.",
        "seed": seed,
        "generator_version": gen["generator_version"],
        "merchants": {
            p.merchant_id: {
                "scenario_id": p.scenario_id,
                "masterplan_definition": p.masterplan,
                "configured_behaviour": {
                    "archetype_mix": p.archetype_mix, "archetypes": p.archetypes,
                    "basket_mean_rupees": p.basket_mean_rupees, "lapse_shock": p.lapse_shock.__dict__,
                    "acquisition_trend": p.acquisition_trend,
                },
                "expected_broad_characteristics": (
                    {"primary_window_repeat_rate_change_pp": "<= -5.0 (lapse signal present)"}
                    if p.masterplan.get("lapse_signal") else
                    {"primary_window_repeat_rate_change_pp": "> -5.0 (no meaningful decline)"}),
                "downstream_truth_for_P3": p.downstream_truth,
                "archetype_counts": truth_df[truth_df["merchant_id"] == p.merchant_id]["archetype"]
                .value_counts().sort_index().to_dict(),
                "lapse_shock_affected_customers": int(truth_df[(truth_df["merchant_id"] == p.merchant_id)]
                                                      ["lapse_shock_affected"].sum()),
            } for p in scenarios
        },
        "injected_fault_counts": pd.Series([f["fault_type"] for f in fault_log], dtype=object)
        .value_counts().sort_index().to_dict(),
        "late_arrivals_generated": int(len(late_truth)),
        "not_in_masterplan_A_to_C": "Appendix G case D (false win / control contamination) needs assignment and "
                                    "exposure data owned by P3; it is not generated by P1.",
    }
    write_json(truth, tdir / "scenario_truth.json")

    # ---- generator metadata (separate from records) ---------------------------
    meta = {
        "dataset_id": f"PULSE-P1-{seed}-{config_hash(settings)[:12]}",
        "generator_version": gen["generator_version"],
        "seed": seed,
        "seed_label": gen.get("seed_label"),
        "config_sha256": config_hash(settings),
        "generated_at": datetime.now(ZoneInfo(tz)).isoformat(timespec="seconds"),
        "history_start_date": start.isoformat(),
        "history_end_date": end.isoformat(),
        "history_days": D,
        "as_of_timestamp": as_of_iso,
        "timezone": tz,
        "currency": currency,
        "scenarios": [{"scenario_id": p.scenario_id, "merchant_id": p.merchant_id,
                       "merchant_alias": p.merchant_alias} for p in scenarios],
        "population": {"customers_per_merchant": int(gen["customers_per_merchant"]),
                       **gen["customers"], "consent": gen["consent"]},
        "faults_enabled": bool(fcfg.get("enabled", False)),
        "record_counts": {"merchants": len(merchants), "customers": int(len(cust_df)),
                          "transactions": int(len(txn_df)), "consent_events": int(len(ev_df))},
        "raw_files": {k: {"path": str(v.relative_to(settings.data_dir)), "sha256": sha256_file(v)}
                      for k, v in files.items()},
        "is_synthetic": True,
    }
    write_json(meta, settings.metadata_dir / "generator_metadata.json")
    log.info("Raw data written: %d customers, %d transactions, %d consent events, %d faults injected",
             len(cust_df), len(txn_df), len(ev_df), len(fault_log))
    return meta
