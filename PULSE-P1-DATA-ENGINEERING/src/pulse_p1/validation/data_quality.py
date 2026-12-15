"""Data-quality validation engine.

Applies every rule in ``validation_rules.RULES`` and returns annotated tables plus
a row-level issue log. Nothing is deleted: each record gets a ``dq_status`` of
VALID, VALID_WITH_WARNING or EXCLUDED, with the rule ids that caused it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from ..ingestion.normalizer import normalise_customers, normalise_transactions
from ..preprocessing.refunds import originals_index, validate_refunds
from ..preprocessing.reversals import validate_reversals
from ..preprocessing.timestamp_normalization import TS_INVALID, TS_MISSING, TS_NAIVE, TS_OTHER_OFFSET, parse_timestamps
from ..schemas import VALID_STATUS_COMBINATIONS
from ..utils import get_logger
from .validation_rules import ERROR, INFO, RULES, WARNING

log = get_logger(__name__)

RAW_TXN_VALUE_COLS = ["transaction_id", "merchant_id", "customer_id", "transaction_timestamp", "ingestion_timestamp",
                      "amount_paise", "currency", "transaction_status", "payment_status", "transaction_type",
                      "payment_method", "refund_reference", "reversal_reference", "source_event_id", "is_synthetic"]

ISSUE_COLUMNS = ["issue_id", "rule_id", "severity", "entity", "record_id", "raw_row_number", "merchant_id",
                 "description", "action", "analytics_affected"]


@dataclass
class ValidationResult:
    merchants: pd.DataFrame
    customers: pd.DataFrame
    consent_events: pd.DataFrame
    transactions: pd.DataFrame
    issues: pd.DataFrame
    as_of: pd.Timestamp
    stats: dict = field(default_factory=dict)


class IssueCollector:
    def __init__(self) -> None:
        self.frames: list[pd.DataFrame] = []

    def add(self, rule_id: str, df: pd.DataFrame, mask: pd.Series, id_col: str) -> None:
        if not mask.any():
            return
        r = RULES[rule_id]
        sub = df.loc[mask[mask].index]
        self.frames.append(pd.DataFrame({
            "rule_id": rule_id, "severity": r.severity, "entity": r.entity,
            "record_id": sub[id_col].astype(object).to_numpy(),
            "raw_row_number": sub["raw_row_number"].to_numpy(),
            "merchant_id": sub["merchant_id"].astype(object).to_numpy() if "merchant_id" in sub else None,
            "description": r.description, "action": r.action, "analytics_affected": r.analytics_affected,
        }))

    def to_frame(self) -> pd.DataFrame:
        if not self.frames:
            return pd.DataFrame(columns=ISSUE_COLUMNS)
        df = pd.concat(self.frames, ignore_index=True)
        df = df.sort_values(["entity", "raw_row_number", "rule_id"], kind="stable").reset_index(drop=True)
        df.insert(0, "issue_id", [f"DQI_{i + 1:07d}" for i in range(len(df))])
        return df[ISSUE_COLUMNS]


def _annotate(df: pd.DataFrame, flags: dict[str, pd.Series], extra_excluded: pd.Series | None = None) -> pd.DataFrame:
    df = df.copy()
    def join(sev):
        cols = [k for k in flags if RULES[k].severity == sev]
        if not cols:
            return pd.Series("", index=df.index)
        acc = pd.Series("", index=df.index, dtype=object)
        for k in cols:
            acc = acc + flags[k].reindex(df.index, fill_value=False).astype(bool).map({True: k + ";", False: ""}).astype(object)
        return acc.str.rstrip(";")
    df["dq_error_rules"] = join(ERROR)
    df["dq_warning_rules"] = join(WARNING)
    df["dq_info_rules"] = join(INFO)
    excluded = df["dq_error_rules"] != ""
    if extra_excluded is not None:
        excluded |= extra_excluded
    df["dq_status"] = "VALID"
    df.loc[df["dq_warning_rules"] != "", "dq_status"] = "VALID_WITH_WARNING"
    df.loc[excluded, "dq_status"] = "EXCLUDED"
    return df


# --------------------------------------------------------------------------- merchants
def validate_merchants(m: pd.DataFrame, supported: list[str], ic: IssueCollector) -> pd.DataFrame:
    import zoneinfo
    def tz_ok(z):
        try:
            zoneinfo.ZoneInfo(z); return True
        except Exception:  # noqa: BLE001
            return False
    bad = ~m["currency"].isin(supported) | ~m["timezone"].map(lambda z: isinstance(z, str) and tz_ok(z))
    ic.add("MER-001", m, bad, "merchant_id")
    return _annotate(m, {"MER-001": bad})


# --------------------------------------------------------------------------- customers
def validate_customers(c_raw: pd.DataFrame, merchants: pd.DataFrame, events_raw: pd.DataFrame,
                       tz_map: dict[str, str], default_tz: str, ic: IssueCollector) -> tuple[pd.DataFrame, pd.DataFrame]:
    c = normalise_customers(c_raw, tz_map, default_tz)
    value_cols = [x for x in c_raw.columns if x not in ("raw_row_number", "source_file")]
    exact_copy = c.duplicated(subset=value_cols, keep="first")
    first = ~c.duplicated("customer_id", keep="first")
    variants = c[~exact_copy].groupby("customer_id").size()
    conflict_ids = set(variants[variants > 1].index)
    conflict = c["customer_id"].isin(conflict_ids)
    ic.add("CUS-ID-001", c, exact_copy & ~conflict, "customer_id")
    ic.add("CUS-ID-002", c, conflict, "customer_id")

    known_m = set(merchants["merchant_id"])
    flags = {
        "CUS-ID-002": conflict,
        "CUS-REF-001": ~c["merchant_id"].isin(known_m),
        "CUS-CON-001": c["consent_missing"],
        "CUS-CON-002": c["consent_invalid"],
        "CUS-CON-003": c["opt_out_invalid"],
        "CUS-ST-001": c["customer_status_clean"] == "INVALID",
        "CUS-TS-001": c["created_parse_status"].isin([TS_MISSING, TS_INVALID]),
    }

    # consent events --------------------------------------------------------
    e = events_raw.copy()
    etz = e["merchant_id"].map(tz_map).fillna(default_tz)
    e["event_ts"], e["event_parse_status"] = parse_timestamps(e["event_timestamp"], etz)
    cust_merchant = c[first].set_index("customer_id")["merchant_id"]
    e_bad_ref = ~e["customer_id"].isin(cust_merchant.index) | (e["customer_id"].map(cust_merchant) != e["merchant_id"])
    e_bad_ts = e["event_parse_status"].isin([TS_MISSING, TS_INVALID])
    ic.add("EVT-REF-001", e, e_bad_ref, "event_id")
    ic.add("EVT-TS-001", e, e_bad_ts, "event_id")
    e = _annotate(e, {"EVT-REF-001": e_bad_ref, "EVT-TS-001": e_bad_ts})

    # consistency of master vs latest event (most restrictive wins)
    ve = e[e["dq_status"] != "EXCLUDED"].sort_values(["customer_id", "event_ts", "raw_row_number"], kind="stable")
    opted = set(ve.loc[ve["event_type"] == "OPT_OUT", "customer_id"])
    last_consent = ve[ve["event_type"].isin(["CONSENT_GRANTED", "CONSENT_DENIED"])].groupby("customer_id")["event_type"].last()
    want_opt = c["customer_id"].isin(opted) & (c["opt_out_status_clean"] == "NOT_OPTED_OUT")
    want_deny = (c["customer_id"].map(last_consent) == "CONSENT_DENIED") & (c["consent_status_clean"] == "GRANTED")
    flags["CUS-CON-004"] = want_opt | want_deny
    c.loc[want_opt, "opt_out_status_clean"] = "OPTED_OUT"
    c.loc[want_deny, "consent_status_clean"] = "DENIED"

    for k in ("CUS-REF-001", "CUS-CON-001", "CUS-CON-002", "CUS-CON-003", "CUS-ST-001", "CUS-TS-001", "CUS-CON-004"):
        ic.add(k, c, flags[k] & first, "customer_id")

    c = _annotate(c, {k: v & (first | (k == "CUS-ID-002")) for k, v in flags.items()},
                  extra_excluded=~first)
    # Conflicting duplicates: keep the first copy for referential integrity (flagged ERROR, ineligible)
    c["is_kept_record"] = first & ~c["merchant_id"].map(lambda m: m not in known_m)
    c["is_duplicate_copy"] = ~first
    c["customer_dq_flag"] = "OK"
    c.loc[c["dq_warning_rules"] != "", "customer_dq_flag"] = "WARNING"
    c.loc[c["dq_error_rules"] != "", "customer_dq_flag"] = "ERROR"
    return c, e


# --------------------------------------------------------------------------- transactions
def validate_transactions(t_raw: pd.DataFrame, merchants: pd.DataFrame, customers: pd.DataFrame,
                          tz_map: dict[str, str], default_tz: str, as_of: pd.Timestamp, vcfg: dict,
                          ic: IssueCollector) -> pd.DataFrame:
    t = normalise_transactions(t_raw, tz_map, default_tz)

    # identity ---------------------------------------------------------------
    exact_copy = t.duplicated(subset=RAW_TXN_VALUE_COLS, keep="first")
    variants = t[~exact_copy].groupby("transaction_id").size()
    conflict = t["transaction_id"].isin(set(variants[variants > 1].index))
    t["is_duplicate_copy"] = exact_copy & ~conflict
    flags: dict[str, pd.Series] = {"TXN-ID-001": t["is_duplicate_copy"], "TXN-ID-002": conflict}

    # relationships ------------------------------------------------------------
    known_m = set(merchants["merchant_id"])
    kept = customers[customers["is_kept_record"]]
    cust_merchant = kept.set_index("customer_id")["merchant_id"]
    missing_m = t["merchant_id"].isna()
    unknown_m = ~missing_m & ~t["merchant_id"].isin(known_m)
    unknown_c = ~t["customer_id"].isin(cust_merchant.index)
    cross = ~missing_m & ~unknown_m & ~unknown_c & (t["customer_id"].map(cust_merchant) != t["merchant_id"])
    flags.update({"TXN-REF-001": missing_m, "TXN-REF-002": unknown_m, "TXN-REF-003": unknown_c, "TXN-REF-004": cross})

    # time -------------------------------------------------------------------
    ps, ips = t["ts_parse_status"], t["ing_parse_status"]
    ts_valid = ~ps.isin([TS_MISSING, TS_INVALID])
    future = ts_valid & (t["transaction_ts"] > as_of + pd.Timedelta(minutes=int(vcfg["max_future_skew_minutes"])))
    ing_valid = ~ips.isin([TS_MISSING, TS_INVALID])
    lag = (t["ingestion_ts"] - t["transaction_ts"])
    ing_before = ts_valid & ing_valid & ~future & (lag < pd.Timedelta(0))
    late = ts_valid & ing_valid & ~future & (lag > pd.Timedelta(hours=float(vcfg["late_arrival_hours"])))
    flags.update({
        "TXN-TS-001": ps == TS_MISSING, "TXN-TS-002": ps == TS_INVALID, "TXN-TS-003": future,
        "TXN-TS-004": ps == TS_OTHER_OFFSET, "TXN-TS-005": ps == TS_NAIVE,
        "TXN-TS-006": ~ing_valid, "TXN-TS-007": ing_before, "TXN-TS-008": late,
    })
    t["ingestion_lag_seconds"] = lag.dt.total_seconds().where(ing_valid & ts_valid)
    t["is_late_arrival"] = late

    # amount & currency -----------------------------------------------------
    amt = t["amount_int"]
    flags["TXN-AMT-001"] = ~t["amount_is_integer"]
    flags["TXN-AMT-002"] = t["amount_is_integer"] & (amt.fillna(0) < 0)
    flags["TXN-AMT-003"] = t["amount_is_integer"] & (amt.fillna(1) == 0)
    flags["TXN-CUR-001"] = ~t["currency_clean"].isin(vcfg["supported_currencies"])

    # status ------------------------------------------------------------------
    tt, ts_, pst = t["transaction_type_clean"], t["transaction_status_clean"], t["payment_status_clean"]
    flags["TXN-ST-004"] = tt.isna()
    flags["TXN-ST-001"] = ts_.isna() | pst.isna()
    flags["TXN-ST-002"] = (t["tstatus_variant"] | t["pstatus_variant"]) & ~flags["TXN-ST-001"]
    combo_ok = pd.Series([(a, b, c) in VALID_STATUS_COMBINATIONS for a, b, c in zip(tt, ts_, pst)], index=t.index)
    flags["TXN-ST-003"] = ~combo_ok & ~flags["TXN-ST-001"] & ~flags["TXN-ST-004"]
    flags["TXN-PAY-001"] = combo_ok & (tt == "PURCHASE") & (ts_ == "FAILED")

    # refunds & reversals (only on records that passed every row-level ERROR) --
    row_error = pd.Series(False, index=t.index)
    for k, v in flags.items():
        if RULES[k].severity == ERROR:
            row_error |= v
    base_ok = ~row_error & ~t["is_duplicate_copy"]
    orig = originals_index(t, base_ok)
    rf = validate_refunds(t, base_ok, orig)
    flags.update(rf)
    rf_bad = pd.concat(rf.values(), axis=1).any(axis=1)
    valid_refund_refs = set(t.loc[base_ok & ~rf_bad & (tt == "REFUND"), "refund_reference"])
    flags.update(validate_reversals(t, base_ok, orig, valid_refund_refs))

    for k, v in flags.items():
        ic.add(k, t, v, "transaction_id")
    t = _annotate(t, flags, extra_excluded=t["is_duplicate_copy"])
    t["exclusion_reason"] = t["dq_error_rules"].where(t["dq_error_rules"] != "", None)
    t.loc[t["is_duplicate_copy"], "exclusion_reason"] = "DUPLICATE_COPY(TXN-ID-001)"
    return t


def run_validation(tables: dict[str, pd.DataFrame], analytics_cfg: dict, as_of: pd.Timestamp,
                   default_tz: str = "Asia/Kolkata") -> ValidationResult:
    vcfg = analytics_cfg["validation"]
    ic = IssueCollector()
    m = validate_merchants(tables["merchants"], vcfg["supported_currencies"], ic)
    tz_map = dict(zip(m["merchant_id"], m["timezone"]))
    c, e = validate_customers(tables["customers"], m, tables["consent_events"], tz_map, default_tz, ic)
    t = validate_transactions(tables["transactions"], m, c, tz_map, default_tz, as_of, vcfg, ic)
    issues = ic.to_frame()
    log.info("Validation: %d issues (%d ERROR, %d WARNING, %d INFO); %d/%d transaction rows excluded",
             len(issues), (issues["severity"] == ERROR).sum(), (issues["severity"] == WARNING).sum(),
             (issues["severity"] == INFO).sum(), (t["dq_status"] == "EXCLUDED").sum(), len(t))
    return ValidationResult(m, c, e, t, issues, as_of, {"generated_at": datetime.now().isoformat()})
