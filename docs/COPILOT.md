# PULSE Copilot

## Overview

The merchant copilot is integrated at `/app/copilot` and uses the authenticated merchant context. The backend provides:

- `POST /api/v1/copilot/chat` — read-only grounded conversation.
- `POST /api/v1/copilot/drafts` — creates a **DRAFT** using the existing PULSE recommendation service and campaign lifecycle. It does not preflight, approve, launch, or dispatch.

The chat data-tool layer selects and executes deterministic PULSE tools (business snapshot, insights, customer-segment aggregates, growth recommendations, stored campaign outcomes). Customer-level pseudonymous rows are removed from the copilot context. All database queries are merchant-scoped through the authenticated principal.

## Optional LLM provider

The copilot works without a key by returning a deterministic English, Hindi, or Hinglish data summary. To enable an OpenAI-compatible chat-completions endpoint, configure these **backend** environment variables:

```env
PULSE_COPILOT_API_KEY=your-server-side-key
PULSE_COPILOT_BASE_URL=https://api.openai.com/v1
PULSE_COPILOT_MODEL=gpt-4o-mini
PULSE_COPILOT_TIMEOUT_SECONDS=12
```

Use the appropriate provider URL/model for your provider. Secrets must never be put in frontend variables. Requests use a low temperature and a timeout; provider errors fall back to deterministic summaries. A numeric-output guard rejects responses containing numeric tokens not found in the grounded evidence. This is a conservative guard, not a proof that every nonnumeric LLM claim is correct; treat the optional LLM as an explanation layer.

## Languages and voice

The UI supports English, Hindi and Hinglish language selection during the same conversation. Voice input and speech output use the browser Web Speech APIs (SpeechRecognition/WebKitSpeechRecognition and SpeechSynthesis); the selected language maps to `en-IN` or `hi-IN`. Availability, accent and quality depend on browser and installed speech services. The UI supports a live interim transcript, sending the final transcript through the same chat endpoint/context, automatic speech toggle, replay latest answer, stop/interruption and switching back to text.

## Safety / campaign boundaries

The copilot is read-only during chat. Campaign drafts are created only through the separate draft action and the existing recommendation engine. All preflight, owner approval, frozen assignment, simulated execution, integrity monitor, measurement and deterministic verdict rules remain authoritative. No live Paytm/Pi/in-app offer integration is introduced. The MVP conversation is kept in browser memory and is not persisted server-side.

## API request examples

```json
{
  "message": "Why are sales changing?",
  "history": [],
  "language": "hinglish"
}
```

Draft creation:

```json
{
  "objective": "WIN_BACK",
  "language": "en"
}
```
A draft request returns 422 when PULSE has no eligible recommendation for that objective; it does not invent an audience or bypass feasibility.

The voice controls also include output mute/unmute, speech pause/resume, replay and stop/interruption. Microphone capture remains separately start/stop controlled. Voice is browser-dependent; production-grade streaming ASR/TTS requires a separately configured service and browser/device verification.

## Expanded AI Merchant dataset tools (Checkpoint 04)

For authenticated synthetic demo tenants only, the copilot can additionally retrieve read-only aggregates from `backend/data/pulse_ai_merchant_expanded/`. The router requires `merchant.is_synthetic=True` and exact `merchant_id` membership in `merchant_profiles.csv`; an unknown ID returns no data. This synthetic dataset is never attached to a real merchant account.

Intent-selected tools include:

- `sales_performance`: exact-date and relative-day lookup (including the dataset-defined yesterday), latest available day, trailing seven-day series, current versus prior 28-day sales and payment-failure/refund aggregates. An absent exact-date row is reported unavailable; another date is never substituted.
- `customer_health`: 28-/90-day buyer counts, repeat-customer count, within-merchant top-quartile high-value count, consent/opt-out aggregates and recency summary; no customer identifiers.
- `product_performance`: top and lowest sales products, category-level 28-day growth, margin and simulated gross-profit fields.
- `inventory` and `demand_forecast`: latest weekly stock summary plus the versioned LightGBM seven-day SKU-demand estimate.
- `support_summary`: ticket counts, unresolved-intent aggregates and language mix; never ticket IDs or raw messages.
- `merchant_profile` / `knowledge_base`: merchant profile plus all currently valid, language-matched `SYNTHETIC_DEMO_FACT` policy/business documents (business profile, hours, returns, loyalty, payment methods, support and campaign guardrails).
- `campaign_simulation`: aggregate treatment/holdout summaries from synthetic campaign arms, labelled as simulation only.

Provider responses are server-labelled as synthetic whenever any expanded dataset evidence is used. All values in this dataset are synthetic; simulated campaign assignments/outcomes do not establish real causal lift, and neither campaign simulation data nor demo feedback enters the existing eligible campaign-learning table.

## Supplied GenAI evaluation set

`backend/scripts/evaluate_genai_dataset.py` evaluates deterministic routing against all 648 supplied synthetic utterances (18 intents × 12 merchants × English/Hindi/Hinglish). The current router selects the mapped tool for **648/648 (100%)**. This is intent/tool-routing coverage only—not response correctness, hallucination rate, LLM quality or voice transcription accuracy. See `docs/GENAI_EVALUATION.md`. The supplied eight safety scenarios cover missing data, tenant isolation, approval, opt-out, simulated lift, unsupported policy, private data and budget approval. Automated coverage remains partial; do not present all eight as independently end-to-end automated.

The chat API still provides the existing contracts. Additional read-only tools are called server-side only for synthetic demo merchants; the UI renders aggregate evidence cards and the exact data-mode disclaimer.
