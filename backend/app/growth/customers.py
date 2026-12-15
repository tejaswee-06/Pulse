"""Paytm-Payment-Analytics-style customer & payment analytics, loyalty clusters and D10 Customer Lifetime Value.

Computed natively by PULSE from its own verified payment records and P1 features (no Paytm analytics API is
called). Customer identities stay pseudonymous keys; nothing here returns names, phone numbers or UPI IDs.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date, timedelta

import pandas as pd

from ..schemas import display_status
from .data import GrowthData, Period, pct_change, reliability

CLV_VERSION = "pulse.clv.simple.1.0.0"

CLUSTERS = [
    ("CHAMPIONS", "Your best customers", "आपके सबसे अच्छे ग्राहक", "Buy often, recently, and spend the most."),
    ("LOYAL", "Loyal regulars", "वफ़ादार नियमित ग्राहक", "Buy often. Thank them; no discount needed."),
    ("POTENTIAL", "Could become regulars", "नियमित बन सकते हैं", "Recent buyers who come now and then."),
    ("NEW", "New faces", "नए ग्राहक", "First purchase recently."),
    ("SLIPPING", "Slipping away (were valuable)", "छूटते जा रहे (कीमती थे)", "Used to buy well, not seen lately."),
    ("QUIET", "Gone quiet", "शांत हो गए", "Bought little and not recently."),
    ("OCCASIONAL", "Occasional buyers", "कभी-कभार ख़रीदने वाले", "Everyone else with a purchase."),
]


def _cluster(r, f, m, tenure) -> str:
    if pd.isna(r):
        return "NONE"
    r, f, m = int(r), int(f), int(m)
    if r >= 4 and f >= 4:
        return "CHAMPIONS"
    if f >= 4 and r >= 3:
        return "LOYAL"
    if r >= 4 and f == 1 and (tenure is not None and not pd.isna(tenure) and tenure <= 30):
        return "NEW"
    if r >= 4 and f in (2, 3):
        return "POTENTIAL"
    if r <= 2 and (f >= 3 or m >= 4):
        return "SLIPPING"
    if r <= 2 and f <= 2:
        return "QUIET"
    return "OCCASIONAL"


def clusters(g: GrowthData) -> dict:
    f = g.feats
    if f.empty or "r_score" not in f.columns:
        return {"items": [], "total": 0, "data_mode": g.data_mode}
    keys = [_cluster(r.r_score, r.f_score, r.m_score, r.tenure_days) for r in f.itertuples()]
    f = f.assign(cluster=keys)
    total = int((f["cluster"] != "NONE").sum())
    items = []
    for key, label, label_hi, desc in CLUSTERS:
        sub = f[f["cluster"] == key]
        if sub.empty:
            continue
        items.append({"key": key, "label": label, "label_hi": label_hi, "description": desc,
                      "customers": int(len(sub)), "share": round(len(sub) / total, 4) if total else None,
                      "net_revenue_90d_paise": int(sub["monetary_net_90d_paise"].sum()),
                      "eligible_to_contact": int((sub["eligibility_status"] == "ELIGIBLE").sum())})
    return {"items": items, "total": total, "data_mode": g.data_mode,
            "technical_name": "RFM segmentation (recency, frequency, monetary quintiles from P1)",
            "note": "Groups come from P1's RFM scores over the last 90 days."}


def customer_flow(g: GrowthData) -> dict:
    """New / repeat / lost customers for the current and previous window."""
    lapsed = 45
    try:
        from ..p1_bridge import load_analytics_config
        lapsed = int(load_analytics_config(str(g.settings.p1_project_dir))["segments"]["lapsed"]["min_recency_days"])
    except Exception:
        pass
    out = {}
    for name, p in (("current", g.period(0)), ("previous", g.period(1))):
        rows = g.rows_in(p)
        buyers = {x.customer_key for x in rows if x.customer_key}
        d0 = p.start.astimezone(g.tz).date()
        d1 = (p.end - timedelta(seconds=1)).astimezone(g.tz).date()
        new = {k for k in buyers if (fp := g.first_purchase.get(k)) and d0 <= fp <= d1}
        # "lost": customers whose last purchase crossed the lapsed threshold during this window
        last: dict[str, object] = {}
        for x in g.rows:
            if x.customer_key and x.at < p.end:
                last[x.customer_key] = max(last.get(x.customer_key, x.at), x.at)
        lost = {k for k, t in last.items() if p.start - timedelta(days=lapsed) <= t < p.end - timedelta(days=lapsed)}
        out[name] = {"label": p.label(g.tz), "buyers": len(buyers), "new": len(new), "repeat": len(buyers - new),
                     "lost": len(lost)}
    return {**out, "lapsed_after_days": lapsed, "data_mode": g.data_mode,
            "definitions": {"new": "First verified purchase falls in the period.",
                            "repeat": "Bought in the period and had bought before.",
                            "lost": f"Last purchase passed {lapsed} days without a return during the period."}}


def cohorts(g: GrowthData, months: int = 4) -> dict:
    """Monthly acquisition cohorts: of customers whose first purchase was in month M, the share who bought in M+1.."""
    tz = g.tz
    first: dict[str, str] = {}
    active: dict[str, set] = defaultdict(set)
    for x in g.rows:
        if not x.customer_key:
            continue
        mkey = x.at.astimezone(tz).strftime("%Y-%m")
        active[mkey].add(x.customer_key)
    for k, fp in g.first_purchase.items():
        first[k] = f"{fp.year:04d}-{fp.month:02d}"
    month_keys = sorted(active)[-(months + 1):]
    rows = []
    for i, mk in enumerate(month_keys[:-1] if len(month_keys) > 1 else month_keys):
        members = {k for k, m in first.items() if m == mk}
        if not members:
            continue
        ret = []
        for j in range(i + 1, len(month_keys)):
            n = len(members & active[month_keys[j]])
            ret.append({"month": month_keys[j], "returned": n, "rate": round(n / len(members), 4)})
        rows.append({"cohort": mk, "customers": len(members), "retention": ret})
    return {"cohorts": rows, "months": month_keys, "data_mode": g.data_mode,
            "note": "Cohorts are 'new to your records', not 'never bought anywhere before'. The latest month may be partial."}


def payment_analytics(g: GrowthData, days: int = 30) -> dict:
    p = Period(g.ref - timedelta(days=days), g.ref)
    prev = Period(p.start - timedelta(days=days), p.start)
    tx = g.txns_in(p)
    ptx = g.txns_in(prev)

    def summarise(rows):
        st = Counter(display_status(t) for t in rows)
        ok = [t for t in rows if t.verified_status == "SUCCESS"]
        fail = [t for t in rows if t.verified_status == "FAILED"]
        att = len(ok) + len(fail)
        return {"attempts": len(rows), "successful": len(ok), "failed": len(fail),
                "pending": st.get("PENDING", 0) + st.get("UNKNOWN", 0),
                "success_rate": round(len(ok) / att, 4) if att else None,
                "collected_paise": sum(t.amount_paise for t in ok),
                "refunded_paise": sum(t.refunded_paise + t.reversed_paise for t in ok),
                "refund_count": sum(1 for t in ok if t.refunded_paise + t.reversed_paise > 0),
                "unmatched_successful": sum(1 for t in ok if not t.customer_key)}

    cur, before = summarise(tx), summarise(ptx)

    def breakdown(attr, labeler=lambda v: v or "Unknown"):
        b = defaultdict(lambda: {"successful": 0, "failed": 0, "collected_paise": 0})
        for t in tx:
            k = labeler(getattr(t, attr))
            if t.verified_status == "SUCCESS":
                b[k]["successful"] += 1
                b[k]["collected_paise"] += t.amount_paise
            elif t.verified_status == "FAILED":
                b[k]["failed"] += 1
        out = []
        for k, v in b.items():
            att = v["successful"] + v["failed"]
            out.append({"key": k, **v, "success_rate": round(v["successful"] / att, 4) if att else None,
                        "share_of_collections": round(v["collected_paise"] / cur["collected_paise"], 4) if cur["collected_paise"] else None})
        return sorted(out, key=lambda r: -r["collected_paise"])

    channel_names = {"PAYTM_PG_CHECKOUT": "Paytm online checkout", "PAYTM_DYNAMIC_QR": "Paytm QR at counter",
                     "POS_CARD": "Card machine (POS)", "STATIC_QR": "Static QR", "STATEMENT": "Statement import",
                     "UPI_ACQUIRER": "UPI (bank feed)", "SALES_POS": "Shop billing (POS)"}
    by_channel = breakdown("source_channel", lambda v: channel_names.get(v, (v or "Unknown").replace("_", " ").title()))
    by_mode = breakdown("payment_mode", lambda v: {"UPI": "UPI", "CARD": "Card", "CC": "Credit card", "DC": "Debit card",
                                                   "NB": "Net banking", "WALLET": "Wallet", "PPI": "Wallet"}.get(v or "", v or "Unknown"))
    reasons = Counter((t.anomaly or t.provider_status or "Not given").split(":")[-1].strip() for t in tx if t.verified_status == "FAILED")
    daily = defaultdict(lambda: {"successful": 0, "failed": 0, "collected_paise": 0})
    for t in tx:
        d = t.txn_at.astimezone(g.tz).date().isoformat()
        if t.verified_status == "SUCCESS":
            daily[d]["successful"] += 1
            daily[d]["collected_paise"] += t.amount_paise
        elif t.verified_status == "FAILED":
            daily[d]["failed"] += 1
    trend = [{"date": d, **v} for d, v in sorted(daily.items())]
    recs = []
    for c in by_channel:
        if c["success_rate"] is not None and c["success_rate"] < 0.97 and c["successful"] + c["failed"] >= 10:
            recs.append({"text": f"{c['key']}: {100 - c['success_rate'] * 100:.1f}% of payments fail. Check the device, network or QR placement.",
                         "text_hi": f"{c['key']}: {100 - c['success_rate'] * 100:.1f}% भुगतान फ़ेल होते हैं। डिवाइस, नेटवर्क या QR की जगह जाँचें।"})
    if cur["successful"] and cur["unmatched_successful"] / cur["successful"] > 0.2:
        recs.append({"text": "Many payments are not linked to a customer. Link bills to customers so PULSE can see who comes back.",
                     "text_hi": "कई भुगतान किसी ग्राहक से जुड़े नहीं हैं। बिल को ग्राहक से जोड़ें ताकि पता चले कौन लौटता है।"})
    if cur["collected_paise"] and cur["refunded_paise"] / cur["collected_paise"] > 0.05:
        recs.append({"text": "Refunds are above 5% of collections. Check which products are returned most.",
                     "text_hi": "रिफ़ंड कलेक्शन के 5% से ज़्यादा हैं। देखें कौन से उत्पाद सबसे ज़्यादा लौटते हैं।"})
    if cur["pending"]:
        recs.append({"text": f"{cur['pending']} payment(s) are still waiting for confirmation. They are not counted as sales yet.",
                     "text_hi": f"{cur['pending']} भुगतान अभी पुष्टि का इंतज़ार कर रहे हैं। इन्हें अभी बिक्री में नहीं गिना गया।"})
    if not recs:
        recs.append({"text": "Payments look healthy: no channel has unusual failures.",
                     "text_hi": "भुगतान ठीक दिख रहे हैं: किसी चैनल में असामान्य फ़ेल नहीं।"})
    return {"window_days": days, "period": p.label(g.tz), "summary": cur, "previous": before,
            "change": {"collected_percent": pct_change(cur["collected_paise"], before["collected_paise"]),
                       "successful_percent": pct_change(cur["successful"], before["successful"])},
            "by_channel": by_channel, "by_mode": by_mode,
            "failure_reasons": [{"reason": k, "count": v} for k, v in reasons.most_common(6)],
            "trend": trend, "recommendations": recs, "customers": customer_flow(g),
            "data_mode": g.data_mode,
            "note": "Only provider-verified payments count as successful. Pending and failed payments are never sales."}


# ---------------------------------------------------------------------------------------------- D10 CLV
def clv(g: GrowthData, horizon_days: int = 90, sample: int = 8) -> dict:
    f = g.feats
    if f.empty:
        return {"status": "INSUFFICIENT_DATA", "groups": [], "data_mode": g.data_mode}
    buyers = f[f["qualifying_purchase_count"] > 0].copy()
    if len(buyers) < g.min_n:
        return {"status": "INSUFFICIENT_DATA", "groups": [], "buyers": int(len(buyers)), "data_mode": g.data_mode}
    tenure = pd.to_numeric(buyers["tenure_days"], errors="coerce").fillna(0).clip(lower=1)
    count = pd.to_numeric(buyers["qualifying_purchase_count"], errors="coerce").fillna(0)
    rate_30 = (count / (tenure.clip(lower=30) / 30)).clip(upper=30)                  # purchases per 30 days
    atv = pd.to_numeric(buyers["avg_transaction_value_paise"], errors="coerce").fillna(0)
    rec = pd.to_numeric(buyers["recency_days"], errors="coerce").fillna(999)
    gap = (30 / rate_30.clip(lower=0.1)).clip(lower=7, upper=180)                      # usual days between visits
    p_active = (-(rec - gap).clip(lower=0) / (2 * gap)).map(math.exp)
    expected = (rate_30 * (horizon_days / 30) * atv * p_active).round()
    buyers = buyers.assign(rate_30=rate_30.round(2), gap=gap.round(1), p_active=p_active.round(3), expected=expected)
    hv_cut = buyers["expected"].quantile(0.8)
    past_cut = pd.to_numeric(buyers["net_purchase_paise"], errors="coerce").quantile(0.6)
    groups_def = {
        "HIGH_VALUE": ("High-value customers", "सबसे कीमती ग्राहक",
                       "Top 20% by expected spend in the next 90 days.", buyers["expected"] >= max(hv_cut, 1)),
        "POTENTIAL_LOYAL": ("Could become loyal", "वफ़ादार बन सकते हैं",
                            "Occasional customers who are buying more often.",
                            (buyers["segment_key"] == "OCCASIONAL") & buyers["activity_trend"].isin(["INCREASING", "NEW_ACTIVITY"])),
        "AT_RISK": ("May not return", "शायद न लौटें",
                    "Used to spend well, now well past their usual gap between visits.",
                    (pd.to_numeric(buyers["net_purchase_paise"], errors="coerce") >= past_cut) & (rec > 1.5 * gap)),
        "POTENTIAL_REPEAT": ("Likely second visit", "दूसरी बार आ सकते हैं",
                             "Bought once, recently.", (count == 1) & (rec <= 30)),
    }
    groups = []
    for key, (label, label_hi, desc, mask) in groups_def.items():
        sub = buyers[mask].sort_values(["expected", "customer_id"], ascending=[False, True])
        groups.append({"key": key, "label": label, "label_hi": label_hi, "description": desc,
                       "customers": int(len(sub)), "expected_value_paise": int(sub["expected"].sum()),
                       "eligible_to_contact": int((sub["eligibility_status"] == "ELIGIBLE").sum()),
                       "examples": [{"customer_key": r.customer_id, "expected_value_paise": int(r.expected),
                                     "past_value_paise": int(r.net_purchase_paise), "usual_gap_days": float(r.gap),
                                     "days_since_last": None if r.recency_days is None or pd.isna(r.recency_days) else int(r.recency_days),
                                     "chance_still_active": float(r.p_active)} for r in sub.head(sample).itertuples()]})
    responders = []
    for e in g.evaluations:
        if e["validity_grade"] in ("A", "B") and e["verdict"] == "KEEP":
            conv = ((e["evaluation"].get("incremental") or {}).get("conversion_pp") or {}).get("estimate")
            responders.append({"cohort": e["target_cohort"], "campaign_id": e["campaign_id"], "measured_lift_pp": conv})
    return {"status": "OK", "horizon_days": horizon_days, "buyers": int(len(buyers)),
            "total_expected_paise": int(buyers["expected"].sum()), "groups": groups,
            "likely_to_respond": {"available": bool(responders), "measured": responders,
                                  "note": ("Based on campaigns measured against a comparison group." if responders else
                                           "Not available yet: PULSE only says who responds to campaigns after a measured test.")},
            "method": "Simple, explainable estimate: purchases per month × average bill × chance the customer is still "
                      "active (falls once they pass their usual gap between visits). Spend, not profit.",
            "limitations": ["Not a validated predictive model. The trained future-spend model scored worse than a "
                            "simple average on held-out data (R² −0.04), so PULSE does not use it.",
                            "Expected spend is not profit and not a promise.",
                            "Customers with one purchase have an uncertain usual gap."],
            "reliability": reliability(int(len(buyers)), g.min_n), "version": CLV_VERSION, "data_mode": g.data_mode}
