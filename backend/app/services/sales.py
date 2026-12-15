"""Merchant invoice, SKU and inventory ingestion; source sales, not payment amounts, drive product analytics."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import (Customer, InventorySnapshot, Merchant, Product, SalesOrder, SalesOrderItem,
                      CampaignAssignment)


def create_sales_order(db: Session, merchant: Merchant, payload, *, source: str = "MERCHANT_POS",
                       connection_id: int | None = None, import_batch_id: int | None = None) -> SalesOrder:
    """Insert an immutable invoice snapshot and upsert the merchant SKU catalogue."""
    external_ref = payload.external_order_ref.strip()
    existing = db.scalar(select(SalesOrder).where(SalesOrder.merchant_id == merchant.merchant_id,
                                                   SalesOrder.source == source,
                                                   SalesOrder.external_order_ref == external_ref))
    if existing:
        raise ValueError(f"Sales order reference {external_ref!r} already exists; use a credit note/return event")
    if payload.customer_key and db.get(Customer, (merchant.merchant_id, payload.customer_key)) is None:
        raise ValueError("customer_key is not known for this merchant")

    now = payload.order_at or utcnow()
    if now.tzinfo is None:
        raise ValueError("order_at must include a timezone")
    now = now.astimezone(timezone.utc)
    subtotal = discount = tax = 0
    for line in payload.items:
        extended = line.unit_price_paise * line.quantity
        if line.discount_paise > extended:
            raise ValueError(f"discount exceeds line value for SKU {line.sku}")
        subtotal += extended
        discount += line.discount_paise
        tax += line.tax_paise
    total = subtotal - discount + tax
    if payload.total_paise is not None and payload.total_paise != total:
        raise ValueError(f"total_paise mismatch: expected {total} from line items")

    order = SalesOrder(
        sales_order_id="SO" + secrets.token_hex(12).upper(), merchant_id=merchant.merchant_id,
        external_order_ref=external_ref, customer_key=payload.customer_key, source=source,
        connection_id=connection_id, import_batch_id=import_batch_id,
        campaign_id=payload.campaign_id, experiment_id=payload.experiment_id,
        assignment_arm=payload.assignment_arm, status=payload.status, currency="INR",
        subtotal_paise=subtotal, discount_paise=discount, tax_paise=tax, total_paise=total,
        order_at=now, is_test=payload.is_test, is_synthetic=False)
    db.add(order)
    db.flush()

    for line in payload.items:
        product = db.get(Product, (merchant.merchant_id, line.sku))
        if product is None:
            product = Product(merchant_id=merchant.merchant_id, sku=line.sku, name=line.name,
                              category=line.category, unit=line.unit, base_cogs_paise=line.unit_cogs_paise,
                              active=True)
            db.add(product)
        else:
            product.name = line.name
            product.category = line.category or product.category
            product.unit = line.unit
            if line.unit_cogs_paise is not None:
                product.base_cogs_paise = line.unit_cogs_paise
        db.add(SalesOrderItem(sales_order_id=order.sales_order_id, merchant_id=merchant.merchant_id,
                              sku=line.sku, product_name_snapshot=line.name, quantity=line.quantity,
                              returned_quantity=0, unit_price_paise=line.unit_price_paise,
                              discount_paise=line.discount_paise, tax_paise=line.tax_paise,
                              unit_cogs_paise=line.unit_cogs_paise))
    db.flush()
    return order


def add_inventory_snapshot(db: Session, merchant_id: str, sku: str, quantity: int, captured_at: datetime,
                           source: str, connection_id: int | None = None) -> InventorySnapshot:
    if db.get(Product, (merchant_id, sku)) is None:
        raise ValueError("Unknown SKU; add it through product catalogue or sales order first")
    if quantity < 0:
        raise ValueError("quantity_on_hand cannot be negative")
    if captured_at.tzinfo is None:
        raise ValueError("captured_at must include a timezone")
    snap = InventorySnapshot(merchant_id=merchant_id, sku=sku, quantity_on_hand=quantity,
                             captured_at=captured_at.astimezone(timezone.utc), source=source,
                             connection_id=connection_id)
    db.add(snap)
    return snap


def _window_metrics(db: Session, merchant_id: str, start: datetime, end: datetime,
                    campaign_id: str | None = None):
    q = (select(SalesOrderItem, SalesOrder).join(SalesOrder, SalesOrder.sales_order_id == SalesOrderItem.sales_order_id)
         .where(SalesOrder.merchant_id == merchant_id, SalesOrder.status == "PAID",
                SalesOrder.order_at >= start, SalesOrder.order_at < end))
    if campaign_id:
        q = q.where(SalesOrder.campaign_id == campaign_id)
    return list(db.execute(q))


def product_campaign_impact(db: Session, merchant_id: str, campaign_id: str, start: datetime, end: datetime,
                            lookback_days: int = 30, min_customers_per_arm: int = 30) -> dict:
    """Descriptive baseline + randomised arm comparison; never labels before/after as causal lift."""
    from datetime import timedelta
    from collections import defaultdict

    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("start/end must be timezone-aware and end must be after start")
    baseline_start = start - timedelta(days=lookback_days)
    duration_days = max((end - start).total_seconds() / 86400, 1 / 24)
    baseline_days = max(lookback_days, 1)
    base = _window_metrics(db, merchant_id, baseline_start, start)
    camp = _window_metrics(db, merchant_id, start, end, campaign_id)

    baseline, campaign = defaultdict(lambda: {"units": 0, "net_revenue": 0, "cogs": 0, "orders": 0}), defaultdict(
        lambda: {"units": 0, "net_revenue": 0, "cogs": 0, "orders": 0})
    arms = defaultdict(lambda: {"TREATMENT": {"customers": set(), "units": 0, "orders": 0, "net": 0},
                                "HOLDOUT": {"customers": set(), "units": 0, "orders": 0, "net": 0}})
    products = {}
    for line, order in base:
        b = baseline[line.sku]
        units = max(0, line.quantity - line.returned_quantity)
        prorated_discount = round(line.discount_paise * units / line.quantity) if line.quantity else 0
        net = max(0, line.unit_price_paise * units - prorated_discount)
        b["units"] += units; b["net_revenue"] += net
        b["cogs"] += (line.unit_cogs_paise or 0) * units
        b["orders"] += 1
        products[line.sku] = line.product_name_snapshot
    for line, order in camp:
        c = campaign[line.sku]
        units = max(0, line.quantity - line.returned_quantity)
        prorated_discount = round(line.discount_paise * units / line.quantity) if line.quantity else 0
        net = max(0, line.unit_price_paise * units - prorated_discount)
        c["units"] += units; c["net_revenue"] += net
        c["cogs"] += (line.unit_cogs_paise or 0) * units
        c["orders"] += 1
        products[line.sku] = line.product_name_snapshot

    # Control customers do not receive the campaign and therefore their invoices normally have no
    # campaign_id. Include all merchant sales in the experiment window when the customer is assigned
    # to this campaign; otherwise holdout sales disappear and the experiment comparison is biased.
    for line, order in _window_metrics(db, merchant_id, start, end):
        arm = order.assignment_arm
        if arm not in ("TREATMENT", "HOLDOUT") and order.customer_key:
            arm = db.scalar(select(CampaignAssignment.arm).where(
                CampaignAssignment.merchant_id == merchant_id,
                CampaignAssignment.campaign_id == campaign_id,
                CampaignAssignment.customer_key == order.customer_key))
        if arm in ("TREATMENT", "HOLDOUT"):
            units = max(0, line.quantity - line.returned_quantity)
            prorated_discount = round(line.discount_paise * units / line.quantity) if line.quantity else 0
            net = max(0, line.unit_price_paise * units - prorated_discount)
            a = arms[line.sku][arm]
            if order.customer_key:
                a["customers"].add(order.customer_key)
            a["units"] += units; a["orders"] += 1; a["net"] += net

    results = []
    for sku in sorted(set(baseline) | set(campaign) | set(arms)):
        b, c = baseline[sku], campaign[sku]
        base_per_day = b["units"] / baseline_days
        campaign_per_day = c["units"] / duration_days
        uplift_pct = ((campaign_per_day - base_per_day) / base_per_day * 100) if base_per_day else None
        has_cogs = all(line.unit_cogs_paise is not None for line, order in camp if line.sku == sku) if c["orders"] else False
        margin = c["net_revenue"] - c["cogs"] if has_cogs else None
        a = arms[sku]
        treatment_n, holdout_n = len(a["TREATMENT"]["customers"]), len(a["HOLDOUT"]["customers"])
        if treatment_n >= min_customers_per_arm and holdout_n >= min_customers_per_arm:
            rate_t = a["TREATMENT"]["units"] / treatment_n
            rate_h = a["HOLDOUT"]["units"] / holdout_n
            causal_lift_pct = ((rate_t - rate_h) / rate_h * 100) if rate_h else None
            evidence = "HOLDOUT_COMPARISON"
        else:
            causal_lift_pct = None
            evidence = "DESCRIPTIVE_ONLY"
        if evidence == "HOLDOUT_COMPARISON" and causal_lift_pct is not None and causal_lift_pct > 0 and (margin is None or margin > 0):
            recommendation = "CONSIDER_REPEAT_TEST"
        elif uplift_pct is not None and uplift_pct > 0:
            recommendation = "PROMISING_BUT_NOT_CAUSAL"
        elif uplift_pct is not None and uplift_pct < 0:
            recommendation = "REVIEW_OR_REMOVE_FROM_CAMPAIGN"
        else:
            recommendation = "COLLECT_MORE_DATA"
        latest_stock = db.scalar(select(InventorySnapshot.quantity_on_hand).where(
            InventorySnapshot.merchant_id == merchant_id, InventorySnapshot.sku == sku)
            .order_by(InventorySnapshot.captured_at.desc()).limit(1))
        results.append({
            "sku": sku, "product_name": products.get(sku, sku),
            "baseline_units": b["units"], "baseline_units_per_day": round(base_per_day, 3),
            "campaign_units": c["units"], "campaign_units_per_day": round(campaign_per_day, 3),
            "descriptive_uplift_percent": round(uplift_pct, 2) if uplift_pct is not None else None,
            "campaign_net_revenue_paise": c["net_revenue"], "campaign_contribution_paise": margin,
            "treatment_customers": treatment_n, "holdout_customers": holdout_n,
            "holdout_adjusted_unit_lift_percent": round(causal_lift_pct, 2) if causal_lift_pct is not None else None,
            "evidence_type": evidence, "current_stock_units": latest_stock,
            "recommendation": recommendation,
            "data_quality_note": "COGS missing; contribution cannot be calculated" if margin is None else None,
        })
    return {"merchant_id": merchant_id, "campaign_id": campaign_id, "window_start": start.isoformat(),
            "window_end": end.isoformat(), "baseline_days": lookback_days,
            "product_count": len(results), "items": results,
            "interpretation": "Before/after movement is descriptive. Only a valid treatment/holdout comparison supports a causal campaign-lift estimate."}


def customer_campaign_cohorts(db: Session, merchant_id: str, campaign_id: str, start: datetime, end: datetime,
                              settings) -> dict:
    """Report customers who purchased in the experiment window across all payment channels.

    Treatment/holdout is intent-to-treat. Payments from PG, DQR, POS and authorised feeds are
    primary; paid invoices without a captured tender are also included as sales-system evidence.
    Split tenders are collapsed to their underlying invoice where possible.
    """
    from collections import defaultdict
    from zoneinfo import ZoneInfo
    from ..models import PaymentTransaction, Merchant, PaymentOrder
    from ..p1_bridge import classify_segment

    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("start/end must be timezone-aware and end must be after start")
    tz_name = db.scalar(select(Merchant.timezone).where(Merchant.merchant_id == merchant_id)) or "Asia/Kolkata"
    tz = ZoneInfo(tz_name)
    assigned = {key: arm for key, arm in db.execute(select(CampaignAssignment.customer_key,
                        CampaignAssignment.arm).where(CampaignAssignment.merchant_id == merchant_id,
                        CampaignAssignment.campaign_id == campaign_id))}
    sales_orders = list(db.scalars(select(SalesOrder).where(SalesOrder.merchant_id == merchant_id,
        SalesOrder.status == "PAID", SalesOrder.order_at >= start, SalesOrder.order_at < end)))
    sale_by_id = {x.sales_order_id: x for x in sales_orders}
    sale_by_ref = {x.external_order_ref: x for x in sales_orders if x.external_order_ref}
    payment_rows = list(db.scalars(select(PaymentTransaction).where(
        PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.is_qualifying.is_(True),
        PaymentTransaction.txn_at >= start, PaymentTransaction.txn_at < end)))
    order_ids = [x.order_id for x in payment_rows if x.order_id]
    payment_orders = {x.order_id: x for x in db.scalars(select(PaymentOrder).where(
        PaymentOrder.merchant_id == merchant_id, PaymentOrder.order_id.in_(order_ids)))} if order_ids else {}

    # One purchase record per invoice/order, even when an invoice was split across UPI + card.
    purchases: dict[str, dict] = {}
    payment_txn_count = len(payment_rows)
    for tx in payment_rows:
        payment_order = payment_orders.get(tx.order_id) if tx.order_id else None
        invoice = (sale_by_id.get(payment_order.sales_order_id) if payment_order and payment_order.sales_order_id else
                   sale_by_ref.get(tx.external_order_ref) if tx.external_order_ref else None)
        customer_key = tx.customer_key or (payment_order.customer_key if payment_order else None) or (
            invoice.customer_key if invoice else None)
        arm = (payment_order.assignment_arm if payment_order and payment_order.assignment_arm in ("TREATMENT", "HOLDOUT") else
               invoice.assignment_arm if invoice and invoice.assignment_arm in ("TREATMENT", "HOLDOUT") else
               assigned.get(customer_key) if customer_key else None)
        campaign_tagged = bool((payment_order and payment_order.campaign_id == campaign_id) or
                               (invoice and invoice.campaign_id == campaign_id))
        if arm is None and campaign_tagged:
            arm = "TREATMENT"
        if arm not in ("TREATMENT", "HOLDOUT"):
            continue
        purchase_key = ("SO:" + invoice.sales_order_id if invoice else
                        "EXT:" + tx.external_order_ref if tx.external_order_ref else
                        "ORD:" + tx.order_id if tx.order_id else "TX:" + tx.provider + ":" + tx.provider_txn_id)
        rec = purchases.setdefault(purchase_key, {"customer_key": customer_key, "arm": arm,
            "revenue_paise": 0, "txn_ids": set(), "invoice": invoice})
        if rec["customer_key"] is None and customer_key:
            rec["customer_key"] = customer_key
        if rec["arm"] != arm:
            # Conflicting arm metadata is never silently counted in either group.
            rec["arm"] = "CONFLICT"
        rec["txn_ids"].add(tx.id)
        if invoice is not None:
            rec["invoice"] = invoice
            rec["revenue_paise"] = max(0, invoice.total_paise - invoice.refunded_paise - invoice.reversed_paise)
        else:
            rec["revenue_paise"] += tx.net_paise

    # POS may deliver paid invoices before its payment feed is enabled. They remain sales-system
    # evidence, explicitly deduplicated against payment-linked invoices above.
    for invoice in sales_orders:
        customer_key = invoice.customer_key
        arm = invoice.assignment_arm if invoice.assignment_arm in ("TREATMENT", "HOLDOUT") else (
            assigned.get(customer_key) if customer_key else None)
        if arm is None and invoice.campaign_id == campaign_id:
            arm = "TREATMENT"
        if arm not in ("TREATMENT", "HOLDOUT"):
            continue
        purchase_key = "SO:" + invoice.sales_order_id
        purchases.setdefault(purchase_key, {"customer_key": customer_key, "arm": arm,
            "revenue_paise": max(0, invoice.total_paise - invoice.refunded_paise - invoice.reversed_paise),
            "txn_ids": set(), "invoice": invoice})

    groups = defaultdict(lambda: {"customers": set(), "orders": 0, "revenue_paise": 0})
    arms = defaultdict(lambda: {"customers": set(), "orders": 0, "revenue_paise": 0})
    segment_cache: dict[str, str] = {}
    for purchase in purchases.values():
        arm, customer_key = purchase["arm"], purchase["customer_key"]
        if arm == "CONFLICT":
            continue
        if not customer_key:
            cohort = "GUEST_UNMATCHED"
        else:
            cohort = segment_cache.get(customer_key)
            if cohort is None:
                past_dates = [t.txn_at.astimezone(tz).date() for t in db.scalars(select(PaymentTransaction).where(
                    PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.customer_key == customer_key,
                    PaymentTransaction.is_qualifying.is_(True), PaymentTransaction.txn_at < start)) if t.txn_at]
                if not past_dates:
                    cohort = "NEW_TO_OBSERVED_HISTORY"
                else:
                    segment = classify_segment(settings.p1_project_dir, merchant_id, past_dates,
                                                start.astimezone(tz).date())["segment_key"]
                    cohort = {"REGULAR": "REGULAR_CUSTOMER", "OCCASIONAL": "OCCASIONAL_CUSTOMER",
                              "LAPSED": "REACTIVATED"}.get(segment, "EXISTING_CUSTOMER")
                segment_cache[customer_key] = cohort
        revenue = purchase["revenue_paise"]
        groups[(arm, cohort)]["orders"] += 1
        groups[(arm, cohort)]["revenue_paise"] += revenue
        arms[arm]["orders"] += 1
        arms[arm]["revenue_paise"] += revenue
        if customer_key:
            groups[(arm, cohort)]["customers"].add(customer_key)
            arms[arm]["customers"].add(customer_key)

    formatted = {}
    for (arm, cohort), values in sorted(groups.items()):
        formatted.setdefault(arm, {})[cohort] = {
            "unique_customers": len(values["customers"]), "purchases": values["orders"],
            "net_revenue_paise": values["revenue_paise"]}
    arm_out = {arm: {"unique_customers": len(values["customers"]), "purchases": values["orders"],
                     "net_revenue_paise": values["revenue_paise"]} for arm, values in arms.items()}
    all_purchase_count = sum(x["orders"] for x in arms.values())
    matched_customers = sum(len(x["customers"]) for x in arms.values())
    return {"merchant_id": merchant_id, "campaign_id": campaign_id, "window_start": start.isoformat(),
            "window_end": end.isoformat(), "experiment_arms": arm_out,
            "cohorts_by_arm": formatted, "payment_transaction_count": payment_txn_count,
            "unique_matched_customers": matched_customers,
            "customer_linkage_coverage_percent": round(matched_customers / all_purchase_count * 100, 2)
                if all_purchase_count else None,
            "note": "Counts are purchase/invoice-level where possible; split tenders against one invoice are collapsed. NEW_TO_OBSERVED_HISTORY means no earlier qualifying purchase exists in PULSE's available merchant history. Regular/occasional/reactivated classification uses P1 rules before experiment start. Treatment-versus-holdout comparisons require valid random assignment and adequate samples."}


def product_demand_outlook(db: Session, merchant_id: str, start: datetime, end: datetime,
                           lookback_days: int = 30, forecast_days: int = 30) -> dict:
    """Deterministic product run-rate view. It is not an ML forecast or a causal campaign claim."""
    from collections import defaultdict
    from datetime import timedelta

    if start.tzinfo is None or end.tzinfo is None or end <= start:
        raise ValueError("start/end must be timezone-aware and end must be after start")
    baseline_start = start - timedelta(days=lookback_days)
    duration = max((end - start).total_seconds() / 86400, 1 / 24)
    result = defaultdict(lambda: {"normal_units": 0, "normal_revenue": 0, "campaign_units": 0,
                                  "campaign_revenue": 0, "normal_orders": 0, "campaign_orders": 0,
                                  "cogs_complete": True, "cogs": 0})
    names = {}
    rows = list(db.execute(select(SalesOrderItem, SalesOrder).join(
        SalesOrder, SalesOrder.sales_order_id == SalesOrderItem.sales_order_id).where(
        SalesOrder.merchant_id == merchant_id, SalesOrder.status == "PAID",
        SalesOrder.order_at >= baseline_start, SalesOrder.order_at < end)))
    for line, order in rows:
        units = max(0, line.quantity - line.returned_quantity)
        if units == 0:
            continue
        net_discount = round(line.discount_paise * units / line.quantity) if line.quantity else 0
        net = max(0, line.unit_price_paise * units - net_discount)
        stats = result[line.sku]
        names[line.sku] = line.product_name_snapshot
        if order.order_at < start and order.campaign_id is None:
            stats["normal_units"] += units
            stats["normal_revenue"] += net
            stats["normal_orders"] += 1
        elif order.order_at >= start and order.campaign_id is not None:
            stats["campaign_units"] += units
            stats["campaign_revenue"] += net
            stats["campaign_orders"] += 1
        elif order.order_at >= start and order.campaign_id is None:
            # A non-campaign purchase in the recent window is useful as a normal-demand signal.
            stats["normal_units"] += units
            stats["normal_revenue"] += net
            stats["normal_orders"] += 1
        if line.unit_cogs_paise is None:
            stats["cogs_complete"] = False
        else:
            stats["cogs"] += line.unit_cogs_paise * units

    items = []
    for sku, stats in result.items():
        normal_days = lookback_days + duration
        normal_rate = stats["normal_units"] / normal_days if normal_days else 0
        campaign_rate = stats["campaign_units"] / duration
        stock = db.scalar(select(InventorySnapshot.quantity_on_hand).where(
            InventorySnapshot.merchant_id == merchant_id, InventorySnapshot.sku == sku)
            .order_by(InventorySnapshot.captured_at.desc()).limit(1))
        projected_units = round(normal_rate * forecast_days, 1)
        cover_days = round(stock / normal_rate, 1) if stock is not None and normal_rate > 0 else None
        if normal_rate > 0 and (cover_days is not None and cover_days < 7):
            recommendation = "REVIEW_RESTOCK"
        elif campaign_rate > normal_rate and stats["campaign_orders"] > 0:
            recommendation = "PROMISING_CAMPAIGN_PRODUCT_TEST"
        elif normal_rate > 0:
            recommendation = "MAINTAIN_REGULAR_STOCK"
        else:
            recommendation = "INSUFFICIENT_SALES_HISTORY"
        items.append({"sku": sku, "product_name": names.get(sku, sku),
            "normal_units_observed": stats["normal_units"], "normal_units_per_day": round(normal_rate, 3),
            "campaign_units_observed": stats["campaign_units"], "campaign_units_per_day": round(campaign_rate, 3),
            "normal_revenue_paise": stats["normal_revenue"], "campaign_revenue_paise": stats["campaign_revenue"],
            "naive_normal_run_rate_estimate_next_period_units": projected_units,
            "forecast_period_days": forecast_days, "current_stock_units": stock,
            "estimated_stock_cover_days": cover_days, "cogs_complete_in_observed_window": stats["cogs_complete"],
            "recommendation": recommendation,
            "data_quality_note": None if stats["normal_units"] or stats["campaign_units"] else "No sales observed"})
    items.sort(key=lambda x: (x["normal_units_per_day"], x["campaign_units_per_day"]), reverse=True)
    return {"merchant_id": merchant_id, "window_start": start.isoformat(), "window_end": end.isoformat(),
            "normal_lookback_days": lookback_days, "forecast_period_days": forecast_days,
            "method": "DETERMINISTIC_HISTORICAL_RUN_RATE_NOT_ML",
            "items": items,
            "interpretation": "This is a simple historical run-rate estimate, not a guaranteed forecast. Campaign-period sales are separated from non-campaign sales. Use a controlled holdout for causal campaign impact; this endpoint is descriptive only."}
