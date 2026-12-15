"""Campaign lifecycle: DRAFT -> (preflight) -> APPROVED (frozen + assigned) -> RUNNING -> COMPLETED.

Nothing executes without an explicit merchant approval by an OWNER, and approval is impossible unless the latest
deterministic preflight for the *current* configuration is READY. Recommendations and explanations have no
write path into this module.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import AuditLog, Campaign, CampaignExposure, CampaignOutcomeFeedback
from . import engine

EDITABLE = ("name", "objective", "target_cohort", "product_skus", "offer_type", "discount_percent",
            "flat_discount_paise", "channel", "start_at", "end_at", "baseline_days", "budget_paise",
            "fixed_cost_paise", "cost_per_message_paise", "holdout_percent", "target_audience_size",
            "expected_metric", "min_detectable_effect_pp", "recommendation")
CHANNELS = {
    # channel -> (is_simulated, delivery status recorded)
    "SIMULATED_MESSAGE": (True, "SIMULATED_DELIVERED"),
    "IN_STORE_MANUAL": (False, "MERCHANT_MANUAL"),
}


class LifecycleError(ValueError):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def audit(db: Session, merchant_id: str, actor: str, action: str, entity_id: str | None, detail: dict | None = None,
          at: datetime | None = None):
    db.add(AuditLog(merchant_id=merchant_id, actor=actor, action=action, entity_type="campaign",
                    entity_id=entity_id, detail=detail, at=at or utcnow()))


def create(db: Session, merchant_id: str, data: dict, actor: str, data_mode: str = "REAL",
           now: datetime | None = None) -> Campaign:
    if data.get("channel", "SIMULATED_MESSAGE") not in CHANNELS:
        raise LifecycleError(f"Unsupported channel. Available: {sorted(CHANNELS)}", 422)
    if data["end_at"] <= data["start_at"]:
        raise LifecycleError("end_at must be after start_at", 422)
    c = Campaign(campaign_id="CMP_" + secrets.token_hex(6).upper(), merchant_id=merchant_id, status="DRAFT",
                 data_mode=data_mode, created_by=actor, **{k: v for k, v in data.items() if k in EDITABLE})
    db.add(c)
    db.flush()
    audit(db, merchant_id, actor, "CAMPAIGN_CREATED", c.campaign_id, {"data_mode": data_mode}, now)
    return c


def update(db: Session, c: Campaign, data: dict, actor: str) -> Campaign:
    if c.status not in ("DRAFT", "PREFLIGHT_READY", "PREFLIGHT_BLOCKED"):
        raise LifecycleError(f"Campaign is {c.status}; configuration is frozen")
    if "channel" in data and data["channel"] not in CHANNELS:
        raise LifecycleError(f"Unsupported channel. Available: {sorted(CHANNELS)}", 422)
    for k, v in data.items():
        if k in EDITABLE:
            setattr(c, k, v)
    if c.end_at <= c.start_at:
        raise LifecycleError("end_at must be after start_at", 422)
    c.status = "DRAFT"                 # any edit invalidates the previous preflight
    audit(db, c.merchant_id, actor, "CAMPAIGN_EDITED", c.campaign_id, {"fields": sorted(data)})
    return c


def run_preflight(db: Session, settings, c: Campaign, actor: str, now: datetime | None = None) -> dict:
    if c.status not in ("DRAFT", "PREFLIGHT_READY", "PREFLIGHT_BLOCKED"):
        raise LifecycleError(f"Campaign is {c.status}; preflight is only for unapproved campaigns")
    result = engine.preflight(db, settings, c, now)
    c.preflight = result
    c.preflight_config_hash = result["config_hash"]
    c.status = "PREFLIGHT_READY" if result["status"] == "READY" else "PREFLIGHT_BLOCKED"
    audit(db, c.merchant_id, actor, "PREFLIGHT_RUN", c.campaign_id,
          {"status": result["status"], "blocking": result["blocking_reasons"]}, now)
    return result


def approve(db: Session, settings, c: Campaign, actor: str, role: str, confirm: bool,
            now: datetime | None = None) -> Campaign:
    now = now or utcnow()
    if role != "OWNER":
        raise LifecycleError("Only the merchant OWNER can approve a campaign", 403)
    if not confirm:
        raise LifecycleError("Explicit confirmation is required to approve", 422)
    if c.status != "PREFLIGHT_READY" or not c.preflight or c.preflight.get("status") != "READY":
        raise LifecycleError("Preflight must be READY before approval")
    if c.preflight_config_hash != engine.config_hash(c):
        raise LifecycleError("Configuration changed after preflight; run preflight again")
    if c.data_mode == "REAL" and c.start_at <= now:
        raise LifecycleError("Start time has passed; choose a future start so assignment precedes exposure")
    c.assignment_seed = c.assignment_seed or secrets.token_hex(8)
    assigned_at = (c.start_at - timedelta(hours=1)) if c.data_mode == "DEMO" else now
    summary = engine.assign(db, settings, c, assigned_at)
    c.config_hash = engine.config_hash(c)
    c.frozen_at = now
    c.approved_by = actor
    c.approved_at = now
    c.status = "APPROVED"
    c.result = {"assignment": summary}
    audit(db, c.merchant_id, actor, "CAMPAIGN_APPROVED", c.campaign_id,
          {"config_hash": c.config_hash, "assignment": summary}, now)
    return c


def launch(db: Session, c: Campaign, actor: str, now: datetime | None = None) -> dict:
    """Dispatch to TREATMENT only, through the configured channel. Simulated sends are always labelled."""
    now = now or utcnow()
    if c.status != "APPROVED":
        raise LifecycleError("Only an APPROVED campaign can be launched")
    if c.config_hash != engine.config_hash(c):
        raise LifecycleError("Frozen configuration was modified; refusing to launch", 409)
    simulated, status = CHANNELS[c.channel]
    sent = failed = 0
    for key, a in sorted(engine.assignments(db, c).items()):
        if a.arm != "TREATMENT":
            continue
        st = status
        if simulated and int(hashlib.sha256(f"{c.campaign_id}|{key}".encode()).hexdigest()[:4], 16) % 100 < 3:
            st = "SIMULATED_FAILED"           # deterministic ~3% simulated failure, for honest monitoring
        db.add(CampaignExposure(merchant_id=c.merchant_id, campaign_id=c.campaign_id, customer_key=key,
                                channel=c.channel, delivery_status=st, is_simulated=simulated,
                                receipt_ref=("SIM-" if simulated else "MAN-") + hashlib.sha256(
                                    f"{c.campaign_id}{key}".encode()).hexdigest()[:12],
                                cost_paise=c.cost_per_message_paise if st != "SIMULATED_FAILED" else 0,
                                exposed_at=min(now, c.start_at) if c.data_mode == "DEMO" else now))
        if st.endswith("FAILED"):
            failed += 1
        else:
            sent += 1
    c.status = "RUNNING"
    receipt = {"channel": c.channel, "simulated": simulated, "attempted": sent + failed, "succeeded": sent,
               "failed": failed,
               "note": "SIMULATED: no real message was sent to any customer." if simulated else
               "Merchant applies the offer manually at the counter for treatment customers."}
    c.result = {**(c.result or {}), "dispatch": receipt}
    audit(db, c.merchant_id, actor, "CAMPAIGN_LAUNCHED", c.campaign_id, receipt, now)
    return receipt


def complete(db: Session, settings, c: Campaign, actor: str, now: datetime | None = None) -> dict:
    now = now or utcnow()
    if c.status != "RUNNING":
        raise LifecycleError("Only a RUNNING campaign can be completed")
    if now < c.end_at:
        raise LifecycleError("Measurement period has not ended yet")
    result = engine.evaluate(db, settings, c, now)
    c.status = "COMPLETED"
    c.completed_at = now
    c.result = {**(c.result or {}), "evaluation": result}
    record_feedback(db, c, result)
    audit(db, c.merchant_id, actor, "CAMPAIGN_COMPLETED", c.campaign_id, result["decision"], now)
    return result


def record_feedback(db: Session, c: Campaign, result: dict) -> CampaignOutcomeFeedback:
    """Store the outcome for P2. Training use is allowed only for valid, uncontaminated, real experiments."""
    d = result["decision"]
    inc = result["incremental"]
    reasons = []
    if c.data_mode != "REAL":
        reasons.append("DEMO_DATA")
    if d["validity_grade"] not in ("A", "B"):
        reasons.append(f"VALIDITY_GRADE_{d['validity_grade']}")
    if result["integrity"]["status"] == "BROKEN":
        reasons.append("INTEGRITY_BROKEN")
    fb = db.scalar(select(CampaignOutcomeFeedback).where(CampaignOutcomeFeedback.campaign_id == c.campaign_id))
    if fb is None:
        fb = CampaignOutcomeFeedback(merchant_id=c.merchant_id, campaign_id=c.campaign_id)
        db.add(fb)
    fb.recommendation = c.recommendation
    fb.target_cohort = c.target_cohort
    fb.product_skus = c.product_skus
    fb.predicted_opportunity_score = (c.recommendation or {}).get("opportunity_score")
    fb.incremental_conversion_pp = inc["conversion_pp"]["estimate"] if inc.get("conversion_pp") else None
    fb.incremental_contribution_paise = inc["contribution_paise"]["estimate"] if inc.get("contribution_paise") else None
    fb.campaign_cost_paise = result["campaign_cost_paise"]
    net = result.get("net_campaign_contribution_paise")
    fb.net_campaign_contribution_paise = net["estimate"] if net else None
    fb.validity_grade = d["validity_grade"]
    fb.verdict = d["verdict"]
    fb.data_mode = c.data_mode
    fb.eligible_for_training = not reasons
    fb.exclusion_reason = ";".join(reasons) or None
    return fb


def monitor(db: Session, settings, c: Campaign, now: datetime | None = None) -> dict:
    now = now or utcnow()
    integ = engine.integrity(db, settings, c, now)
    partial = engine.evaluate(db, settings, c, now) if c.status in ("RUNNING", "COMPLETED") and now > c.start_at else None
    alerts = [{"severity": "HIGH" if ch["status"] == "FAIL" else "MEDIUM", "code": ch["code"], "detail": ch["detail"]}
              for ch in integ["checks"] if ch["status"] in ("FAIL", "WARN")]
    out = {"campaign_id": c.campaign_id, "status": c.status, "as_of": now.isoformat(),
           "days_elapsed": round(max(0.0, (min(now, c.end_at) - c.start_at).total_seconds() / 86400), 2),
           "measurement_days": round(engine.measurement_days(c), 2), "integrity": integ, "alerts": alerts,
           "dispatch": (c.result or {}).get("dispatch"), "assignment": (c.result or {}).get("assignment")}
    if partial:
        out["interim"] = {"arms": partial["arms"], "incremental": partial["incremental"],
                          "note": "Interim numbers. Do not decide before the measurement period ends."}
    return out
