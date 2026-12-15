"""Read APIs behind the blueprint pages (Insights, Customers, Payments). Additive; existing contracts unchanged."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..assurance.data import merchant_tz, p1_features, purchases
from ..context import AppContext
from ..intelligence import insights as ins
from ..models import (Campaign, CampaignAssignment, Customer, MerchantPaytmConnection, PaymentEvent,
                      PaymentTransaction, ProviderConnection)
from ..schemas import display_status
from .assurance import mode, reference_time
from .deps import Principal, current_principal, get_ctx, get_db

router = APIRouter(prefix="/api/v1", tags=["merchant-app"])


def _ref(db, p, as_of):
    if as_of is not None and as_of.tzinfo is None:
        raise HTTPException(422, "as_of must include a timezone")
    return as_of or reference_time(db, p.merchant)


@router.get("/insights")
def insights(as_of: datetime | None = None, p: Principal = Depends(current_principal), db: Session = Depends(get_db),
             ctx: AppContext = Depends(get_ctx)):
    return {"data_mode": mode(p.merchant), **ins.compute(db, ctx.settings, p.merchant.merchant_id, _ref(db, p, as_of))}


@router.get("/insights/{insight_id}")
def insight(insight_id: str, as_of: datetime | None = None, p: Principal = Depends(current_principal),
            db: Session = Depends(get_db), ctx: AppContext = Depends(get_ctx)):
    out = ins.compute(db, ctx.settings, p.merchant.merchant_id, _ref(db, p, as_of))
    item = next((i for i in out["items"] if i["id"] == insight_id), None)
    if item is None:
        raise HTTPException(404, "Insight not found")
    return {"data_mode": mode(p.merchant), "as_of": out["as_of"], "periods": out["periods"], **item}


@router.get("/customers/movement")
def movement(as_of: datetime | None = None, p: Principal = Depends(current_principal), db: Session = Depends(get_db),
             ctx: AppContext = Depends(get_ctx)):
    return {"data_mode": mode(p.merchant),
            **ins.customer_movement(db, ctx.settings, p.merchant.merchant_id, _ref(db, p, as_of))}


@router.get("/customers/campaign-impact")
def campaign_impact(campaign_id: str | None = None, p: Principal = Depends(current_principal),
                    db: Session = Depends(get_db)):
    """Customer-level view of a finished campaign, read from the stored evaluation (no recalculation)."""
    q = select(Campaign).where(Campaign.merchant_id == p.merchant.merchant_id, Campaign.status == "COMPLETED")
    if campaign_id:
        q = q.where(Campaign.campaign_id == campaign_id)
    c = db.scalars(q.order_by(Campaign.completed_at.desc())).first()
    if c is None:
        return {"data_mode": mode(p.merchant), "campaign": None}
    ev = c.result["evaluation"]
    co = ev["cohorts"]
    t = lambda k, f="converted": co.get(k, {}).get("TREATMENT", {}).get(f, 0)  # noqa: E731
    conv = ev["incremental"]["conversion_pp"]
    n_t = ev["arms"]["TREATMENT"]["assigned_customers"]
    return {"data_mode": mode(p.merchant),
            "campaign": {"campaign_id": c.campaign_id, "name": c.name, "verdict": ev["decision"]["verdict"]},
            "new": t("NEW_TO_OBSERVED_HISTORY"), "reactivated": t("REACTIVATED"),
            "retained": t("REGULAR_CUSTOMER") + t("OCCASIONAL_CUSTOMER"),
            "at_risk": (t("REGULAR_CUSTOMER", "assigned") - t("REGULAR_CUSTOMER"))
                       + (t("OCCASIONAL_CUSTOMER", "assigned") - t("OCCASIONAL_CUSTOMER")),
            "estimated_extra_customers": {k: (round(v * n_t / 100, 1) if v is not None else None)
                                          for k, v in conv.items() if k != "method"} if conv else None,
            "lift_pp": conv,
            "definitions": {"new": "Offer customers new to your records who bought",
                            "reactivated": "Offer customers who had stopped visiting and came back",
                            "retained": "Offer customers who were regular/occasional and bought again",
                            "at_risk": "Regular/occasional offer customers who did not buy during the campaign",
                            "estimated_extra_customers": "Difference vs the holdout group x customers who got the offer"}}


@router.get("/customers/{customer_key}/profile")
def customer_profile(customer_key: str, p: Principal = Depends(current_principal), db: Session = Depends(get_db),
                     ctx: AppContext = Depends(get_ctx)):
    m = p.merchant
    if db.get(Customer, (m.merchant_id, customer_key)) is None:
        raise HTTPException(404, "Customer not found")
    ref = reference_time(db, m)
    tz = merchant_tz(db, m.merchant_id)
    feats = p1_features(db, ctx.settings.p1_project_dir, m.merchant_id, ref.astimezone(tz).date())
    row = feats[feats["customer_id"] == customer_key].iloc[0]
    hist = [x for x in purchases(db, m.merchant_id, ref - timedelta(days=3650), ref) if x.customer_key == customer_key]
    hist.sort(key=lambda x: x.at, reverse=True)
    camps = [{"campaign_id": a.campaign_id, "arm": a.arm, "assigned_at": a.assigned_at.isoformat()}
             for a in db.scalars(select(CampaignAssignment).where(CampaignAssignment.merchant_id == m.merchant_id,
                                                                    CampaignAssignment.customer_key == customer_key))]
    def val(v):
        return None if str(v) in ("None", "nan", "NaT", "<NA>") else v
    return {"data_mode": mode(m), "customer_key": customer_key, "segment_key": row["segment_key"],
            "status": status_label(row), "purchases_90d": int(row["frequency_90d"]),
            "total_purchases": int(row["qualifying_purchase_count"]), "net_spend_paise": int(row["net_purchase_paise"]),
            "avg_transaction_value_paise": val(row["avg_transaction_value_paise"]) and int(row["avg_transaction_value_paise"]),
            "first_purchase": val(str(row["first_purchase_date"])), "last_purchase": val(str(row["last_purchase_date"])),
            "recency_days": val(row["recency_days"]) and int(row["recency_days"]), "activity_trend": row["activity_trend"],
            "eligibility": row["eligibility_status"], "eligibility_reasons": row["eligibility_reason_codes"],
            "campaigns": camps,
            "activity": [{"at": x.at.isoformat(), "net_paise": x.net_revenue_paise, "discount_paise": x.discount_paise,
                          "items": [{"sku": s, "units": u} for s, u in x.units.items()],
                          "has_invoice": x.has_invoice, "verified_payment": x.payment_verified,
                          "campaign_id": x.campaign_id} for x in hist[:50]],
            "note": "Customers are pseudonymous. PULSE does not store names, phone numbers or UPI IDs."}


def status_label(row) -> str:
    seg, trend = row["segment_key"], row["activity_trend"]
    if seg == "REGULAR":
        return "At risk" if trend == "DECLINING" else "Regular"
    if seg == "OCCASIONAL":
        return "Returning" if int(row["qualifying_purchase_count"]) >= 2 else "New"
    if seg == "LAPSED":
        return "Not seen lately"
    return "Not bought yet"


@router.get("/payments/overview")
def payments_overview(days: int = Query(30, ge=1, le=365), as_of: datetime | None = None,
                      p: Principal = Depends(current_principal), db: Session = Depends(get_db),
                      ctx: AppContext = Depends(get_ctx)):
    m = p.merchant
    end = _ref(db, p, as_of)
    start = end - timedelta(days=days)
    tz = merchant_tz(db, m.merchant_id)
    txs = list(db.scalars(select(PaymentTransaction).where(PaymentTransaction.merchant_id == m.merchant_id,
               PaymentTransaction.source != "P1_HISTORY", PaymentTransaction.txn_at >= start,
               PaymentTransaction.txn_at < end)))
    counts = defaultdict(int)
    daily = defaultdict(lambda: {"amount_paise": 0, "count": 0})
    for t in txs:
        counts[display_status(t)] += 1
        if t.verified_status == "SUCCESS":
            d = daily[t.txn_at.astimezone(tz).date().isoformat()]
            d["amount_paise"] += t.net_paise
            d["count"] += 1
    series, d = [], start.astimezone(tz).date()
    while d <= (end - timedelta(seconds=1)).astimezone(tz).date():
        series.append({"date": d.isoformat(), **daily.get(d.isoformat(), {"amount_paise": 0, "count": 0})})
        d += timedelta(days=1)
    ok = [t for t in txs if t.verified_status == "SUCCESS"]
    conn = db.scalar(select(MerchantPaytmConnection).where(MerchantPaytmConnection.merchant_id == m.merchant_id,
                                                          MerchantPaytmConnection.status == "ACTIVE"))
    last_hook = db.scalar(select(func.max(PaymentEvent.received_at)).where(PaymentEvent.merchant_id == m.merchant_id,
                                                                        PaymentEvent.signature_valid.is_(True)))
    if m.is_synthetic:
        paytm = {"state": "SIMULATED", "label": "Demo feed — simulated provider, not connected to Paytm",
                 "environment": None, "webhook": "Not applicable (simulated)"}
    elif conn is None:
        paytm = {"state": "NOT_CONNECTED", "label": "Not connected", "environment": None,
                 "webhook": "Not set up"}
    else:
        paytm = {"state": "CONNECTED_" + ("LIVE" if conn.environment == "production" else "TEST"),
                 "label": f"Paytm Payment Gateway ({'live' if conn.environment == 'production' else 'staging / test'})",
                 "environment": conn.environment,
                 "webhook": ("Receiving signed updates" if last_hook else "Configured, no update received yet")
                 if conn.webhook_enabled else "Not configured — PULSE checks status itself",
                 "last_webhook_at": last_hook.isoformat() if last_hook else None,
                 "credentials_present": bool(ctx.settings.paytm_merchant_key) if conn.secret_reference == "env:PAYTM_MERCHANT_KEY" else None}
    others = [{"provider": c.provider, "channel": c.channel, "status": c.status,
               "freshness": "BATCH" if c.access_mode == "REPORT_IMPORT" else "NEAR_REAL_TIME"}
              for c in db.scalars(select(ProviderConnection).where(ProviderConnection.merchant_id == m.merchant_id))]
    return {"data_mode": mode(m), "window": {"start": start.isoformat(), "end": end.isoformat(), "days": days},
            "total_received_paise": sum(t.net_paise for t in ok), "successful": len(ok),
            "pending": counts.get("PENDING", 0) + counts.get("UNKNOWN", 0), "failed": counts.get("FAILED", 0),
            "refunded": counts.get("REFUNDED", 0) + counts.get("PARTIALLY_REFUNDED", 0) + counts.get("REVERSED", 0),
            "linked": sum(1 for t in ok if t.customer_key), "unmatched": sum(1 for t in ok if not t.customer_key),
            "daily": series, "paytm": paytm, "other_connections": others,
            "simulated": bool(txs) and all(t.source == "DEMO_SIMULATED" for t in txs),
            "receives": ["Payment confirmation (server-verified)", "Transaction ID", "Amount and status",
                         "Refund updates"]}
