"""Probe 3: open the hours pane and capture its markup; test a multi-result list query."""
import re, json
from urllib.parse import quote_plus
from pathlib import Path
from playwright.sync_api import sync_playwright
out = Path("state/probe")
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context("state/browser_profiles/probe", headless=False,
                                               locale="en-US", viewport={"width": 1366, "height": 900})
    page = ctx.pages[0]
    page.goto("https://www.google.com/maps/search/" + quote_plus("COVERT BUICK GMC Austin TX") + "?hl=en")
    page.wait_for_selector('button[data-item-id="oh"]', timeout=20000)
    page.locator('button[data-item-id="oh"]').click()
    page.wait_for_timeout(3000)
    h = page.content()
    (out / "maps_hours_pane.html").write_text(h, encoding="utf-8")
    page.screenshot(path=str(out / "maps_hours_pane.png"))
    for k in ["Monday", "Sunday"]:
        for m in list(re.finditer(k, h))[:2]:
            i = m.start(); print(k, ":", re.sub(r"\s+", " ", h[max(0, i-300):i+200])); print()
    page.goto("https://www.google.com/maps/search/" + quote_plus("Buick GMC dealer Austin TX") + "?hl=en")
    page.wait_for_selector("a[href*='/maps/place/']", timeout=20000)
    page.wait_for_timeout(2500)
    links = page.locator("a[href*='/maps/place/']").evaluate_all(
        "els=>els.map(e=>({label:e.getAttribute('aria-label'),href:e.href.slice(0,200)}))")
    print("LIST:", len(links)); print(json.dumps(links[:6], indent=1))
    (out / "maps_list.html").write_text(page.content(), encoding="utf-8")
    page.screenshot(path=str(out / "maps_list.png"))
    ctx.close()
