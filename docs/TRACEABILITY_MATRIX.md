# Traceability matrix — A1 / A2 / A3 / B4 / B5 / D10 and all requested capabilities

## 1. The six mandatory identifiers

**Source search (what was checked):** both ZIPs (code, docs, tests, data), the V6 masterplan (all 1,360 paragraphs and
tables), the pitch PDF (9 pages), the earlier PULSE conversations in this project, and the prompt itself.
**Not supplied:** the screenshot and the original feature-selection source named in the prompt (§1 item 7) did not
arrive with the upload.

**Finding:** the identifiers do not appear in either codebase, the masterplan's feature lists or the pitch. The V6
masterplan has an appendix heading "D.10 Secure API configuration and validation", but it has no A1–A3, B4 or B5, so
it cannot be the source of the full set. The only material where all six fit one consistent lettering is §7 of the
prompt itself, which groups the 16 capabilities as A (1–3), B (4–6), C (7–9), D (10–12), E (13–16).

| ID | Most consistent reading (prompt §7) | Status of the definition | Implemented | Where in the app | Backend | Tests |
|---|---|---|---|---|---|---|
| A1 | Merchant Growth Score | **UNCONFIRMED** — needs the screenshot | Yes | Home → "Your business health" | `growth/health.py::growth_score`, `GET /growth/score` | `test_growth_score_is_explained_weighted_and_renormalised`, `test_new_shop_gets_no_invented_score`, e2e "home: score ring" |
| A2 | AI Profit Leak Detector | **UNCONFIRMED** | Yes | Insights → "Where profit may be leaking" | `health.py::profit_leaks`, `GET /growth/leaks` | `test_profit_leaks_find_measured_campaign_loss…`, e2e "insights: S2 campaign loss detected" |
| A3 | Merchant Business Health Early Warning | **UNCONFIRMED** | Yes | Home + Insights → "Early warnings" | `health.py::early_warnings`, `GET /growth/warnings` | `test_early_warnings_flag_the_failed_campaign…`, e2e "home: early warnings card" |
| B4 | What-If Business Simulator | **UNCONFIRMED** | Yes | Campaigns → Plan before you spend → "What if…?" | `planning.py::simulate/compare`, `GET /growth/simulate` | `test_whatif_math_is_consistent…`, `test_simulator_refuses_to_estimate_without_data`, e2e "what-if low/likely/high" |
| B5 | Intelligent Growth Budget Allocator | **UNCONFIRMED** | Yes | Campaigns → "Budget" | `planning.py::allocate`, `GET /growth/budget` | `test_budget_never_exceeds_budget_and_skips_measured_failures`, e2e "budget planner with reserve" |
| D10 | Customer Lifetime Value Predictor | **UNCONFIRMED** (alternative reading: V6 Appendix D.10 "Secure API configuration and validation", covered in `SECURITY_REPORT.md`) | Yes | Customers → "Customer value: who to focus on" | `customers.py::clv`, `GET /growth/clv` | `test_clv_groups_and_limitations`, e2e "four customer-value groups" |

Because all 16 capabilities are implemented, every candidate reading is covered. If the screenshot defines any of these
IDs differently, that definition replaces the reading above. Send it and the matrix can be confirmed or corrected.

## 2. All requested capabilities

| Requirement (prompt §) | Implemented | Location | Evidence / status |
|---|---|---|---|
| §5A Paytm Payment Analytics: new/repeat/lost, RFM, cohorts, retention, payment source, success/failure, behaviour, trends, recommendations | Yes (native PULSE, no Paytm API) | Payments + Customers | `customers.py`; tests `test_payment_analytics_counts_failed_and_pending_correctly`; connector NOT_CONNECTED |
| §5B Paytm Pi Sales & Marketing: targeting, recommendations, planning, ad copy, creative, channels, budget/duration, FB/IG, WhatsApp, performance | Yes except creative images, FB/IG, WhatsApp (not connected) | Campaigns | existing campaign engine reused (no duplicate); `agents.py`, ad copy; Pi adapter SIMULATED |
| §5C m'loyal / loyalty intelligence | Yes (native) | Customers + Settings → Loyalty | RFM groups, rewards engine analytics |
| §5 other Paytm capabilities | Mapped, not connected | Settings → Payments & integrations | `paytm.py::CAPABILITIES`; `test_capability_map_claims_no_live_paytm_integration` |
| §6 V6 (13 functions, 4 engines) | Preserved unchanged | Campaigns / Monitor / Results | all prior assurance tests pass; 8 demo verdicts reproduce on SQLite and PostgreSQL |
| §7.1–7.16 sixteen AI capabilities | Yes | see `GROWTH_ARCHITECTURE.md` §3 | C7 inventory and C8 staffing are expansion features; E16 is internal-only |
| §8 Subscriptions | Yes (demo billing) | Settings → Your plan | `test_plans_are_enforced_on_the_server`, `test_usage_limits_return_429…` |
| §9 Referral programme | Yes (demo credit) | Settings → Refer a merchant; sign-up | `test_referral_rewards_only_after_verified_qualifying_onboarding`, `test_self_referral…` |
| §10 Loyalty & unified rewards | Yes | Customers, customer page, Settings → Loyalty | 7 tests in `test_rewards_referrals_network.py` |
| §11 Geographic expansion intelligence | Yes, **synthetic labelled data** | `/app/paytm` (internal) + Home "Ideas for your area" | `test_internal_views_are_separate_from_merchant_sessions` |
| §12 Gemini central intelligence | Yes; live calls **require credentials** | Ask PULSE on every page | `test_gemini_numeric_guard_and_action_allow_list`, `test_chat_uses_gemini_when_configured…` (mocked) |
| §13 ElevenLabs voice everywhere | Yes; live calls **require credentials**; your original files were not supplied | Ask PULSE (mic) on every page | `test_elevenlabs_tts_proxy_returns_audio…` (mocked), e2e voice flow with a scripted speech engine |
| §14 ML integration (Checkpoint 04) | Yes, gates preserved | Products (SKU model, dataset shops only), Campaigns (deterministic ranking) | `ML_INTEGRATION_REPORT.md` |
| §15 Connected workflow | Yes | whole app | `JUDGE_DEMO_FLOW.md` |
| §16 Paytm monetisation | Documented + internal levers view | `/app/paytm` | `PAYTM_CAPABILITIES.md` |
| §17 Features inside existing pages, simple language | Yes | dock unchanged (vitest + e2e) | e2e "dock unchanged", "no technical jargon" |
| §19 Security & governance | Yes | — | `SECURITY_REPORT.md` |
