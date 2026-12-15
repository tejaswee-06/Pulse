# PULSE — P1 Data Engineering & Customer Analytics

PULSE is a campaign-assurance concept for merchants (masterplan v6). **P1** owns the trusted data foundation:
synthetic data, schemas, ingestion, validation, cleaning, customer features, RFM, merchant metrics, repeat-purchase
metrics, segments, eligibility, signal evidence, data-quality reporting and the handoff packs for P2 and P3.

Everything here is **synthetic**: three merchant scenarios (A, B, C), ~1,400 pseudonymous customers each, 180 days of
transactions (2026-06-01 → 2026-11-27), reproducible from a fixed seed (`20261128`).

## P1 scope

| P1 builds | P1 does **not** build (owner) |
|---|---|
| Seeded generator, scenario truth, fault fixtures | Opportunity scoring, campaign candidates, reason codes, explanations (P2) |
| Data dictionary + schemas (Markdown + JSON) | Preflight, approval, execution, assignment, integrity monitor (P3) |
| Ingestion, 42 data-quality rules, quarantine | Outcome measurement and KEEP / CHANGE / STOP / INCONCLUSIVE (P3) |
| Cleaning, purchase ledger, refunds/reversals | Frontend, FastAPI, persistence (P3) |
| RFM, customer features, merchant metrics, repeat-purchase windows | |
| Segments (regular / occasional / lapsed), eligibility with reason codes | |
| CustomerFeaturePack → P2, MerchantEvidencePack → P3, DataQualityReport | |

## Architecture

```
generate → raw/ → validate → preprocess (clean + quarantine + ledger) → features (RFM) → segment (+ eligibility)
         → merchant-metrics → evidence (repeat purchase) → export (packs)
```
Details: `docs/architecture.md`.

## Folder structure

```
PULSE-P1-DATA-ENGINEERING/
  config/            generator_config.yaml, scenario_config.yaml, analytics_config.yaml, settings.py
  src/pulse_p1/      schemas/ generator/ ingestion/ validation/ preprocessing/ analytics/
                     segmentation/ evidence/ exports/ pipeline/  settings.py utils.py
  scripts/           generate_data.py validate_data.py run_analytics.py export_handoffs.py run_all.py
  tests/             12 test modules (pytest)
  docs/              architecture, data_dictionary (.md + .json), scenario_design, metric_definitions,
                     data_quality_rules, p1_handoff_contracts, limitations, p1_implementation_report
  data/              raw/ processed/ features/ segments/ evidence/ metadata/ reports/ exports/  (generated)
```

## Installation

Requires Python ≥ 3.10.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                                       # installs the `pulse-p1` command
```

Dependencies: pandas, numpy, pyarrow (Parquet), pydantic v2, PyYAML, pytest. Optional environment overrides: copy
`.env.example` → `.env` (or export the variables). CLI flags win over environment variables, which win over YAML.

## Commands

| # | Task | Command |
|---|---|---|
| 1 | Generate the six-month dataset | `pulse-p1 generate` |
| 2 | Validate raw data (reports only) | `pulse-p1 validate` |
| 3 | Clean and preprocess | `pulse-p1 preprocess` |
| 4 | Customer features + RFM | `pulse-p1 features` |
| 5 | Merchant metrics | `pulse-p1 merchant-metrics` (run after `segment`) |
| 6 | Segmentation + eligibility | `pulse-p1 segment` |
| 7 | Repeat-purchase evidence | `pulse-p1 evidence` |
| 8 | Export P2 / P3 handoffs | `pulse-p1 export` |
| 9 | Run everything | `pulse-p1 all` |
| 10 | Run all tests | `pytest` |

Stage order for manual runs: `generate → preprocess → features → segment → merchant-metrics → evidence → export`.
Equivalent scripts: `python scripts/run_all.py`, `scripts/generate_data.py`, `scripts/validate_data.py`,
`scripts/run_analytics.py`, `scripts/export_handoffs.py`. Without installing: `PYTHONPATH=src python -m pulse_p1 all`.

Options (any stage):

```bash
pulse-p1 all --seed 7                    # different seed
pulse-p1 all --start-date 2026-03-01     # shift the history for another demo date
pulse-p1 all --customers 2000            # customers per merchant
pulse-p1 all --scenarios A C             # subset of merchant scenarios
pulse-p1 all --data-dir ./data_alt       # output location
pulse-p1 all --days 120                  # history length
pulse-p1 all --analysis-date 2026-10-31  # analyse an earlier date
pulse-p1 all --no-faults                 # clean data without injected DQ faults
pulse-p1 dictionary                      # regenerate docs/data_dictionary.{md,json}
```

A full run takes about 12 seconds; the test suite about 45 seconds.

## Output locations

| Path | Contents |
|---|---|
| `data/raw/` | merchants, customers, transactions, consent_events (CSV, raw strings incl. injected faults) |
| `data/metadata/generator_metadata.json` | seed, version, config hash, history range, as-of, counts, raw file hashes |
| `data/metadata/scenario_truth/` | ground truth for tests only — never used by analytics or exports |
| `data/processed/` | transactions_clean, purchase_ledger, customers_clean, consent_events_clean, quarantine_*, processing_manifest |
| `data/features/` | customer_features_base, rfm_summary, merchant_metrics, merchant_{daily,weekly,monthly,rolling_30d}_summary |
| `data/segments/` | customer_segments, customer_eligibility, segment_summaries |
| `data/evidence/` | repeat_purchase_evidence (customer-level trace rows), repeat_purchase_metrics |
| `data/reports/` | data_quality_report.json, dq_issues.csv, rule / merchant summaries, pipeline_run.json |
| `data/exports/` | **customer_feature_pack/** (P2), **merchant_evidence_pack/** (P3), **data_quality_report/** |

## Default results (seed 20261128)

| | A — Sweet Shop | B — Bakery | C — Kirana |
|---|---|---|---|
| 28-day repeat-purchase rate (prev → current) | 54.87% → 46.24% | 60.46% → 50.87% | 57.49% → 56.25% |
| Change | −8.63 pp | −9.59 pp | −1.24 pp |
| Masterplan signal criteria met | yes | yes | no |

These come from the code, not from configuration of the outcome. See `docs/p1_implementation_report.md`.

## Known limitations

Synthetic behaviour parameters are assumptions; rate levels differ from Appendix G's illustrative values; ~±6 pp
sampling noise on window differences; no seasonality by default; Appendix G case D needs P3 exposure data.
Full list: `docs/limitations.md`.
