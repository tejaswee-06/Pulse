"""Invoice/order, product catalogue, stock and product-campaign intelligence API."""
from __future__ import annotations
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..context import AppContext
from ..models import InventorySnapshot, Merchant, Product, SalesOrder, SalesOrderItem
from ..schemas import InventorySnapshotIn, SalesOrderIn
from ..services.sales import (add_inventory_snapshot, create_sales_order, product_campaign_impact, customer_campaign_cohorts, product_demand_outlook)
from .deps import current_merchant, get_ctx, get_db

router = APIRouter(prefix="/api/v1", tags=["sales", "products"])


@router.post("/sales/orders", status_code=201)
def ingest_sales_order(req: SalesOrderIn, merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    try:
        order = create_sales_order(db, merchant, req, source="MERCHANT_POS")
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from None
    return {"sales_order_id": order.sales_order_id, "external_order_ref": order.external_order_ref,
            "total_paise": order.total_paise, "status": order.status, "line_count": len(req.items),
            "customer_link_state": "LINKED" if order.customer_key else "UNMATCHED"}


@router.get("/sales/orders")
def list_sales_orders(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db),
                      since: datetime | None = None, until: datetime | None = None,
                      limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
    q = select(SalesOrder).where(SalesOrder.merchant_id == merchant.merchant_id)
    if since: q = q.where(SalesOrder.order_at >= since)
    if until: q = q.where(SalesOrder.order_at < until)
    rows = list(db.scalars(q.order_by(SalesOrder.order_at.desc()).limit(limit).offset(offset)))
    return {"items": [{"sales_order_id": x.sales_order_id, "external_order_ref": x.external_order_ref,
                       "customer_key": x.customer_key, "campaign_id": x.campaign_id, "status": x.status,
                       "total_paise": x.total_paise, "order_at": x.order_at.isoformat()} for x in rows],
            "limit": limit, "offset": offset}


@router.get("/sales/orders/{sales_order_id}")
def get_sales_order(sales_order_id: str, merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    order = db.scalar(select(SalesOrder).where(SalesOrder.sales_order_id == sales_order_id,
                                                SalesOrder.merchant_id == merchant.merchant_id))
    if order is None: raise HTTPException(404, "Sales order not found")
    lines = list(db.scalars(select(SalesOrderItem).where(SalesOrderItem.sales_order_id == sales_order_id)))
    return {"sales_order_id": order.sales_order_id, "external_order_ref": order.external_order_ref,
            "customer_key": order.customer_key, "campaign_id": order.campaign_id,
            "subtotal_paise": order.subtotal_paise, "discount_paise": order.discount_paise,
            "tax_paise": order.tax_paise, "total_paise": order.total_paise,
            "items": [{"sku": x.sku, "name": x.product_name_snapshot, "quantity": x.quantity,
                       "returned_quantity": x.returned_quantity, "unit_price_paise": x.unit_price_paise,
                       "discount_paise": x.discount_paise, "tax_paise": x.tax_paise,
                       "unit_cogs_paise": x.unit_cogs_paise} for x in lines]}


@router.get("/products")
def list_products(merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(Product).where(Product.merchant_id == merchant.merchant_id,
                                                  Product.active.is_(True)).order_by(Product.name)))
    return {"items": [{"sku": x.sku, "name": x.name, "category": x.category, "unit": x.unit,
                       "base_cogs_paise": x.base_cogs_paise} for x in rows]}


@router.post("/inventory/snapshots", status_code=201)
def ingest_inventory(req: InventorySnapshotIn, merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db)):
    try:
        snap = add_inventory_snapshot(db, merchant.merchant_id, req.sku, req.quantity_on_hand,
                                      req.captured_at or datetime.now().astimezone(), "MERCHANT_POS_API")
        db.commit()
    except ValueError as exc:
        db.rollback(); raise HTTPException(422, str(exc)) from None
    return {"snapshot_id": snap.id, "sku": snap.sku, "quantity_on_hand": snap.quantity_on_hand,
            "captured_at": snap.captured_at.isoformat()}


@router.get("/campaigns/{campaign_id}/product-impact")
def product_impact(campaign_id: str, start: datetime, end: datetime,
                   merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db),
                   lookback_days: int = Query(30, ge=1, le=365), min_customers_per_arm: int = Query(30, ge=1, le=10000)):
    try:
        return product_campaign_impact(db, merchant.merchant_id, campaign_id, start, end,
                                       lookback_days, min_customers_per_arm)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/campaigns/{campaign_id}/customer-cohorts")
def customer_cohorts(campaign_id: str, start: datetime, end: datetime,
                     merchant: Merchant = Depends(current_merchant), ctx: AppContext = Depends(get_ctx),
                     db: Session = Depends(get_db)):
    try:
        return customer_campaign_cohorts(db, merchant.merchant_id, campaign_id, start, end, ctx.settings)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@router.get("/products/demand-outlook")
def products_demand_outlook(start: datetime, end: datetime,
                            merchant: Merchant = Depends(current_merchant), db: Session = Depends(get_db),
                            lookback_days: int = Query(30, ge=1, le=365),
                            forecast_days: int = Query(30, ge=1, le=90)):
    """Normal-day product velocity, campaign sales and a clearly-labelled run-rate estimate."""
    try:
        return product_demand_outlook(db, merchant.merchant_id, start, end, lookback_days, forecast_days)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
