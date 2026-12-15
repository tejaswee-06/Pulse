"""Customer payment history, segment counts and campaign impact (all merchant-scoped)."""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..context import AppContext
from ..models import (CampaignAssignment, Customer, CustomerPaymentSummary, Merchant, PaymentOrder,
                      PaymentTransaction)
from ..p1_bridge import eligibility_for
from ..schemas import AssignmentsRequest, CustomerPaymentsOut, payment_to_out, summary_to_out
from ..services.campaigns import customer_impact
from ..database import utcnow
from .deps import current_merchant, get_ctx, get_db

router = APIRouter(prefix="/api/v1", tags=["customers", "campaigns"])


@router.get("/customers/{customer_key}/payments", response_model=CustomerPaymentsOut)
def customer_payments(customer_key: str, merchant: Merchant = Depends(current_merchant),
                      ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                      limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    cust = db.get(Customer, (merchant.merchant_id, customer_key))
    if cust is None:
        raise HTTPException(404, "Customer not found")
    summary = db.get(CustomerPaymentSummary, (merchant.merchant_id, customer_key))
    if summary is None:
        raise HTTPException(404, "Customer summary not available")
    rows = list(db.scalars(select(PaymentTransaction).where(
        PaymentTransaction.merchant_id == merchant.merchant_id, PaymentTransaction.customer_key == customer_key)
        .order_by(PaymentTransaction.txn_at.desc(), PaymentTransaction.id.desc()).limit(limit).offset(offset)))
    cmap = dict(((o, (c, a)) for o, c, a in db.execute(
        select(PaymentOrder.order_id, PaymentOrder.campaign_id, PaymentOrder.assignment_arm)
        .where(PaymentOrder.merchant_id == merchant.merchant_id, PaymentOrder.customer_key == customer_key))))
    elig = eligibility_for(ctx.settings.p1_project_dir, merchant_id=merchant.merchant_id, customer_key=customer_key,
                           consent_status=cust.consent_status, opt_out_status=cust.opt_out_status,
                           customer_status=cust.customer_status, customer_dq_flag=cust.customer_dq_flag)
    return CustomerPaymentsOut(
        summary=summary_to_out(summary, elig),
        payments=[payment_to_out(r, campaign_id=cmap.get(r.order_id, (None, None))[0],
                                 assignment_arm=cmap.get(r.order_id, (None, None))[1]) for r in rows])


@router.get("/segments/summary")
def segment_summary(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    """Customer counts per P1 segment, from live summaries (updates as payments are verified)."""
    rows = db.execute(select(CustomerPaymentSummary.segment_key, func.count())
                      .where(CustomerPaymentSummary.merchant_id == merchant.merchant_id)
                      .group_by(CustomerPaymentSummary.segment_key)).all()
    life = db.execute(select(CustomerPaymentSummary.lifecycle_label, func.count())
                      .where(CustomerPaymentSummary.merchant_id == merchant.merchant_id)
                      .group_by(CustomerPaymentSummary.lifecycle_label)).all()
    return {"merchant_id": merchant.merchant_id, "segments": {k: n for k, n in rows},
            "lifecycle": {k: n for k, n in life}}


@router.post("/campaigns/{campaign_id}/assignments", status_code=201)
def upsert_assignments(campaign_id: str, req: AssignmentsRequest, merchant: Merchant = Depends(current_merchant),
                       db: Session = Depends(get_db)):
    """Experiment assignment (TREATMENT / HOLDOUT) from the campaign engine; a customer is assigned once."""
    from ..models import Campaign
    managed = db.get(Campaign, campaign_id)
    if managed is not None:
        # Lifecycle campaigns are assigned once at approval and frozen; never accept outside edits.
        raise HTTPException(409, "This campaign's assignments are managed by PULSE and frozen at approval")
    known = set(db.scalars(select(Customer.customer_key).where(
        Customer.merchant_id == merchant.merchant_id,
        Customer.customer_key.in_([a.customer_key for a in req.assignments]))))
    unknown = sorted({a.customer_key for a in req.assignments} - known)
    if unknown:
        raise HTTPException(422, f"Unknown customer_key(s) for this merchant: {unknown[:5]}")
    already = set(db.scalars(select(CampaignAssignment.customer_key).where(
        CampaignAssignment.merchant_id == merchant.merchant_id, CampaignAssignment.campaign_id == campaign_id)))
    at = req.assigned_at or utcnow()
    added = 0
    for a in req.assignments:
        if a.customer_key in already:
            continue
        db.add(CampaignAssignment(merchant_id=merchant.merchant_id, campaign_id=campaign_id,
                                  customer_key=a.customer_key, arm=a.arm, assigned_at=at))
        already.add(a.customer_key)
        added += 1
    db.commit()
    return {"campaign_id": campaign_id, "added": added, "ignored_existing": len(req.assignments) - added}


@router.get("/campaigns/{campaign_id}/customer-impact")
def campaign_customer_impact(campaign_id: str, merchant: Merchant = Depends(current_merchant),
                             ctx: AppContext = Depends(get_ctx), db: Session = Depends(get_db),
                             until: datetime | None = None):
    return customer_impact(db, ctx.settings, merchant.merchant_id, campaign_id, until)
