"""Probe 2: final place URL (IDs), expanded hours, and a multi-result list page."""
import re, sys, json
from urllib.parse import quote_plus
from pathlib import Path
from playwright.sync_api import sync_playwright
out = Path("state/probe")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context("state/browser_profiles/probe", headless=False,
                                               locale="en-US", viewport={"width": 1366, "height": 900})
    page = ctx.pages[0]
    page.goto("https://www.google.com/maps/search/" + quote_plus("COVERT BUICK GMC Austin TX") + "?hl=en")
    page.wait_for_selector("h1", timeout=20000)
    try:
        page.wait_for_url(re.compile(r"/maps/place/"), timeout=15000)
    except Exception as e:
        print("no place url", e)
    print("PLACE URL:", page.url)
    page.locator('[data-item-id="oh"], [aria-label*="See more hours"]').first.click()
    page.wait_for_timeout(2000)
    rows = page.locator("table tr").all_inner_texts()
    print("HOURS ROWS:", json.dumps(rows[:10]))
    labels = page.locator('[aria-label*="day"]').evaluate_all("els=>els.map(e=>e.getAttribute('aria-label')).slice(0,10)")
    print("DAY LABELS:", json.dumps(labels))
    page.screenshot(path=str(out / "maps_hours.png"))
    # multi-result list
    page.goto("https://www.google.com/maps/search/" + quote_plus("GMC near 11750 Research Blvd Austin TX 78759") + "?hl=en")
    page.wait_for_selector("a[href*='/maps/place/'], h1", timeout=20000)
    page.wait_for_timeout(3000)
    links = page.locator("a[href*='/maps/place/']").evaluate_all(
        "els=>els.map(e=>({label:e.getAttribute('aria-label'),href:e.href.slice(0,220)}))")
    print("LIST URL:", page.url)
    print("LIST RESULTS:", len(links)); print(json.dumps(links[:12], indent=1))
    (out / "maps_list.html").write_text(page.content(), encoding="utf-8")
    page.screenshot(path=str(out / "maps_list.png"))
    ctx.close()
