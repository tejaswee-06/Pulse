"""Rebuild inconsistent SKU sales/inventory aggregates from supplied order-item evidence.

The supplied v1 dataset's daily_sku_sales.csv was entirely zero despite non-zero
order_items.csv; this script preserves those source aggregates in _source_backup and
reconstructs deterministic daily values from the provided order-item ledger.
"""
from __future__ import annotations
import argparse
import shutil
from pathlib import Path
import numpy as np
import pandas as pd


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data-dir', type=Path, default=Path(__file__).resolve().parents[1] / 'data' / 'pulse_ai_merchant_expanded')
    ap.add_argument('--force', action='store_true')
    args = ap.parse_args()
    root = args.data_dir.resolve()
    items_path, products_path = root / 'order_items.csv', root / 'products.csv'
    daily_path, inv_path = root / 'daily_sku_sales.csv', root / 'inventory_snapshots.csv'
    for p in (items_path, products_path, daily_path, inv_path):
        if not p.exists():
            raise FileNotFoundError(p)

    items = pd.read_csv(items_path, parse_dates=['purchase_date'])
    products = pd.read_csv(products_path)
    original_daily = pd.read_csv(daily_path)
    original_inv = pd.read_csv(inv_path)
    if not args.force and (original_daily['units_sold'].fillna(0).sum() > 0):
        raise SystemExit('daily_sku_sales.csv already contains non-zero units; use --force only after review')
    if items.empty or int(items['quantity'].sum()) <= 0:
        raise ValueError('Order-item source contains no positive quantities; refusing to fabricate sales')

    backup = root / '_source_backup'
    backup.mkdir(exist_ok=True)
    for p in (daily_path, inv_path):
        dest = backup / f'{p.stem}_before_repair.csv'
        if not dest.exists():
            shutil.copy2(p, dest)

    items['sales_date'] = pd.to_datetime(items['purchase_date']).dt.strftime('%Y-%m-%d')
    aggregate = items.groupby(['merchant_id', 'sku', 'sales_date'], as_index=False).agg(
        units_sold=('quantity', 'sum'),
        orders=('transaction_id', 'nunique'),
        gross_sales_paise=('line_total_paise', 'sum'),
        refund_paise=('refund_paise', 'sum'),
        reversal_paise=('reversal_paise', 'sum'),
        net_sales_paise=('net_sales_paise', 'sum'),
        discounts_paise=('discount_paise', 'sum'),
        gross_profit_paise=('gross_profit_paise', 'sum'),
    )
    aggregate['sales_date'] = pd.to_datetime(aggregate['sales_date'])
    base = products[['merchant_id', 'sku', 'product_id', 'category']].drop_duplicates()
    days = pd.date_range(pd.to_datetime(items['purchase_date']).min(), pd.to_datetime(items['purchase_date']).max(), freq='D')
    idx = pd.MultiIndex.from_product([base.index.tolist(), days], names=['product_index', 'sales_date']).to_frame(index=False)
    idx = idx.merge(base.reset_index(names='product_index'), on='product_index', how='left')
    daily = idx.merge(aggregate, on=['merchant_id', 'sku', 'sales_date'], how='left')
    quantity_cols = ['units_sold', 'orders', 'gross_sales_paise', 'refund_paise', 'reversal_paise',
                     'net_sales_paise', 'discounts_paise', 'gross_profit_paise']
    for col in quantity_cols:
        daily[col] = daily[col].fillna(0).astype('int64')
    daily['is_synthetic'] = True
    daily['derived_from_order_items'] = True
    daily = daily.sort_values(['merchant_id', 'sku', 'sales_date']).reset_index(drop=True)

    # Reconstruct weekly stock movement from the existing starting stock and the corrected sales.
    inv = original_inv.copy()
    inv['snapshot_date'] = pd.to_datetime(inv['snapshot_date'])
    daily_idx = daily.set_index(['merchant_id', 'sku', 'sales_date'])['units_sold']
    inv = inv.sort_values(['merchant_id', 'sku', 'snapshot_date']).copy()
    rebuilt = []
    for (merchant_id, sku), group in inv.groupby(['merchant_id', 'sku'], sort=False):
        prior_stock = None
        for row in group.itertuples(index=False):
            dt = row.snapshot_date
            window = pd.date_range(dt - pd.Timedelta(days=6), dt, freq='D')
            sold = int(sum(daily_idx.get((merchant_id, sku, day), 0) for day in window))
            if prior_stock is None:
                stock = int(row.stock_on_hand)
                inbound = 0
            else:
                projected = max(0, prior_stock - sold)
                reorder = int(row.reorder_point)
                inbound = max(0, 2 * reorder - projected) if projected <= reorder else 0
                stock = projected + inbound
            cover = round(stock / max(sold / 7.0, 0.1), 1)
            rebuilt.append({
                'snapshot_date': dt.strftime('%Y-%m-%d'), 'merchant_id': merchant_id,
                'product_id': row.product_id, 'sku': sku, 'category': row.category,
                'stock_on_hand': stock, 'units_sold_previous_7d': sold,
                'inbound_units': inbound, 'reorder_point': int(row.reorder_point),
                'lead_time_days': int(row.lead_time_days), 'low_stock_flag': bool(stock <= int(row.reorder_point)),
                'estimated_days_of_cover': cover, 'is_synthetic': True,
                'derived_from_order_items': True,
            })
            prior_stock = stock
    inventory = pd.DataFrame(rebuilt)
    daily.to_csv(daily_path, index=False)
    inventory.to_csv(inv_path, index=False)

    # Reconciliation: the daily table must sum back to its order-item source.
    sums = daily[quantity_cols].sum().to_dict()
    src = items[['quantity', 'transaction_id', 'line_total_paise', 'refund_paise', 'reversal_paise',
                 'net_sales_paise', 'discount_paise', 'gross_profit_paise']]
    source_sums = {
        'units_sold': int(src.quantity.sum()), 'orders': int(aggregate['orders'].sum()),
        'gross_sales_paise': int(src.line_total_paise.sum()), 'refund_paise': int(src.refund_paise.sum()),
        'reversal_paise': int(src.reversal_paise.sum()), 'net_sales_paise': int(src.net_sales_paise.sum()),
        'discounts_paise': int(src.discount_paise.sum()), 'gross_profit_paise': int(src.gross_profit_paise.sum()),
    }
    mismatches = {k: {'daily': int(sums[k]), 'source': v} for k, v in source_sums.items() if int(sums[k]) != v}
    if mismatches:
        raise AssertionError(f'Daily SKU totals do not reconcile to order_items: {mismatches}')
    print(f'Repaired {len(daily):,} daily SKU rows; units={sums["units_sold"]:,}; sales=₹{sums["gross_sales_paise"] / 100:,.2f}')
    print(f'Rebuilt {len(inventory):,} weekly inventory snapshots; low_stock={int(inventory.low_stock_flag.sum()):,}; inbound={int(inventory.inbound_units.sum()):,}')
    print(f'Original zero/invalid tables preserved in: {backup}')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
