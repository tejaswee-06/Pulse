# Judge demo flow (about 6–8 minutes)

All data is **synthetic demo data**; campaign delivery and Paytm connections are **simulated** and labelled as such.
Start: backend with `PULSE_DEMO_MODE=1` and frontend running (see `SETUP_WINDOWS.md` / `README.md`), then open `http://localhost:5173/app`.
The steps below mirror what `frontend/e2e/routes.py` and `frontend/e2e/growth.py` exercise automatically.

1. **Landing (`/`)** — animated story; click **Open PULSE** → `/app` in the same tab. Point out: no dashboard on the landing page.
2. **Pick a demo shop** — choose **S2 (sales up, profit down)**. Bottom dock shows the separate pages.
3. **Home** — business health score, today's summary, what-to-do-today, early warning ("campaign did not pay off"). Open **Ask PULSE**.
4. **Monitor → Results (S2)** — verdict **CHANGE**: sales rose but contribution fell; the verdict comes from fixed rules, not from AI text.
5. **Insights** — profit-leak card detects the S2 campaign loss. **Products** — demand forecast table.
6. **Customers** — plain-language RFM groups, customer-value groups, loyalty tiles with reward liability.
7. **Campaigns** — marketing advisor, **what-if** (low / likely / high, labelled *estimate*), budget planner with reserve,
   the measured "would have bought anyway" figure from the holdout, English + Hindi drafts with opt-out line.
   Then **idea → check (READY) → owner approval → launch** (launch is `SIMULATED`; nothing is sent).
8. **Payments** — search by transaction/order; the integrations page shows **no live Paytm claim**.
9. **Settings** — Your plan (three plans, demo billing label), Loyalty & rewards (suggestion → draft → owner approval → active),
   Refer a merchant (unique code), Partner shops (joint offer, simulated acceptance), Expenses & profit.
10. **Assistant** — ask a Payments question (page-aware), ask in Hindi (answered in Hindi, same conversation), say
    "create a loyalty offer" (creates a *draft* that opens Loyalty for owner approval). Voice: speech-to-text → same chat → spoken reply;
    without ElevenLabs/Gemini keys the browser voice and deterministic fallbacks are used.
11. **Other shops** — S1 KEEP, S3 STOP (regulars buy anyway), S4 INCONCLUSIVE (data integrity failure), S5 KEEP, S6 CHANGE,
    S7 payment FAILED (never shown as success), S8 SUCCESS but UNMATCHED.

## Honest framing for judges
- No live Paytm/bank/UPI/POS or WhatsApp/SMS integration; trained ML models did not clear ship gates, deterministic ranking is active.
- Growth Score, Profit Leak, Early Warning, What-If, Budget Allocator and Lifetime Value map to feature IDs A1/A2/A3/B4/B5/D10;
  that mapping is **UNCONFIRMED** (original source not supplied; see `docs/TRACEABILITY_MATRIX.md`).
- Estimates (what-if, forecasts) are labelled as estimates; they are not causal lift claims.
