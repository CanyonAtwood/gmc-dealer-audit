"""Probe 5: screenshot right after clicking the hours row; look for the 'limited view' notice."""
import re
from urllib.parse import quote_plus
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context("state/browser_profiles/probe", headless=False,
                                               locale="en-US", viewport={"width": 1366, "height": 900})
    page = ctx.pages[0]
    page.goto("https://www.google.com/maps/search/" + quote_plus("COVERT BUICK GMC Austin TX") + "?hl=en")
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=20000); page.wait_for_timeout(2500)
    print("limited view notice on load:", "limited view" in page.inner_text("body"))
    page.locator('button[data-item-id="oh"]').click(); page.wait_for_timeout(3000)
    page.screenshot(path="state/probe/maps_after_hours_click.png")
    t = page.inner_text("body"); i = t.find("limited view")
    print("after click, limited-view text:", repr(t[max(0,i-150):i+120]) if i >= 0 else None)
    ctx.close()
