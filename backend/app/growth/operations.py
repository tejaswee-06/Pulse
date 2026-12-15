"""C7 Demand & inventory forecaster, C8 Smart staffing & peak-hour planner, C9 Expense & margin intelligence.

Demand forecasts reuse PULSE's evaluated forecaster (each SKU's method is chosen by rolling backtest and the page
says when it is no better than "same as last week"). Inventory advice appears only where stock counts exist.
Profit is only computed from costs that are actually recorded; collections, revenue and profit are kept apart.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select

from ..intelligence.recommend import product_insights
from ..models import CampaignExposure, MerchantExpense
from .data import GrowthData, Period, pct_change

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
WEEKDAYS_HI = ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"]
TARGET_COVER_DAYS = 14
LEAD_TIME_DAYS = 3
EXPENSE_CATEGORIES = ("RENT", "STAFF", "UTILITIES", "PAYMENT_CHARGES", "MARKETING", "OTHER")


# ------------------------------------------------------------------------------------------------ C7
def demand(g: GrowthData, horizon: int = 7) -> dict:
    items = product_insights(g.db, g.mid, g.ref, horizon=horizon)
    tz = g.tz
    start = g.ref - timedelta(days=56)
    by_wd: dict[str, list[float]] = defaultdict(lambda: [0.0] * 7)
    for x in g.rows:
        if x.at < start or not x.has_invoice:
            continue
        wd = x.at.astimezone(tz).weekday()
        for sku, u in x.units.items():
            by_wd[sku][wd] += u
    out = []
    for it in items:
        f = it["forecast"] or {}
        total = f.get("forecast_total_units") if f.get("status") == "OK" else None
        rate = it["normal_units_per_day"]
        reorder = None
        if it["stock_units"] is not None:
            daily = (total / horizon) if total is not None else rate
            need = daily * (TARGET_COVER_DAYS + LEAD_TIME_DAYS)
            qty = max(0, math.ceil(need - it["stock_units"]))
            reorder = {"quantity": qty, "target_cover_days": TARGET_COVER_DAYS, "lead_time_days": LEAD_TIME_DAYS,
                       "plain": (f"Order about {qty} more to cover {TARGET_COVER_DAYS} days plus {LEAD_TIME_DAYS} days delivery."
                                 if qty else "Stock is enough for the next two weeks."),
                       "assumption": f"Lead time {LEAD_TIME_DAYS} days is a default — set your supplier's real lead time."}
        wd = by_wd.get(it["sku"])
        peak = None
        if wd and sum(wd) > 0:
            i = max(range(7), key=lambda k: wd[k])
            peak = {"weekday": WEEKDAYS[i], "weekday_hi": WEEKDAYS_HI[i], "share": round(wd[i] / sum(wd), 3)}
        beats = (f.get("backtest") or {}).get("beats_naive")
        out.append({"sku": it["sku"], "name": it["name"], "category": it["category"],
                    "units_per_day": rate, "trend": it["trend"], "forecast_units": total, "horizon_days": horizon,
                    "forecast_method": f.get("method"), "forecast_status": f.get("status"),
                    "forecast_reliability": ("Better than “same as last week”" if beats
                                             else "No better than “same as last week” — use as a rough guide"),
                    "stock_units": it["stock_units"], "stock_cover_days": it["stock_cover_days"],
                    "restock_needed": it["restock_needed"], "reorder": reorder, "peak_day": peak,
                    "promote": it["needs_promotion"] and (it["unit_margin_percent"] or 0) >= 20,
                    "unit_margin_percent": it["unit_margin_percent"]})
    dataset = None
    try:
        from ..intelligence.dataset_tools import build_dataset_evidence
        if g.merchant.is_synthetic:
            root = g.settings.p1_project_dir.resolve().parent
            ev = build_dataset_evidence(root, g.mid, ["inventory"], "en")
            if ev.get("available") and _dataset_matches(g, ev):
                dataset = ev.get("demand_forecast")
    except Exception:
        dataset = None
    return {"items": out, "horizon_days": horizon, "data_mode": g.data_mode,
            "ml_forecast": dataset,
            "inventory_known": any(i["stock_units"] is not None for i in out),
            "note": "Forecasts come from your invoice history and are estimates. Reorder advice needs stock counts.",
            "expansion": "Inventory optimisation is an expansion capability outside the core campaign-assurance MVP."}


def _dataset_matches(g: GrowthData, ev: dict) -> bool:
    """Use the expanded synthetic dataset only when the database shop IS that dataset shop (same name)."""
    prof = (ev.get("merchant_profile") or {}).get("merchant_name")
    return bool(prof) and prof.lower() in (g.merchant.name or "").lower()


# ------------------------------------------------------------------------------------------------ C8
def peak_hours(g: GrowthData, weeks: int = 8) -> dict:
    start = g.ref - timedelta(days=7 * weeks)
    grid = [[0] * 24 for _ in range(7)]
    n = 0
    for x in g.rows:
        if x.at < start:
            continue
        t = x.at.astimezone(g.tz)
        grid[t.weekday()][t.hour] += 1
        n += 1
    if n < g.min_n:
        return {"status": "INSUFFICIENT_DATA", "purchases": n, "data_mode": g.data_mode,
                "note": f"Needs at least {g.min_n} purchases in the last {weeks} weeks."}
    avg = [[c / weeks for c in row] for row in grid]
    open_hours = sorted({h for row in grid for h, c in enumerate(row) if c > 0})
    cells = [(d, h, avg[d][h]) for d in range(7) for h in open_hours]
    vals = sorted(v for _, _, v in cells)
    q1, q3 = vals[len(vals) // 4], vals[(3 * len(vals)) // 4]
    busy = sorted([c for c in cells if c[2] >= q3], key=lambda c: -c[2])[:5]
    slow = sorted([c for c in cells if c[2] <= q1 and c[2] > 0], key=lambda c: c[2])[:5]
    by_hour = [round(sum(avg[d][h] for d in range(7)) / 7, 2) for h in range(24)]
    by_day = [round(sum(avg[d]), 1) for d in range(7)]
    mean_hour = sum(by_hour[h] for h in open_hours) / len(open_hours) if open_hours else 0
    first, last = (open_hours[0], open_hours[-1]) if open_hours else (None, None)
    recs = []
    if busy:
        d, h, v = busy[0]
        recs.append({"kind": "STAFFING", "text": f"Add a helper on {WEEKDAYS[d]} around {h:02d}:00–{h + 1:02d}:00 (about {v:.1f} bills an hour).",
                     "text_hi": f"{WEEKDAYS_HI[d]} को {h:02d}:00–{h + 1:02d}:00 के आसपास एक सहायक रखें (लगभग {v:.1f} बिल प्रति घंटा)।"})
        recs.append({"kind": "STOCK_PREP", "text": f"Prepare fast-moving items before {h:02d}:00 on busy days.",
                     "text_hi": f"व्यस्त दिनों में {h:02d}:00 से पहले तेज़ बिकने वाला सामान तैयार रखें।"})
    if slow:
        d, h, v = slow[0]
        recs.append({"kind": "PROMO_TIMING", "text": f"Quiet time: {WEEKDAYS[d]} {h:02d}:00. Try a no-discount reminder or a combo then, not a shop-wide discount.",
                     "text_hi": f"शांत समय: {WEEKDAYS_HI[d]} {h:02d}:00। तब छूट नहीं, रिमाइंडर या कॉम्बो आज़माएँ।"})
    if first is not None and mean_hour and by_hour[first] < 0.35 * mean_hour:
        recs.append({"kind": "HOURS", "text": f"The first hour ({first:02d}:00) is very quiet on most days. Consider opening a little later.",
                     "text_hi": f"पहला घंटा ({first:02d}:00) ज़्यादातर दिन बहुत शांत रहता है। थोड़ा देर से खोलने पर विचार करें।"})
    if last is not None and mean_hour and by_hour[last] > 1.2 * mean_hour:
        recs.append({"kind": "HOURS", "text": f"Customers still buy a lot in the last hour ({last:02d}:00). Staying open longer may help.",
                     "text_hi": f"आख़िरी घंटे ({last:02d}:00) में भी ख़ूब बिक्री होती है। देर तक खोलना फ़ायदेमंद हो सकता है।"})
    return {"status": "OK", "weeks": weeks, "purchases": n, "grid_avg_per_week": [[round(v, 2) for v in row] for row in avg],
            "by_hour": by_hour, "by_day": by_day, "weekdays": WEEKDAYS, "weekdays_hi": WEEKDAYS_HI,
            "open_hours": open_hours,
            "busy": [{"weekday": WEEKDAYS[d], "weekday_hi": WEEKDAYS_HI[d], "hour": h, "bills_per_hour": round(v, 2)} for d, h, v in busy],
            "slow": [{"weekday": WEEKDAYS[d], "weekday_hi": WEEKDAYS_HI[d], "hour": h, "bills_per_hour": round(v, 2)} for d, h, v in slow],
            "recommendations": recs, "timezone": str(g.tz), "data_mode": g.data_mode,
            "note": "Averages of your own bills by hour (shop time). Staffing advice is an estimate."}


# ------------------------------------------------------------------------------------------------ C9
def _month_bounds(month: str, tz) -> tuple[datetime, datetime]:
    y, m = (int(v) for v in month.split("-"))
    start = datetime(y, m, 1, tzinfo=tz)
    end = datetime(y + (m == 12), (m % 12) + 1, 1, tzinfo=tz)
    return start, end


def months_available(g: GrowthData, n: int = 4) -> list[str]:
    t = g.ref.astimezone(g.tz)
    out = []
    y, m = t.year, t.month
    for _ in range(n):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def margin(g: GrowthData, month: str | None = None) -> dict:
    month = month or months_available(g, 1)[0]
    ms, me = _month_bounds(month, g.tz)
    me_eff = min(me, g.ref)
    p = Period(ms, me_eff)
    st = g.period_stats(p)
    tx = [t for t in g.txns_in(p) if t.verified_status == "SUCCESS"]
    collections = sum(t.amount_paise for t in tx)
    refunds = sum(t.refunded_paise + t.reversed_paise for t in tx)
    rows = g.rows_in(p)
    tax = sum(x.tax_paise for x in rows)
    exp_rows = list(g.db.scalars(select(MerchantExpense).where(MerchantExpense.merchant_id == g.mid,
                                                              MerchantExpense.month == month)))
    expenses = {e.category: e.amount_paise for e in exp_rows}
    camp_cost = 0
    for c in g.campaigns:
        if c.start_at and ms <= c.start_at < me:
            ev = (c.result or {}).get("evaluation") or {}
            if ev.get("campaign_cost_paise") is not None:
                camp_cost += int(ev["campaign_cost_paise"])
            else:
                camp_cost += int(c.fixed_cost_paise or 0) + int(sum(x.cost_paise for x in g.db.scalars(
                    select(CampaignExposure).where(CampaignExposure.campaign_id == c.campaign_id))))
    gm = st["gross_margin_paise"]
    opex = sum(expenses.values())
    lines = [
        {"key": "collections", "label": "Money received (collections)", "label_hi": "प्राप्त राशि", "paise": collections,
         "note": "All verified payments, including tax. This is not your income."},
        {"key": "refunds", "label": "Refunds and reversals", "label_hi": "रिफ़ंड", "paise": -refunds},
        {"key": "tax", "label": "Tax collected on bills", "label_hi": "बिल पर टैक्स", "paise": -tax,
         "note": "From invoice lines; payments without invoices have unknown tax."},
        {"key": "revenue", "label": "Sales revenue (after discounts, ex-tax)", "label_hi": "बिक्री आय", "paise": st["net_revenue_paise"]},
        {"key": "discounts", "label": "Discounts given (already taken out of revenue)", "label_hi": "दी गई छूट", "paise": -st["discount_paise"], "memo": True},
        {"key": "cogs", "label": "Cost of products sold", "label_hi": "उत्पादों की लागत", "paise": -st["cogs_paise"] if st["cogs_paise"] is not None else None},
        {"key": "gross_margin", "label": "Gross margin", "label_hi": "सकल मार्जिन", "paise": gm},
        {"key": "campaign_costs", "label": "Campaign costs (messages + fixed)", "label_hi": "कैंपेन लागत", "paise": -camp_cost},
    ]
    for cat in EXPENSE_CATEGORIES:
        if cat in expenses:
            lines.append({"key": f"expense_{cat.lower()}", "label": cat.replace("_", " ").title(),
                          "label_hi": {"RENT": "किराया", "STAFF": "स्टाफ़", "UTILITIES": "बिजली-पानी",
                                       "PAYMENT_CHARGES": "भुगतान शुल्क", "MARKETING": "मार्केटिंग", "OTHER": "अन्य"}[cat],
                          "paise": -expenses[cat]})
    missing = []
    if gm is None:
        missing.append("PRODUCT_COSTS")
    if not expenses:
        missing.append("OPERATING_EXPENSES")
    profit = None
    if gm is not None and expenses:
        profit = gm - camp_cost - opex
    prev_month = months_available(g, 2)[1] if month == months_available(g, 1)[0] else None
    rising = []
    if prev_month:
        prev = {e.category: e.amount_paise for e in g.db.scalars(select(MerchantExpense).where(
            MerchantExpense.merchant_id == g.mid, MerchantExpense.month == prev_month))}
        for cat, amt in expenses.items():
            ch = pct_change(amt, prev.get(cat))
            if ch is not None and ch >= 10:
                rising.append({"category": cat, "change_percent": ch, "current_paise": amt, "previous_paise": prev[cat]})
    return {"month": month, "months": months_available(g), "partial_month": me > g.ref,
            "lines": lines, "operating_profit_paise": profit,
            "gross_margin_rate": round(gm / st["invoice_net_revenue_paise"], 4) if gm is not None and st["invoice_net_revenue_paise"] else None,
            "discount_share_of_sales": round(st["discount_paise"] / st["gross_paise"], 4) if st["gross_paise"] else None,
            "missing": missing, "rising_costs": rising,
            "expenses": [{"category": e.category, "amount_paise": e.amount_paise, "note": e.note} for e in exp_rows],
            "explain": {"en": "Collections are the money that came in. Revenue is what you earned from sales after "
                              "discounts and refunds, without tax. Profit is what is left after product costs, campaign "
                              "costs and your shop expenses.",
                        "hi": "कलेक्शन वह पैसा है जो आया। आय वह है जो छूट और रिफ़ंड के बाद, बिना टैक्स, बिक्री से कमाई। "
                              "मुनाफ़ा वह है जो उत्पाद लागत, कैंपेन लागत और दुकान के ख़र्च के बाद बचता है।"},
            "data_mode": g.data_mode,
            "note": ("Profit is not shown until product costs and this month's expenses are entered."
                     if profit is None else "Profit uses only the costs recorded here.")}
