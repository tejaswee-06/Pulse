"""Reproducible DEMO merchants for the eight required proof scenarios.

Every demo record is synthetic and labelled (merchant.is_synthetic, names prefixed "DEMO", payment source
DEMO_SIMULATED, verification SIMULATED_PROVIDER). Campaigns go through the REAL lifecycle code: preflight ->
owner approval -> seeded assignment -> simulated dispatch -> measurement -> deterministic verdict.
Customer behaviour in the campaign window is generated AFTER assignment, from fixed seeds, so the expected
verdicts are reproducible. The generator never decides the verdict; the assurance engine does.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..assurance import lifecycle
from ..models import (AuditLog, Campaign, CampaignAssignment, CampaignExposure, CampaignOutcomeFeedback, Customer,
                      CustomerPaymentSummary, InventorySnapshot, Merchant, MerchantApiKey, MerchantSettings,
                      MerchantUser, OrderPaymentAllocation, PaymentTransaction, Product, SalesOrder, SalesOrderItem,
                      UserSession)
from ..services.customers import recompute_all_summaries
from ..services.seed import create_api_key

IST = timezone(timedelta(hours=5, minutes=30))
CAMPAIGN_START = datetime(2026, 11, 10, 0, 0, tzinfo=IST).astimezone(timezone.utc)
MEASURE_DAYS = 10
HISTORY_DAYS = 120

PRODUCTS = [  # sku, name, category, price paise, cogs paise, weight in normal baskets
    ("SKU_LADDOO", "Besan Laddoo 250g", "Sweets", 18000, 9000, 3),
    ("SKU_KAJU", "Kaju Katli 250g", "Sweets", 32000, 20800, 2),
    ("SKU_NAMKEEN", "Namkeen Mix 200g", "Snacks", 9000, 5400, 4),
    ("SKU_SAMOSA", "Samosa (2 pcs)", "Snacks", 4000, 1600, 5),
    ("SKU_RASGULLA", "Rasgulla Tin 1kg", "Sweets", 26000, 18200, 1),
    ("SKU_CHAI", "Masala Chai", "Beverages", 2000, 600, 5),
]
PRICE = {p[0]: p[3] for p in PRODUCTS}
COGS = {p[0]: p[4] for p in PRODUCTS}
NAME = {p[0]: p[1] for p in PRODUCTS}


@dataclass
class Spec:
    key: str
    title: str
    story: str
    expected: list[str]
    seed: int
    counts: dict = field(default_factory=lambda: {"REGULAR": 90, "OCCASIONAL": 120, "LAPSED": 420, "NEW": 60})
    campaign: dict | None = None
    # campaign-window behaviour for ASSIGNED customers: purchase probability per arm
    p_treat: float = 0.0
    p_hold: float = 0.0
    promo_attach_treat: float = 0.0      # chance a treatment purchase includes the promoted SKU (product scenarios)
    promo_attach_hold: float = 0.0
    promo_qty: tuple[int, int] = (1, 1)
    gap_days: tuple[int, ...] = ()       # campaign-window days with NO data (feed outage)
    contaminate_holdout: float = 0.0     # share of holdout buyers who were given the offer anyway
    payments: list[str] = field(default_factory=list)   # extra simulated payment stories


SPECS = [
    Spec("S1", "Successful win-back campaign", "Lapsed customers got 10% off. Many more came back than in the "
         "holdout group and the extra contribution covered the cost.", ["KEEP"], 101,
         campaign=dict(name="Welcome Back Offer", objective="WIN_BACK", target_cohort="LAPSED", offer_type="PERCENT_OFF",
                       discount_percent=10, fixed_cost_paise=100000, cost_per_message_paise=50, budget_paise=2000000,
                       holdout_percent=25), p_treat=0.34, p_hold=0.08),
    Spec("S2", "Sales up, profit down", "A deep 35% discount brought customers back, but discounts and a big "
         "flyer cost wiped out the gain.", ["CHANGE", "STOP"], 202,
         campaign=dict(name="Mega Comeback Sale", objective="WIN_BACK", target_cohort="LAPSED", offer_type="PERCENT_OFF",
                       discount_percent=35, fixed_cost_paise=1500000, cost_per_message_paise=50, budget_paise=5000000,
                       holdout_percent=25), p_treat=0.30, p_hold=0.08),
    Spec("S3", "Regulars buy anyway", "Regular customers were offered 10% off. They bought, but just as often as "
         "regulars without the offer. The discount was wasted.", ["STOP", "INCONCLUSIVE"], 303,
         counts={"REGULAR": 220, "OCCASIONAL": 100, "LAPSED": 120, "NEW": 40},
         campaign=dict(name="Loyalty 10% Off", objective="RETAIN_REGULAR", target_cohort="REGULAR",
                       offer_type="PERCENT_OFF", discount_percent=10, fixed_cost_paise=50000,
                       cost_per_message_paise=50, budget_paise=3000000, holdout_percent=25),
         p_treat=0.86, p_hold=0.86),
    Spec("S4", "Data integrity failure", "Same offer as Scenario 1, but the payment feed went down for four days "
         "and some holdout customers were given the discount at the counter.", ["INCONCLUSIVE"], 404,
         campaign=dict(name="Welcome Back (broken feed)", objective="WIN_BACK", target_cohort="LAPSED",
                       offer_type="PERCENT_OFF", discount_percent=10, fixed_cost_paise=100000,
                       cost_per_message_paise=50, budget_paise=2000000, holdout_percent=25),
         p_treat=0.34, p_hold=0.08, gap_days=(3, 4, 5, 6), contaminate_holdout=0.5),
    Spec("S5", "Product campaign success", "Occasional customers got 10% off Besan Laddoo (50% margin). Laddoo "
         "units rose versus holdout and contribution grew.", ["KEEP"], 505,
         counts={"REGULAR": 80, "OCCASIONAL": 480, "LAPSED": 120, "NEW": 40},
         campaign=dict(name="Laddoo Week", objective="PRODUCT_PUSH", target_cohort="OCCASIONAL",
                       product_skus=["SKU_LADDOO"], offer_type="PERCENT_OFF", discount_percent=10,
                       fixed_cost_paise=50000, cost_per_message_paise=50, budget_paise=2000000, holdout_percent=25),
         p_treat=0.42, p_hold=0.16, promo_attach_treat=0.9, promo_attach_hold=0.2, promo_qty=(1, 3)),
    Spec("S6", "Product campaign failure", "Occasional customers got 25% off Rasgulla Tins (30% margin). More tins "
         "sold, but each one earned almost nothing and the campaign cost was not covered.", ["CHANGE", "STOP"], 606,
         counts={"REGULAR": 80, "OCCASIONAL": 480, "LAPSED": 120, "NEW": 40},
         campaign=dict(name="Rasgulla Bonanza", objective="PRODUCT_PUSH", target_cohort="OCCASIONAL",
                       product_skus=["SKU_RASGULLA"], offer_type="PERCENT_OFF", discount_percent=25,
                       fixed_cost_paise=1200000, cost_per_message_paise=50, budget_paise=5000000, holdout_percent=25),
         p_treat=0.30, p_hold=0.16, promo_attach_treat=0.9, promo_attach_hold=0.15, promo_qty=(1, 2)),
    Spec("S7", "Payment failure", "A payment was started, but the provider's status check returned failure. "
         "PULSE shows FAILED and never counts it as a sale.", ["PAYMENT_FAILED"], 707,
         counts={"REGULAR": 40, "OCCASIONAL": 60, "LAPSED": 60, "NEW": 20},
         payments=["FAILED", "PENDING", "SUCCESS_LINKED"]),
    Spec("S8", "Unmatched payment", "A payment was verified successfully, but there is no invoice or customer "
         "reference. It counts as a sale but stays UNMATCHED.", ["PAYMENT_SUCCESS_UNMATCHED"], 808,
         counts={"REGULAR": 40, "OCCASIONAL": 60, "LAPSED": 60, "NEW": 20},
         payments=["SUCCESS_UNMATCHED", "SUCCESS_LINKED"]),
]
SPEC_BY_KEY = {s.key: s for s in SPECS}


def demo_clock() -> datetime:
    """Reference 'now' for demo merchants: the day after the measurement period ends."""
    return CAMPAIGN_START + timedelta(days=MEASURE_DAYS + 1)


def merchant_id(key: str) -> str:
    return f"DEMO_{key}"


class _Builder:
    def __init__(self, db: Session, mid: str, rng: random.Random):
        self.db, self.mid, self.rng = db, mid, rng
        self.n_inv = 0
        self.invoices: list[dict] = []
        self.lines: list[dict] = []
        self.txns: list[dict] = []

    def basket(self, promo: str | None = None, promo_qty: int = 0) -> list[tuple[str, int]]:
        skus = [p[0] for p in PRODUCTS if p[0] != promo]
        weights = [p[5] for p in PRODUCTS if p[0] != promo]
        k = self.rng.choice((1, 2, 2, 3))
        chosen = list(dict.fromkeys(self.rng.choices(skus, weights, k=k)))
        items = [(s, self.rng.choice((1, 1, 2))) for s in chosen]
        if promo:
            items.append((promo, promo_qty))
        return items

    def purchase(self, customer: str | None, at: datetime, items: list[tuple[str, int]], *, campaign_id=None,
                 arm=None, discount_percent=0, discount_skus: set[str] | None = None, with_invoice=True,
                 refund_fraction: float = 0.0):
        self.n_inv += 1
        ref = f"INV-{self.mid[-2:]}-{self.n_inv:06d}"
        sub = disc = tax = 0
        so_id = f"SO_{self.mid}_{self.n_inv:06d}"
        for sku, q in items:
            line_disc = 0
            if discount_percent and (discount_skus is None or sku in discount_skus):
                line_disc = PRICE[sku] * q * discount_percent // 100
            line_tax = (PRICE[sku] * q - line_disc) * 5 // 100        # 5% GST on sweets/snacks (illustrative)
            sub += PRICE[sku] * q
            disc += line_disc
            tax += line_tax
            if with_invoice:
                self.lines.append(dict(sales_order_id=so_id, merchant_id=self.mid, sku=sku,
                                       product_name_snapshot=NAME[sku], quantity=q, returned_quantity=0,
                                       unit_price_paise=PRICE[sku], discount_paise=line_disc, tax_paise=line_tax,
                                       unit_cogs_paise=COGS[sku]))
        total = sub - disc + tax
        if with_invoice:
            self.invoices.append(dict(sales_order_id=so_id, merchant_id=self.mid, external_order_ref=ref,
                                      customer_key=customer, source="DEMO_POS", campaign_id=campaign_id,
                                      assignment_arm=arm, status="PAID", currency="INR", subtotal_paise=sub,
                                      discount_paise=disc, tax_paise=tax, total_paise=total, refunded_paise=0,
                                      reversed_paise=0, order_at=at, is_test=True, is_synthetic=True))
        self.txns.append(dict(merchant_id=self.mid, customer_key=customer, source="DEMO_SIMULATED",
                              provider="DEMO_SIMULATOR", provider_txn_id=f"SIMTXN-{self.mid}-{self.n_inv:06d}",
                              source_channel=self.rng.choice(("PAYTM_PG_CHECKOUT", "PAYTM_DYNAMIC_QR", "POS_CARD")),
                              verification_level="SIMULATED_PROVIDER", data_freshness="REAL_TIME",
                              external_order_ref=ref if with_invoice else None, amount_paise=total, currency="INR",
                              payment_mode="UPI", provider_status="SIMULATED_TXN_SUCCESS", verified_status="SUCCESS",
                              txn_at=at, refunded_paise=round(total * refund_fraction), reversed_paise=0,
                              is_qualifying=refund_fraction < 1, is_test=True, is_synthetic=True,
                              _so=so_id if with_invoice else None))

    def flush(self):
        db = self.db
        if self.invoices:
            db.bulk_insert_mappings(SalesOrder, self.invoices)
            db.bulk_insert_mappings(SalesOrderItem, self.lines)
        txns = [{k: v for k, v in t.items() if k != "_so"} for t in self.txns]
        db.bulk_insert_mappings(PaymentTransaction, txns)
        db.flush()
        ids = dict(db.execute(select(PaymentTransaction.provider_txn_id, PaymentTransaction.id).where(
            PaymentTransaction.merchant_id == self.mid, PaymentTransaction.provider == "DEMO_SIMULATOR")).all())
        allocs = [dict(sales_order_id=t["_so"], payment_transaction_id=ids[t["provider_txn_id"]],
                       allocated_paise=t["amount_paise"]) for t in self.txns if t["_so"]]
        if allocs:
            db.bulk_insert_mappings(OrderPaymentAllocation, allocs)
        db.flush()
        self.invoices, self.lines, self.txns = [], [], []


def _day_time(rng: random.Random, day: datetime) -> datetime:
    return day + timedelta(hours=rng.randint(9, 20), minutes=rng.randint(0, 59))


def wipe(db: Session, mid: str) -> None:
    so_ids = select(SalesOrder.sales_order_id).where(SalesOrder.merchant_id == mid)
    db.execute(delete(OrderPaymentAllocation).where(OrderPaymentAllocation.sales_order_id.in_(so_ids)))
    db.execute(delete(SalesOrderItem).where(SalesOrderItem.merchant_id == mid))
    camp_ids = select(Campaign.campaign_id).where(Campaign.merchant_id == mid)
    for model in (CampaignExposure, CampaignOutcomeFeedback):
        db.execute(delete(model).where(model.campaign_id.in_(camp_ids)))
    # Growth-layer rows (rewards ledger first: it references payments and offers).
    from ..models import (LoyaltyLedger, LoyaltyProgram, MerchantExpense, MerchantReferral, MerchantSubscription,
                          NetworkProfile, Partnership, ReferralCode, RewardOffer, SubscriptionEvent, UsageCounter)
    db.execute(delete(LoyaltyLedger).where(LoyaltyLedger.merchant_id == mid))
    prof_ids = select(NetworkProfile.id).where(NetworkProfile.merchant_id == mid)
    db.execute(delete(Partnership).where((Partnership.proposer_merchant_id == mid) | Partnership.partner_profile_id.in_(prof_ids)))
    db.execute(delete(MerchantReferral).where((MerchantReferral.referrer_merchant_id == mid) |
                                              (MerchantReferral.referred_merchant_id == mid)))
    for model in (RewardOffer, LoyaltyProgram, MerchantSubscription, SubscriptionEvent, UsageCounter, ReferralCode,
                  MerchantExpense, NetworkProfile):
        db.execute(delete(model).where(model.merchant_id == mid))
    # Demo logins (and their sessions) belong to the demo merchant and are removed with it.
    for model in (UserSession, MerchantUser, CampaignAssignment, AuditLog, InventorySnapshot, CustomerPaymentSummary,
                  SalesOrder, PaymentTransaction, Campaign, Product, MerchantApiKey, MerchantSettings, Customer):
        db.execute(delete(model).where(model.merchant_id == mid))
    db.execute(delete(Merchant).where(Merchant.merchant_id == mid))
    db.flush()


def build(db: Session, settings, spec: Spec, run_to_completion: bool = False) -> dict:
    """Create one demo merchant. Returns its API key (demo only) and campaign id."""
    mid = merchant_id(spec.key)
    wipe(db, mid)
    rng = random.Random(spec.seed)
    S = CAMPAIGN_START
    db.add(Merchant(merchant_id=mid, name=f"DEMO · Shree Sweets {spec.key} — {spec.title}", category="SWEETS_AND_SNACKS",
                    timezone="Asia/Kolkata", scenario_id=spec.key, is_synthetic=True))
    db.flush()
    db.add(MerchantSettings(merchant_id=mid, display_name=f"Shree Sweets (DEMO {spec.key})",
                            monthly_campaign_budget_paise=5000000))
    for sku, name, cat, price, cogs, _ in PRODUCTS:
        db.add(Product(merchant_id=mid, sku=sku, name=name, category=cat, base_cogs_paise=cogs, active=True))
    db.flush()

    groups: dict[str, list[str]] = {}
    custs = []
    n = 0
    for g, cnt in spec.counts.items():
        groups[g] = []
        for _ in range(cnt):
            n += 1
            key = f"DCUST_{spec.key}_{n:05d}"
            groups[g].append(key)
            consent = "GRANTED" if rng.random() < 0.93 else rng.choice(("DENIED", "UNKNOWN"))
            opt = "OPTED_OUT" if rng.random() < 0.03 else "NOT_OPTED_OUT"
            created = S - timedelta(days=rng.randint(5, 50) if g == "NEW" else rng.randint(150, 600))
            custs.append(dict(merchant_id=mid, customer_key=key, customer_created_at=created, consent_status=consent,
                              opt_out_status=opt, customer_status="ACTIVE", customer_dq_flag="OK",
                              acquisition_channel="IN_STORE", is_synthetic=True))
    db.bulk_insert_mappings(Customer, custs)
    db.flush()

    b = _Builder(db, mid, rng)
    day0 = S - timedelta(days=HISTORY_DAYS)
    # History before the campaign (shapes the P1 segments as of the day before start).
    for key in groups["REGULAR"]:
        d = rng.randint(0, 5)
        while d < HISTORY_DAYS - 1:
            b.purchase(key, _day_time(rng, day0 + timedelta(days=d)), b.basket())
            d += rng.randint(3, 8)
    for key in groups["OCCASIONAL"]:
        b.purchase(key, _day_time(rng, S - timedelta(days=rng.randint(46, 89))), b.basket())
        b.purchase(key, _day_time(rng, S - timedelta(days=rng.randint(4, 40))), b.basket())
    for key in groups["LAPSED"]:
        for _ in range(rng.randint(2, 4)):
            b.purchase(key, _day_time(rng, S - timedelta(days=rng.randint(50, HISTORY_DAYS - 1))), b.basket())
    for _ in range(HISTORY_DAYS // 2):                      # walk-in guests with no customer identity
        b.purchase(None, _day_time(rng, day0 + timedelta(days=rng.randint(0, HISTORY_DAYS - 1))), b.basket())
    b.flush()
    for sku, *_ in PRODUCTS:
        db.add(InventorySnapshot(merchant_id=mid, sku=sku, quantity_on_hand=rng.randint(400, 900),
                                 captured_at=S - timedelta(days=1), source="DEMO_POS"))
    db.flush()
    recompute_all_summaries(db, settings, mid, (S - timedelta(days=1)).astimezone(IST).date())

    out = {"merchant_id": mid, "scenario": spec.key, "title": spec.title, "expected": spec.expected}
    if spec.campaign:
        cfg = dict(spec.campaign)
        cfg.update(start_at=S, end_at=S + timedelta(days=MEASURE_DAYS), channel="SIMULATED_MESSAGE",
                   baseline_days=30, min_detectable_effect_pp=10.0, product_skus=cfg.get("product_skus"))
        c = lifecycle.create(db, mid, cfg, "demo:merchant-owner", data_mode="DEMO", now=S - timedelta(days=3))
        c.assignment_seed = f"demo-{spec.seed}"
        pre = lifecycle.run_preflight(db, settings, c, "demo:merchant-owner", now=S - timedelta(days=2))
        if pre["status"] != "READY":
            raise RuntimeError(f"Demo {spec.key} preflight not READY: {pre['blocking_reasons']}")
        lifecycle.approve(db, settings, c, "demo:merchant-owner", "OWNER", True, now=S - timedelta(days=2))
        lifecycle.launch(db, c, "demo:merchant-owner", now=S - timedelta(hours=1))
        _campaign_window(db, b, spec, c, groups)
        b.flush()
        out["campaign_id"] = c.campaign_id
        if run_to_completion:
            lifecycle.complete(db, settings, c, "demo:merchant-owner", now=c.end_at + timedelta(hours=1))
    else:
        _normal_window(b, spec, groups)
    b.flush()
    if spec.payments:
        out["payments"] = _payment_stories(db, b, spec, groups)
    db.flush()
    out["api_key"] = create_api_key(db, mid, "demo")
    return out


def _normal_window(b: _Builder, spec: Spec, groups: dict, exclude: set[str] = frozenset(),
                   assigned: dict | None = None):
    rng, S = b.rng, CAMPAIGN_START
    for g, keys in groups.items():
        for key in keys:
            if key in exclude:
                continue
            if g == "REGULAR":
                d = rng.randint(0, 5)
                while d < MEASURE_DAYS:
                    if d not in spec.gap_days:
                        b.purchase(key, _day_time(rng, S + timedelta(days=d)), b.basket())
                    d += rng.randint(3, 8)
            else:
                p = {"OCCASIONAL": 0.12, "LAPSED": 0.06, "NEW": 0.05}[g]
                if rng.random() < p:
                    d = rng.randint(0, MEASURE_DAYS - 1)
                    if d not in spec.gap_days:
                        b.purchase(key, _day_time(rng, S + timedelta(days=d)), b.basket())
    for _ in range(MEASURE_DAYS // 2):
        d = rng.randint(0, MEASURE_DAYS - 1)
        if d not in spec.gap_days:
            b.purchase(None, _day_time(rng, S + timedelta(days=d)), b.basket())


def _campaign_window(db: Session, b: _Builder, spec: Spec, c: Campaign, groups: dict):
    rng, S = b.rng, CAMPAIGN_START
    asg = {a.customer_key: a.arm for a in db.scalars(select(CampaignAssignment).where(
        CampaignAssignment.campaign_id == c.campaign_id))}
    promo = (c.product_skus or [None])[0]
    disc_skus = set(c.product_skus) if c.product_skus else None
    for key, arm in sorted(asg.items()):
        p = spec.p_treat if arm == "TREATMENT" else spec.p_hold
        visits = 1
        if spec.campaign["target_cohort"] == "REGULAR":
            visits = 2                                          # regulars visit ~twice in 10 days either way
        for _ in range(visits):
            if rng.random() >= p:
                continue
            d = rng.randint(0, MEASURE_DAYS - 1)
            at = _day_time(rng, S + timedelta(days=d))
            attach = spec.promo_attach_treat if arm == "TREATMENT" else spec.promo_attach_hold
            qty = rng.randint(*spec.promo_qty)
            items = b.basket(promo, qty) if promo and rng.random() < attach else b.basket()
            if d in spec.gap_days:
                continue                                         # purchase happened but the feed lost it
            if arm == "TREATMENT":
                b.purchase(key, at, items, campaign_id=c.campaign_id, arm="TREATMENT",
                           discount_percent=c.discount_percent, discount_skus=disc_skus)
            elif spec.contaminate_holdout and rng.random() < spec.contaminate_holdout:
                b.purchase(key, at, items, campaign_id=c.campaign_id, arm="TREATMENT",
                           discount_percent=c.discount_percent, discount_skus=disc_skus)   # offer leaked to holdout
            else:
                b.purchase(key, at, items)
    _normal_window(b, spec, groups, exclude=set(asg))


def _payment_stories(db: Session, b: _Builder, spec: Spec, groups: dict) -> list[dict]:
    """Simulated provider responses for the payment scenarios. Status comes from a simulated status check."""
    out = []
    at = CAMPAIGN_START + timedelta(days=2, hours=6)
    known = groups["OCCASIONAL"][0]
    for i, story in enumerate(spec.payments):
        status = {"FAILED": "FAILED", "PENDING": "PENDING"}.get(story, "SUCCESS")
        cust = known if story == "SUCCESS_LINKED" else None
        if story == "SUCCESS_LINKED":
            b.purchase(cust, at + timedelta(minutes=10 * i), [("SKU_LADDOO", 1), ("SKU_CHAI", 2)])
            b.flush()
            out.append({"story": story, "status": "SUCCESS", "customer": cust})
            continue
        tx = PaymentTransaction(merchant_id=b.mid, customer_key=cust, source="DEMO_SIMULATED", provider="DEMO_SIMULATOR",
                                provider_txn_id=f"SIMTXN-{b.mid}-STORY{i}", source_channel="PAYTM_PG_CHECKOUT",
                                verification_level="SIMULATED_PROVIDER", data_freshness="REAL_TIME",
                                amount_paise=45000, currency="INR", payment_mode="UPI",
                                provider_status={"FAILED": "SIMULATED_TXN_FAILURE", "PENDING": "SIMULATED_PENDING"}
                                .get(story, "SIMULATED_TXN_SUCCESS"),
                                verified_status=status, txn_at=at + timedelta(minutes=10 * i),
                                is_qualifying=status == "SUCCESS", is_test=True, is_synthetic=True,
                                anomaly="SIMULATED_PROVIDER_FAILURE: insufficient funds (simulated)" if story == "FAILED" else None)
        db.add(tx)
        out.append({"story": story, "status": status, "customer": cust})
    db.flush()
    return out


def build_all(db: Session, settings, run_to_completion: bool = False) -> list[dict]:
    return [build(db, settings, s, run_to_completion) for s in SPECS]
