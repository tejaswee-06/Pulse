from datetime import date
from pathlib import Path
import importlib.util

import pandas as pd


ROOT = Path(__file__).resolve().parents[2]
BUILDER_PATH = ROOT / "backend/scripts/build_expanded_tables.py"


def test_daily_sku_builder_normalizes_string_purchase_date_keys():
    spec = importlib.util.spec_from_file_location("pulse_expanded_builder", BUILDER_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    products = pd.DataFrame([{"merchant_id": "MERCHANT_001", "sku": "SKU_1",
                              "product_id": "PROD_1", "category": "Bakery"}])
    # Mirrors the uploaded builder's source representation: purchase_date is a string.
    items = pd.DataFrame([{
        "merchant_id": "MERCHANT_001", "sku": "SKU_1", "purchase_date": "2026-11-28",
        "quantity": 2, "transaction_id": "TXN_1", "line_total_paise": 5000,
        "refund_paise": 0, "reversal_paise": 0, "net_sales_paise": 5000,
        "discount_paise": 0, "gross_profit_paise": 2000,
    }])
    result = module.make_daily_sku_sales(items, products, date(2026, 11, 28), date(2026, 11, 29))
    assert int(result.units_sold.sum()) == 2
    assert int(result.net_sales_paise.sum()) == 5000
    assert int(result.loc[result.sales_date == date(2026, 11, 28), "orders"].iloc[0]) == 1
