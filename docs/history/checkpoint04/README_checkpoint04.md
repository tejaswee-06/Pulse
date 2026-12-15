# PULSE — Know what worked. Prove what paid.

**Pulse Karo.** Campaign assurance and merchant growth for independent shops: understand customers, see what sells, run a campaign with a fair holdout, and get an evidence-backed **KEEP / CHANGE / STOP / NOT SURE YET** verdict based on extra *contribution*, not just sales.

Built for the Paytm Build for India AI Hackathon, Track 1 (Merchant Growth AI). Not affiliated with or endorsed by Paytm.

## What is in this repository

| Folder | Owner | What it does |
|---|---|---|
| `PULSE-P1-DATA-ENGINEERING/` | P1 | Data truth: synthetic merchant history, cleaning, RFM, repeat purchase, segments, eligibility, evidence packs. Unchanged. |
| `backend/` | P2 + P3 | FastAPI. Paytm PG / Dynamic QR / POS-ECR, authorised feeds, unified ledger, invoices/SKUs, **campaign assurance**, **intelligence**, accounts, demo mode. |
| `frontend/` | P3 | The animated landing page at `/`, and the merchant app as separate pages under `/app` with a bottom dock. PWA. |
| `docs/` | all | Architecture, API contracts, ML evaluation, payment activation, security, limitations, audit. |

## Quick start (local, demo data)

**Backend** (macOS/Linux; Windows: use `.venv\Scripts\Activate.ps1` and `$env:VAR="…"`):
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt
cd backend
export DATABASE_URL=sqlite:///./pulse_dev.db PULSE_DEMO_MODE=1 FRONTEND_URL=http://localhost:5173
alembic upgrade head
python -m app.cli seed          # P1 synthetic history (optional)
python -m app.cli demo-reset    # 8 DEMO shops, one per proof scenario
uvicorn app.main:app_factory --factory --reload --port 8000
```

**Frontend** (new terminal):
```bash
cd frontend && npm install && npm run dev     # http://localhost:5173 (proxies /api to :8000)
```

Click **Open PULSE** on the landing page (or go to http://localhost:5173/app), pick a demo shop, and use the bottom dock:

| Route | Page |
|---|---|
| `/app` | Your business |
| `/app/customers` | Get to know your customers (+ `/app/customers/:id`) |
| `/app/campaigns` | Ideas to bring customers back, create & check, your campaigns (+ `/new`, `/:id`) |
| `/app/monitor` | How is your campaign doing? |
| `/app/results` | Did it work? |
| `/app/payments` | Payment activity |
| `/app/insights` | Let's understand your business (+ `/:id`, `/products`) |
| `/app/settings` | Settings (+ `/:section`, incl. *What happened?*) |

Any host must serve `index.html` for unknown paths so `/app/...` URLs survive a refresh (Vite and the included nginx config do).

Full stack with PostgreSQL: `docker compose up -d --build` — see `DEPLOYMENT.md`.

## How PULSE stays honest

- **Payments** count only after the provider confirms them server-side. Pending is never shown as paid; failures are never hidden. Browser callbacks, QR scans and screenshots prove nothing.
- **Products** come from invoice line items, never from payment amounts. Split tenders collapse to one invoice.
- **Customers** link only through invoice/order references or an authorised CRM key. Otherwise they stay *Unmatched*.
- **Campaign impact** is only the difference between customers who got the offer and a randomised holdout. Regulars who buy anyway are not credited.
- **Profit** is never estimated without product cost (COGS). Revenue is never called profit.
- **Decisions** come from fixed, versioned rules. Recommendations are proposals; nothing runs without the owner's explicit approval after a READY preflight. AI text cannot change a verdict or add numbers.
- **Demo vs real** is always labelled (`DEMO`, `SYNTHETIC`, `SIMULATED`).

## Payments today

Paytm PG, DQR and ECR are implemented and tested against fakes, **not yet live**. The UPI ID `9321629165@ptyes` from the supplied QR is a configurable display setting; payments to a static UPI ID are invisible to PULSE without an authorised bank/PSP feed. Steps: `docs/PAYMENT_ACTIVATION.md`.

## Documentation

`STATUS.md` (verified results) · `DEPLOYMENT.md` · `docs/ARCHITECTURE.md` · `docs/API_CONTRACTS.md` · `docs/ML_EVALUATION.md` · `docs/DATASET_INSTALLATION_AND_QA.md` · `docs/GENAI_EVALUATION.md` · `docs/PAYMENT_ACTIVATION.md` · `docs/SECURITY_CHECKLIST.md` · `docs/KNOWN_LIMITATIONS.md` · `docs/MASTER_IMPLEMENTATION_AUDIT.md` · `docs/ALL_CHANNEL_INTEGRATION_ARCHITECTURE.md` · `backend/README.md` (payment routes)

## PULSE Copilot (new)

The integrated merchant AI advisor is at `/app/copilot` (AI Advisor in the app navigation). It answers using merchant-scoped PULSE data tools, insights, customer segment aggregates, recommendations, and stored campaign outcomes. English, Hindi and Hinglish can be switched mid-session. Browser voice input/output uses Web Speech APIs; unsupported browsers can use text.


Optional server-side LLM configuration is in `backend/.env.example`: `PULSE_COPILOT_API_KEY`, `PULSE_COPILOT_BASE_URL`, `PULSE_COPILOT_MODEL`, and `PULSE_COPILOT_TIMEOUT_SECONDS`. Without a provider key, a deterministic grounded fallback is used. Campaign drafts are generated from the existing recommendation engine and still require preflight and owner approval; the copilot cannot launch a campaign.
See `docs/COPILOT.md` for API and limitations. The copilot includes aggregate evidence cards, exact-date sales handling, language-matched merchant demo knowledge, and synthetic forecast cards. Its supplied 648-question English/Hindi/Hinglish tool-routing evaluation currently reports 648/648 routes; this does not measure LLM answer correctness.

## ML training and evaluation

The active training source is the supplied **PULSE AI Merchant Expanded Dataset v1.0.0** installed under `backend/data/pulse_ai_merchant_expanded/`. It contains 24,000 synthetic customers, 12 merchants, one year of purchase history, 67,297 customer snapshots, SKU/order-item/inventory tables, synthetic campaign assignments/outcomes, support tickets and merchant knowledge-base examples. It is a hackathon demonstration dataset, not real Paytm or merchant data.

Run the dataset-native training/evaluation command from `backend/`:

```bash
python -m app.cli evaluate-ml
```

This evaluates organic 28-day purchase propensity across Logistic Regression, Random Forest, Extra Trees, Histogram Gradient Boosting, XGBoost and LightGBM; selects on the supplied validation period; reports an untouched later temporal test; performs a separate four-merchant holdout diagnostic; evaluates future spend and conditional time-to-next-purchase; and benchmarks daily SKU demand against seasonal-naive and moving-average baselines. SKU forecasting is available to the synthetic-demo copilot. Propensity remains an offline candidate unless it clears the fixed AUC-gain and calibration gates. Churn is not scored because 60-day labels are absent from validation/test.

Current model cards are under `backend/models/dataset_propensity/` and `backend/models/sku_demand_forecast/`. **Both are synthetic-only and never production eligible.** The current propensity candidate fails the predeclared improvement gate, so the deterministic PULSE customer-ranking logic remains active. The SKU forecaster beats the temporal seasonal-naive baseline in this synthetic benchmark and is available only for clearly labelled demo guidance; verify real stock, sales and supplier lead times before any operational use.

The expanded demo-data copilot tools are read-only and exact-merchant-scoped. They expose aggregate sales, customer health, product performance, stock, SKU forecasts, support summaries, merchant profile/knowledge and simulated campaign-arm summaries. Synthetic dataset evidence is supplied only to authenticated synthetic merchants with an exact merchant-ID match; real merchants never receive it. Customer IDs, ticket IDs and raw support messages are not returned to the model.

See `docs/ML_EVALUATION.md` for current metrics and promotion decisions, `docs/DATASET_INSTALLATION_AND_QA.md` for provenance, repair/reconciliation and run instructions, and `docs/COPILOT.md` for the conversational integration. The older P1 evaluator remains available explicitly via `python -m app.cli evaluate-ml --legacy-p1`.
