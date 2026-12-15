# Environment variables (names only)

Derived from `backend/app/config.py`, `docker-compose.yml`, `PULSE-P1-DATA-ENGINEERING/src/pulse_p1/settings.py`,
`frontend/vite.config.js`, `frontend/src` and `frontend/e2e`. **No values are recorded here.** Copy the relevant
`.env.example` template to `.env` locally and fill values on your own machine; never commit `.env`.
"Secret" = treat as a credential (server-side only, never in the browser bundle).

## Backend core
| Name | Secret | Default (non-secret) | Purpose |
|---|---|---|---|
| `DATABASE_URL` | if it embeds a password | `sqlite:///./pulse_dev.db` | SQLAlchemy URL (SQLite for dev, PostgreSQL in compose) |
| `FRONTEND_URL` | no | `http://localhost:3000` | Allowed origin; also decides whether API docs are on by default |
| `PULSE_DEMO_MODE` | no | off | `1`/`true`/`yes` enables demo shops and `/api/v1/demo/*` |
| `PULSE_CORS_ORIGINS` | no | empty | Comma-separated extra origins |
| `PULSE_API_DOCS` | no | on only for a localhost `FRONTEND_URL` | `1`/`0` forces `/docs` on or off |
| `PULSE_ADMIN_TOKEN` | **yes** | empty | Guards `/api/v1/admin/*` (`X-Admin-Token`) |
| `PULSE_INTERNAL_TOKEN` | **yes** | empty | Guards the internal/field-sales routes (`X-Pulse-Internal-Token`) |
| `PULSE_P1_DIR` | no | `PULSE-P1-DATA-ENGINEERING/` | Location of the P1 project |
| `PULSE_MIN_ORDER_PAISE`, `PULSE_MAX_ORDER_PAISE` | no | 100 / 20000000 | Order amount limits |
| `PULSE_RECONCILE_INTERVAL_SECONDS` | no | 0 (off) | Background reconcile interval |

## Paytm (all optional; without them PULSE uses fakes/simulation and shows no live claim)
`PAYTM_ENV` (`staging`/`production`), `PAYTM_MID`, `PAYTM_MERCHANT_KEY` (**secret**), `PAYTM_WEBSITE_NAME`, `PAYTM_CLIENT_ID`,
`PAYTM_DQR_BASE_URL`, `PAYTM_POS_BASE_URL`, `PAYTM_CALLBACK_URL`, `PAYTM_PAYMENT_WEBHOOK_URL`, `PAYTM_REFUND_WEBHOOK_URL`,
`PAYTM_PULSE_MERCHANT_ID`.

## Gemini / assistant (server-side only)
| Name | Secret | Purpose |
|---|---|---|
| `GEMINI_API_KEY` (alias `GOOGLE_API_KEY`) | **yes** | Grounded assistant answers. Without it, deterministic fallback answers are used. |
| `PULSE_GEMINI_MODEL` (alias `GEMINI_MODEL`), `PULSE_GEMINI_BASE_URL`, `PULSE_GEMINI_TIMEOUT_SECONDS` | no | Model / endpoint / timeout |
| `PULSE_COPILOT_API_KEY` | **yes** | Optional OpenAI-compatible copilot provider |
| `PULSE_COPILOT_BASE_URL`, `PULSE_COPILOT_MODEL`, `PULSE_COPILOT_TIMEOUT_SECONDS` | no | Its endpoint / model / timeout |

## ElevenLabs voice (server-side only)
`ELEVENLABS_API_KEY` (alias `XI_API_KEY`, **secret**), `ELEVENLABS_VOICE_ID_EN`, `ELEVENLABS_VOICE_ID_HI` (shared fallback
`ELEVENLABS_VOICE_ID`), `ELEVENLABS_MODEL_ID`, `ELEVENLABS_STT_MODEL_ID`, `ELEVENLABS_BASE_URL`, `ELEVENLABS_TIMEOUT_SECONDS`,
`PULSE_VOICE_MAX_CHARS`. Without the key the browser's own speech engine is used.

## P1 data engineering (optional overrides)
`PULSE_SEED`, `PULSE_START_DATE`, `PULSE_CUSTOMERS_PER_MERCHANT`, `PULSE_DATA_DIR`.

## Docker Compose
`POSTGRES_PASSWORD` (**secret**, compose has a dev default), plus the Gemini/ElevenLabs/Paytm/admin/internal names above passed through.

## Frontend (build-time, public by design)
| Name | Purpose |
|---|---|
| `VITE_API_URL` | Backend base URL; empty = same origin (`/api` proxied) |
| `VITE_SUGGESTED_UPI_VPA` | Display-only suggested UPI ID in Settings |
| `PULSE_API_PROXY` | Dev/preview proxy target (default `http://localhost:8000`) |

Anything prefixed `VITE_` is shipped to the browser. Never put a secret in a `VITE_` variable.

## Test tooling
`PULSE_URL` (E2E base URL, default `http://localhost:4173`), `SHOTS_DIR` (screenshot folder), `CHROME_PATH` (Chrome binary for Playwright).
