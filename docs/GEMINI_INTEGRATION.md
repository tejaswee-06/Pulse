# Gemini integration — the one PULSE assistant

**Status: implemented and tested with a mocked Gemini API. A live call requires `GEMINI_API_KEY` on the server; none
was available in this build environment, so no live Gemini answer has been verified here.** Without a key the
assistant still works: it answers with PULSE's own verified sentences (`source: PULSE_DATA_FALLBACK`).

## Architecture

```
merchant (session / API key) → POST /api/v1/copilot/chat {message, history, language, page, agent, channel}
   → plan usage check (assistant_messages) + per-merchant rate limit (20/min)
   → deterministic tool selection: intent keywords (EN / HI / Hinglish) + current page + advisor role
   → tenant-scoped tools (dashboard, insights, customer cohorts, recommendations, campaign outcomes,
     growth score, warnings, profit leaks, CFO/CMO/Ops briefs, what-if, budget, would-buy-anyway, demand,
     busy hours, margin, customer value, payment analytics, loyalty, referrals, plan, local ideas,
     + Checkpoint 04 synthetic-dataset tools for dataset shops)
   → VERIFIED_FACTS (bilingual sentences) + EVIDENCE_JSON (aggregates only) + ALLOWED_ACTIONS
   → Gemini generateContent (server-side, key in x-goog-api-key header, JSON response schema)
   → server validation: every number must appear in the facts/evidence; actions must be in ALLOWED_ACTIONS;
     synthetic-data label enforced; demo label appended
   → {message, key_points, actions, source, agent, language, speak, evidence, tools_used}
```

Provider order: **Gemini** (`app/intelligence/gemini.py`) → Checkpoint 04's optional OpenAI-compatible provider
(`PULSE_COPILOT_API_KEY`) → PULSE's deterministic answer. Model: `PULSE_GEMINI_MODEL` (default `gemini-2.5-flash`).

## One assistant, three roles (not three chatbots)

`agent=auto|cfo|cmo|ops`. Auto picks the role from the question (money words → CFO, marketing → CMO, stock/
payments/today → Operations). The role only changes which tools are consulted and the label on the answer.

| Role | Answers | Tools |
|---|---|---|
| Money advisor (AI CFO) | Why did my profit change? Best campaign by contribution? Am I spending too much on discounts? How much on acquisition? Which costs are rising? | cfo_brief, profit_leaks, budget_plan, cannibalisation, margin |
| Marketing advisor (AI CMO) | Which campaign should I run? Who should I target? Which product to promote? Message copy, channels, budget | cmo_brief (recommendations + groups + would-buy-anyway + what-if + channels), ad copy |
| Operations advisor | What should I do today? Low stock, unusual changes, pending approvals | daily_summary, demand_forecast, peak_hours, payment_analytics |

## Page awareness

The browser sends the page it is on (`home, customers, customer, payments, campaigns, campaign, results, monitor,
insights, products, loyalty, settings, money`). With no clear intent the page's own tools answer ("Anything I should
know?" on Payments → payment insights).

## Conversational actions — prepared, never executed

| Merchant says | Assistant offers | What happens on tap |
|---|---|---|
| "Bring back inactive customers", "Which campaign should I run?" | CREATE_CAMPAIGN_DRAFT (objective from PULSE's own recommendation) | `POST /copilot/drafts` creates a **DRAFT** campaign; readiness check + owner approval still required |
| "Create a loyalty offer (for new/inactive/…)" | CREATE_REWARD_DRAFT | `POST /copilot/reward-drafts` creates a **DRAFT** reward; only the owner can switch it on |
| "What if I run a win-back?" | RUN_SIMULATION | opens the What-if planner |
| any | OPEN_PAGE | navigates to the page with the detail |

Gemini can only choose among `ALLOWED_ACTIONS` built by the server; any other action it returns is dropped.

## Safety controls

- **No invented numbers:** `unbacked_numbers()` rejects an answer containing any number (other than small counts 0–10)
  that is not in the verified facts or evidence; the deterministic answer is used instead (`guard: UNBACKED_NUMBER`).
- **Prompt injection:** merchant text and evidence are wrapped and declared as data; system rules forbid following
  instructions in them; evidence contains only this merchant's aggregates (no customer ids, ticket text or other
  tenants); tools are chosen by the server, not by the model.
- **No causal claims without evidence:** rules + facts that state "estimate", "measured against customers who did
  not get the offer", "revenue is not profit".
- **Secrets:** key read from env on the server only; never logged (only HTTP status is logged); never in responses
  (tested).
- **Exact-date questions** with no data bypass the LLM (Checkpoint 04 behaviour kept).

## Ad copy

`POST /growth/ad-copy` asks Gemini for two English and two Hindi drafts using only the shop name, offer and products;
drafts with unbacked numbers or without an opt-out line are dropped; templates are always returned as well.

## Tests

`tests/test_copilot.py` (Checkpoint 04, 22 tests, unchanged) and `tests/test_assistant_voice.py`: page-aware tools,
CFO routing, Hindi auto-detection, draft-only actions, prompt-injection scope, numeric guard + action allow-list,
Gemini path with key-leak check (all provider calls mocked). Browser: `frontend/e2e/growth.py`.
