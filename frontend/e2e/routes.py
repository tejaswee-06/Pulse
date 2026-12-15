"""Route-level end-to-end check for the separate-page merchant app (see e2e/README.md)."""
import asyncio, os, sys
from playwright.async_api import async_playwright

BASE = os.environ.get("PULSE_URL", "http://localhost:4173")
SHOTS = os.environ.get("SHOTS_DIR", "e2e-shots"); os.makedirs(SHOTS, exist_ok=True)
PAGES = [("Home", "/app", "Hi "), ("Customers", "/app/customers", "Your customers"), ("Campaigns", "/app/campaigns", "Let's bring your customers back"),
         ("Monitor", "/app/monitor", "Can we still trust"), ("Results", "/app/results", "Let's see how your campaign did"),
         ("Payments", "/app/payments", "Payment Activity"), ("Insights", "/app/insights", "Let's understand your shop"),
         ("Settings", "/app/settings", "Let's set things up")]
fails = []
def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond: fails.append(msg)

async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None, args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        page = await ctx.new_page()
        r = await page.request.post(BASE + "/api/v1/demo/reset")   # repeatable: fresh demo shops every run
        check(r.ok, "demo shops reset")
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        await page.goto(BASE + "/", wait_until="networkidle")
        await page.screenshot(path=f"{SHOTS}/landing_hero.png")
        check(await page.locator(".pa, .pa-dock, #app, .pc-sectionbar").count() == 0, "landing page contains no app/dashboard elements")
        check(await page.locator("#start").count() == 1 and await page.locator("#top").count() == 1, "landing scenes present")
        await page.locator("a.nav__cta").click()
        await page.wait_for_url(BASE + "/app")
        check(len(ctx.pages) == 1, "Open PULSE navigated in the same tab")
        check(await page.locator("#top").count() == 0, "landing disappears on /app")
        await page.locator(".pc-scenario", has_text="S2").first.click()
        await page.wait_for_selector(".pa-tile", timeout=30000)
        for label, path, heading in PAGES:
            await page.locator(".pa-dock__item", has_text=label).first.click()
            await page.wait_for_url(BASE + path)
            await page.wait_for_selector(f"h1:has-text(\"{heading}\"), h2:has-text(\"{heading}\")", timeout=30000)
            active = await page.locator(".pa-dock__item.is-active").first.inner_text()
            check(label in active, f"dock: {label} -> {path}, heading shown, highlighted")
            await page.wait_for_timeout(900)
            await page.screenshot(path=f"{SHOTS}/desk_{label.lower()}.png", full_page=True)
        check(await page.locator(".nav, .pc-sectionbar").count() == 0, "no top navigation bar in the app")
        await page.go_back(); await page.wait_for_url(BASE + "/app/insights"); check(True, "Back -> /app/insights")
        await page.go_back(); await page.wait_for_url(BASE + "/app/payments"); check(True, "Back -> /app/payments")
        await page.go_forward(); await page.wait_for_url(BASE + "/app/insights"); check(True, "Forward -> /app/insights")
        for _, path, heading in PAGES + [("", "/app/insights/comeback", "Customers coming back"), ("", "/app/settings/privacy", "Privacy and data"), ("", "/app/insights/products", "Normal demand")]:
            await page.goto(BASE + path, wait_until="networkidle")
            ok = await page.locator(f"h1:has-text(\"{heading}\"), h2:has-text(\"{heading}\")").count() > 0
            check(ok, f"direct URL + refresh works: {path}")
        # campaign flow: running S2 -> monitor -> finish -> results
        await page.goto(BASE + "/app/monitor", wait_until="networkidle")
        skip = page.get_by_role("button", name="Skip to end of measurement (demo)")
        await skip.wait_for(timeout=20000); await skip.click()
        await page.wait_for_url("**/app/results/**", timeout=30000)
        await page.wait_for_selector(".pc-verdict-hero .pc-verdict", timeout=30000)
        v = await page.locator(".pc-verdict-hero .pc-verdict").first.inner_text()
        check(v in ("Change it", "Stop it"), f"S2 result page verdict = {v}")
        await page.screenshot(path=f"{SHOTS}/desk_results_s2.png", full_page=True)
        # idea -> builder -> check -> approve -> launch -> campaign detail
        await page.goto(BASE + "/app/campaigns", wait_until="networkidle")
        await page.get_by_role("button", name="Review this campaign idea →").click()
        await page.wait_for_url(BASE + "/app/campaigns/new")
        await page.get_by_role("button", name="Save draft and check").click()
        await page.wait_for_selector(".pc-preflight .pc-checks", timeout=30000)
        status = await page.locator(".pc-preflight .pc-verdict").first.inner_text()
        check(status == "Ready to approve", f"idea passes its preflight ({status})")
        if status == "Ready to approve":
            await page.locator(".pc-check input").check()
            await page.get_by_role("button", name="Approve").click()
            await page.wait_for_selector("text=customers will get the offer", timeout=30000)
            await page.get_by_role("button", name="Launch (simulated send)").click()
            await page.wait_for_url("**/app/campaigns/CMP_*", timeout=30000)
            await page.wait_for_selector("text=SIMULATED", timeout=30000)
            check(True, "approve + launch -> campaign detail with SIMULATED receipt")
            await page.screenshot(path=f"{SHOTS}/desk_campaign_detail.png", full_page=True)
        # payments search
        await page.goto(BASE + "/app/payments", wait_until="networkidle")
        first = (await page.locator(".pc-table.is-payments tbody tr td .pc-mono").first.inner_text()).strip()
        await page.fill("input[placeholder^='Search transaction']", first[-6:])
        await page.get_by_role("button", name="Search", exact=True).click()
        await page.wait_for_timeout(1500)
        rows = await page.locator(".pc-table.is-payments tbody tr").count()
        check(rows >= 1, f"payment search finds {first[-6:]} ({rows} rows)")
        # customers -> individual customer
        await page.goto(BASE + "/app/customers", wait_until="networkidle")
        await page.locator(".pc-table.is-clickable tbody tr").first.click()
        await page.wait_for_url("**/app/customers/DCUST_*")
        await page.wait_for_selector("text=Recent activity")
        check(True, "customer row opens individual customer page")
        # back to landing via brand
        await page.locator(".pa-top__brand").click(); await page.wait_for_url(BASE + "/")
        check(await page.locator("#top").count() == 1, "brand link returns to landing page")
        check(not errors, f"no console errors ({errors[:3]})")
        # mobile
        m = await b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, reduced_motion="reduce")
        mp = await m.new_page()
        await mp.goto(BASE + "/app", wait_until="networkidle")
        await mp.locator(".pc-scenario", has_text="S7").first.click()
        await mp.wait_for_selector(".pa-tile", timeout=30000)
        for label, path, heading in PAGES:
            await mp.goto(BASE + path, wait_until="networkidle")
            await mp.wait_for_timeout(700)
            w = await mp.evaluate("document.documentElement.scrollWidth")
            check(w <= 390, f"mobile {path}: no horizontal overflow ({w}px)")
            await mp.screenshot(path=f"{SHOTS}/mob_{label.lower()}.png")
        await mp.goto(BASE + "/app", wait_until="networkidle")
        vis = await mp.locator(".pa-dock__item:visible").count()
        await mp.get_by_role("button", name="More").click()
        await mp.locator(".pa-dock__tray .pa-dock__item", has_text="Payments").click()
        await mp.wait_for_url(BASE + "/app/payments")
        check(vis == 5, f"mobile dock shows 4 + More ({vis}); More tray navigates to Payments")
        await mp.screenshot(path=f"{SHOTS}/mob_payments_via_more.png")
        await b.close()
    print("\nRESULT:", "ALL PASSED" if not fails else f"{len(fails)} FAILED")
    sys.exit(1 if fails else 0)
asyncio.run(main())
