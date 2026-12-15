# Security report

This report covers the security of the whole build: the existing V6 controls (unchanged, still tested) plus the new
growth, assistant, voice, billing, referral, loyalty and internal surfaces. `SECURITY_CHECKLIST.md` remains the
launch checklist.

PULSE holds no PCI DSS, RBI, DPDP or ISO certification and makes no compliance claim.

## Secrets handling in this build

- **Environment files were never opened.** No `.env` or other environment or credential file was opened, read,
  printed, copied or modified while building this. The `.env.example` files from the original upload are carried
  over unchanged.
- **Variable names come from source code.** Required variable names were taken from `backend/app/config.py`,
  `docker-compose.yml` and `frontend/src/**` (see `ENVIRONMENT_VARIABLES.md`).
- **Ignored by git.** `.gitignore` covers `.env`, `.env.*` (with `!.env.example`) and `*.local`. The delivery ZIP is
  built without any `.env` file.
- **Keys stay on the server.**
  - Gemini, ElevenLabs, Paytm and the internal token are read from the server environment only.
  - The browser has no provider key. Voice goes through `/api/v1/voice/*`, and a test checks the frontend never
    sends a provider key.
  - Provider errors log only the HTTP status. Tests check that keys never appear in responses.

## V6 Appendix D.10 — Secure API configuration and validation

| D.10 control | Status | Evidence |
|---|---|---|
| HTTPS / TLS | 🟡 deployment | nginx and compose are ready; TLS terminates at the ingress (not configured here). No secrets or personal data in URLs (SSE uses a 120 s signed token) |
| Authentication on routes | ✅ | every growth, loyalty, plan, referral, network, copilot and voice route depends on `current_principal`. Internal routes need the internal token. Demo routes are gated by `PULSE_DEMO_MODE` (`test_auth_roles_rate_limit_and_demo_guards`, `test_internal_views_are_separate_from_merchant_sessions`, `test_internal_demo_session_is_off_without_demo_mode`) |
| Object-level permission (IDOR) | ✅ | the merchant always comes from the credential. Foreign ids return 404 (`test_cross_merchant_access_is_denied`, `test_growth_data_is_tenant_scoped`, `test_loyalty_customer_profile_is_tenant_scoped`, offer status by another shop → 404, `test_prompt_injection_in_message_cannot_reach_other_tenant`). OWNER-only plan, expense and approval actions (`test_viewer_role_cannot_change_plan_or_expenses`) |
| Input validation | ✅ | Pydantic schemas with `extra=forbid` and ranges/enums. Examples: referral code `^[A-Za-z0-9]{4,16}$`, language `en/hi/hinglish`, offer values (percent 1–50, bonus 1–5,000), plan enum, month `YYYY-MM` |
| CORS / browser security | ✅ | allow-list `FRONTEND_URL` + `PULSE_CORS_ORIGINS`. Bearer tokens, no cookies (no CSRF surface). Security headers on the API and nginx |
| Rate and size limits | ✅ / 🟡 | login and registration 10 per 5 min; assistant 20/min per merchant; voice 30/min per merchant; plan monthly quotas (429). Uploads: statements capped, audio 4 MB plus MIME check, TTS text 900 chars. The limiters are in-process (🟡 move to Redis for multiple workers). There is no global per-IP API limiter |
| Database safety | ✅ | SQLAlchemy ORM / bound parameters only. No string-built SQL in new code |
| Error handling | ✅ / 🟡 | safe messages and structured `{code, message}` details for plan and reward errors. No stack traces or secrets in responses. Request IDs are **not** implemented (🟡) |
| Secrets and dependencies | ✅ / ❌ | env-only secrets, references only in the database. Rotation, KMS and dependency scanning are not done (❌) |
| API documentation | ✅ (new) | `/docs`, `/redoc` and `/openapi.json` are **off by default when `FRONTEND_URL` is not localhost**. Override with `PULSE_API_DOCS=1/0` (`test_interactive_api_docs_are_off_for_deployed_frontends`). A static `docs/openapi.json` ships for reviewers |

## V6 D.13 acceptance checklist — evidence

| Check | Evidence |
|---|---|
| Unauthenticated access blocked | auth tests; every new route returns 401 without a credential |
| Expired or revoked sessions rejected, logout invalidates | `test_auth_roles_rate_limit_and_demo_guards` |
| A read-only user cannot approve, execute or change limits | `test_auth_roles_rate_limit_and_demo_guards`, `test_viewer_role_cannot_change_plan_or_expenses` |
| No cross-merchant access via id, URL or body | the IDOR evidence listed above |
| Sensitive events audited | `audit_log` rows for approvals, plan changes, reward activation, redemption, referral approval and expense changes |
| Changing an approved configuration invalidates the approval | `test_approval_requires_owner_confirmation_and_unchanged_config` |
| Total, daily and per-customer limits; stop-loss | V6 preflight and monitor tests (unchanged); `test_out_of_stock_and_low_budget_block_preflight` |
| Repeated execute creates no duplicate | V6 idempotent dispatch tests; idempotent reward ledger and redemption tests |
| Opted-out or ineligible customers excluded | V6 eligibility (P1 consent and eligibility) tests, unchanged |
| Contamination or exposure mismatch flagged | `test_s4_integrity_failure_is_inconclusive_grade_f` |
| Underpowered evidence cannot KEEP | S4/S6 demo verdicts reproduce (INCONCLUSIVE / CHANGE) on SQLite and PostgreSQL |
| No passwords, tokens, names or phones in responses or logs | `test_payload_minimisation_and_no_secrets_in_logs_or_responses`, `test_chat_uses_gemini_when_configured_and_never_leaks_the_key`, `test_elevenlabs_tts_proxy_returns_audio_and_hides_key`. Assistant evidence holds aggregates only |
| Invalid fields, ranges, enums and oversized uploads rejected | Pydantic tests; offer validation 422; audio type rejected |
| CORS, HTTPS, secrets, errors, API docs checked | the D.10 table above |
| Simulated connectors labelled, no live Paytm/Pi claim | `test_capability_map_claims_no_live_paytm_integration`; e2e "no live Paytm claim"; synthetic labels on geo, prospects and demo partners |

## New-surface threat notes

| Threat | Control |
|---|---|
| The LLM invents numbers or advice | numeric guard against verified facts and evidence; deterministic fallback; facts carry "estimate" and "revenue is not profit" wording |
| The LLM triggers actions | action allow-list. Actions only create DRAFTs; owner approval and the readiness check are still required |
| Prompt injection via the message or data | data is wrapped and declared as non-instructions; the server chooses the tools; evidence is tenant-scoped aggregates only |
| Reward abuse (double earn, refund-then-redeem, replay) | unique ledger keys, proportional reversal, idempotency keys, refund-abuse review, per-customer offer limit |
| Referral fraud | self-referral, fingerprint and duplicate-referred checks; only verified non-synthetic payments count; owner approval required |
| Plan bypass from the browser | `require_feature` on the server; assistant tools filtered by plan |
| Internal geo/sales data leaking to merchants | separate router, internal token or a demo-only signed token (HMAC, 2 h expiry). Merchant credentials are rejected |
| Voice abuse or cost | auth, plan gate, rate limit, character quota, upload size and type limits |

## Not done (before production)

MFA and password reset · central secret manager, KMS and key rotation · request IDs and a log-redaction test · a
shared (Redis) rate limiter · WAF and bot protection · dependency, SAST and DAST scans · backups and restore · DPDP
retention and deletion workflows · independent penetration test · real billing provider · authorised Paytm APIs.
