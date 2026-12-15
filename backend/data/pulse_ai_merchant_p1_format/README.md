# User dataset in P1 format (optional seed source)

This is the user-supplied `PULSE_AI_MERCHANT_DATASET` v1.0.0 converted to the P1 "processed" file layout,
exactly as it was installed in Checkpoint 04 (24,000 customers, 137,201 purchase-ledger rows, 12 synthetic
merchants). It is **not** the default seed: the default seed stays P1's own generator output, so P1's 84 tests
and the 4,200 / 15,910 seed counts are unchanged.

Use it only when you want the copilot's expanded-dataset tools (products, inventory, SKU forecast, support,
knowledge base) and the database to describe the *same* synthetic shops:

```
python -m app.cli seed --expanded-dataset
```

Do not combine it with the default P1 seed in one database: both use the ids MERCHANT_001..003.
