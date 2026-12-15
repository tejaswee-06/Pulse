# Customer-linked statement imports

PULSE statement imports can now accept a combined payment + customer export.

## Required payment columns
- `provider_txn_id`
- `status`
- `txn_at`
- `amount` or `amount_paise`

## Customer linking
Include `customer_key` on each payment row to link purchases to a merchant-scoped customer.
If that key does not yet exist for the signed-in merchant, PULSE creates a pseudonymous
customer record in that merchant's tenant before importing the payment.

Optional customer columns:
- `customer_created_at`
- `consent_status` (`GRANTED`, `DENIED`, or `UNKNOWN`)
- `opt_out_status` (`OPTED_OUT` or `NOT_OPTED_OUT`)
- `customer_status` (`ACTIVE`, `INACTIVE`, or `DEACTIVATED`)
- `acquisition_channel`
- `is_synthetic`

If consent is omitted, it defaults to `UNKNOWN`. PULSE must not treat unknown consent as
permission to send marketing. Customer keys are scoped to the authenticated merchant;
the same key in another merchant account is a different customer.

The demo file `demo-data/NOREN_clothing_customers_and_payments_demo.csv` contains synthetic
clothing-store data: 40 pseudonymous customers and 120 payment rows, including repeat
purchases, failed/pending payments, and varied consent/opt-out states. It is test data,
not a real Paytm export or real customer consent record.

CSV imports remain batch imports, not live Paytm feeds.
