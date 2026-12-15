"""Merchant-scoped, read-only tools over the supplied synthetic demo dataset.

Only synthetic PULSE demo tenants may access these files. Every table is filtered by
merchant_id before aggregation; no customer IDs or raw support messages are returned.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd


def dataset_dir(project_root: Path) -> Path:
    return project_root / "backend" / "data" / "pulse_ai_merchant_expanded"


@lru_cache(maxsize=12)
def _read_csv(path: str, usecols_key: tuple[str, ...] | None = None) -> pd.DataFrame:
    return pd.read_csv(path, usecols=list(usecols_key) if usecols_key else None)


def _table(root: Path, name: str, columns: list[str] | None = None) -> pd.DataFrame:
    p = root / name
    if not p.is_file():
        return pd.DataFrame()
    return _read_csv(str(p), tuple(columns) if columns else None).copy()


def _merchant_rows(df: pd.DataFrame, merchant_id: str) -> pd.DataFrame:
    if df.empty or "merchant_id" not in df.columns:
        return pd.DataFrame()
    return df[df.merchant_id.astype(str) == str(merchant_id)].copy()


@lru_cache(maxsize=2)
def _load_sku_forecast_artifact(path: str) -> dict[str, Any]:
    import joblib
    return joblib.load(path)


def forecast_merchant_sku_demand(project_root: Path, merchant_id: str, horizon_days: int = 7) -> dict[str, Any]:
    """Create a bounded rolling SKU forecast from the validated offline model artifact."""
    import numpy as np
    data_root = dataset_dir(project_root)
    artifact_path = project_root / "backend" / "models" / "sku_demand_forecast" / "pulse_sku_demand_user_dataset_v1.joblib"
    if not artifact_path.is_file():
        return {"available": False, "reason": "Validated SKU forecast artifact is not installed"}
    if not 1 <= int(horizon_days) <= 14:
        raise ValueError("horizon_days must be between 1 and 14")
    daily = _merchant_rows(_table(data_root, "daily_sku_sales.csv",
        ["merchant_id", "sales_date", "sku", "product_id", "category", "units_sold"]), merchant_id)
    if daily.empty:
        return {"available": False, "reason": "No SKU sales exist for this merchant"}
    artifact = _load_sku_forecast_artifact(str(artifact_path))
    if not artifact.get("dataset_synthetic"):
        return {"available": False, "reason": "Forecast artifact is not marked synthetic"}
    model = artifact["model"]
    ncols, ccols, xcols = artifact["numeric_columns"], artifact["categorical_columns"], artifact["feature_columns"]
    category_values = artifact.get("category_values", {})
    daily["sales_date"] = pd.to_datetime(daily.sales_date).dt.normalize()
    daily["units_sold"] = pd.to_numeric(daily.units_sold, errors="coerce").fillna(0.0)
    products = _merchant_rows(_table(data_root, "products.csv", ["merchant_id", "sku", "product_name"]), merchant_id)
    product_names = dict(zip(products.sku.astype(str), products.product_name.astype(str))) if not products.empty else {}
    promos = _merchant_rows(_table(data_root, "promotion_calendar.csv", ["merchant_id", "start_date", "end_date"]), merchant_id)
    if not promos.empty:
        promos["start_date"] = pd.to_datetime(promos.start_date).dt.normalize()
        promos["end_date"] = pd.to_datetime(promos.end_date).dt.normalize()
    forecasts: list[dict[str, Any]] = []
    end_date = daily.sales_date.max()
    for (sku, product_id, category), group in daily.groupby(["sku", "product_id", "category"], dropna=False):
        group = group.sort_values("sales_date").drop_duplicates("sales_date", keep="last")
        history_index = pd.date_range(group.sales_date.min(), end_date, freq="D")
        hist = group.set_index("sales_date").units_sold.reindex(history_index, fill_value=0).astype(float).tolist()
        if len(hist) < 28:
            continue
        predicted: list[float] = []
        for step in range(int(horizon_days)):
            target_day = end_date + pd.Timedelta(days=step + 1)
            promo_known = int(bool(not promos.empty and ((promos.start_date <= target_day) & (promos.end_date >= target_day)).any()))
            values = {"lag_1": hist[-1], "lag_7": hist[-7], "lag_14": hist[-14], "lag_28": hist[-28],
                      "mean_7": float(np.mean(hist[-7:])), "mean_28": float(np.mean(hist[-28:])),
                      "promo_known": promo_known, "merchant_id": str(merchant_id), "sku": str(sku),
                      "category": str(category), "dow": str(target_day.dayofweek)}
            frame = pd.DataFrame([{col: values[col] for col in xcols}])
            for col in ccols:
                frame[col] = pd.Categorical(frame[col].astype(str), categories=category_values.get(col, []))
            value = max(0.0, float(model.predict(frame)[0]))
            predicted.append(value)
            hist.append(value)
        forecasts.append({"sku": str(sku), "product_id": str(product_id), "product_name": product_names.get(str(sku), str(sku)),
                          "category": str(category), "forecast_units_next_7d": round(float(sum(predicted)), 1),
                          "daily_forecast_units": [round(v, 2) for v in predicted], "as_of": str(end_date.date())})
    if not forecasts:
        return {"available": False, "reason": "Not enough consecutive sales history to forecast this merchant"}
    forecasts.sort(key=lambda x: (-x["forecast_units_next_7d"], x["sku"]))
    return {"available": True, "data_mode": "SYNTHETIC_DEMO", "synthetic": True,
            "merchant_scope": merchant_id, "as_of": str(end_date.date()), "horizon_days": int(horizon_days),
            "top_demand_skus": forecasts[:5], "lowest_demand_skus": sorted(forecasts, key=lambda x: (x["forecast_units_next_7d"], x["sku"]))[:5],
            "model_version": "user-dataset-1.0.0", "production_eligible": False,
            "warning": "Synthetic directional demand forecast only; validate live POS sales, stock, inbound and supplier lead times before replenishment."}


def build_dataset_evidence(project_root: Path, merchant_id: str, tools: list[str], language: str | None = None, requested_sales_date: str | None = None) -> dict[str, Any]:
    """Build compact aggregate facts for one already-authorised synthetic merchant."""
    root = dataset_dir(project_root)
    manifest_path = root / "dataset_manifest.json"
    if not manifest_path.exists():
        return {"available": False, "reason": "Expanded merchant dataset is not installed"}
    import json
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not manifest.get("synthetic", False):
        return {"available": False, "reason": "Dataset is not explicitly marked synthetic"}
    # Refuse unknown merchant IDs before reading any other table. Exact identity matching is
    # the tenant boundary; no nearest-name or positional fallback is permitted.
    profiles = _merchant_rows(_table(root, "merchant_profiles.csv", ["merchant_id", "merchant_name"]), merchant_id)
    if profiles.empty:
        return {"available": False, "merchant_found": False,
                "reason": "No exact merchant_id match in the synthetic demo dataset"}
    out: dict[str, Any] = {"available": True, "merchant_found": True, "data_mode": "SYNTHETIC_DEMO", "synthetic": True,
                           "merchant_scope": merchant_id, "source": "PULSE AI Merchant demo dataset"}

    if "merchant_profile" in tools:
        profiles = _merchant_rows(_table(root, "merchant_profiles.csv"), merchant_id)
        if not profiles.empty:
            r = profiles.iloc[0]
            out["merchant_profile"] = {k: r[k] for k in ["merchant_name", "business_category", "city", "state", "country",
                "preferred_languages", "store_hours_mon_sat", "store_hours_sunday", "primary_channel", "other_channels"]}

    if "sales_performance" in tools:
        cols = ["merchant_id", "sales_date", "net_revenue_paise", "gross_revenue_paise", "qualifying_purchases",
                "refund_rate", "failed_payment_attempts", "active_customers"]
        sales = _merchant_rows(_table(root, "merchant_daily_kpis.csv", cols), merchant_id)
        if not sales.empty:
            sales["sales_date"] = pd.to_datetime(sales["sales_date"])
            end = sales.sales_date.max()
            current = sales[(sales.sales_date > end - pd.Timedelta(days=28)) & (sales.sales_date <= end)]
            previous = sales[(sales.sales_date > end - pd.Timedelta(days=56)) & (sales.sales_date <= end - pd.Timedelta(days=28))]
            cur_rev, prev_rev = int(current.net_revenue_paise.sum()), int(previous.net_revenue_paise.sum())
            last7 = sales[sales.sales_date > end - pd.Timedelta(days=7)].sort_values("sales_date")
            latest = sales[sales.sales_date == end].iloc[-1]
            sales_result = {"period_end": str(end.date()),
                "latest_available_day": {"date": str(end.date()), "gross_revenue_paise": int(latest.gross_revenue_paise),
                    "net_revenue_paise": int(latest.net_revenue_paise),
                    "successful_purchases": int(latest.qualifying_purchases),
                    "failed_payment_attempts": int(latest.failed_payment_attempts)},
                "last_7_days": [{"date": str(r.sales_date.date()), "net_revenue_paise": int(r.net_revenue_paise),
                    "successful_purchases": int(r.qualifying_purchases), "failed_payment_attempts": int(r.failed_payment_attempts)}
                    for r in last7.itertuples(index=False)],
                "current_28d_revenue_paise": cur_rev, "previous_28d_revenue_paise": prev_rev,
                "revenue_change_pct": round((cur_rev - prev_rev) / prev_rev * 100, 2) if prev_rev else None,
                "current_28d_purchases": int(current.qualifying_purchases.sum()),
                "previous_28d_purchases": int(previous.qualifying_purchases.sum()),
                "current_28d_failed_payments": int(current.failed_payment_attempts.sum()),
                "previous_28d_failed_payments": int(previous.failed_payment_attempts.sum()),
                "current_28d_refund_rate": round(float(current.refund_rate.mean()), 4),
                "data_note": "Synthetic transaction-ledger aggregation. Latest available day is not asserted to be the live current day; revenue is not profit."}
            if requested_sales_date:
                requested = requested_sales_date
                if requested == "YESTERDAY":
                    requested_day = end - pd.Timedelta(days=1)
                elif requested == "TODAY":
                    requested_day = end
                elif requested == "UNSPECIFIED":
                    requested_day = None
                else:
                    requested_day = pd.to_datetime(requested, errors="coerce")
                if requested_day is None or pd.isna(requested_day):
                    sales_result["requested_day"] = {"available": False, "date": None,
                        "reason": "No valid exact date was supplied. Ask the merchant for a date; do not substitute another day."}
                else:
                    requested_day = pd.Timestamp(requested_day).normalize()
                    match = sales[sales.sales_date.dt.normalize() == requested_day]
                    if match.empty:
                        sales_result["requested_day"] = {"available": False, "date": str(requested_day.date()),
                            "reason": "No daily sales record exists for this exact date. Do not infer or substitute another date."}
                    else:
                        rr = match.iloc[0]
                        sales_result["requested_day"] = {"available": True, "date": str(requested_day.date()),
                            "gross_revenue_paise": int(rr.gross_revenue_paise), "net_revenue_paise": int(rr.net_revenue_paise),
                            "successful_purchases": int(rr.qualifying_purchases), "failed_payment_attempts": int(rr.failed_payment_attempts)}
            out["sales_performance"] = sales_result

    if "customer_health" in tools:
        customers = _merchant_rows(_table(root, "customer_behavior_snapshots.csv",
            ["merchant_id", "customer_id", "cutoff_date", "temporal_split", "consent_status", "opt_out_status",
             "customer_status", "orders_28d", "orders_90d", "net_spend_90d_paise", "days_since_last_purchase",
             "recency_vs_usual_gap"]), merchant_id)
        customers = customers[customers.temporal_split == "TEST"] if not customers.empty else customers
        if not customers.empty:
            out["customer_health"] = {"snapshot_date": str(customers.cutoff_date.max()),
                "customers_in_snapshot": int(customers.customer_id.nunique()),
                "active_customers": int((customers.customer_status == "ACTIVE").sum()),
                "consent_granted": int((customers.consent_status == "GRANTED").sum()),
                "opted_out": int((customers.opt_out_status == "OPTED_OUT").sum()),
                "buyers_last_28d": int((customers.orders_28d > 0).sum()),
                "buyers_last_90d": int((customers.orders_90d > 0).sum()),
                "repeat_customers_90d": int((customers.orders_90d > 1).sum()),
                "high_value_customers_top_quartile_count": int((customers.net_spend_90d_paise >= customers.net_spend_90d_paise.quantile(0.75)).sum()),
                "median_net_spend_90d_paise": int(customers.net_spend_90d_paise.median()),
                "median_days_since_purchase": round(float(customers.days_since_last_purchase.median()), 1),
                "customers_later_than_usual": int((customers.recency_vs_usual_gap > 1.5).sum()),
                "note": "Snapshot aggregates only. High-value count is a within-merchant top-quartile definition; individual customer identities are not returned."}

    if "product_performance" in tools:
        cols = ["merchant_id", "sales_date", "sku", "product_id", "category", "units_sold", "net_sales_paise", "gross_profit_paise"]
        daily = _merchant_rows(_table(root, "daily_sku_sales.csv", cols), merchant_id)
        products = _merchant_rows(_table(root, "products.csv", ["merchant_id", "sku", "product_name", "gross_margin_pct", "active"]), merchant_id)
        if not daily.empty:
            daily["sales_date"] = pd.to_datetime(daily["sales_date"])
            end = daily.sales_date.max()
            current = daily[(daily.sales_date > end - pd.Timedelta(days=28)) & (daily.sales_date <= end)]
            previous = daily[(daily.sales_date > end - pd.Timedelta(days=56)) & (daily.sales_date <= end - pd.Timedelta(days=28))]
            agg = current.groupby(["sku", "product_id", "category"], as_index=False).agg(
                units_sold=("units_sold", "sum"), net_sales_paise=("net_sales_paise", "sum"),
                gross_profit_paise=("gross_profit_paise", "sum"))
            prev = previous.groupby("sku").net_sales_paise.sum().rename("previous_net_sales_paise")
            agg = agg.merge(prev, on="sku", how="left").fillna({"previous_net_sales_paise": 0})
            if not products.empty:
                agg = agg.merge(products, on="sku", how="left")
            top = agg.sort_values(["net_sales_paise", "sku"], ascending=[False, True]).head(5)
            low = agg.sort_values(["net_sales_paise", "sku"], ascending=[True, True]).head(5)
            def pack(frame):
                fields = ["sku", "product_name", "category", "units_sold", "net_sales_paise", "gross_profit_paise", "previous_net_sales_paise", "gross_margin_pct"]
                return [{k: (None if pd.isna(row.get(k)) else row.get(k)) for k in fields if k in frame.columns}
                        for row in frame.to_dict("records")]
            cat = current.groupby("category", as_index=False).agg(net_sales_paise=("net_sales_paise", "sum"),
                units_sold=("units_sold", "sum"), gross_profit_paise=("gross_profit_paise", "sum"))
            prev_cat = previous.groupby("category").net_sales_paise.sum().rename("previous_net_sales_paise")
            cat = cat.merge(prev_cat, on="category", how="left").fillna({"previous_net_sales_paise": 0})
            cat["sales_change_pct"] = cat.apply(lambda r: round((r.net_sales_paise-r.previous_net_sales_paise)/r.previous_net_sales_paise*100, 2)
                if r.previous_net_sales_paise else None, axis=1)
            cat = cat.sort_values(["sales_change_pct", "net_sales_paise"], ascending=[False, False], na_position="last")
            out["product_performance"] = {"period_end": str(end.date()), "top_products": pack(top), "lowest_sales_products": pack(low),
                "category_performance": cat.to_dict("records"), "fastest_growing_category": cat.iloc[0].category if not cat.empty else None,
                "products_with_sales": int((agg.units_sold > 0).sum()),
                "data_note": "Synthetic SKU-level sales derived from the supplied order-item ledger; gross profit is a simulated cost estimate. Category growth compares the latest 28 days with the preceding 28 days."}

    if "inventory" in tools:
        cols = ["merchant_id", "snapshot_date", "sku", "product_id", "category", "stock_on_hand", "units_sold_previous_7d",
                "inbound_units", "reorder_point", "lead_time_days", "low_stock_flag", "estimated_days_of_cover"]
        inv = _merchant_rows(_table(root, "inventory_snapshots.csv", cols), merchant_id)
        if not inv.empty:
            inv["snapshot_date"] = pd.to_datetime(inv.snapshot_date)
            latest_date = inv.snapshot_date.max()
            latest = inv[inv.snapshot_date == latest_date].copy()
            low = latest[latest.low_stock_flag.astype(bool)].sort_values(["estimated_days_of_cover", "sku"]).head(8)
            cover = latest.sort_values(["estimated_days_of_cover", "sku"]).head(8)
            out["inventory"] = {"snapshot_date": str(latest_date.date()), "sku_count": int(latest.sku.nunique()),
                "low_stock_count": int(latest.low_stock_flag.astype(bool).sum()),
                "low_stock_items": low[["sku", "category", "stock_on_hand", "reorder_point", "lead_time_days", "estimated_days_of_cover", "inbound_units"]].to_dict("records"),
                "lowest_cover_items": cover[["sku", "category", "stock_on_hand", "reorder_point", "lead_time_days", "estimated_days_of_cover", "inbound_units"]].to_dict("records"),
                "data_note": "Synthetic inventory simulation. Inbound quantities were reconstructed from stock and supplied sales; verify before any real replenishment decision."}

    if any(t in tools for t in ("inventory", "product_performance")):
        forecast = forecast_merchant_sku_demand(project_root, merchant_id, horizon_days=7)
        if forecast.get("available"):
            out["demand_forecast"] = forecast

    if "support_summary" in tools:
        cols = ["merchant_id", "language", "intent", "sentiment", "priority", "resolution_status"]
        tickets = _merchant_rows(_table(root, "support_tickets.csv", cols), merchant_id)
        if not tickets.empty:
            unresolved = tickets[~tickets.resolution_status.astype(str).str.upper().isin(["RESOLVED", "CLOSED"])]
            out["support_summary"] = {"tickets": int(len(tickets)), "unresolved": int(len(unresolved)),
                "top_unresolved_intents": unresolved.intent.value_counts().head(5).to_dict(),
                "languages": tickets.language.value_counts().to_dict(),
                "high_priority_unresolved": int(((unresolved.priority.astype(str).str.upper() == "HIGH")).sum()),
                "note": "Aggregate synthetic support-ticket statistics only; message text and customer IDs are not disclosed."}

    if "knowledge_base" in tools:
        kb = _merchant_rows(_table(root, "merchant_knowledge_base.csv",
            ["merchant_id", "doc_type", "language", "title", "content", "trust_level", "valid_from", "valid_to"]), merchant_id)
        if not kb.empty:
            kb = kb[(kb.trust_level == "SYNTHETIC_DEMO_FACT") & (kb.valid_from <= manifest.get("history_end", "")) &
                    (kb.valid_to >= manifest.get("history_end", "")) & (kb.doc_type != "PRODUCT_CATALOG")]
            if language:
                exact_language = kb[kb.language.astype(str).str.lower() == language.lower()]
                if not exact_language.empty:
                    kb = exact_language
            out["knowledge_base"] = {"documents": [{"type": r.doc_type, "language": r.language, "title": r.title,
                "content": r.content, "trust_level": r.trust_level, "valid_to": r.valid_to} for r in kb.itertuples(index=False)],
                "note": "Sample policies and business facts are synthetic demo content, not real merchant policy."}

    if "campaign_simulation" in tools:
        rows = _merchant_rows(_table(root, "campaign_arm_summary.csv"), merchant_id)
        if not rows.empty:
            summaries = []
            for campaign_id, g in rows.groupby("campaign_id"):
                t, h = g[g.arm == "TREATMENT"], g[g.arm == "HOLDOUT"]
                if t.empty or h.empty:
                    continue
                tr, hr = t.iloc[0], h.iloc[0]
                summaries.append({"campaign_id": campaign_id, "treatment_n": int(tr.assigned), "holdout_n": int(hr.assigned),
                    "treatment_conversion_rate": round(float(tr.conversion_rate), 4),
                    "holdout_conversion_rate": round(float(hr.conversion_rate), 4),
                    "conversion_difference_pp": round(float((tr.conversion_rate - hr.conversion_rate) * 100), 2),
                    "treatment_net_contribution_per_assigned_paise": round(float(tr.net_contribution_paise / max(tr.assigned, 1)), 2),
                    "holdout_net_contribution_per_assigned_paise": round(float(hr.net_contribution_paise / max(hr.assigned, 1)), 2)})
            out["campaign_simulation"] = {"campaigns": summaries,
                "data_mode": "SYNTHETIC_SIMULATION_ONLY",
                "warning": "These simulated randomized arms demonstrate the calculation only. They are not real campaign evidence and do not enter PULSE campaign learning."}
    return out
