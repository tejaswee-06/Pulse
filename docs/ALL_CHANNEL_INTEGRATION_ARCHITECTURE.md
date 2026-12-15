# PULSE All-Channel Payments, Sales and Campaign Intelligence

**Scope:** backend and data platform only. No frontend or ML model is included.

## 1. System goal

PULSE should maintain one merchant-scoped ledger across the payment sources that a merchant has explicitly authorised:

1. Paytm Payment Gateway checkout initiated by PULSE.
2. Paytm Dynamic QR created for an invoice.
3. Paytm POS/ECR terminal requests initiated by PULSE.
4. Static QR / UPI / card / POS transactions delivered through a merchant's acquiring bank, PSP, POS provider, or authorised middleware feed.
5. Provider settlement/transaction CSV reports imported as batch history.
6. Invoice/product sales events from the merchant's POS/billing system.

The unified ledger stores source, provider, channel, provider transaction reference, verification level, freshness, terminal/outlet, amount in paise, invoice reference and an optional verified customer mapping. A payment is not a product sale: item-level sales are stored separately in `sales_order` and `sales_order_item`.

## 2. Channel support matrix

| Channel | Code path in this package | How data is received | Important boundary |
|---|---|---|---|
| Paytm PG checkout | Implemented | Initiate Transaction + payment/refund webhooks + Transaction Status API | Captures checkouts created through this PULSE integration only. |
| Paytm Dynamic QR | Implemented | Create QR API + server-side Transaction Status API verification | Merchant needs Paytm DQR entitlement, MID, terminal/POS ID, client ID and merchant key. Existing static QR is not converted into a feed. |
| Paytm POS/ECR | Implemented | Sale request to terminal + Status Enquiry API | An ECR `A` response is only accepted by the terminal; PULSE waits for status `S` and validates MID/TID/merchant transaction ID/amount. Existing terminal sales not started by PULSE need a POS/acquirer feed or report. |
| Other UPI/QR/acquirer feeds | Adapter contract + signed HMAC bridge | Provider-specific webhook/middleware connector | This route is a canonical bridge contract, not a universal bank/UPI webhook. Implement each provider's own signature and field mapping. |
| Other POS/card providers | Adapter contract + signed HMAC bridge | Provider API/webhook/middleware | Provider credentials and integration approval required. No raw PAN/CVV is collected. |
| Static QR / historical merchant activity | Implemented CSV report importer | Merchant/provider-authorised CSV report | Batch data; not real-time. Canonical CSV headers are required; provider exports may need field mapping. |
| Products and invoices | Implemented sales API | Merchant POS/billing API or integration sends invoice line items | Product analytics cannot be derived from a payment amount or a payer QR screenshot. |

## 3. Canonical ledger and data model

- `provider_connection`: one record per merchant + provider + channel + account/terminal. It stores a secret reference such as `env:PAYTM_DQR_KEY`, never the key value.
- `provider_event`: deduplicated provider event ID, signature result, processing state and an allowlisted payload. Payer VPA/mobile/name is not persisted.
- `payment_transaction`: one normalized payment/attempt with provider, provider transaction ID, source channel, verification level, freshness, terminal/outlet, status, refunds and reversals.
- `sales_order`: a merchant invoice/order with customer, campaign/experiment/assignment, subtotal, discount, tax, total and invoice status.
- `sales_order_item`: SKU, product name snapshot, quantity, returns, unit price, discount, tax and optional cost of goods sold (COGS).
- `order_payment_allocation`: maps multiple tender transactions to one invoice. This supports split tender, e.g. ₹300 UPI + ₹700 card against a ₹1,000 bill.
- `product`, `inventory_snapshot`, `statement_import_batch`, and `reconciliation_issue` support catalog, stock, imports and exception review.

### Source and trust labels

Typical values:

- `verification_level`: `PROVIDER_VERIFIED`, `POS_STATUS_VERIFIED`, `PROVIDER_WEBHOOK`, `AUTHORITATIVE_REPORT`, `PENDING_PROVIDER`.
- `data_freshness`: `REAL_TIME`, `NEAR_REAL_TIME`, `BATCH`.
- Sources include `PAYTM_LIVE`, `PROVIDER_WEBHOOK`, `STATEMENT_IMPORT`, and `P1_HISTORY`.

`SUCCESS` means verified according to the relevant provider contract. A merchant-uploaded screenshot or unverified browser callback is never sufficient. Guest/unmatched transactions remain `customer_key = NULL`; PULSE must not invent identities.

## 4. Customer lifecycle and campaign measurement

For a campaign period, PULSE compares the customer's *pre-campaign* purchase history using P1's own segment rules:

- `NEW_TO_OBSERVED_HISTORY`: no earlier qualifying merchant purchase in PULSE's available history. This does not prove the customer has never bought from the shop before the data history began.
- `REGULAR_CUSTOMER`: P1 identifies the customer as `REGULAR` before the campaign.
- `OCCASIONAL_CUSTOMER`: P1 identifies the customer as `OCCASIONAL` before the campaign.
- `REACTIVATED`: P1 identifies the customer as `LAPSED` before campaign start and a qualifying purchase is observed in the experiment window.
- `GUEST_UNMATCHED`: payment/invoice cannot be safely linked to a customer.

The customer-cohort endpoint separates `TREATMENT` and `HOLDOUT` arms. An order from a holdout customer is included in the experiment-window analysis even when the invoice has no `campaign_id`. This prevents holdout sales from silently disappearing. Campaign-period purchases by regular customers are *not* automatically attributed to the campaign; compare treatment to holdout before describing incremental impact.

## 5. Product intelligence

Product reports are based on invoice line items, not payment totals.

The campaign product-impact endpoint returns baseline units/day, campaign units/day, descriptive change, campaign net revenue, contribution when COGS is available, treatment/holdout customer counts, holdout-adjusted unit lift when the minimum sample size is met, stock and a cautious recommendation.

The product demand-outlook endpoint separates non-campaign (normal-day) sales from campaign-tagged sales and provides a simple historical normal-demand run-rate estimate. It is **not ML, not a causal result and not a guaranteed sales forecast**. Inventory recommendations are only as reliable as the uploaded sales history and stock snapshots.

Always keep SKU, line-level discounts, returns and COGS current. If the POS does not provide COGS, PULSE cannot claim contribution/profitability.

## 6. Provider configuration

Create a provider connection through the admin route `POST /api/v1/admin/provider-connections` with `X-Admin-Token`. Example for an acquiring bank webhook:

```json
{
  "merchant_id": "MERCHANT_001",
  "provider": "BANK_ACQUIRER",
  "channel": "UPI_ACQUIRER",
  "connection_name": "Merchant UPI feed",
  "external_account_id": "ACQUIRER_MID_123",
  "environment": "production",
  "access_mode": "WEBHOOK",
  "secret_reference": "env:BANK_ACQUIRER_WEBHOOK_SECRET",
  "authorisation_ref": "BANK_APPROVAL_OR_MANDATE_REFERENCE",
  "status": "ACTIVE"
}
```

Only activate a connection after the merchant has signed/approved the data access arrangement and the provider has enabled the relevant API/webhook/report. The HMAC bridge expects `X-Pulse-Signature: <hex HMAC-SHA256 of exact raw request body>`; a provider adapter/middleware must verify the provider's *real* signature before translating the event into the canonical event shape. Do not configure a provider's webhook to use this HMAC format unless the provider explicitly supports it.

For multiple terminals/accounts, each connection has its own ID. Dynamic QR and POS create routes accept `provider_connection_id` where multiple merchant terminals are configured.

## 7. Statement import CSV template

`POST /api/v1/connectors/{connection_id}/statements` accepts UTF-8 CSV up to 10 MB. Headers:

```csv
provider_txn_id,status,txn_at,amount_paise,currency,payment_mode,bank_txn_id,external_order_ref,customer_key,terminal_id,outlet_id
BANKTXN001,SUCCESS,2026-11-28T12:00:00+05:30,12500,INR,UPI,RRN001,INV-1001,,TERM-01,OUTLET-01
```

Required: `provider_txn_id`, `status`, `txn_at`, and one of `amount_paise` or `amount`. Status supports `SUCCESS/PAID/TXN_SUCCESS`, `FAILED/TXN_FAILURE`, `PENDING`, or `UNKNOWN`. `amount` is rupees with at most two decimals; `amount_paise` is integer paise. `external_order_ref` is preferred to link a payment to a previously ingested invoice. `customer_key` must already exist for that merchant; cross-merchant and unknown keys are rejected. Exact file hashes are idempotent; individual bad rows are quarantined without rolling back valid rows.

A provider's export headers are not assumed to match this canonical template. Map the bank/Paytm/POS export into these fields first; a provider-specific CSV parser should only be added after an authorised sample export is available.

## 8. API route map

Merchant routes require `X-Pulse-Api-Key`:

- `POST /api/v1/payments/create-order`, `GET /api/v1/payments`, `POST /api/v1/payments/orders/{order_id}/verify` — Paytm PG.
- `POST /api/v1/payments/dynamic-qr`, `POST /api/v1/payments/dynamic-qr/{order_id}/verify` — Paytm DQR.
- `POST /api/v1/payments/paytm-pos/initiate`, `POST /api/v1/payments/paytm-pos/{order_id}/verify` — Paytm ECR.
- `POST /api/v1/payments/stream-token`, `GET /api/v1/payments/stream?stream_token=...` — short-lived SSE auth (2-minute token; never put permanent API key in URL).
- `GET /api/v1/connectors`, `POST /api/v1/connectors/{id}/statements` — merchant connections and batch transaction reports.
- `POST /api/v1/webhooks/connections/{id}` — signed canonical bridge for a merchant-authorised middleware/provider adapter.
- `POST /api/v1/sales/orders`, `GET /api/v1/sales/orders`, `GET /api/v1/sales/orders/{id}` — invoice/item ingestion and query.
- `GET /api/v1/products`, `POST /api/v1/inventory/snapshots`, `GET /api/v1/products/demand-outlook` — catalogue, stock and descriptive run-rate.
- `GET /api/v1/campaigns/{id}/customer-cohorts`, `GET /api/v1/campaigns/{id}/product-impact` — customer and product campaign analysis.

Admin routes require `X-Admin-Token`, including provider-connection registration.

## 9. Activation and production checklist

1. Create/approve the merchant's Paytm PG, DQR and/or ECR products separately. Obtain the proper staging/production MID, merchant key, client ID (DQR), channel ID (ECR), terminal/TID and account-specific endpoints.
2. Obtain explicit written permission/mandate for bank/acquirer statements or live feeds. There is no generic public API for PULSE to read all UPI payments made to a merchant's static QR or VPA.
3. Have every provider identify webhook signature method, retry/idempotency fields, refund/reversal event fields, report export columns and settlement semantics. Implement a provider-specific adapter; never assume one provider's fields apply to another.
4. Publish the PULSE API over public HTTPS, register provider callbacks/webhooks, and test against real staging/live test credentials.
5. Confirm with the merchant's POS provider that invoice item lines, discounts, returns, taxes and COGS can be exported. Payment-only APIs do not expose the basket.
6. Reconcile provider transaction totals to settlement/merchant reports. Keep statement-import records visibly marked `BATCH`.
7. Before production, add operational controls such as rate limits, request idempotency for create operations, SIEM/alerting, secrets manager/KMS, retention/deletion, pentesting, backup/restore, multi-worker SSE via Redis or PostgreSQL LISTEN/NOTIFY, monitoring and provider incident procedures.

PULSE is a merchant analytics/technology layer in this design. It must not hold, pool or settle merchant funds. Provider permissions, licences and legal review remain the merchant/operator's responsibility.
