"""
Probe: open a visible browser, run one Google search and one Maps search for a dealer,
and save HTML + screenshots so we can design the extractor from real pages.
Usage: python tools/probe_google.py "COVERT BUICK GMC Austin TX"
"""
import sys
from pathlib import Path
from urllib.parse import quote_plus
from playwright.sync_api import sync_playwright

q = sys.argv[1]
out = Path("state/probe"); out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context("state/browser_profiles/probe", headless=False,
                                               locale="en-US", viewport={"width": 1366, "height": 900})
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    r = page.goto(f"https://www.google.com/search?q={quote_plus(q)}&hl=en&gl=us", wait_until="domcontentloaded")
    page.wait_for_timeout(3000)
    print("SEARCH status", r.status if r else None, "url", page.url)
    (out / "search.html").write_text(page.content(), encoding="utf-8")
    page.screenshot(path=str(out / "search.png"), full_page=True)
    r = page.goto(f"https://www.google.com/maps/search/{quote_plus(q)}?hl=en", wait_until="domcontentloaded")
    try:
        page.wait_for_selector("h1, a[href*='/maps/place/']", timeout=15000)
    except Exception as e:
        print("maps wait failed", e)
    page.wait_for_timeout(3000)
    print("MAPS status", r.status if r else None, "url", page.url)
    (out / "maps.html").write_text(page.content(), encoding="utf-8")
    page.screenshot(path=str(out / "maps.png"))
    ctx.close()
