"""One cached, tenant-scoped view of a merchant's verified records for a single request.

Every growth module reads through ``GrowthData`` so a page that shows five cards does not recompute P1 features
five times, and so every card uses the same reference time, windows and definitions.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from functools import cached_property

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..assurance.data import merchant_tz, p1_features, purchases
from ..models import Campaign, Merchant, MerchantSettings, PaymentTransaction, Product
from ..p1_bridge import load_analytics_config

HISTORY_DAYS = 182


def reference_time(db: Session, m: Merchant) -> datetime:
    from ..api.assurance import reference_time as _ref
    return _ref(db, m)


def pct_change(cur: float | int | None, prev: float | int | None) -> float | None:
    """Relative change in percent, or None when the base is zero/unknown (never divide into a fake number)."""
    if cur is None or prev is None or prev == 0:
        return None
    return round((cur - prev) / abs(prev) * 100, 1)


def clamp(v: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, v))


@dataclass
class Period:
    start: datetime
    end: datetime

    def label(self, tz) -> str:
        a, b = self.start.astimezone(tz), (self.end - timedelta(seconds=1)).astimezone(tz)
        return f"{a:%d %b} – {b:%d %b %Y}"


class GrowthData:
    def __init__(self, db: Session, settings, merchant: Merchant, ref: datetime | None = None):
        self.db, self.settings, self.merchant = db, settings, merchant
        self.mid = merchant.merchant_id
        self.ref = ref or reference_time(db, merchant)
        self.tz = merchant_tz(db, self.mid)
        cfg = load_analytics_config(str(settings.p1_project_dir))
        self.window_days = int(cfg["windows"]["primary_signal_days"])
        self.min_n = int(cfg["repeat_purchase"]["min_denominator_for_rate"])
        self.decline_pp = float(cfg["signal_evidence"]["decline_threshold_pp"])
        self.data_mode = "DEMO" if merchant.is_synthetic else "REAL"

    # ------------------------------------------------------------------------------------------------ windows
    def period(self, back: int = 0, days: int | None = None) -> Period:
        d = days or self.window_days
        end = self.ref - timedelta(days=d * back)
        return Period(end - timedelta(days=d), end)

    @cached_property
    def rows(self):
        return purchases(self.db, self.mid, self.ref - timedelta(days=HISTORY_DAYS), self.ref)

    def rows_in(self, p: Period):
        return [x for x in self.rows if p.start <= x.at < p.end]

    @cached_property
    def feats(self):
        return p1_features(self.db, self.settings.p1_project_dir, self.mid, self.ref.astimezone(self.tz).date())

    @cached_property
    def first_purchase(self) -> dict[str, date]:
        f = self.feats
        if f.empty:
            return {}
        return {r.customer_id: r.first_purchase_date for r in f.itertuples()
                if isinstance(r.first_purchase_date, date)}

    @cached_property
    def txns(self) -> list[PaymentTransaction]:
        return list(self.db.scalars(select(PaymentTransaction).where(
            PaymentTransaction.merchant_id == self.mid,
            PaymentTransaction.txn_at >= self.ref - timedelta(days=HISTORY_DAYS),
            PaymentTransaction.txn_at < self.ref)))

    def txns_in(self, p: Period) -> list[PaymentTransaction]:
        return [t for t in self.txns if t.txn_at and p.start <= t.txn_at < p.end]

    @cached_property
    def campaigns(self) -> list[Campaign]:
        return list(self.db.scalars(select(Campaign).where(Campaign.merchant_id == self.mid)
                                    .order_by(Campaign.created_at.desc())))

    @cached_property
    def products(self) -> dict[str, Product]:
        return {p.sku: p for p in self.db.scalars(select(Product).where(Product.merchant_id == self.mid))}

    @cached_property
    def settings_row(self) -> MerchantSettings | None:
        return self.db.get(MerchantSettings, self.mid)

    @cached_property
    def evaluations(self) -> list[dict]:
        """Stored evaluations of completed campaigns, with the fields growth modules need."""
        out = []
        for c in self.campaigns:
            ev = (c.result or {}).get("evaluation") or {}
            if c.status != "COMPLETED" or not ev:
                continue
            dec = ev.get("decision") or {}
            net = (ev.get("net_campaign_contribution_paise") or {})
            arms = ev.get("arms") or {}
            out.append({"campaign_id": c.campaign_id, "name": c.name, "objective": c.objective,
                        "target_cohort": c.target_cohort, "discount_percent": c.discount_percent,
                        "offer_type": c.offer_type, "verdict": dec.get("verdict"),
                        "validity_grade": dec.get("validity_grade") or ev.get("validity_grade"),
                        "net_paise": net.get("estimate"), "net_low": net.get("ci95_low"), "net_high": net.get("ci95_high"),
                        "evaluation": ev, "arms": arms, "start_at": c.start_at, "end_at": c.end_at,
                        "data_mode": c.data_mode})
        return out

    # ------------------------------------------------------------------------------------------------- stats
    def period_stats(self, p: Period) -> dict:
        rows = self.rows_in(p)
        buyers: dict[str, int] = defaultdict(int)
        for x in rows:
            if x.customer_key:
                buyers[x.customer_key] += 1
        net = sum(x.net_revenue_paise for x in rows)
        disc = sum(x.discount_paise for x in rows)
        gross = sum(x.gross_paise for x in rows)
        inv = [x for x in rows if x.has_invoice]
        cogs_complete = bool(inv) and all(x.cogs_paise is not None for x in inv)
        cogs = sum(x.cogs_paise for x in inv if x.cogs_paise is not None) if cogs_complete else None
        inv_net = sum(x.net_revenue_paise for x in inv)
        d0, d1 = p.start.astimezone(self.tz).date(), (p.end - timedelta(seconds=1)).astimezone(self.tz).date()
        new = sum(1 for k in buyers if (fp := self.first_purchase.get(k)) and d0 <= fp <= d1)
        tx = self.txns_in(p)
        ok = sum(1 for t in tx if t.verified_status == "SUCCESS")
        failed = sum(1 for t in tx if t.verified_status == "FAILED")
        return {
            "label": p.label(self.tz), "start": p.start.isoformat(), "end": p.end.isoformat(),
            "net_revenue_paise": net, "gross_paise": gross, "discount_paise": disc,
            "purchases": len(rows), "buyers": len(buyers),
            "repeat_buyers": sum(1 for v in buyers.values() if v >= 2), "new_buyers": new,
            "average_order_paise": round(net / len(rows)) if rows else None,
            "invoice_net_revenue_paise": inv_net, "cogs_paise": cogs, "cogs_complete": cogs_complete,
            "gross_margin_paise": (inv_net - cogs) if cogs is not None else None,
            "payments_success": ok, "payments_failed": failed,
            "payment_success_rate": round(ok / (ok + failed), 4) if ok + failed else None,
        }

    def comeback(self) -> dict:
        """Share of last window's buyers who bought again this window (same definition as Insights)."""
        p0, p1, p2 = self.period(2), self.period(1), self.period(0)
        b = [{x.customer_key for x in self.rows_in(p) if x.customer_key} for p in (p0, p1, p2)]
        prev_n, cur_n = len(b[0]), len(b[1])
        prev = len(b[0] & b[1]) / prev_n if prev_n >= self.min_n else None
        cur = len(b[1] & b[2]) / cur_n if cur_n >= self.min_n else None
        return {"previous": round(prev, 4) if prev is not None else None,
                "current": round(cur, 4) if cur is not None else None,
                "previous_base": prev_n, "current_base": cur_n,
                "change_pp": round((cur - prev) * 100, 2) if cur is not None and prev is not None else None}

    @cached_property
    def margin_rate(self) -> dict:
        """Revenue-weighted product margin from invoice lines in the last 90 days (None when COGS is missing)."""
        start = self.ref - timedelta(days=90)
        net = cogs = 0
        missing = 0
        for x in self.rows:
            if x.at < start or not x.has_invoice:
                continue
            for sku, ln in x.line_net.items():
                c = x.line_cogs.get(sku)
                if c is None:
                    missing += ln
                    continue
                net += ln
                cogs += c
        if net == 0:
            return {"rate": None, "covered_share": 0.0, "basis": "no invoice lines with product cost"}
        covered = net / (net + missing) if net + missing else 0.0
        return {"rate": round((net - cogs) / net, 4), "covered_share": round(covered, 4),
                "basis": "revenue-weighted (price after discount − product cost) over invoice lines, last 90 days"}

    @cached_property
    def segment_counts(self) -> dict[str, dict]:
        f = self.feats
        out: dict[str, dict] = {}
        if f.empty:
            return out
        for key, g in f.groupby("segment_key"):
            out[key] = {"count": int(len(g)), "eligible": int((g["eligibility_status"] == "ELIGIBLE").sum())}
        return out

    def aov_30d(self) -> int | None:
        rows = self.rows_in(Period(self.ref - timedelta(days=30), self.ref))
        return round(sum(x.net_revenue_paise for x in rows) / len(rows)) if rows else None


def reliability(n: int | None, min_n: int, coverage: float = 1.0) -> dict:
    """'How reliable this is' in plain words, from sample size and data coverage."""
    if not n or n < min_n or coverage < 0.4:
        return {"level": "LOW", "label": "Early signal — not enough data to rely on", "n": n or 0}
    if n < 4 * min_n or coverage < 0.75:
        return {"level": "MEDIUM", "label": "Fairly reliable — check before big decisions", "n": n}
    return {"level": "HIGH", "label": "Reliable — based on plenty of your records", "n": n}


def ceil_to(v: float, step: int) -> int:
    return int(math.ceil(v / step) * step) if v > 0 else 0
