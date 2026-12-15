# PULSE web app (P3)

`/` is the animated landing page (unchanged). `/app/*` is the merchant application: separate pages (React Router) with a bottom dock, loaded as its own chunk (`src/app/AppRoot.jsx`).
The app talks to the FastAPI backend at `/api` (Vite proxies to `localhost:8000` in dev; nginx in production).

```bash
npm install
npm run dev        # http://localhost:5173  (backend on :8000, PULSE_DEMO_MODE=1 for demo shops)
npm test           # Vitest
npm run build      # dist/  (PWA: manifest + offline shell; /api is never cached)
```

`src/app/`: `AppRoot.jsx` (routes), `AppShell.jsx` (header + page + dock), `Dock.jsx`, `pages/*` (one file per page), `sections/*` (builder, monitor, payment widgets, products, onboarding, history reused by pages), `api.js` (client, SSE + polling), `format.js` (paise -> ₹), `store.js`, `ui/kit.jsx` + `ui/bits.jsx`. Styles: `src/styles/app.css` (same palette as the story). Env: `.env.example`.

---

# PULSE — animated brand landing page

**Understand your business. Make smarter moves. Know what really works.**

A scroll-driven graphic story for PULSE, the campaign-intelligence and campaign-assurance platform for independent merchants. It's built with React + Vite + GSAP ScrollTrigger + SVG, uses Framer Motion for UI interactions, and has no 3D.

```bash
npm install
npm run dev       # http://localhost:5173
npm run build     # production build → dist/
npm run preview   # serve the production build
```

## What I took from the Karobaar reference

| Reference technique | PULSE version |
|---|---|
| Full-bleed illustrated scenes that keep moving under the text | Every scene is a pinned, full-screen SVG composition that is scrubbed by scroll |
| Paint/ink swirl wipes between scenes | **Pulse ripple**: the next scene's colour spreads as a circle from its top edge, led by thin gold rings (`animations/transitions.js`) |
| Bold title card, then a world that fills up | Hero storefront disc, then a busy shop that gets messier as you scroll |
| One story the whole way through | The same objects travel between scenes (see below) |
| Poster-style finale | Everything comes back together and forms the PULSE mark |

## The scenes and how things travel between them

1. **Hero:** the storefront assembles, objects fly in, the heartbeat line draws itself, and the mouse gives a parallax effect. On desktop, scene 02 slides over the hero as a ripple.
2. **The reality (02):** customers walk in, receipts, coins and bags pop up, transaction lines scribble across the screen and question notes pile up, until it all breaks apart.
3. **Meet PULSE (03):** this uses the *same pinned stage* as 02. The receipts stretch into the four spokes of the network, every other object glides onto an orbit and becomes a node, and the Sales, Customers, Insights and Campaigns hubs appear. The **Customers** hub then floods the screen in cream.
4. **Customers (04):** the scene starts inside that cream. Regulars loop back (olive, solid circles), new faces arrive (sage, diamonds) and others drift away (terracotta, hollow squares). Each group differs in shape and motion as well as colour. The drifting group gets lassoed.
5. **Campaigns (05):** the lassoed group becomes the target. Paper layers stack up: who, offer, message, preview, and finally **your approval**. Approve and Not now are real buttons. Nothing is ever sent.
6. **Results (06):** one cluster splits into an offer group and a comparison group. Purchases light up, the lines are compared, the difference is shaded, and the cost is subtracted. Every number is labelled illustrative.
7. **Explore (07):** three working tabs (with keyboard arrows). The chosen graphic comes forward and the others shrink away.
8. **Final (08):** pieces from every scene converge into the PULSE mark, followed by the headline, CTAs and tagline.

## Project structure

```
src/
  App.jsx                 page assembly, smooth scroll, nav theme triggers
  config.js               ← set your real "Get started" / "Explore the demo" URLs here
  components/             Navbar, Button (magnetic), Kinetic (masked headline words),
                          ScrollProgress (top bar + scene counter), Cursor, SceneBg, Footer
  scenes/                 Hero, BusinessReality (02+03), CustomerIntelligence, Campaigns,
                          Results, InteractiveExperience, FinalReveal
  graphics/               Objects (receipt, bag, coin, person…), Storefront, PulseMark
  animations/transitions  ripple wipe + word reveal helpers
  lib/                    gsap setup, useScene (scoped + auto cleanup), store, scroll, orientation
  styles/                 tokens.css (palette/type), global.css, landing.css
```

## Notes

- **Cleanup:** every scene runs inside `useScene`, which uses `gsap.matchMedia`. It reverts all tweens, pins and ScrollTriggers on unmount or when a breakpoint changes.
- **Reduced motion:** if the visitor's system asks for less motion, nothing is pinned or wiped, and every scene shows its complete static composition.
- **Mobile and portrait tablets** get their own compositions: stacked layouts, portrait SVG layouts for the stage and finale, a paper "deck" for campaigns, and no hero pin.
- **Performance:** animations use only transforms and opacity, plus SVG attributes and stroke drawing. Always-running loops pause when their scene is off screen.
- **Product accuracy:** all figures are marked illustrative, campaigns are labelled as simulated, and the page never suggests anything goes out without the merchant's approval. No integrations are named.
- **CTAs:** while `config.js` has `null` links, both final buttons scroll to the interactive section.

## Tested

- Production build and dev server both run with no console errors.
- Scroll-through screenshots at 320×640, 390×844, 768×1024, 1280×800, 1440×900 and 1920×1080.
- Clicked through nav links, the mobile menu, the explore tabs (mouse and keyboard) and Approve / Not now / Review again.
- Full-page render with reduced motion turned on.
