# Known limitations

Honest list of what is not done or not proven. Ordered roughly by impact.

## Not live
1. **No real payment provider has been connected.** All Paytm, DQR, ECR and acquirer paths are tested against fakes/mocks. See `PAYMENT_ACTIVATION.md`.
2. **The static UPI ID is display-only.** Payments to it are invisible to PULSE without an authorised bank/PSP feed or statement.
3. **No real messaging channel.** Campaign delivery is either `SIMULATED_MESSAGE` (nothing is sent, always labelled) or `IN_STORE_MANUAL` (merchant applies the offer at the counter). WhatsApp/SMS connectors need provider accounts, templates and consent records.

## Data and models
4. **All data is synthetic** (P1 generator + demo scenarios). Model and forecast results may not hold for real merchants; re-run `python -m app.cli evaluate-ml` on real data.
5. **No trained model ships.** Logistic regression / gradient boosting did not clear the pre-set bar. Uplift models need real randomised outcomes (collected in `campaign_outcome_feedback`).
6. **Demo outcomes are generated** from seeded behaviour after assignment; the verdict engine is real, the customer behaviour is not.
7. **Forecast method selection on a short window does not always transfer** (it beat naive on 2 of 3 P1 merchants). The UI says when a forecast is no better than naive.
8. **Planning power uses baseline variance for both arms** (standard shortcut; slightly optimistic for large lifts). Results use exact Newcombe/Welch intervals.
9. **Contribution requires COGS on every line**; partial COGS makes contribution unavailable rather than estimated.
10. **Customer cohorts are "new to observed history"**, not "never bought before".

## Engineering
11. **Single worker in production** until the SSE broker and rate limiter move to Redis / PostgreSQL LISTEN-NOTIFY (both process-local today).
12. **Docker images were not built here** (no Docker daemon in the build environment). The production command (`gunicorn … UvicornWorker`) and PostgreSQL path were verified directly.
13. **Backend test suite runs on SQLite.** PostgreSQL was validated with migrations up/down/up, schema-vs-model diff, full P1 seed and all 8 scenarios, not the full pytest suite.
14. **Not tested on physical devices or Safari/iOS**; verified in Chrome desktop 1440×900 and mobile emulation 390×844.
15. The landing bundle is ~645 kB JS (GSAP + Framer Motion + router). App pages are split into their own chunks.
15a. Real routes need the host to serve `index.html` for unknown paths and the app to be served from the domain root (`base: '/'`). Sub-folder hosting needs `base` and the router `basename` changed together.
15b. Customer names are not shown: PULSE stores pseudonymous customer references only (blueprint mock-ups show names).
15c. Notification preferences are informational: only in-app alerts exist; email/SMS are marked "not available yet".
16. No create-order idempotency key; no password reset / MFA; no backup automation; no monitoring.

## Product
17. Campaign window is configurable; default measurement is 10 days. Longer purchase cycles need longer windows.
18. Returns are read from invoice lines; a standalone credit-note workflow is not included.
19. Hinglish/Hindi explanations are template-based by default; when a server-side `GEMINI_API_KEY` is configured the assistant can produce grounded answers (see `GEMINI_INTEGRATION.md`), which were only tested with mocks here. AI text cannot change a verdict or add numbers.

## Added by the 29 Nov 2026 verification pass
20. **Gemini and ElevenLabs need server-side credentials** (`GEMINI_API_KEY`, `ELEVENLABS_API_KEY`; names in `ENVIRONMENT_VARIABLES.md`). No real key was available, so the live provider calls were not exercised. Without keys: deterministic fallback answers and the browser's speech engine. The voice E2E uses a scripted fake speech engine, so real audio quality is unverified.
21. **Growth-layer feature IDs A1 / A2 / A3 / B4 / B5 / D10 are UNCONFIRMED.** The original screenshot/feature-selection source was not supplied; the meanings used (Growth Score, Profit Leak Detector, Early Warning, What-If Simulator, Budget Allocator, Customer Lifetime Value) are the most consistent reading (`TRACEABILITY_MATRIX.md`).
22. **Geographic / field-sales opportunity data is synthetic and labelled so** unless a permitted real source is connected (`GEO_INTELLIGENCE.md`).
23. **Trained models did not clear ship gates**; deterministic ranking stays active. What-if and forecast figures are estimates, not causal campaign lift.
24. **`backend/requirements-ml-extras.txt` is needed for the full backend test suite.** Without `lightgbm`, 3 tests in `tests/test_copilot.py` fail (environment gap, verified in this pass).
25. **Windows PowerShell scripts (`scripts/*.ps1`) and `SETUP_WINDOWS.md` were not executed on Windows.**
26. `docs/openapi.json` was not regenerated from the running app in this pass; `API_CONTRACTS.md` was regenerated from the file as shipped (117 operations).
27. The checkpoint had no `.git` metadata, so history/provenance of changes could not be inspected.
