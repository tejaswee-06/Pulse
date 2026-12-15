"""Merchant insights ("Let's understand your business") computed from the unified ledger.

Every insight answers: what was observed, what data supports it (windows + denominators), why it matters and
what the merchant could do next. Insights are DESCRIPTIVE patterns, never causal claims. Thresholds come from
P1's analytics config (primary signal window, decline threshold, minimum denominator) so P1 stays the source of
truth. With too little data an insight says so instead of showing a number.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..assurance.data import merchant_tz, p1_features, purchases
from ..models import Customer
from ..p1_bridge import load_analytics_config

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _cfg(settings) -> dict:
    cfg = load_analytics_config(str(settings.p1_project_dir))
    return {"window": int(cfg["windows"]["primary_signal_days"]),
            "decline_pp": float(cfg["signal_evidence"]["decline_threshold_pp"]),
            "min_n": int(cfg["repeat_purchase"]["min_denominator_for_rate"]),
            "lapsed_days": int(cfg["segments"]["lapsed"]["min_recency_days"])}


def _periods(ref: datetime, w: int):
    p2 = (ref - timedelta(days=w), ref)
    p1 = (ref - timedelta(days=2 * w), p2[0])
    p0 = (ref - timedelta(days=3 * w), p1[0])
    return p0, p1, p2


def _fmt_window(p, tz) -> str:
    a, b = p[0].astimezone(tz), (p[1] - timedelta(seconds=1)).astimezone(tz)
    return f"{a:%d %b} – {b:%d %b %Y}"


def _bucket(rows, p):
    return [x for x in rows if p[0] <= x.at < p[1]]


def comeback_rates(rows, periods) -> dict:
    p0, p1, p2 = (_bucket(rows, p) for p in periods)
    b0, b1, b2 = ({x.customer_key for x in b if x.customer_key} for b in (p0, p1, p2))
    return {"prev": (len(b0 & b1), len(b0)), "cur": (len(b1 & b2), len(b1)), "buyers": (b0, b1, b2)}


def compute(db: Session, settings, merchant_id: str, ref: datetime) -> dict:
    c = _cfg(settings)
    w = c["window"]
    tz = merchant_tz(db, merchant_id)
    periods = _periods(ref, w)
    rows = purchases(db, merchant_id, periods[0][0], ref)
    p1_rows, p2_rows = _bucket(rows, periods[1]), _bucket(rows, periods[2])
    win_prev, win_cur = _fmt_window(periods[1], tz), _fmt_window(periods[2], tz)
    out: list[dict] = []

    # 1. Are customers coming back? (P1 masterplan first signal)
    cr = comeback_rates(rows, periods)
    (np_, dp), (nc, dc) = cr["prev"], cr["cur"]
    base = {"id": "comeback", "kind": "customers", "title": "Customers coming back",
            "how_calculated": f"We took the customers who bought in one {w}-day period and checked how many bought "
                              f"again in the next {w} days. We did this for the previous period and for the latest one.",
            "why_it_matters": "Repeat visits are the cheapest sales a shop gets. A drop means fewer people are "
                              "returning, which a campaign aimed at past customers may help with.",
            "next_steps": [{"label": "See customers we haven't seen lately", "to": "/app/customers?cohort=LAPSED"},
                           {"label": "Find ways to bring customers back", "to": "/app/campaigns"}],
            "data": {"previous": {"returned": np_, "of": dp, "window": _fmt_window(periods[0], tz) + " → " + win_prev},
                     "current": {"returned": nc, "of": dc, "window": win_prev + " → " + win_cur},
                     "min_customers": c["min_n"], "attention_threshold_pp": c["decline_pp"]}}
    if dp < c["min_n"] or dc < c["min_n"]:
        out.append({**base, "status": "insufficient", "headline": "Not enough repeat-customer history yet",
                    "detail": f"We need at least {c['min_n']} known customers in each period to compare fairly."})
    else:
        prev, cur = np_ / dp, nc / dc
        diff = round((cur - prev) * 100, 2)
        status = "attention" if diff <= c["decline_pp"] else ("good" if diff >= -c["decline_pp"] else "watch")
        out.append({**base, "status": status,
                    "headline": ("Fewer customers are coming back to your shop" if diff < 0 else
                                 "More customers are coming back to your shop") if abs(diff) >= 0.5 else
                                "About the same share of customers are coming back",
                    "detail": f"Last period, {prev * 100:.2f}% of your previous customers returned. This period, it is {cur * 100:.2f}%.",
                    "previous": {"label": "Previous period", "value": round(prev, 4), "unit": "rate"},
                    "current": {"label": "Current period", "value": round(cur, 4), "unit": "rate"},
                    "change": {"value": diff, "unit": "pp"}})

    # 2. Changes in sales
    rev_p, rev_c = sum(x.net_revenue_paise for x in p1_rows), sum(x.net_revenue_paise for x in p2_rows)
    sales = {"id": "sales", "kind": "sales", "title": "Changes in sales",
             "how_calculated": f"Net sales (after discounts, returns and refunds, before tax) in the latest {w} days "
                               f"compared with the {w} days before. Verified payments without an invoice count as sales "
                               "with unknown products.",
             "why_it_matters": "A change in sales tells you where to look. On its own it does not say why sales moved.",
             "next_steps": [{"label": "See what is selling", "to": "/app/insights/products"},
                            {"label": "Look at payments", "to": "/app/payments"}],
             "data": {"previous": {"net_revenue_paise": rev_p, "purchases": len(p1_rows), "window": win_prev},
                      "current": {"net_revenue_paise": rev_c, "purchases": len(p2_rows), "window": win_cur}}}
    if not p1_rows or not p2_rows:
        out.append({**sales, "status": "insufficient", "headline": "Not enough sales history to compare yet",
                    "detail": "We need purchases in both periods."})
    else:
        pct = round((rev_c - rev_p) / rev_p * 100, 1) if rev_p else None
        st = "attention" if pct is not None and pct <= -10 else ("good" if pct is not None and pct >= 10 else "watch")
        out.append({**sales, "status": st,
                    "headline": f"Sales are {'down' if pct < 0 else 'up'} {abs(pct)}% on the previous {w} days" if pct else "Sales are flat",
                    "detail": f"{len(p2_rows)} purchases this period vs {len(p1_rows)} before.",
                    "previous": {"label": "Previous period", "value": rev_p, "unit": "paise"},
                    "current": {"label": "Current period", "value": rev_c, "unit": "paise"},
                    "change": {"value": pct, "unit": "percent"}})

    # 3. Average amount spent
    if p1_rows and p2_rows:
        a_p, a_c = round(rev_p / len(p1_rows)), round(rev_c / len(p2_rows))
        pct = round((a_c - a_p) / a_p * 100, 1) if a_p else None
        out.append({"id": "basket", "kind": "sales", "title": "Average amount spent",
                    "status": "watch" if pct is not None and abs(pct) >= 10 else "info",
                    "headline": f"Customers spend {'more' if a_c >= a_p else 'less'} per visit ({abs(pct)}% {'up' if a_c >= a_p else 'down'})",
                    "detail": f"Average purchase was ₹{a_c / 100:,.0f} this period, ₹{a_p / 100:,.0f} before.",
                    "previous": {"label": "Previous period", "value": a_p, "unit": "paise"},
                    "current": {"label": "Current period", "value": a_c, "unit": "paise"},
                    "change": {"value": pct, "unit": "percent"},
                    "how_calculated": "Net sales divided by the number of purchases in each period (split payments for "
                                      "one bill count as one purchase).",
                    "why_it_matters": "A smaller basket can mean deeper discounts or customers buying fewer items.",
                    "next_steps": [{"label": "See what is selling", "to": "/app/insights/products"}],
                    "data": {"previous_purchases": len(p1_rows), "current_purchases": len(p2_rows)}})

    # 4. Customer shopping habits: busiest day + who brings the sales
    if p2_rows:
        days = Counter(x.at.astimezone(tz).weekday() for x in p2_rows)
        top, n_top = days.most_common(1)[0]
        feats = p1_features(db, settings.p1_project_dir, merchant_id, (periods[2][0] - timedelta(days=1)).astimezone(tz).date())
        seg = dict(zip(feats["customer_id"], feats["segment_key"])) if not feats.empty else {}
        share = defaultdict(int)
        for x in p2_rows:
            share[seg.get(x.customer_key, "UNMATCHED") if x.customer_key else "UNMATCHED"] += x.net_revenue_paise
        total = sum(share.values()) or 1
        reg = share.get("REGULAR", 0) / total
        out.append({"id": "habits", "kind": "customers", "title": "Customer shopping habits", "status": "info",
                    "headline": f"{WEEKDAYS[top]} is your busiest day; regular customers bring {reg * 100:.0f}% of sales",
                    "detail": f"{n_top} of {len(p2_rows)} purchases happened on {WEEKDAYS[top]}s.",
                    "how_calculated": "Purchases in the latest period grouped by weekday, and sales grouped by each "
                                      "customer's group at the start of the period (P1 rules).",
                    "why_it_matters": "Knowing your busy days and who your sales depend on helps you plan stock, staff "
                                      "and which customers not to discount (regulars buy anyway).",
                    "next_steps": [{"label": "Get to know your customers", "to": "/app/customers"}],
                    "data": {"purchases_by_weekday": {WEEKDAYS[k]: v for k, v in sorted(days.items())},
                             "sales_share_by_group": {k: round(v / total, 4) for k, v in share.items()},
                             "window": win_cur}})

    # 5. Regulars slowing down (at risk)
    feats_now = p1_features(db, settings.p1_project_dir, merchant_id, ref.astimezone(tz).date())
    if not feats_now.empty:
        regs = feats_now[feats_now["segment_key"] == "REGULAR"]
        declining = int((regs["activity_trend"] == "DECLINING").sum())
        lapsed = int((feats_now["segment_key"] == "LAPSED").sum())
        out.append({"id": "at_risk", "kind": "customers", "title": "Regulars who are slowing down",
                    "status": "watch" if declining else "good",
                    "headline": f"{declining} of your {len(regs)} regular customers are visiting less" if declining
                                else "None of your regular customers are slowing down",
                    "detail": f"Also, {lapsed} customers have not visited for {c['lapsed_days']}+ days.",
                    "how_calculated": "P1 compares each customer's purchases in the last 28 days with the 28 days "
                                      "before; a drop of a third or more is marked as declining.",
                    "why_it_matters": "A regular who slows down is easier to keep than to win back later.",
                    "next_steps": [{"label": "See regular customers", "to": "/app/customers?cohort=REGULAR"},
                                   {"label": "Ideas to bring customers back", "to": "/app/campaigns"}],
                    "data": {"regulars": int(len(regs)), "declining": declining, "lapsed": lapsed}})

    # 6. Payments we cannot link to a customer
    verified = [x for x in p2_rows if x.payment_verified]
    if verified:
        un = sum(1 for x in verified if not x.customer_key)
        sh = un / len(verified)
        out.append({"id": "unmatched", "kind": "data", "title": "Payments without a customer",
                    "status": "watch" if sh > 0.2 else "info",
                    "headline": f"{sh * 100:.0f}% of verified payments are not linked to a customer",
                    "detail": f"{un} of {len(verified)} verified payments have no invoice or customer reference.",
                    "how_calculated": "Verified payments in the latest period with no customer linked through an "
                                      "invoice or order reference.",
                    "why_it_matters": "Unlinked payments still count as sales, but they cannot be used to judge "
                                      "customers or campaigns. PULSE never guesses who paid.",
                    "next_steps": [{"label": "Look at payments", "to": "/app/payments"}],
                    "data": {"unmatched": un, "verified": len(verified), "window": win_cur}})

    order = {"attention": 0, "watch": 1, "good": 2, "info": 3, "insufficient": 4}
    out.sort(key=lambda i: (order[i["status"]], i["id"]))
    for i in out:
        i["evidence_type"] = "DESCRIPTIVE"
        i["note"] = "This is a pattern in your records, not proof of a cause."
    return {"merchant_id": merchant_id, "as_of": ref.isoformat(), "window_days": w,
            "periods": {"previous": win_prev, "current": win_cur}, "items": out,
            "source": "Unified ledger (verified payments + invoices) and P1 segment rules"}


def customer_movement(db: Session, settings, merchant_id: str, ref: datetime) -> dict:
    c = _cfg(settings)
    w = c["window"]
    tz = merchant_tz(db, merchant_id)
    periods = _periods(ref, w)
    history = purchases(db, merchant_id, ref - timedelta(days=3650), ref)
    known = [x for x in history if x.customer_key]
    first: dict[str, datetime] = {}
    last_before: dict[str, datetime] = {}
    for x in known:
        first[x.customer_key] = min(first.get(x.customer_key, x.at), x.at)
        if x.at < periods[2][0]:
            last_before[x.customer_key] = max(last_before.get(x.customer_key, x.at), x.at)
    b1 = {x.customer_key for x in _bucket(known, periods[1])}
    b2 = {x.customer_key for x in _bucket(known, periods[2])}
    new = {k for k in b2 if first[k] >= periods[2][0]}
    react = {k for k in b2 - new if (periods[2][0] - last_before[k]).days >= c["lapsed_days"]}
    retained = b1 & b2
    at_risk = b1 - b2
    prev_records = len({k for k, t in first.items() if t < periods[2][0]})
    cur_records = len(first)
    total_customers = db.scalar(select(func.count()).select_from(Customer).where(Customer.merchant_id == merchant_id)) or 0
    feats_now = p1_features(db, settings.p1_project_dir, merchant_id, ref.astimezone(tz).date())
    feats_prev = p1_features(db, settings.p1_project_dir, merchant_id, periods[2][0].astimezone(tz).date())
    segs = lambda f: f["segment_key"].value_counts().to_dict() if not f.empty else {}  # noqa: E731
    cr = comeback_rates(history, periods)
    rate = lambda t: round(t[0] / t[1], 4) if t[1] >= c["min_n"] else None  # noqa: E731
    return {"merchant_id": merchant_id, "as_of": ref.isoformat(), "window_days": w,
            "periods": {"previous": _fmt_window(periods[1], tz), "current": _fmt_window(periods[2], tz)},
            "customers_in_records": total_customers, "customers_with_purchases": {"previous": prev_records, "current": cur_records},
            "came_back_rate": {"previous": rate(cr["prev"]), "current": rate(cr["cur"]),
                               "denominators": {"previous": cr["prev"][1], "current": cr["cur"][1]}},
            "segments": {"now": segs(feats_now), "previous": segs(feats_prev)},
            "movement": {"new": len(new), "reactivated": len(react), "retained": len(retained), "at_risk": len(at_risk)},
            "definitions": {
                "new": "First purchase in your records happened this period (they may have bought before records began).",
                "reactivated": f"Bought this period after {c['lapsed_days']}+ days without buying.",
                "retained": "Bought in both the previous and the current period.",
                "at_risk": "Bought in the previous period but not in this one."},
            "source": "Customers linked through invoices/orders; unmatched payments are excluded"}
