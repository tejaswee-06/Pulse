# Deployment

## Option A — Docker Compose (local integration or a single VM)

```bash
cp .env.example .env            # set POSTGRES_PASSWORD; PULSE_DEMO_MODE=1 for a demo box, 0 for real merchants
docker compose up -d --build db backend worker web
docker compose run --rm migrate # alembic upgrade head
docker compose run --rm seed    # optional: load P1 synthetic history
docker compose run --rm demo    # optional: build the 8 DEMO scenario shops (needs PULSE_DEMO_MODE=1)
# open http://localhost:8080
```

Services: `db` (PostgreSQL 16), `backend` (gunicorn + uvicorn worker, port 8000, internal), `worker` (Paytm reconcile every 10 min), `web` (nginx serving the built app on 8080 and proxying `/api` with SSE buffering off).

> The Dockerfiles were written and their commands verified, but images were not built in the delivery environment (no Docker daemon). Build them once before relying on them.

## Option B — without Docker

### macOS / Linux
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt -r PULSE-P1-DATA-ENGINEERING/requirements.txt gunicorn
cd backend && cp .env.example .env      # set DATABASE_URL=postgresql+psycopg://..., FRONTEND_URL, PULSE_ADMIN_TOKEN
alembic upgrade head
python -m app.cli seed                  # optional
PULSE_DEMO_MODE=1 python -m app.cli demo-reset   # optional demo shops
gunicorn "app.main:app_factory()" -k uvicorn.workers.UvicornWorker -w 1 -b 0.0.0.0:8000

cd ../frontend && npm ci && npm run build   # output: frontend/dist (static; serve behind the same origin as /api)
```

### Windows PowerShell
```powershell
py -3.12 -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt -r PULSE-P1-DATA-ENGINEERING\requirements.txt
cd backend; Copy-Item .env.example .env   # edit values
alembic upgrade head
python -m app.cli seed
$env:PULSE_DEMO_MODE="1"; python -m app.cli demo-reset
uvicorn app.main:app_factory --factory --host 0.0.0.0 --port 8000   # gunicorn is not available on Windows
cd ..\frontend; npm ci; npm run build
```

## Production requirements

- **HTTPS** at the edge (load balancer / ingress). Paytm webhooks need public port 443.
- **One backend worker** until SSE + rate limiting move to Redis (`docs/KNOWN_LIMITATIONS.md` #11). Scale vertically meanwhile.
- **Run migrations explicitly** (`alembic upgrade head`) on deploy; the app never alters the schema on start.
- **Secrets** (`PAYTM_MERCHANT_KEY`, `PULSE_ADMIN_TOKEN`, DB password) from a secret manager, not files.
- **`PULSE_DEMO_MODE=0`** on any deployment that serves real merchants, unless the demo has its own database.
- **Health check:** `GET /health`. Public config: `GET /api/v1/config/public`.
- **Scheduled jobs:** `python -m app.cli reconcile` every 5–15 min; `python -m app.cli refresh-summaries` daily.
- **Frontend env (build time):** `VITE_API_URL` (empty = same origin, recommended), `VITE_SUGGESTED_UPI_VPA` (optional).

## Environment variables

| Variable | Where | Purpose |
|---|---|---|
| `DATABASE_URL` | backend | `postgresql+psycopg://user:pass@host:5432/db` (SQLite for local dev) |
| `FRONTEND_URL`, `PULSE_CORS_ORIGINS` | backend | Allowed browser origins |
| `PULSE_ADMIN_TOKEN` | backend | Enables `/api/v1/admin/*` (empty disables) |
| `PULSE_DEMO_MODE` | backend | `1` enables demo endpoints (synthetic merchants only) |
| `PULSE_P1_DIR` | backend | Path to `PULSE-P1-DATA-ENGINEERING` (Docker sets it) |
| `PAYTM_ENV`, `PAYTM_MID`, `PAYTM_MERCHANT_KEY`, `PAYTM_WEBSITE_NAME` | backend | Paytm PG |
| `PAYTM_CALLBACK_URL`, `PAYTM_PAYMENT_WEBHOOK_URL`, `PAYTM_REFUND_WEBHOOK_URL` | backend | Public HTTPS URLs registered with Paytm |
| `PAYTM_CLIENT_ID`, `PAYTM_DQR_BASE_URL`, `PAYTM_POS_BASE_URL` | backend | DQR / ECR (when entitled) |
| `PAYTM_PULSE_MERCHANT_ID` | backend | PULSE merchant that owns the configured MID |
| `PULSE_RECONCILE_INTERVAL_SECONDS` | backend | In-process reconcile loop (0 = use cron/worker) |
| `VITE_API_URL`, `VITE_SUGGESTED_UPI_VPA` | frontend build | API origin; optional UPI suggestion |

## Verifying a deployment

```bash
cd backend
DATABASE_URL=postgresql+psycopg://... ./scripts/verify_postgres_url.sh   # disposable DB only: it downgrades to base
```
