# Location-wise Paytm expansion intelligence

**Status:** implemented and tested with **synthetic, clearly labelled demonstration data**
(`pulse.geo.synthetic.1.0.0`, seed 20261129). No real Paytm, census or market data is used, and no statistic here
describes the real world. Real use needs authorised, aggregated Paytm data and a privacy review.

## Who sees what

| View | Audience | Where |
|---|---|---|
| Expansion map, category gaps, field-sales prospects and route, retention signals, capability map, monetisation levers | **Internal Paytm staff only** | `/app/paytm` (not in the merchant navigation). Access needs `X-Pulse-Internal-Token` = `PULSE_INTERNAL_TOKEN`, or in demo mode a 2-hour HMAC-signed demo token from `POST /api/v1/demo/internal-session`. Merchant sessions and API keys are rejected (403) |
| "Ideas for your area" (nearby demand gaps and partner-shop ideas) | Merchant | Home, in plain language and with the synthetic label |

## Data model (synthetic)

- **Coverage:** 35 areas across Mumbai, Pune, Ahmedabad, Delhi and Bengaluru × 10 shop categories.
- **Per area and category:** estimated merchants, digital merchants, the number not yet digital, a demand index, a
  growth estimate and suggested Paytm products (QR, Soundbox, POS, PG).
- **PULSE footprint:** the real count of PULSE shops per area from the PULSE database.
- **Opportunity score:** `100 × (0.5 × share not yet digital + 0.35 × demand/100 + 0.15 × growth/14)`. The formula
  and weights are returned with every area as evidence.

## Map

An interactive SVG map with no external map tiles, so no third-party requests and no API key:

- bubbles sized by opportunity, and a colour scale
- filters for city and category
- click an area to see its top gaps, the recommendation and the evidence
- labels only for the top 6 areas and the selected one, to keep it readable

## Field-sales agent (capability 16, internal)

- **Prospects:** synthetic prospects with deterministic ids, a priority, reasons, the suggested device and
  cross-sell notes. Financial products are only ever "an eligibility conversation via an authorised partner — no
  claims".
- **Route:** a nearest-neighbour visit order.
- **Retention signals:** from PULSE shops' own verified payment counts (aggregate only, no customer data).

## API

`GET /api/v1/internal/geo?city=&category=` · `/internal/field-sales` · `/internal/capabilities` ·
`/internal/monetisation`

## Tests

- `test_internal_views_are_separate_from_merchant_sessions` (merchant session, no token and a forged token are all
  rejected; synthetic label, evidence formula, deterministic scores, prospects and route)
- `test_internal_demo_session_is_off_without_demo_mode`
- e2e: the map renders with at least 10 areas, the synthetic label is visible, area detail opens, the category
  filter updates the field-sales visit list
