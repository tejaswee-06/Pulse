"""PULSE growth layer: deterministic merchant intelligence built on the existing ledger, P1 features and
campaign assurance engine.

Rules shared by every module here:
- Numbers come from verified records (server-verified payments, PAID invoices, P1 features, stored campaign
  evaluations). Nothing is estimated silently: every estimate says it is one and lists its assumptions.
- Revenue is not profit. Contribution/profit is only computed when product costs (COGS) or entered expenses exist.
- Propensity ("likely to buy") is never presented as campaign uplift. Only a valid holdout comparison is causal
  evidence, and only the assurance engine produces it.
- Every function takes an already-authenticated merchant_id; callers never pass another tenant's id.
"""
