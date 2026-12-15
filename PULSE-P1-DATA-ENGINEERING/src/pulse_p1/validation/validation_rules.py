"""Registry of every data-quality rule (single source for code, report and docs)."""
from __future__ import annotations

from dataclasses import asdict, dataclass

ERROR, WARNING, INFO = "ERROR", "WARNING", "INFO"
RULE_VERSION = "p1.rules.1.0.0"


@dataclass(frozen=True)
class Rule:
    rule_id: str
    entity: str
    category: str
    severity: str
    description: str
    action: str
    analytics_affected: bool

    def to_dict(self):
        return asdict(self)


_R = Rule
RULES: dict[str, Rule] = {r.rule_id: r for r in [
    # ---------------- merchants
    _R("MER-001", "merchant", "schema", ERROR, "Merchant has unsupported currency or invalid timezone.",
       "Merchant flagged; its records still processed with default tz Asia/Kolkata.", True),
    # ---------------- customers
    _R("CUS-ID-001", "customer", "identity", WARNING, "Exact duplicate customer record.",
       "Duplicate copy dropped; first copy kept.", False),
    _R("CUS-ID-002", "customer", "identity", ERROR, "Same customer_id appears with conflicting content.",
       "First copy kept for referential integrity; customer marked DQ ERROR and made campaign-ineligible.", True),
    _R("CUS-REF-001", "customer", "relationship", ERROR, "Customer references a missing/unknown merchant.",
       "Customer quarantined; its transactions fail TXN-REF-003.", True),
    _R("CUS-CON-001", "customer", "consent", WARNING, "Consent status missing (NULL).",
       "Normalised to UNKNOWN; customer NOT campaign-eligible (EXCL_CONSENT_UNKNOWN).", True),
    _R("CUS-CON-002", "customer", "consent", ERROR, "Consent status has an invalid value.",
       "Treated as UNKNOWN; customer NOT campaign-eligible (EXCL_DQ_CUSTOMER_RECORD).", True),
    _R("CUS-CON-003", "customer", "consent", ERROR, "Opt-out status has an invalid value.",
       "Opt-out set INVALID; customer NOT campaign-eligible (EXCL_DQ_CUSTOMER_RECORD).", True),
    _R("CUS-CON-004", "customer", "consent", WARNING,
       "Customer master consent/opt-out disagrees with the latest consent event.",
       "Most restrictive state applied (opt-out / denial wins).", True),
    _R("CUS-ST-001", "customer", "schema", ERROR, "customer_status has an invalid value.",
       "Customer marked DQ ERROR; NOT campaign-eligible (EXCL_DQ_CUSTOMER_RECORD).", True),
    _R("CUS-TS-001", "customer", "time", WARNING, "customer_created_at missing or invalid.",
       "account_age_days set null.", False),
    # ---------------- consent events
    _R("EVT-REF-001", "consent_event", "relationship", ERROR, "Consent event references unknown customer or merchant mismatch.",
       "Event quarantined; not applied.", False),
    _R("EVT-TS-001", "consent_event", "time", ERROR, "Consent event timestamp missing or invalid.",
       "Event quarantined; not applied.", False),
    # ---------------- transactions: identity & relationships
    _R("TXN-ID-001", "transaction", "identity", WARNING, "Exact duplicate transaction record (replayed delivery).",
       "Duplicate copy excluded; first copy kept.", False),
    _R("TXN-ID-002", "transaction", "identity", ERROR, "Same transaction_id with conflicting content.",
       "All copies quarantined (cannot tell which is correct).", True),
    _R("TXN-REF-001", "transaction", "relationship", ERROR, "merchant_id missing.", "Record quarantined.", True),
    _R("TXN-REF-002", "transaction", "relationship", ERROR, "merchant_id not in merchant master.", "Record quarantined.", True),
    _R("TXN-REF-003", "transaction", "relationship", ERROR, "customer_id not in customer master.", "Record quarantined.", True),
    _R("TXN-REF-004", "transaction", "relationship", ERROR,
       "Cross-merchant leakage: customer belongs to a different merchant than the transaction.",
       "Record quarantined (tenant isolation).", True),
    # ---------------- transactions: time
    _R("TXN-TS-001", "transaction", "time", ERROR, "transaction_timestamp missing.", "Record quarantined.", True),
    _R("TXN-TS-002", "transaction", "time", ERROR, "transaction_timestamp not a valid ISO-8601 timestamp.",
       "Record quarantined.", True),
    _R("TXN-TS-003", "transaction", "time", ERROR, "transaction_timestamp is after the dataset as-of time (future).",
       "Record quarantined.", True),
    _R("TXN-TS-004", "transaction", "time", WARNING, "Timestamp offset differs from merchant timezone (e.g. UTC 'Z').",
       "Same instant converted to merchant-local time; record kept.", False),
    _R("TXN-TS-005", "transaction", "time", WARNING, "Timestamp has no timezone offset (naive).",
       "Interpreted as merchant-local time; record kept.", False),
    _R("TXN-TS-006", "transaction", "time", WARNING, "ingestion_timestamp missing or invalid.",
       "Record kept; lateness unknown; excluded from freshness calculation.", False),
    _R("TXN-TS-007", "transaction", "time", WARNING, "ingestion_timestamp earlier than transaction_timestamp.",
       "Record kept; ingestion timestamp treated as unreliable.", False),
    _R("TXN-TS-008", "transaction", "time", INFO, "Late-arriving record (ingested > late_arrival_hours after the event).",
       "Record kept and counted in its event-time window.", False),
    # ---------------- transactions: amount & currency
    _R("TXN-AMT-001", "transaction", "amount", ERROR, "amount_paise missing or not an integer.", "Record quarantined.", True),
    _R("TXN-AMT-002", "transaction", "amount", ERROR, "amount_paise negative.", "Record quarantined.", True),
    _R("TXN-AMT-003", "transaction", "amount", ERROR, "amount_paise zero.", "Record quarantined.", True),
    _R("TXN-CUR-001", "transaction", "currency", ERROR, "Unsupported currency.", "Record quarantined.", True),
    # ---------------- transactions: status
    _R("TXN-ST-001", "transaction", "status", ERROR, "transaction_status / payment_status not a recognised value.",
       "Record quarantined.", True),
    _R("TXN-ST-002", "transaction", "status", INFO, "Non-canonical status spelling normalised (e.g. 'success').",
       "Normalised to canonical value; record kept.", False),
    _R("TXN-ST-003", "transaction", "status", ERROR,
       "Inconsistent (transaction_type, transaction_status, payment_status) combination.", "Record quarantined.", True),
    _R("TXN-ST-004", "transaction", "status", ERROR, "transaction_type not recognised.", "Record quarantined.", True),
    _R("TXN-PAY-001", "transaction", "status", INFO, "Failed payment attempt.",
       "Kept as a FAILED attempt; never counted as a purchase.", False),
    # ---------------- refunds & reversals
    _R("TXN-RF-001", "transaction", "refund", ERROR, "Refund reference missing or points to a non-existent transaction.",
       "Refund quarantined; not applied to any purchase.", True),
    _R("TXN-RF-002", "transaction", "refund", ERROR,
       "Refund references a non-qualifying original (failed/excluded/not a purchase) or a different merchant/customer.",
       "Refund quarantined; not applied.", True),
    _R("TXN-RF-003", "transaction", "refund", ERROR, "Refund timestamp earlier than the original purchase.",
       "Refund quarantined; not applied.", True),
    _R("TXN-RF-004", "transaction", "refund", ERROR, "Cumulative refunds would exceed the original purchase amount.",
       "The refund that breaches the limit is quarantined; earlier refunds stay applied.", True),
    _R("TXN-RV-001", "transaction", "reversal", ERROR,
       "Reversal reference missing, non-existent, non-qualifying or cross-merchant/customer.",
       "Reversal quarantined; not applied.", True),
    _R("TXN-RV-002", "transaction", "reversal", ERROR, "Reversal timestamp earlier than the original purchase.",
       "Reversal quarantined; not applied.", True),
    _R("TXN-RV-003", "transaction", "reversal", ERROR,
       "Reversal amount differs from the original amount, or purchase already reversed/refunded.",
       "Reversal quarantined; not applied.", True),
]}


def rule(rule_id: str) -> Rule:
    return RULES[rule_id]
