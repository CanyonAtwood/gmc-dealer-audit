"""Probe 4: try several ways to reveal the full weekly hours."""
import re, json
from urllib.parse import quote_plus
from pathlib import Path
from playwright.sync_api import sync_playwright
out = Path("state/probe")
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
def has_week(page):
    t = page.locator("[role='main']").first.inner_text() if page.locator("[role='main']").count() else page.inner_text("body")
    return sum(d in t for d in DAYS)
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context("state/browser_profiles/probe", headless=False,
                                               locale="en-US", viewport={"width": 1366, "height": 900})
    page = ctx.pages[0]
    page.goto("https://www.google.com/maps/search/" + quote_plus("COVERT BUICK GMC Austin TX") + "?hl=en")
    page.wait_for_selector('button[data-item-id="oh"]', timeout=20000)
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=20000); page.wait_for_timeout(2500)
    print("days visible before:", has_week(page))
    page.locator('button[data-item-id="oh"]').click()
    try:
        page.wait_for_function("()=>/Monday[\s\S]*Sunday|Sunday[\s\S]*Monday/.test(document.body.innerText)", timeout=8000)
    except Exception as e:
        print("A) click oh: no week text")
    print("after click oh:", has_week(page))
    if has_week(page) < 7:
        page.get_by_role("tab", name=re.compile("About")).click(); page.wait_for_timeout(2500)
        print("B) about tab:", has_week(page))
    txt = page.inner_text("body")
    i = txt.find("Monday")
    print("TEXT around Monday:", repr(txt[max(0,i-200):i+400]))
    h = page.content()
    for m in list(re.finditer("Monday", h))[:2]:
        k = m.start(); print("HTML:", re.sub(r"\s+", " ", h[max(0,k-500):k+300])); print()
    page.screenshot(path=str(out / "maps_hours_try.png"))
    (out / "maps_hours_try.html").write_text(h, encoding="utf-8")
    ctx.close()
