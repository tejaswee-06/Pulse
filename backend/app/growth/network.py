"""D11 Cross-Merchant Growth Network.

Complementary shops can find each other and run a joint offer (e.g. cafe + bookstore). Rules:
- A shop appears only after it opts in; only its display name, category, city/area and blurb are shown.
- No customer list, customer id, phone or payment is ever shared between merchants — only redemption counts.
- A partnership runs only after BOTH sides accept. Directory-only demo partners are labelled synthetic and their
  acceptance is simulated.
"""
from __future__ import annotations

import secrets

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import utcnow
from ..models import AuditLog, Merchant, NetworkProfile, Partnership

COMPLEMENTS = {
    "SWEETS_AND_SNACKS": ["FLOWERS_AND_GIFTS", "CAFE", "GROCERY_KIRANA", "PHOTO_STUDIO"],
    "BAKERY_AND_CAFE": ["BOOKSTORE", "STATIONERY", "FLOWERS_AND_GIFTS", "COWORKING"],
    "CAFE": ["BOOKSTORE", "BAKERY_AND_CAFE", "STATIONERY", "COWORKING"],
    "BOOKSTORE": ["CAFE", "BAKERY_AND_CAFE", "STATIONERY"],
    "SALON": ["APPAREL_AND_FASHION", "COSMETICS", "FOOTWEAR"],
    "APPAREL_AND_FASHION": ["SALON", "FOOTWEAR", "TAILOR", "COSMETICS"],
    "GYM": ["HEALTHY_FOOD", "PHARMACY", "SPORTS_GOODS"],
    "HEALTHY_FOOD": ["GYM", "YOGA_STUDIO", "PHARMACY"],
    "GROCERY_KIRANA": ["PHARMACY", "SWEETS_AND_SNACKS", "DAIRY"],
    "PHARMACY": ["GROCERY_KIRANA", "GYM", "HEALTHY_FOOD"],
}
CATEGORY_LABEL = {
    "SWEETS_AND_SNACKS": "Sweet shop", "BAKERY_AND_CAFE": "Bakery & café", "CAFE": "Café", "BOOKSTORE": "Bookstore",
    "SALON": "Salon", "APPAREL_AND_FASHION": "Clothing boutique", "GYM": "Gym", "HEALTHY_FOOD": "Healthy food",
    "GROCERY_KIRANA": "Kirana store", "PHARMACY": "Pharmacy", "FLOWERS_AND_GIFTS": "Flowers & gifts",
    "STATIONERY": "Stationery", "PHOTO_STUDIO": "Photo studio", "COSMETICS": "Cosmetics", "FOOTWEAR": "Footwear",
    "TAILOR": "Tailor", "YOGA_STUDIO": "Yoga studio", "SPORTS_GOODS": "Sports goods", "DAIRY": "Dairy",
    "COWORKING": "Co-working space",
}
DEMO_DIRECTORY = [
    ("DEMO · Gulmohar Flowers & Gifts", "FLOWERS_AND_GIFTS", "Mumbai", "Andheri West", "Bouquets and festive gift hampers."),
    ("DEMO · Chai Corner Café", "CAFE", "Mumbai", "Andheri East", "Cutting chai, sandwiches, quick bites."),
    ("DEMO · Pages & Co. Bookstore", "BOOKSTORE", "Mumbai", "Dadar", "New and second-hand books, kids' corner."),
    ("DEMO · Studio Click Photos", "PHOTO_STUDIO", "Mumbai", "Andheri West", "Family and festival photo shoots."),
    ("DEMO · Fresh Basket Kirana", "GROCERY_KIRANA", "Mumbai", "Jogeshwari", "Daily groceries and home delivery."),
    ("DEMO · FitZone Gym", "GYM", "Mumbai", "Andheri West", "Strength and cardio, morning batches."),
    ("DEMO · Green Bowl Healthy Food", "HEALTHY_FOOD", "Mumbai", "Bandra", "Salads, smoothies and protein bowls."),
    ("DEMO · Looks Unisex Salon", "SALON", "Pune", "Kothrud", "Haircuts, styling and grooming."),
    ("DEMO · Threads Boutique", "APPAREL_AND_FASHION", "Pune", "Kothrud", "Ethnic and casual wear."),
]


def ensure_demo_directory(db: Session) -> None:
    if db.scalar(select(NetworkProfile).where(NetworkProfile.is_synthetic.is_(True), NetworkProfile.merchant_id.is_(None))):
        return
    for name, cat, city, area, blurb in DEMO_DIRECTORY:
        db.add(NetworkProfile(merchant_id=None, display_name=name, category=cat, city=city, area=area, blurb=blurb,
                              opted_in=True, is_synthetic=True))
    db.flush()


def own_profile(db: Session, merchant: Merchant) -> NetworkProfile | None:
    return db.scalar(select(NetworkProfile).where(NetworkProfile.merchant_id == merchant.merchant_id))


def profile_out(p: NetworkProfile) -> dict:
    return {"id": p.id, "display_name": p.display_name, "category": p.category,
            "category_label": CATEGORY_LABEL.get(p.category, p.category.replace("_", " ").title()),
            "city": p.city, "area": p.area, "blurb": p.blurb, "is_synthetic": p.is_synthetic, "opted_in": p.opted_in}


def upsert_profile(db: Session, merchant: Merchant, data: dict, actor: str) -> NetworkProfile:
    p = own_profile(db, merchant)
    if p is None:
        p = NetworkProfile(merchant_id=merchant.merchant_id, display_name=data.get("display_name") or merchant.name,
                           category=data.get("category") or merchant.category or "OTHER", city=data.get("city") or "Mumbai",
                           is_synthetic=merchant.is_synthetic)
        db.add(p)
    for k in ("display_name", "category", "city", "area", "blurb"):
        if data.get(k) is not None:
            setattr(p, k, str(data[k])[:240])
    if "opted_in" in data:
        p.opted_in = bool(data["opted_in"])
    db.add(AuditLog(merchant_id=merchant.merchant_id, actor=actor, action="NETWORK_PROFILE_UPDATED",
                    entity_type="network_profile", entity_id=merchant.merchant_id, detail={"opted_in": p.opted_in}))
    db.flush()
    return p


def discover(db: Session, merchant: Merchant) -> dict:
    ensure_demo_directory(db)
    mine = own_profile(db, merchant)
    category = (mine.category if mine else None) or merchant.category or "SWEETS_AND_SNACKS"
    city = mine.city if mine else "Mumbai"
    wanted = COMPLEMENTS.get(category, [])
    q = select(NetworkProfile).where(NetworkProfile.opted_in.is_(True))
    if not merchant.is_synthetic:
        q = q.where(NetworkProfile.is_synthetic.is_(False))          # real shops never see demo partners
    rows = [p for p in db.scalars(q) if p.merchant_id != merchant.merchant_id]
    matches = []
    for p in rows:
        if p.category not in wanted:
            continue
        score = 2 if p.city == city else 0
        score += 1 if mine and mine.area and p.area == mine.area else 0
        matches.append({**profile_out(p), "match": "Same area" if score >= 3 else ("Same city" if score >= 2 else "Other city"),
                        "why": f"{CATEGORY_LABEL.get(p.category, p.category)} customers often also visit a "
                               f"{CATEGORY_LABEL.get(category, category).lower()}.", "_score": score})
    matches.sort(key=lambda m: (-m["_score"], m["display_name"]))
    for m in matches:
        m.pop("_score")
    parts = list(db.scalars(select(Partnership).where(Partnership.proposer_merchant_id == merchant.merchant_id)
                            .order_by(Partnership.created_at.desc())))
    by_id = {p.id: p for p in db.scalars(select(NetworkProfile).where(
        NetworkProfile.id.in_([x.partner_profile_id for x in parts] or [-1])))}
    return {"my_profile": profile_out(mine) if mine else None, "category": category, "city": city,
            "suggested_categories": [CATEGORY_LABEL.get(c, c) for c in wanted], "partners": matches[:12],
            "partnerships": [partnership_out(x, by_id.get(x.partner_profile_id)) for x in parts],
            "privacy": "Partners see only your shop name, category, area and redemption counts — never your customers.",
            "privacy_hi": "पार्टनर सिर्फ़ आपकी दुकान का नाम, श्रेणी, इलाका और रिडेम्प्शन गिनती देखते हैं — आपके ग्राहक कभी नहीं।"}


def partnership_out(x: Partnership, partner: NetworkProfile | None) -> dict:
    return {"id": x.id, "partner": profile_out(partner) if partner else None, "offer_text": x.offer_text,
            "proposer_share_percent": x.proposer_share_percent, "code": x.code, "status": x.status,
            "redemptions": {"at_your_shop": x.redemptions_at_proposer, "at_partner": x.redemptions_at_partner},
            "is_simulated": x.is_simulated, "created_at": x.created_at.isoformat()}


def propose(db: Session, merchant: Merchant, partner_profile_id: int, offer_text: str, share: int, actor: str) -> dict:
    mine = own_profile(db, merchant)
    if mine is None or not mine.opted_in:
        raise HTTPException(409, "Join the partner network first (your shop must opt in).")
    partner = db.get(NetworkProfile, partner_profile_id)
    if partner is None or not partner.opted_in or partner.merchant_id == merchant.merchant_id:
        raise HTTPException(404, "Partner not found")
    if partner.is_synthetic and not merchant.is_synthetic:
        raise HTTPException(404, "Partner not found")
    x = Partnership(proposer_merchant_id=merchant.merchant_id, partner_profile_id=partner.id, offer_text=offer_text[:300],
                    proposer_share_percent=max(0, min(100, share)), code="PX" + secrets.token_hex(3).upper(),
                    status="PROPOSED", is_simulated=partner.is_synthetic)
    if partner.is_synthetic:
        # Directory-only demo partner: acceptance is simulated and labelled.
        x.status, x.partner_consent_at = "ACCEPTED", utcnow()
    db.add(x)
    db.flush()
    db.add(AuditLog(merchant_id=merchant.merchant_id, actor=actor, action="PARTNERSHIP_PROPOSED", entity_type="partnership",
                    entity_id=str(x.id), detail={"partner": partner.display_name, "simulated": x.is_simulated}))
    return partnership_out(x, partner)


def set_status(db: Session, merchant: Merchant, partnership_id: int, status: str, actor: str) -> dict:
    x = db.get(Partnership, partnership_id)
    if x is None:
        raise HTTPException(404, "Partnership not found")
    partner = db.get(NetworkProfile, x.partner_profile_id)
    is_proposer = x.proposer_merchant_id == merchant.merchant_id
    is_partner = partner is not None and partner.merchant_id == merchant.merchant_id
    if not (is_proposer or is_partner):
        raise HTTPException(404, "Partnership not found")
    allowed = {"PROPOSED": {"ACCEPTED": is_partner, "DECLINED": is_partner, "ENDED": is_proposer},
               "ACCEPTED": {"ACTIVE": is_proposer, "ENDED": True}, "ACTIVE": {"ENDED": True}}
    if not allowed.get(x.status, {}).get(status):
        raise HTTPException(409, f"Cannot move this partnership from {x.status} to {status}")
    x.status = status
    if status == "ACCEPTED":
        x.partner_consent_at = utcnow()
    db.add(AuditLog(merchant_id=merchant.merchant_id, actor=actor, action=f"PARTNERSHIP_{status}",
                    entity_type="partnership", entity_id=str(x.id)))
    return partnership_out(x, partner)
