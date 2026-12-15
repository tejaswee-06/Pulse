"""Read helpers shared by preflight, integrity, economics and intelligence.

Purchases are counted at INVOICE level when an invoice exists (split tenders collapse to one invoice) and at
verified-payment level otherwise. Only server-verified SUCCESS payments (is_qualifying) and PAID invoices count.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (Customer, InventorySnapshot, Merchant, OrderPaymentAllocation, PaymentOrder,
                      PaymentTransaction, Product, SalesOrder, SalesOrderItem)
from ..p1_bridge import p1_feature_pack


def merchant_tz(db: Session, merchant_id: str) -> ZoneInfo:
    return ZoneInfo(db.scalar(select(Merchant.timezone).where(Merchant.merchant_id == merchant_id)) or "Asia/Kolkata")


@dataclass
class Purchase:
    key: str
    customer_key: str | None
    at: datetime
    net_revenue_paise: int              # ex-tax, after discounts, returns and refunds
    gross_paise: int                    # before discount, ex-tax
    discount_paise: int
    tax_paise: int
    returns_paise: int
    cogs_paise: int | None              # None when ANY line lacks COGS
    units: dict[str, int] = field(default_factory=dict)
    line_net: dict[str, int] = field(default_factory=dict)
    line_cogs: dict[str, int | None] = field(default_factory=dict)
    campaign_id: str | None = None
    arm: str | None = None
    has_invoice: bool = False
    payment_verified: bool = False


def purchases(db: Session, merchant_id: str, start: datetime, end: datetime) -> list[Purchase]:
    """All qualifying purchases in [start, end) without double counting split tenders."""
    out: dict[str, Purchase] = {}
    invoices = list(db.scalars(select(SalesOrder).where(SalesOrder.merchant_id == merchant_id,
                    SalesOrder.status == "PAID", SalesOrder.order_at >= start, SalesOrder.order_at < end)))
    inv_ids = [i.sales_order_id for i in invoices]
    lines = defaultdict(list)
    if inv_ids:
        for ln in db.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id.in_(inv_ids))):
            lines[ln.sales_order_id].append(ln)
    linked_txn: set[int] = set()
    verified_invoice: set[str] = set()
    money_refunds: dict[str, int] = defaultdict(int)     # provider refunds/reversals on tenders of an invoice
    if inv_ids:
        for so_id, tx_id, status, refd, revd in db.execute(select(OrderPaymentAllocation.sales_order_id,
                OrderPaymentAllocation.payment_transaction_id, PaymentTransaction.verified_status,
                PaymentTransaction.refunded_paise, PaymentTransaction.reversed_paise)
                .join(PaymentTransaction, PaymentTransaction.id == OrderPaymentAllocation.payment_transaction_id)
                .where(OrderPaymentAllocation.sales_order_id.in_(inv_ids))):
            if tx_id in linked_txn:
                continue
            linked_txn.add(tx_id)
            if status == "SUCCESS":
                verified_invoice.add(so_id)
                money_refunds[so_id] += refd + revd
        for so_id, tx_id, refd, revd in db.execute(select(PaymentOrder.sales_order_id, PaymentTransaction.id,
                PaymentTransaction.refunded_paise, PaymentTransaction.reversed_paise)
                .join(PaymentTransaction, PaymentTransaction.order_id == PaymentOrder.order_id)
                .where(PaymentOrder.sales_order_id.in_(inv_ids), PaymentTransaction.is_qualifying.is_(True))):
            if tx_id in linked_txn:
                continue
            linked_txn.add(tx_id)
            verified_invoice.add(so_id)
            money_refunds[so_id] += refd + revd
    by_ref = {i.external_order_ref: i for i in invoices if i.external_order_ref}
    for inv in invoices:
        gross = disc = tax = ret = cogs = 0
        cogs_ok = True
        units, line_net, line_cogs = {}, {}, {}
        for ln in lines[inv.sales_order_id]:
            kept = max(0, ln.quantity - ln.returned_quantity)
            disc_kept = round(ln.discount_paise * kept / ln.quantity) if ln.quantity else 0
            gross += ln.unit_price_paise * ln.quantity
            disc += disc_kept
            tax += round(ln.tax_paise * kept / ln.quantity) if ln.quantity else 0
            ret += ln.unit_price_paise * (ln.quantity - kept)
            net_line = max(0, ln.unit_price_paise * kept - disc_kept)
            units[ln.sku] = units.get(ln.sku, 0) + kept
            line_net[ln.sku] = line_net.get(ln.sku, 0) + net_line
            if ln.unit_cogs_paise is None:
                cogs_ok = False
                line_cogs[ln.sku] = None
            else:
                cogs += ln.unit_cogs_paise * kept
                if line_cogs.get(ln.sku, 0) is not None:
                    line_cogs[ln.sku] = line_cogs.get(ln.sku, 0) + ln.unit_cogs_paise * kept
        # A refund and a line return usually describe the SAME event: deduct the larger, never both.
        refunds = max(inv.refunded_paise + inv.reversed_paise, money_refunds.get(inv.sales_order_id, 0))
        ret_value = max(ret, refunds)
        net = max(0, gross - disc - ret_value)
        ret = ret_value
        out["SO:" + inv.sales_order_id] = Purchase(
            key="SO:" + inv.sales_order_id, customer_key=inv.customer_key, at=inv.order_at, net_revenue_paise=net,
            gross_paise=gross, discount_paise=disc, tax_paise=tax, returns_paise=ret,
            cogs_paise=cogs if cogs_ok and lines[inv.sales_order_id] else None, units=units, line_net=line_net,
            line_cogs=line_cogs, campaign_id=inv.campaign_id, arm=inv.assignment_arm, has_invoice=True,
            payment_verified=inv.sales_order_id in verified_invoice)
    # Verified payments with no invoice: revenue known, products and COGS unknown.
    for tx in db.scalars(select(PaymentTransaction).where(PaymentTransaction.merchant_id == merchant_id,
                         PaymentTransaction.is_qualifying.is_(True), PaymentTransaction.txn_at >= start,
                         PaymentTransaction.txn_at < end)):
        if tx.id in linked_txn or (tx.external_order_ref and tx.external_order_ref in by_ref):
            continue
        out["TX:" + str(tx.id)] = Purchase(
            key="TX:" + str(tx.id), customer_key=tx.customer_key, at=tx.txn_at, net_revenue_paise=tx.net_paise,
            gross_paise=tx.amount_paise, discount_paise=0, tax_paise=0,
            returns_paise=tx.refunded_paise + tx.reversed_paise, cogs_paise=None, payment_verified=True)
    return sorted(out.values(), key=lambda p: (p.at, p.key))


def p1_features(db: Session, p1_dir, merchant_id: str, as_of: date):
    """P1 feature pack (+ segment + eligibility) for every customer of a merchant, computed by P1's code."""
    tz = merchant_tz(db, merchant_id)
    ledger = [dict(customer_id=c, purchase_date=t.astimezone(tz).date(), gross_paise=a, refunded_paise=r,
                   reversed_paise=v, is_qualifying=q)
              for c, t, a, r, v, q in db.execute(select(
                  PaymentTransaction.customer_key, PaymentTransaction.txn_at, PaymentTransaction.amount_paise,
                  PaymentTransaction.refunded_paise, PaymentTransaction.reversed_paise,
                  PaymentTransaction.is_qualifying).where(
                  PaymentTransaction.merchant_id == merchant_id, PaymentTransaction.verified_status == "SUCCESS",
                  PaymentTransaction.customer_key.is_not(None), PaymentTransaction.txn_at.is_not(None)))]
    customers = [dict(customer_id=c.customer_key, customer_created_at=c.customer_created_at,
                      consent_status=c.consent_status, opt_out_status=c.opt_out_status,
                      customer_status=c.customer_status, customer_dq_flag=c.customer_dq_flag)
                 for c in db.scalars(select(Customer).where(Customer.merchant_id == merchant_id))]
    return p1_feature_pack(p1_dir, merchant_id, ledger, customers, as_of)


def latest_stock(db: Session, merchant_id: str, sku: str) -> int | None:
    return db.scalar(select(InventorySnapshot.quantity_on_hand).where(InventorySnapshot.merchant_id == merchant_id,
                     InventorySnapshot.sku == sku).order_by(InventorySnapshot.captured_at.desc()).limit(1))


def sku_daily_units(db: Session, merchant_id: str, sku: str, start: datetime, end: datetime,
                    exclude_campaign: bool = True) -> dict[date, int]:
    tz = merchant_tz(db, merchant_id)
    out: dict[date, int] = defaultdict(int)
    q = (select(SalesOrderItem.quantity, SalesOrderItem.returned_quantity, SalesOrder.order_at)
         .join(SalesOrder, SalesOrder.sales_order_id == SalesOrderItem.sales_order_id)
         .where(SalesOrder.merchant_id == merchant_id, SalesOrderItem.sku == sku, SalesOrder.status == "PAID",
                SalesOrder.order_at >= start, SalesOrder.order_at < end))
    if exclude_campaign:
        q = q.where(SalesOrder.campaign_id.is_(None))
    for qty, ret, at in db.execute(q):
        out[at.astimezone(tz).date()] += max(0, qty - ret)
    d = start.astimezone(tz).date()
    last = (end - timedelta(microseconds=1)).astimezone(tz).date()
    while d <= last:
        out.setdefault(d, 0)
        d += timedelta(days=1)
    return dict(sorted(out.items()))


def product_unit_economics(db: Session, merchant_id: str, sku: str) -> dict:
    p = db.get(Product, (merchant_id, sku))
    price = db.scalar(select(SalesOrderItem.unit_price_paise).join(SalesOrder,
                      SalesOrder.sales_order_id == SalesOrderItem.sales_order_id).where(
                      SalesOrderItem.merchant_id == merchant_id, SalesOrderItem.sku == sku)
                      .order_by(SalesOrder.order_at.desc()).limit(1))
    cogs = p.base_cogs_paise if p else None
    margin_pct = round((price - cogs) / price * 100, 2) if price and cogs is not None else None
    return {"sku": sku, "name": p.name if p else sku, "category": p.category if p else None,
            "unit_price_paise": price, "unit_cogs_paise": cogs, "unit_margin_percent": margin_pct}
