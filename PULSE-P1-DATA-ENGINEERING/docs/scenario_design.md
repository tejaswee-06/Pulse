# PULSE P1 — Scenario Design

## 1. What the masterplan specifies (v6 §14, §22.2, Appendix G)

| Item | Masterplan text (paraphrased) | Implemented as |
|---|---|---|
| History | 90 days of seeded synthetic history | **180 days** (assignment brief extends it) — `history_days: 180` |
| Scale | ≈1,400 customers per merchant as a starting fixture | `customers_per_merchant: 1400` |
| Randomness | fixed seed + documented generator version + scenario metadata | `seed: 20261128`, `generator_version: 1.0.0`, `generator_metadata.json` |
| Seed label | Appendix G.3 proposes `PULSE_V6_DEMO_20261128` | `seed_label` |
| Merchant A | injected positive offer effect (e.g. +15 pp return rate) | lapse signal in history; +15 pp stored as **downstream truth for P3** |
| Merchant B | similar lapse signal, true offer effect ≈ 0, cost > contribution | lapse signal in history; effect 0 stored as downstream truth |
| Merchant C | normal weekly variation, no meaningful decline; alert suppressed | stable history; Appendix G: ~34% vs ~33% |
| Defect fixtures | failed payments, refunds, reversals, duplicates, missing timestamps, low-volume, late data | all generated (low-volume via `--customers 40`, tested) |
| Provenance | every row synthetic; seed/version/injected truth stored separately | `is_synthetic` on every row; truth in `data/metadata/scenario_truth/` |
| Signal default | ≥5 pp decline vs prior four weeks, ≥500 customers, fresh data (§5) | `signal_evidence` config |

**Not specified by the masterplan** (P1 assumptions, configurable, need approval): merchant categories and aliases, basket
sizes, purchase rates, customer archetypes and mix, churn, lapse-shock size and timing, consent/opt-out shares,
failure/refund/reversal rates, ingestion delays, payment-method mix, fault counts.

**Appendix G case D** (false win / control contamination) needs assignment and exposure data, which P3 owns. P1 does not
generate it; this is noted in `scenario_truth.json`.

The offer effects of A and B describe what a *campaign* would do. P1 does not simulate campaigns, so these values are only
stored in scenario truth for P3's measurement checks and never touch P1 analytics.

## 2. Behaviour model (assumption)

Each customer gets an **archetype** (regular, occasional, rare, one-time, or registered-only) with:
- a base purchase rate per 30 days (with ±30% lognormal individual variation),
- a monthly churn hazard (after churning the customer stops buying),
- a basket size (merchant mean × lognormal customer factor × lognormal per-purchase noise).

Daily purchases are Poisson draws from rate × day-of-week profile (weekend-heavy) × optional seasonal multiplier.
New customers (registered during the history) make a purchase on registration day; pre-existing customers (62%) were
registered up to 540 days before the history. Payment attempts fail 3.5% of the time (60% are retried successfully),
1.8% of successes are refunded (45% partially) and 0.6% are reversed.

**Lapse shock (A and B).** From day 152 (2026-10-31, i.e. the current four-week window) a share of established regular and
occasional customers buy at a fraction of their normal rate. This is what creates the masterplan's "repeat-transaction decline".
The shock parameters live only in config and scenario truth; analytics see only the resulting transactions.

| Parameter | A — Sweet Shop A | B — Bakery B | C — Kirana Store C |
|---|---|---|---|
| merchant_id | MERCHANT_001 | MERCHANT_002 | MERCHANT_003 |
| Category (assumption) | SWEETS_AND_SNACKS | BAKERY_AND_CAFE | GROCERY_KIRANA |
| Mean basket | ₹340 | ₹210 | ₹620 |
| Archetype mix R/O/Ra/1x | 30/36/24/10% | 32/34/24/10% | 28/38/24/10% |
| Rates per 30d (R/O/Ra) | 1.45 / 0.85 / 0.35 | 1.6 / 0.9 / 0.35 | 1.35 / 0.85 / 0.35 |
| Acquisition trend | flat | −20% | +10% |
| Lapse shock | 42% of established R/O at 0.20× | 30% at 0.25× | none |

## 3. What the default seed produces (measured, not hard-coded)

| | A | B | C |
|---|---|---|---|
| Customers | 1,400 | 1,400 | 1,400 |
| Valid transaction rows | 5,543 | 5,808 | 5,548 |
| ATV | ₹343.28 | ₹214.01 | ₹637.37 |
| 28-day repeat rate, previous → current | 54.87% → 46.24% | 60.46% → 50.87% | 57.49% → 56.25% |
| Change | **−8.63 pp** | **−9.59 pp** | −1.24 pp |
| Current denominator | 545 | 578 | 576 |
| Masterplan signal criteria met | yes | yes | no |

Rate *levels* (~55–60%) are higher than Appendix G's illustrative 34%/33% for C. Appendix G says target values are fixtures and
the pitch must use the actual run output, so levels were not forced; the required *behaviour* (A and B decline ≥ 5 pp, C does
not, all with ≥ 500 customers) holds. Reaching ~34% with ≥ 500 customers per window would need a larger population than 1,400.

## 4. Robustness note

With ~550 customers per denominator, one window's rate has a 95% sampling band of roughly ±4 pp, and a difference of two windows
about ±6 pp. Re-running the full pipeline with seeds 1–6: A's change ranged −12.3 to −14.9 pp (signal on every seed), C's −1.3 to +5.3 pp (no false signal on any seed), and B's −4.7 to −9.9 pp — B met the criteria on 5 of 6 seeds (seed 4: −4.74 pp). The fixed default seed is the demo fixture; tests pin its behaviour.

## 5. Reproducibility

- `numpy.random.default_rng([seed, scenario_index, stream])`: separate streams for customers, transactions and faults per scenario,
  so generating only scenario C reproduces exactly the same C rows (tested).
- IDs are blocked per scenario: `CUSTOMER_1xxxxx` (A), `2xxxxx` (B), `3xxxxx` (C); `TXN_1xxxxxxx`…
- `generator_metadata.json` records seed, version, config hash, history range, as-of time, counts and SHA-256 of every raw file.
  The same seed + config gives identical raw file hashes (tested); only `generated_at` differs.
- `--start-date` shifts the whole history for a different demo date.

## 6. Scenario truth layer (`data/metadata/scenario_truth/`)

| File | Contents |
|---|---|
| `scenario_truth.json` | masterplan definition, configured behaviour, expected broad characteristics, downstream truth for P3, archetype counts, fault counts |
| `customer_labels.csv` | per customer: archetype, pre-existing flag, base rate, churn day, lapse-shock flag |
| `injected_faults.csv` | every injected fault: merchant, entity, type, record id, detail |
| `late_arrivals.csv` | transaction ids generated as late arrivals |

Only tests read these files. Exports are checked to contain none of their columns.
