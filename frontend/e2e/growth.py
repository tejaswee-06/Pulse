"""Browser check for the growth layer inside the EXISTING pages + the one assistant (text and voice).

Run the backend with PULSE_DEMO_MODE=1 and `npx vite preview --port 4173`, then: python e2e/growth.py
The browser's speech engine is replaced by a scripted fake (headless Chrome has no microphone or voices), so this
verifies the voice FLOW — transcript, same chat, spoken reply, interrupt, mute — not real audio quality.
"""
import asyncio, os
from playwright.async_api import async_playwright

BASE = os.environ.get("PULSE_URL", "http://localhost:4173")
SHOTS = os.environ.get("SHOTS_DIR", "e2e-shots"); os.makedirs(SHOTS, exist_ok=True)
fails = []

FAKE_SPEECH = """
(() => {
  window.__spoken = []; window.__cancelled = 0;
  class FakeRec {
    constructor(){ this.lang='en-IN'; this.interimResults=true; }
    start(){ window.__recLang = this.lang; const t = window.__nextUtterance || 'How are my payments doing?';
      setTimeout(() => this.onresult && this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: t.slice(0, 8) }], { isFinal: false })] }), 80);
      setTimeout(() => this.onresult && this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: t }], { isFinal: true })] }), 200);
      setTimeout(() => this.onend && this.onend(), 260); }
    stop(){} abort(){}
  }
  window.SpeechRecognition = FakeRec; window.webkitSpeechRecognition = FakeRec;
  const synth = { speak: (u) => { window.__spoken.push({ text: u.text, lang: u.lang }); setTimeout(() => u.onend && u.onend(), 50); },
                  cancel: () => { window.__cancelled++; }, getVoices: () => [] };
  Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
  window.SpeechSynthesisUtterance = function(text){ this.text = text; };
})();
"""


def check(cond, msg):
    print(("PASS " if cond else "FAIL ") + msg)
    if not cond:
        fails.append(msg)


async def text_of(page, sel):
    return (await page.locator(sel).first.inner_text()) if await page.locator(sel).count() else ""


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=os.environ.get("CHROME_PATH") or None, args=["--no-sandbox"])
        ctx = await b.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        await ctx.add_init_script(FAKE_SPEECH)
        page = await ctx.new_page()
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        r = await page.request.post(BASE + "/api/v1/demo/reset")
        check(r.ok, "demo shops reset")
        await page.goto(BASE + "/app", wait_until="networkidle")
        await page.locator(".pc-scenario", has_text="S2").first.click()
        await page.wait_for_selector(".pg-score", timeout=40000)
        # finish S2's running campaign (demo control) so measured evidence exists, as a merchant would after 10 days
        await page.goto(BASE + "/app/monitor", wait_until="networkidle")
        skip = page.get_by_role("button", name="Skip to end of measurement (demo)")
        await skip.wait_for(timeout=20000); await skip.click()
        await page.wait_for_url("**/app/results/**", timeout=30000)
        await page.goto(BASE + "/app", wait_until="networkidle")
        await page.wait_for_selector(".pg-score", timeout=40000)

        # ---------------------------------------------------------------- Home
        check(await page.locator(".pg-ring").count() == 1, "home: business health score ring shown")
        check(await page.locator(".pg-today .pg-facts li").count() >= 1, "home: today's summary has facts")
        check(await page.locator(".pg-todo li").count() >= 1, "home: what-to-do-today list")
        check("Early warnings" in await page.content(), "home: early warnings card (S2 campaign did not pay off)")
        check(await page.locator(".pa-dock__item").count() == 9, "dock unchanged: 8 pages + More (no new navigation items)")
        check(await page.locator(".pg-fab").count() == 1, "home: Ask PULSE button present")
        await page.screenshot(path=f"{SHOTS}/g_home.png", full_page=True)

        # ---------------------------------------------------------------- Customers
        await page.locator(".pa-dock__item", has_text="Customers").first.click()
        await page.wait_for_selector("text=Your most valuable customers", timeout=40000)
        await page.wait_for_selector(".pg-groups li", timeout=40000)
        check(await page.locator(".pg-groups li").count() >= 3, "customers: RFM groups in plain words")
        await page.wait_for_selector(".pg-clv", timeout=40000)
        check(await page.locator(".pg-clv").count() == 4, "customers: four customer-value groups")
        await page.wait_for_selector("text=Unused rewards you may owe", timeout=40000)
        check(True, "customers: loyalty tiles with reward liability")
        check("RFM" not in await text_of(page, ".pg-groups"), "customers: no technical jargon in the main view")
        await page.screenshot(path=f"{SHOTS}/g_customers.png", full_page=True)

        # ---------------------------------------------------------------- Payments
        await page.locator(".pa-dock__item", has_text="Payments").first.click()
        await page.wait_for_selector(".pg-payan .pa-tile", timeout=40000)
        check("Payments that went through" in await text_of(page, ".pg-payan"), "payments: payment success insight card")
        await page.screenshot(path=f"{SHOTS}/g_payments.png", full_page=True)

        # ---------------------------------------------------------------- Campaigns: planner tabs
        await page.locator(".pa-dock__item", has_text="Campaigns").first.click()
        await page.wait_for_selector(".pg-planner", timeout=40000)
        await page.wait_for_selector(".pg-planner .pg-facts li", timeout=60000)
        check(await page.locator(".pg-planner .pg-facts li").count() >= 2, "campaigns: marketing advisor facts")
        await page.locator(".pg-planner .pc-tab", has_text="What if").click()
        await page.wait_for_selector(".pg-case", timeout=60000)
        check(await page.locator(".pg-case").count() == 3, "campaigns: what-if shows low / likely / high")
        check("Estimates, not guaranteed" in await text_of(page, ".pg-planner"), "campaigns: what-if labelled as estimate")
        await page.locator(".pg-planner .pc-tab", has_text="Budget").click()
        await page.wait_for_selector(".pg-alloc li.is-reserve", timeout=60000)
        check(True, "campaigns: budget planner with reserve")
        await page.locator(".pg-planner .pc-tab", has_text="Would buy anyway").click()
        await page.wait_for_selector("text=Measured in your campaigns", timeout=40000)
        check(True, "campaigns: measured 'would buy anyway' from the holdout")
        await page.locator(".pg-planner .pc-tab", has_text="Message writer").click()
        await page.locator(".pg-planner button", has_text="Write messages").click()
        await page.wait_for_selector(".pg-copy li", timeout=30000)
        copies = await page.locator(".pg-copy li p").all_inner_texts()
        check(len(copies) >= 2 and all("STOP" in c for c in copies), "campaigns: English + Hindi drafts with opt-out line")
        await page.screenshot(path=f"{SHOTS}/g_campaigns.png", full_page=True)

        # ---------------------------------------------------------------- Insights + products
        await page.locator(".pa-dock__item", has_text="Insights").first.click()
        await page.wait_for_selector(".pg-money .pg-facts li", timeout=60000)
        check("Where profit may be leaking" in await page.content(), "insights: profit leak card")
        check(await page.locator("text=cost more than it earned").count() >= 1, "insights: S2 campaign loss detected as a leak")
        await page.screenshot(path=f"{SHOTS}/g_insights.png", full_page=True)
        await page.goto(BASE + "/app/insights/products", wait_until="networkidle")
        await page.wait_for_selector("text=Demand & stock for the next 7 days", timeout=40000)
        await page.wait_for_selector("text=Busy and quiet hours", timeout=40000)
        await page.wait_for_selector(".pg-bars", timeout=40000)
        check(await page.locator("tbody tr").count() >= 3, "products: demand table rows")
        await page.screenshot(path=f"{SHOTS}/g_products.png", full_page=True)

        # ---------------------------------------------------------------- Settings sections
        await page.goto(BASE + "/app/settings", wait_until="networkidle")
        for t in ("Your plan", "Loyalty & rewards", "Refer a merchant", "Partner shops", "Expenses & profit", "Payments & integrations"):
            check(await page.locator(".pa-row", has_text=t).count() >= 1, f"settings lists '{t}'")
        await page.goto(BASE + "/app/settings/plan", wait_until="networkidle")
        await page.wait_for_selector(".pg-plan", timeout=30000)
        check(await page.locator(".pg-plan").count() == 3 and "Demo billing" in await page.content(), "plan: three plans + demo billing label")
        await page.goto(BASE + "/app/settings/loyalty", wait_until="networkidle")
        await page.wait_for_selector("text=Reward liability", timeout=40000)
        if await page.locator("button", has_text="Save as draft").count():
            await page.locator("button", has_text="Save as draft").first.click()
            await page.wait_for_selector("button:has-text('Approve & switch on')", timeout=20000)
            await page.locator("button", has_text="Approve & switch on").first.click()
            await page.wait_for_selector(".pg-list .pc-chip:has-text('active')", timeout=20000)
        check(await page.locator(".pg-list .pc-chip", has_text="active").count() >= 1, "loyalty: suggestion → draft → owner approval → active")
        await page.screenshot(path=f"{SHOTS}/g_loyalty.png", full_page=True)
        await page.goto(BASE + "/app/settings/referrals", wait_until="networkidle")
        await page.wait_for_selector(".pg-refcode", timeout=20000)
        check((await text_of(page, ".pg-refcode strong")).startswith("PL"), "referrals: unique code shown")
        await page.goto(BASE + "/app/settings/network", wait_until="networkidle")
        await page.wait_for_selector("text=Join the partner network", timeout=20000)
        await page.locator("button", has_text="Join the partner network").click()
        await page.wait_for_selector("button:has-text('Propose joint offer')", timeout=20000)
        await page.locator("button", has_text="Propose joint offer").first.click()
        await page.wait_for_selector("text=Your partnerships", timeout=20000)
        check(await page.locator("text=Simulated acceptance").count() >= 1, "network: joint offer proposed (demo partner, simulated acceptance)")
        await page.goto(BASE + "/app/settings/expenses", wait_until="networkidle")
        await page.wait_for_selector(".pg-pnl", timeout=30000)
        await page.locator(".pg-expense-grid input").nth(0).fill("20000")
        await page.locator(".pg-expense-grid input").nth(1).fill("15000")
        await page.locator("button", has_text="Save costs").click()
        await page.wait_for_function("() => !document.querySelector('.pg-pnl .is-total strong').innerText.includes('Not available')", timeout=30000)
        check(True, "expenses: operating profit appears after costs are entered")
        await page.screenshot(path=f"{SHOTS}/g_expenses.png", full_page=True)

        # ---------------------------------------------------------------- Internal Paytm view
        await page.goto(BASE + "/app/settings/integrations", wait_until="networkidle")
        await page.wait_for_selector("text=No live Paytm integration", timeout=20000)
        check(True, "integrations: no live Paytm claim")
        await page.locator("button", has_text="Open internal demo view").click()
        await page.wait_for_url(BASE + "/app/paytm")
        await page.wait_for_selector(".pg-map__pt", timeout=30000)
        check(await page.locator(".pg-map__pt").count() >= 10, "internal: map of areas")
        check("SYNTHETIC" in await page.content(), "internal: synthetic data label visible")
        await page.locator(".pg-map__pt").first.click()
        await page.wait_for_selector(".pg-area", timeout=10000)
        await page.select_option("select >> nth=1", "GROCERY_KIRANA")
        await page.wait_for_timeout(800)
        check(await page.locator("tbody tr").count() >= 1, "internal: field sales visit list")
        await page.screenshot(path=f"{SHOTS}/g_internal.png", full_page=True)

        # ---------------------------------------------------------------- Assistant: text, page-aware, Hindi, actions
        await page.goto(BASE + "/app/payments", wait_until="networkidle")
        await page.locator(".pg-fab").click()
        await page.wait_for_selector(".pg-assist", timeout=10000)
        await page.locator(".pg-assist__input input").fill("Anything I should know?")
        await page.locator(".pg-assist__input button", has_text="Send").click()
        await page.wait_for_selector(".pg-msg.is-assistant .pg-msg__text", timeout=40000)
        ans = await page.locator(".pg-msg.is-assistant .pg-msg__text").last.inner_text()
        check("payment" in ans.lower(), "assistant: page-aware answer on Payments")
        await page.locator(".pg-assist__lang button", has_text="हिं").click()
        await page.locator(".pg-assist__input input").fill("मेरा व्यापार कैसा चल रहा है?")
        await page.locator(".pg-assist__input button").last.click()
        await page.wait_for_function("() => document.querySelectorAll('.pg-msg.is-assistant:not(.is-typing)').length >= 2", timeout=40000)
        hi = await page.locator(".pg-msg.is-assistant .pg-msg__text").last.inner_text()
        check(any("ऀ" <= ch <= "ॿ" for ch in hi), "assistant: Hindi question answered in Hindi (same conversation)")
        await page.locator(".pg-assist__lang button", has_text="EN").click()
        await page.locator(".pg-assist__input input").fill("Create a loyalty offer for inactive customers")
        await page.locator(".pg-assist__input button", has_text="Send").click()
        await page.wait_for_selector(".pg-msg__actions button:has-text('reward')", timeout=40000)
        await page.locator(".pg-msg__actions button", has_text="reward").last.click()
        await page.wait_for_url(BASE + "/app/settings/loyalty", timeout=20000)
        check(True, "assistant: 'create a loyalty offer' → draft reward → opens Loyalty for approval")
        # the conversation persists across pages (panel may still be open on desktop)
        if await page.locator(".pg-fab").count():
            await page.locator(".pg-fab").click()
        await page.wait_for_selector(".pg-assist", timeout=10000)
        check(await page.locator(".pg-msg").count() >= 6, "assistant: shared history kept across pages")

        # ---------------------------------------------------------------- Voice flow (scripted speech engine)
        await page.evaluate("window.__nextUtterance = 'How are my payments doing?'")
        await page.locator(".pg-mic").click()
        await page.wait_for_function("() => document.querySelectorAll('.pg-msg.is-user .pg-msg__tag').length >= 1", timeout=20000)
        await page.wait_for_function("() => window.__spoken.length >= 1", timeout=40000)
        spoken = await page.evaluate("window.__spoken")
        check(len(spoken) >= 1 and spoken[-1]["lang"] == "en-IN", "voice: transcript → same chat → spoken reply (en-IN)")
        await page.locator(".pg-assist__lang button", has_text="हिं").click()
        await page.evaluate("window.__nextUtterance = 'मेरे भुगतान कैसे चल रहे हैं?'")
        before = len(spoken)
        await page.locator(".pg-mic").click()
        await page.wait_for_function(f"() => window.__spoken.length > {before}", timeout=40000)
        rec_lang = await page.evaluate("window.__recLang")
        spoken = await page.evaluate("window.__spoken")
        check(rec_lang == "hi-IN" and spoken[-1]["lang"] == "hi-IN", "voice: Hindi recognition and Hindi speech (hi-IN)")
        cancels = await page.evaluate("window.__cancelled")
        check(cancels >= 1, "voice: speaking is interrupted when the merchant talks / a new answer starts")
        await page.locator(".pg-assist__controls button", has_text="Voice on").click()
        n = len(spoken)
        await page.evaluate("window.__nextUtterance = 'What should I do today?'")
        await page.locator(".pg-mic").click()
        await page.wait_for_function("() => document.querySelectorAll('.pg-msg.is-assistant:not(.is-typing)').length >= 6", timeout=40000)
        await page.wait_for_timeout(500)
        check(len(await page.evaluate("window.__spoken")) == n, "voice: mute stops spoken replies")
        await page.screenshot(path=f"{SHOTS}/g_assistant.png")

        # ---------------------------------------------------------------- mobile
        m = await b.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce", is_mobile=True, has_touch=True)
        await m.add_init_script(FAKE_SPEECH)
        mp = await m.new_page()
        await mp.goto(BASE + "/app", wait_until="networkidle")
        await mp.locator(".pc-scenario", has_text="S1").first.click()
        await mp.wait_for_selector(".pg-score", timeout=40000)
        for path in ("/app", "/app/customers", "/app/campaigns", "/app/payments", "/app/insights", "/app/settings/plan", "/app/settings/loyalty"):
            await mp.goto(BASE + path, wait_until="networkidle")
            await mp.wait_for_timeout(1200)
            over = await mp.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
            check(over <= 1, f"mobile {path}: no horizontal overflow")
        await mp.goto(BASE + "/app", wait_until="networkidle")
        await mp.locator(".pg-fab").click()
        box = await mp.locator(".pg-assist").bounding_box()
        check(box and box["width"] <= 390 and box["x"] >= 0, "mobile: assistant panel fits the screen")
        await mp.screenshot(path=f"{SHOTS}/g_mobile_assistant.png")
        await mp.locator(".pg-assist__close").click()
        await mp.screenshot(path=f"{SHOTS}/g_mobile_home.png", full_page=True)

        real = [e for e in errors if "favicon" not in e]
        check(not real, f"no console errors ({real[:3]})")
        await b.close()
    print("\nRESULT:", "ALL PASSED" if not fails else f"{len(fails)} FAILED: {fails}")


asyncio.run(main())
