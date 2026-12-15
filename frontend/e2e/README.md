# Browser end-to-end check (Playwright, Python)

Run the backend with `PULSE_DEMO_MODE=1`, then `npm run build && npx vite preview --port 4173`.

```bash
pip install playwright && python -m playwright install chromium   # or set CHROME_PATH to an installed Chrome
python e2e/routes.py
```

It resets the demo shops, then checks: landing has no app content; Open PULSE -> `/app` in the same tab; all 8 dock pages
load on their own and are highlighted; no top navigation in the app; Back/Forward; direct URL + refresh on 11 routes;
monitor -> result; idea -> check -> approve -> launch; payment search; customer page; brand link back to the landing;
no console errors; 390 px mobile: no horizontal overflow, dock with More tray. Screenshots go to `e2e-shots/`.
