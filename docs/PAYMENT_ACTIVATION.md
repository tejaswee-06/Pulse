# Payment activation — what is real, what is simulated, what is still needed

## Status today

| Capability | Code | Tested with | Live? |
|---|---|---|---|
| Paytm PG checkout (create order → JS Checkout → server status check) | yes | fake Paytm server that signs like the real one | **No** — needs credentials |
| Paytm payment / refund webhooks, callback (checksum verified) | yes | signed test payloads | **No** |
| Paytm Dynamic QR | yes | mocked client | **No** — needs DQR entitlement |
| Paytm POS / ECR | yes | mocked client | **No** — needs ECR entitlement, TID |
| Authorised acquirer / PSP feed (HMAC bridge) | yes (canonical bridge) | signed test events | **No** — needs a provider adapter |
| Statement CSV import (BATCH) | yes | test files | Works with any authorised export mapped to the canonical columns |
| Demo simulator | yes | tests + browser | Simulated only, labelled `SYNTHETIC` / `SIMULATED_PROVIDER` |
| Static UPI ID `9321629165@ptyes` | stored as a merchant setting, shown as a QR | tests | **Display only. Not a feed.** |

No real Paytm, bank, UPI or POS connection has been made from this environment.

## About the supplied UPI ID

The UPI ID from the supplied QR (`9321629165@ptyes`, account name shown on the QR) is treated as a **configurable merchant payment destination**:

- Set it in **Settings → UPI ID** (or offer it as a suggestion with `VITE_SUGGESTED_UPI_VPA` in `frontend/.env`). It is never hard-coded into payment logic.
- PULSE renders a `upi://pay` QR from it so customers can pay. **PULSE cannot see those payments.** There is no public API that lets a third party read payments made to a static UPI ID. To bring them into PULSE, the account owner must obtain an authorised transaction feed, API, webhook or downloadable statement from the bank/PSP behind `@ptyes`, then:
  1. register a provider connection (`POST /api/v1/admin/provider-connections`, channel `STATIC_QR`, access mode `REPORT_IMPORT` or `WEBHOOK`), and
  2. import statements (`POST /api/v1/connectors/{id}/statements`, shown as `BATCH`) or deliver verified events through a provider-specific adapter.
- `upi_destination_verified` stays `false` until ownership is confirmed out of band. Confirm the account owner consents before using the ID for a real merchant.
- A QR scan, screenshot or customer saying "paid" never marks a payment successful.

## Paytm PG activation checklist

1. Paytm business account for the merchant; PG product approved. Obtain **staging** MID and Merchant Key (`WEBSTAGING`).
2. Backend env: `PAYTM_ENV=staging`, `PAYTM_MID`, `PAYTM_MERCHANT_KEY` (server only, secret manager in production), `PAYTM_WEBSITE_NAME`, `PAYTM_PULSE_MERCHANT_ID` (which PULSE merchant owns this MID).
3. Publish the backend on **public HTTPS (443)**. Set and register in the Paytm dashboard:
   - callback `https://<host>/api/v1/payments/paytm/callback`
   - payment webhook `https://<host>/api/v1/webhooks/paytm/payment-status`
   - refund webhook `https://<host>/api/v1/webhooks/paytm/refund-status`
4. `python -m app.cli seed` (binds the MID to the merchant) or create the connection via admin API.
5. Run a staging payment from **Payments → Pay with Paytm**. Confirm: order shows *Pending verification* until the server status check returns `TXN_SUCCESS`; amount/MID/order match; webhook replays do not double count; a forced failure shows *Failed*.
6. Run `python -m app.cli reconcile` on a schedule (compose `worker` does every 10 min).
7. Confirm refund-notification field names against Paytm's current refund webhook sample (the parser is tolerant but was built from documentation, not a live sample).
8. Only after a full staging pass: production MID/key/hosts, `PAYTM_ENV=production`. The UI then labels payments `LIVE`.

## Dynamic QR / POS-ECR

Separate Paytm entitlements. DQR needs MID, terminal/POS ID, client ID, merchant key and the production DQR host Paytm assigns. ECR needs TID, channel ID and host. An ECR `A` (accepted) response is not a payment; only status `S` with matching MID/TID/order/amount is.

## Multi-merchant

Each merchant must connect its own provider account. Operating PULSE as a platform for many merchants on one Paytm account requires Paytm's platform / sub-merchant approval. PULSE never holds, pools or settles funds and does not claim any Paytm partnership or endorsement.
