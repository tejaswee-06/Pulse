# Change log — separate merchant pages, bottom dock, blueprint content (29 Nov 2026)

## Route structure

| Route | Page (blueprint name) | Blueprint page |
|---|---|---|
| `/` | Existing landing page (unchanged) | — |
| `/app` | Your Business — homepage | 2 |
| `/app/customers` | Get to Know Your Customers | 3–4 |
| `/app/customers/:key` | One customer's activity | 4 |
| `/app/payments` | Payment Activity | 5–7 |
| `/app/insights` | Let's Understand Your Business | 8 |
| `/app/insights/:id` | Why Are We Seeing This? | 1 (Signal Evidence) |
| `/app/insights/products` | See what is selling (product intelligence) | — |
| `/app/campaigns` | Ideas to Bring Customers Back + your campaigns | 9 |
| `/app/campaigns/new` | Create a campaign · Check Before You Start | 9 |
| `/app/campaigns/:id` | Campaign details: check, approve, launch, How Is Your Campaign Doing?, What Happened? | 9 |
| `/app/monitor` | How Is Your Campaign Doing? (dock shortcut) | 1 |
| `/app/results` and `/app/results/:id` | Did It Work? | 10 |
| `/app/settings` | Settings | 11 |
| `/app/settings/:section` | shop, data, notifications, language, currency, privacy, security, activity (What Happened?), help, about | 11 |

Unknown `/app/...` paths redirect to `/app`; unknown top-level paths redirect to `/`. Pages use React Router (`BrowserRouter`) in the same tab; Back/Forward, direct URLs and refresh work (the host serves `index.html` for unknown paths — Vite dev/preview and `frontend/nginx.conf` do).

Bottom dock: Home, Customers, Campaigns, Monitor, Results, Payments, Insights, Settings (all eight on screens wider than 760 px; Home, Customers, Campaigns, Results + **More** tray on phones). No top navigation in the app; the slim header shows only the PULSE mark (link back to `/`), the shop name and the DEMO/REAL badge.

## Landing page

Restored to its original files except where the links lead: the navbar's **Open PULSE** and **Your shop**, the final scene's two buttons (via the existing `CTA_LINKS` hook in `src/config.js`) and the footer's **Your shop** link now go to `/app` in the same tab. The merchant app is no longer appended to the landing page. Verified by pixel comparison with the previous build: identical except the scroll-progress line and the scene counter (the page is shorter, and the counter is back to the original 8 scenes).

## Changed files

**Backend (additive; existing contracts unchanged)**
- `backend/app/intelligence/insights.py` — new: insights and customer movement from the unified ledger + P1 config.
- `backend/app/api/pages.py` — new: `/insights`, `/insights/{id}`, `/customers/movement`, `/customers/campaign-impact`, `/customers/{key}/profile`, `/payments/overview`.
- `backend/app/api/payments.py` — optional `q` search on `GET /payments`.
- `backend/app/api/assurance.py` — customer list gains `status`, `payments` and an optional `status` filter.
- `backend/app/demo/scenarios.py` — fix: demo reset now also removes demo logins/sessions (was failing with a foreign-key error after a demo sign-in).
- `backend/app/main.py` — registers the new router.
- `backend/tests/test_pages.py` — new (5 tests).

**Frontend**
- `src/main.jsx` — router: `/` landing, `/app/*` merchant app (lazy chunk).
- `src/app/AppRoot.jsx`, `AppShell.jsx`, `Dock.jsx` — new route tree, layout, bottom dock.
- `src/app/pages/*` — new pages listed above; `src/app/ui/bits.jsx` — shared page pieces.
- `src/app/sections/Create.jsx`, `Monitor.jsx`, `Payments.jsx` — now navigate between pages instead of scrolling; reused by the pages.
- Removed: `src/app/MerchantApp.jsx` (scrolling app) and the sections it alone used (`Home`, `Customers`, `Ideas`, `Results`, `Settings`).
- `src/styles/app.css` — page layouts and dock in the existing PULSE palette; removed the scroll-app/section-bar styles.
- Landing: `src/App.jsx`, `components/ScrollProgress.jsx`, `lib/scroll.js`, `scenes/FinalReveal.jsx` restored to original; `config.js`, `components/Navbar.jsx`, `components/Footer.jsx` link to `/app`.
- `vite.config.js` (`base: '/'` for real routes), `index.html`, `public/manifest.webmanifest`, `public/sw.js` (absolute paths, start URL `/app`).
- `package.json` — adds `react-router-dom`.
- Tests: `src/app/routes.test.jsx` (dock/routing), `e2e/routes.py` (44-check browser run).

**Docs:** `docs/API_CONTRACTS.md`, `docs/openapi.json`, this file, `README.md`, `STATUS.md`, `docs/KNOWN_LIMITATIONS.md`, `frontend/README.md`, `frontend/e2e/README.md`.
