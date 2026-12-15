"""Paytm ecosystem capability map, Location-wise Paytm Expansion Intelligence and the Field Sales agent.

IMPORTANT — what is real here:
- The capability map states, for every Paytm capability PULSE references, what PULSE implements natively from
  its own verified data and whether any Paytm connector is connected. None is connected live in this build.
- Geographic figures are LABELLED SYNTHETIC DEMONSTRATION DATA generated from a fixed seed. They are not Paytm
  market data, market share or live adoption numbers. Real use needs authorised, aggregated Paytm data.
- Internal views (geography, field sales) are for authorised Paytm staff only and never appear on merchant screens.
"""
from __future__ import annotations

import hashlib
import math
import random
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import Merchant, MerchantPaytmConnection, NetworkProfile, PaymentTransaction, ProviderConnection

GEO_SEED = 20261129
GEO_VERSION = "pulse.geo.synthetic.1.0.0"

CAPABILITIES = [
    # group A — Paytm Payment Analytics
    {"id": "payment_analytics", "group": "A", "group_name": "Paytm Payment Analytics",
     "name": "New / repeat / lost customers, RFM, cohorts, retention, payment source & success insights",
     "pulse_native": "Computed by PULSE from provider-verified payments and P1 customer features.",
     "where": ["/app/payments", "/app/customers"], "connector": "NOT_CONNECTED",
     "connector_note": "Paytm Payment Analytics has no authorised API connection in this build. PULSE complements it "
                       "with its own verified-data analytics and does not claim to replace it."},
    # group B — Paytm Pi Sales & Marketing Agent
    {"id": "pi_marketing", "group": "B", "group_name": "Paytm Pi Sales & Marketing Agent",
     "name": "Audience targeting, campaign planning, ad copy, channels, budget & duration, performance",
     "pulse_native": "PULSE's existing campaign engine (recommendations → readiness check → owner approval → "
                     "measured results) plus the marketing advisor and message writer.",
     "where": ["/app/campaigns"], "connector": "SIMULATED",
     "connector_note": "Pi is treated as a channel adapter. Dispatch is simulated and labelled; Facebook/Instagram "
                       "and WhatsApp lead generation need authorised business accounts and are not connected."},
    # group C — m'loyal / Loyalty Intelligence
    {"id": "mloyal", "group": "C", "group_name": "Paytm m'loyal / Loyalty Intelligence",
     "name": "Customer clustering, loyalty intelligence, repeat purchase, reward effectiveness, programme performance",
     "pulse_native": "PULSE's unified rewards engine (verified-purchase points, tiers, offers, reversal, expiry, "
                     "liability) and RFM-based customer groups.",
     "where": ["/app/customers", "/app/settings/loyalty"], "connector": "NOT_CONNECTED",
     "connector_note": "No m'loyal API connection. Loyalty data stays inside PULSE."},
    {"id": "soundbox_qr_pos", "group": "other", "group_name": "AI Soundbox, QR & POS",
     "name": "Dynamic QR, POS/ECR and payment confirmation", "pulse_native": "Code paths for Dynamic QR and POS/ECR with "
     "server-side status verification (tested against mocks).", "where": ["/app/payments"],
     "connector": "CODE_READY_NEEDS_CREDENTIALS",
     "connector_note": "Needs a Paytm MID, merchant key and the DQR/ECR entitlements."},
    {"id": "pg_checkout", "group": "other", "group_name": "Payment Gateway", "name": "Online checkout with signed webhooks",
     "pulse_native": "Paytm PG create-order, JS checkout, callback & webhooks with checksum verification.",
     "where": ["/app/payments"], "connector": "CODE_READY_NEEDS_CREDENTIALS",
     "connector_note": "Needs staging MID/key and public HTTPS callback URLs."},
    {"id": "payment_failures", "group": "other", "group_name": "Payment failure analytics & AI Router",
     "name": "Failure reasons by channel and mode", "pulse_native": "Failure-rate and reason breakdown from verified events.",
     "where": ["/app/payments"], "connector": "NOT_CONNECTED",
     "connector_note": "AI Router (payment routing) is a Paytm-side capability; PULSE only reports outcomes."},
    {"id": "fraud_promo_protection", "group": "other", "group_name": "Transaction monitoring, Pi fraud detection, promotion protection",
     "name": "Duplicate / replayed events, refund reversals, reward abuse checks",
     "pulse_native": "Idempotent payment & reward ledgers, refund-linked point reversal, self-referral and "
                     "duplicate-signup checks, campaign integrity monitor.",
     "where": ["/app/monitor", "/app/settings/loyalty"], "connector": "NOT_CONNECTED",
     "connector_note": "Paytm's fraud models are not connected; PULSE applies its own deterministic rules."},
    {"id": "refund_settlement", "group": "other", "group_name": "Refund & settlement information",
     "name": "Refund status and amounts", "pulse_native": "Refund webhooks and statement imports reduce sales and reverse points.",
     "where": ["/app/payments"], "connector": "CODE_READY_NEEDS_CREDENTIALS",
     "connector_note": "Settlement reports are not ingested; PULSE never holds or settles funds."},
    {"id": "merchant_ads", "group": "other", "group_name": "Merchant advertising",
     "name": "Sponsored campaigns", "pulse_native": "Budget planner shows sponsored campaigns as an unavailable option.",
     "where": ["/app/campaigns"], "connector": "NOT_CONNECTED", "connector_note": "Requires an authorised ads integration."},
    {"id": "financial_services", "group": "other", "group_name": "Eligible financial-service discovery",
     "name": "Loans / insurance discovery through authorised partners",
     "pulse_native": "Internal field-sales view can flag a shop for an eligibility conversation only.",
     "where": ["/app/paytm"], "connector": "NOT_CONNECTED",
     "connector_note": "PULSE does not assess credit, quote offers or claim eligibility."},
    {"id": "acquisition_agents", "group": "other", "group_name": "Merchant acquisition, onboarding & lifecycle",
     "name": "Prospect prioritisation, onboarding, retention signals",
     "pulse_native": "Internal Paytm view: synthetic prospect map + real retention signals from PULSE shops.",
     "where": ["/app/paytm"], "connector": "NOT_CONNECTED", "connector_note": "Uses synthetic geography until authorised data exists."},
]


def capability_map(db: Session, merchant: Merchant | None = None) -> dict:
    live_mid = 0
    if merchant is not None:
        live_mid = db.scalar(select(func.count()).select_from(MerchantPaytmConnection).where(
            MerchantPaytmConnection.merchant_id == merchant.merchant_id, MerchantPaytmConnection.status == "ACTIVE")) or 0
    return {"items": CAPABILITIES, "merchant_paytm_connections_active": int(live_mid),
            "statement": "No live Paytm integration is claimed. Capabilities marked NOT_CONNECTED or SIMULATED need an "
                         "authorised Paytm API before real use.",
            "states": {"NATIVE": "Implemented by PULSE itself", "SIMULATED": "Works with a labelled simulator",
                       "CODE_READY_NEEDS_CREDENTIALS": "Code exists and is tested with mocks; needs credentials",
                       "NOT_CONNECTED": "No connection; PULSE uses its own data or shows nothing"}}


# ------------------------------------------------------------------------------------------------ geography
AREAS = {
    "Mumbai": [("Andheri West", 19.136, 72.829), ("Andheri East", 19.115, 72.870), ("Bandra", 19.060, 72.836),
               ("Dadar", 19.018, 72.843), ("Borivali", 19.229, 72.857), ("Malad", 19.187, 72.849),
               ("Goregaon", 19.165, 72.849), ("Kurla", 19.072, 72.879), ("Ghatkopar", 19.086, 72.908),
               ("Powai", 19.118, 72.906), ("Chembur", 19.052, 72.900), ("Colaba", 18.907, 72.815),
               ("Lower Parel", 18.996, 72.830), ("Jogeshwari", 19.136, 72.849), ("Thane", 19.218, 72.978),
               ("Vashi", 19.077, 73.000)],
    "Pune": [("Kothrud", 18.507, 73.807), ("Hinjewadi", 18.591, 73.739), ("Viman Nagar", 18.567, 73.914),
             ("Hadapsar", 18.508, 73.926), ("Baner", 18.559, 73.786), ("Shivajinagar", 18.531, 73.847)],
    "Ahmedabad": [("Navrangpura", 23.037, 72.561), ("Maninagar", 22.996, 72.603), ("Satellite", 23.030, 72.517),
                  ("Bopal", 23.035, 72.465)],
    "Delhi": [("Lajpat Nagar", 28.567, 77.243), ("Karol Bagh", 28.651, 77.190), ("Dwarka", 28.592, 77.046),
              ("Rohini", 28.736, 77.113), ("Saket", 28.524, 77.206)],
    "Bengaluru": [("Koramangala", 12.935, 77.624), ("Indiranagar", 12.978, 77.641), ("Whitefield", 12.970, 77.750),
                  ("Jayanagar", 12.925, 77.593)],
}
GEO_CATEGORIES = {
    "GROCERY_KIRANA": ("Kirana / grocery", 2300, "AI Soundbox + QR"),
    "SWEETS_AND_SNACKS": ("Sweets & snacks", 32000, "AI Soundbox + QR"),
    "BAKERY_AND_CAFE": ("Bakery & café", 26000, "QR + Payment Gateway (delivery)"),
    "PHARMACY": ("Pharmacy", 41000, "AI Soundbox + QR"),
    "APPAREL_AND_FASHION": ("Clothing & fashion", 120000, "Card machine (POS) + QR"),
    "SALON": ("Salon & beauty", 65000, "Card machine (POS) + QR"),
    "RESTAURANT": ("Restaurant", 52000, "POS + QR + Payment Gateway"),
    "ELECTRONICS": ("Electronics & mobile", 310000, "Card machine (POS), EMI-capable"),
}


def _rng(*parts) -> random.Random:
    h = hashlib.sha256(("|".join(map(str, (GEO_SEED, *parts)))).encode()).hexdigest()
    return random.Random(int(h[:12], 16))


def _cells() -> list[dict]:
    rows = []
    for city, areas in AREAS.items():
        for area, lat, lng in areas:
            r0 = _rng(city, area)
            density = r0.uniform(0.6, 1.6)
            affluence = r0.uniform(0.5, 1.5)
            for cat, (label, ticket, device) in GEO_CATEGORIES.items():
                r = _rng(city, area, cat)
                base = {"GROCERY_KIRANA": 420, "SWEETS_AND_SNACKS": 90, "BAKERY_AND_CAFE": 110, "PHARMACY": 160,
                        "APPAREL_AND_FASHION": 180, "SALON": 120, "RESTAURANT": 210, "ELECTRONICS": 80}[cat]
                est = max(8, round(base * density * r.uniform(0.7, 1.3)))
                digital_share = min(0.95, max(0.15, r.gauss(0.58, 0.16)))
                digital = round(est * digital_share)
                demand = round(min(100, max(5, 50 * density * affluence * r.uniform(0.7, 1.3))), 1)
                growth = round(r.uniform(-4, 14), 1)
                gap = 1 - digital / est
                score = round(100 * (0.5 * gap + 0.35 * demand / 100 + 0.15 * max(0, growth) / 14), 1)
                rows.append({"city": city, "area": area, "lat": lat, "lng": lng, "category": cat, "category_label": label,
                             "estimated_merchants": est, "digital_merchants": digital,
                             "not_yet_digital": est - digital, "coverage_share": round(digital / est, 3),
                             "demand_index": demand, "demand_growth_percent": growth,
                             "typical_ticket_paise": ticket, "suggested_products": device, "opportunity_score": score})
    return rows


def _pulse_footprint(db: Session) -> dict[tuple[str, str], int]:
    out: dict[tuple[str, str], int] = {}
    for city, area in db.execute(select(NetworkProfile.city, NetworkProfile.area).where(NetworkProfile.merchant_id.is_not(None))):
        out[(city, area)] = out.get((city, area), 0) + 1
    return out


def geo_overview(db: Session, city: str | None = None, category: str | None = None) -> dict:
    cells = [c for c in _cells() if (not city or c["city"] == city) and (not category or c["category"] == category)]
    foot = _pulse_footprint(db)
    areas: dict[tuple[str, str], dict] = {}
    for c in cells:
        k = (c["city"], c["area"])
        a = areas.setdefault(k, {"city": c["city"], "area": c["area"], "lat": c["lat"], "lng": c["lng"],
                                 "estimated_merchants": 0, "digital_merchants": 0, "demand_index": [], "categories": [],
                                 "pulse_merchants": foot.get(k, 0)})
        a["estimated_merchants"] += c["estimated_merchants"]
        a["digital_merchants"] += c["digital_merchants"]
        a["demand_index"].append(c["demand_index"])
        a["categories"].append(c)
    out = []
    for a in areas.values():
        cats = sorted(a.pop("categories"), key=lambda c: -c["opportunity_score"])
        a["demand_index"] = round(sum(a["demand_index"]) / len(a["demand_index"]), 1)
        a["coverage_share"] = round(a["digital_merchants"] / a["estimated_merchants"], 3) if a["estimated_merchants"] else None
        a["opportunity_score"] = round(sum(c["opportunity_score"] for c in cats[:3]) / min(3, len(cats)), 1) if cats else 0
        a["top_gaps"] = [{"category": c["category"], "label": c["category_label"], "not_yet_digital": c["not_yet_digital"],
                          "opportunity_score": c["opportunity_score"], "suggested_products": c["suggested_products"]}
                         for c in cats[:3]]
        a["recommendation"] = (f"Prioritise {cats[0]['category_label'].lower()} shops: about {cats[0]['not_yet_digital']} "
                               f"not yet digital, demand index {cats[0]['demand_index']}. Lead with {cats[0]['suggested_products']}."
                               if cats else None)
        a["evidence"] = {"gap_weight": 0.5, "demand_weight": 0.35, "growth_weight": 0.15,
                         "formula": "100 × (0.5 × share not yet digital + 0.35 × demand/100 + 0.15 × growth/14)"}
        out.append(a)
    out.sort(key=lambda a: -a["opportunity_score"])
    cat_gaps: dict[str, dict] = {}
    for c in cells:
        g = cat_gaps.setdefault(c["category"], {"category": c["category"], "label": c["category_label"],
                                                "not_yet_digital": 0, "estimated_merchants": 0,
                                                "suggested_products": c["suggested_products"]})
        g["not_yet_digital"] += c["not_yet_digital"]
        g["estimated_merchants"] += c["estimated_merchants"]
    return {"data_label": "SYNTHETIC DEMONSTRATION DATA — not Paytm market data", "version": GEO_VERSION,
            "seed": GEO_SEED, "cities": list(AREAS), "categories": [{"id": k, "label": v[0]} for k, v in GEO_CATEGORIES.items()],
            "filters": {"city": city, "category": category}, "areas": out,
            "category_gaps": sorted(cat_gaps.values(), key=lambda g: -g["not_yet_digital"]),
            "bounds": _bounds(out),
            "limitations": ["Merchant counts, coverage and demand are generated, not measured.",
                            "No market share, adoption or location statistic here describes the real world.",
                            "Real use requires authorised, aggregated Paytm data with privacy review."]}


def _bounds(areas: list[dict]) -> dict | None:
    if not areas:
        return None
    lats, lngs = [a["lat"] for a in areas], [a["lng"] for a in areas]
    return {"min_lat": min(lats), "max_lat": max(lats), "min_lng": min(lngs), "max_lng": max(lngs)}


def local_suggestions(db: Session, merchant: Merchant) -> dict:
    """Merchant-facing: only useful local growth ideas (no Paytm-internal numbers)."""
    prof = db.scalar(select(NetworkProfile).where(NetworkProfile.merchant_id == merchant.merchant_id))
    city = prof.city if prof else "Mumbai"
    area = prof.area if prof else None
    ideas = [{"text": "Partner with a nearby complementary shop for a joint offer (Settings → Partner shops).",
              "text_hi": "पास की किसी पूरक दुकान के साथ संयुक्त ऑफ़र चलाएँ (Settings → Partner shops)।",
              "to": "/app/settings/network"}]
    if area:
        ideas.append({"text": f"Customers in {area} often pay by UPI at the counter — keep your QR visible and the Soundbox on.",
                      "text_hi": f"{area} में ग्राहक अक्सर काउंटर पर UPI से भुगतान करते हैं — QR दिखता रखें और साउंडबॉक्स चालू रखें।",
                      "to": "/app/payments"})
    return {"city": city, "area": area, "ideas": ideas,
            "note": "General local ideas. PULSE does not show other merchants' sales or Paytm's internal market data."}


# ------------------------------------------------------------------------------------------- field sales
def field_sales(db: Session, city: str | None = None, category: str | None = None, limit: int = 15) -> dict:
    geo = geo_overview(db, city, category)
    prospects = []
    for a in geo["areas"][:8]:
        for gap in a["top_gaps"][:2]:
            r = _rng("prospect", a["city"], a["area"], gap["category"])
            for i in range(2):
                pri = round(min(100, gap["opportunity_score"] * r.uniform(0.85, 1.15)), 1)
                prospects.append({"prospect_id": "P-" + hashlib.sha256(f"{a['area']}|{gap['category']}|{i}".encode()).hexdigest()[:6].upper(),
                                  "label": f"Synthetic prospect · {gap['label']} #{i + 1}", "city": a["city"],
                                  "area": a["area"], "lat": a["lat"] + r.uniform(-0.006, 0.006),
                                  "lng": a["lng"] + r.uniform(-0.006, 0.006), "category": gap["category"],
                                  "priority": pri, "device": gap["suggested_products"],
                                  "reasons": [f"{gap['not_yet_digital']} {gap['label'].lower()} shops in {a['area']} not yet digital (synthetic)",
                                              f"Area demand index {a['demand_index']} (synthetic)"],
                                  "cross_sell": ["Payment Gateway for delivery orders"] if gap["category"] in ("BAKERY_AND_CAFE", "RESTAURANT") else
                                                ["Eligibility conversation for working-capital products via an authorised lending partner — no claims"],
                                  "is_synthetic": True})
    prospects.sort(key=lambda p: -p["priority"])
    prospects = prospects[:limit]
    route = _route(prospects)
    return {"data_label": "SYNTHETIC PROSPECTS for demonstration", "prospects": prospects, "visit_order": route,
            "retention_signals": retention_signals(db), "device_guide": {k: v[2] for k, v in GEO_CATEGORIES.items()},
            "note": "Field-sales view is internal to authorised Paytm staff. Prospects are synthetic; retention signals "
                    "aggregate PULSE merchants' own verified payment counts only (no customer data)."}


def _route(ps: list[dict]) -> list[str]:
    if not ps:
        return []
    left = ps[:]
    cur = left.pop(0)
    order = [cur["prospect_id"]]
    while left:
        nxt = min(left, key=lambda p: math.hypot(p["lat"] - cur["lat"], p["lng"] - cur["lng"]) - p["priority"] / 5000)
        left.remove(nxt)
        order.append(nxt["prospect_id"])
        cur = nxt
    return order


def retention_signals(db: Session, days: int = 28) -> list[dict]:
    """Merchants whose verified payment count fell sharply (aggregate counts only)."""
    now = utcnow()
    out = []
    for m in db.scalars(select(Merchant)):
        latest = db.scalar(select(func.max(PaymentTransaction.txn_at)).where(PaymentTransaction.merchant_id == m.merchant_id))
        if latest is None:
            continue
        ref = min(now, latest + timedelta(days=1)) if m.is_synthetic else now
        cur = db.scalar(select(func.count()).select_from(PaymentTransaction).where(
            PaymentTransaction.merchant_id == m.merchant_id, PaymentTransaction.verified_status == "SUCCESS",
            PaymentTransaction.txn_at >= ref - timedelta(days=days), PaymentTransaction.txn_at < ref)) or 0
        prev = db.scalar(select(func.count()).select_from(PaymentTransaction).where(
            PaymentTransaction.merchant_id == m.merchant_id, PaymentTransaction.verified_status == "SUCCESS",
            PaymentTransaction.txn_at >= ref - timedelta(days=2 * days), PaymentTransaction.txn_at < ref - timedelta(days=days))) or 0
        connected = (db.scalar(select(func.count()).select_from(ProviderConnection).where(
            ProviderConnection.merchant_id == m.merchant_id, ProviderConnection.status == "ACTIVE")) or 0) > 0
        change = round((cur - prev) / prev * 100, 1) if prev else None
        signal = "AT_RISK" if change is not None and change <= -20 else ("WATCH" if change is not None and change <= -10 else "OK")
        out.append({"merchant": m.name, "merchant_id": m.merchant_id, "is_synthetic": m.is_synthetic,
                    "verified_payments_28d": cur, "previous_28d": prev, "change_percent": change, "signal": signal,
                    "has_provider_connection": connected})
    order = {"AT_RISK": 0, "WATCH": 1, "OK": 2}
    return sorted(out, key=lambda r: (order[r["signal"]], r["change_percent"] if r["change_percent"] is not None else 0))
