# Security checklist

Status key: ✅ implemented and tested · 🟡 implemented, needs production hardening · ❌ not done (required before launch)

## Data never stored
- ✅ UPI PIN, OTP, bank passwords, card PAN/CVV — no fields exist; payloads are minimised (payer email/mobile/VPA dropped)
- ✅ Merchant secret keys — DB stores references (`env:NAME`) only; keys never sent to the browser
- ✅ Passwords — scrypt (n=2^14, r=8, p=1, 16-byte salt); session tokens and API keys stored as SHA-256 hashes
- ✅ No `.env` committed (`.gitignore`); example files contain names only

## Authentication and authorisation
- ✅ Sessions (12 h expiry, revocable on logout), API keys for integrations
- ✅ Roles OWNER / STAFF / VIEWER; approval, launch and settings are OWNER-only
- ✅ Tenant isolation: merchant derived from credential; cross-tenant ids → 404 (tested for campaigns, results, monitor, explain, preflight, demo advance, customers, payments)
- ✅ SSE uses a 120 s signed stream token, never the API key in a URL
- 🟡 Login/registration rate limit is in-process (10 per 5 min per IP+email) → move to Redis for multi-worker
- ❌ MFA for owners; password reset flow; account lockout notifications

## Payments
- ✅ Paytm checksum verification on webhooks/callbacks; replay/duplicate protection; amount/MID/order/currency checks
- ✅ Browser callbacks never mark success (tested)
- ✅ Signed HMAC bridge with exact-raw-body signature
- ✅ Demo simulator gated by `PULSE_DEMO_MODE` and refused for non-demo merchants
- ❌ Create-order idempotency key header

## Web
- ✅ CORS restricted to `FRONTEND_URL` + `PULSE_CORS_ORIGINS`
- ✅ Security headers on API (nosniff, frame DENY, no-referrer, no-store) and on nginx (CSP allowing only self + Paytm checkout hosts)
- ✅ Pydantic validation with `extra=forbid` on all new inputs; safe error messages in the UI
- ✅ Bearer tokens (not cookies) → no CSRF surface for the API; session token kept in sessionStorage (cleared on tab close / 401)
- 🟡 HTTPS: terminate TLS at the load balancer / ingress (not configured here)
- ❌ Web application firewall / bot protection

## Operations
- ✅ Audit log of account, settings and campaign lifecycle actions
- 🟡 Structured access logs (gunicorn); application log redaction relies on never logging secrets/payloads — add a redaction filter test
- ❌ Central secret manager / KMS, key rotation
- ❌ Backups + tested restore; retention and deletion workflows (DPDP Act 2023 obligations to be reviewed with counsel)
- ❌ Monitoring / alerting / SIEM; incident runbook with Paytm
- ❌ Independent security review and penetration test

PULSE holds no certifications (no PCI DSS, RBI, DPDP or ISO claims). Applicable Indian privacy, payment and cybersecurity obligations must be reviewed with qualified professionals before commercial launch.
