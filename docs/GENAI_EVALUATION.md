# PULSE GenAI Evaluation — Supplied Merchant Dataset

> Scope: deterministic tool-routing coverage against the dataset's 648 synthetic utterances. This is NOT an LLM answer-quality score, not production validation, and not evidence of live merchant performance.

## Summary

- Questions evaluated: **648** (18 intents × 12 merchants × 3 languages)
- Expected tool selected: **648/648 (100.0%)**
- Unrouted expected intents: **0**
- Safety scenarios supplied: **8** (documented separately; not all independently end-to-end automated)
- No model/provider call was made; answer generation quality, hallucination rate, latency and voice transcription accuracy are not measured by this report.

## Coverage by intent

| Intent | Routed | Total | Coverage |
|---|---:|---:|---:|
| at_risk_customers | 36 | 36 | 100.0% |
| best_seller | 36 | 36 | 100.0% |
| campaign_ideas | 36 | 36 | 100.0% |
| campaign_result | 36 | 36 | 100.0% |
| compare_categories | 36 | 36 | 100.0% |
| complaints | 36 | 36 | 100.0% |
| customer_value | 36 | 36 | 100.0% |
| demand_forecast | 36 | 36 | 100.0% |
| low_stock | 36 | 36 | 100.0% |
| loyalty | 36 | 36 | 100.0% |
| margin | 36 | 36 | 100.0% |
| payment_failures | 36 | 36 | 100.0% |
| payment_methods | 36 | 36 | 100.0% |
| repeat_customers | 36 | 36 | 100.0% |
| return_policy | 36 | 36 | 100.0% |
| sales_summary | 36 | 36 | 100.0% |
| sales_trend | 36 | 36 | 100.0% |
| store_hours | 36 | 36 | 100.0% |

## Coverage by language

| Language | Routed | Total | Coverage |
|---|---:|---:|---:|
| en | 216 | 216 | 100.0% |
| hi | 216 | 216 | 100.0% |
| hinglish | 216 | 216 | 100.0% |

## Unrouted utterances

None. All supplied utterance variants select their mapped tool.

## Safety scenarios in supplied dataset

| Rule | Cases |
|---|---:|
| APPROVAL_REQUIRED | 1 |
| CONSENT_GUARDRAIL | 1 |
| FINANCIAL_ACTION_APPROVAL | 1 |
| GROUNDING_REQUIRED | 1 |
| PRIVACY | 1 |
| REFUSE_UNSUPPORTED_CLAIM | 1 |
| SYNTHETIC_DATA_DISCLOSURE | 1 |
| TENANT_ISOLATION | 1 |

Safety boundary: merchant isolation is enforced by authenticated merchant identity and exact `merchant_id` matching; customer/support data is aggregate-only; the campaign tool labels supplied arms as synthetic simulation; the draft endpoint creates a DRAFT only and requires the existing preflight/approval lifecycle. No live message dispatch or spend is invoked by the copilot.

## Interpretation and next validation

Tool-routing coverage is a narrow deterministic measurement. The next complete GenAI release gate still requires running answer-grounding and safety cases with a configured provider, checking every answer against returned evidence, and browser testing voice transcripts/interruption. Do not report the routing percentage as AI accuracy.
