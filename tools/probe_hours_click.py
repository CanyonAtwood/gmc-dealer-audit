"""R5 probe: which way of activating the hours row actually opens the weekly-hours pane?"""
import re, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from audit.browser import open_worker_context, maps_search_url
def opened(page):
    return "Wednesday" in page.inner_text("body")
with sync_playwright() as p:
    ctx = open_worker_context(p, "probe")
    page = ctx.new_page()
    page.goto(maps_search_url("Covert Buick GMC Austin TX"))
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=20000)
    btn = page.locator('button[data-item-id="oh"]')
    btn.wait_for(timeout=15000)
    page.wait_for_timeout(3000)
    methods = [
        ("click", lambda: btn.click()),
        ("enter", lambda: (btn.focus(), page.keyboard.press("Enter"))),
        ("mouse", lambda: (lambda b: (page.mouse.move(b["x"] + b["width"] - 30, b["y"] + b["height"] / 2),
                                      page.mouse.down(), page.mouse.up()))(btn.bounding_box())),
        ("chevron", lambda: btn.locator("xpath=..").locator("span, div").last.click()),
        ("dispatch", lambda: btn.dispatch_event("click")),
    ]
    for name, fn in methods:
        try:
            fn(); page.wait_for_timeout(3000)
        except Exception as e:
            print(name, "error", str(e)[:120]); continue
        print(name, "-> opened:", opened(page))
        if opened(page):
            page.screenshot(path="state/probe/R5_hours_open.png")
            (Path("state/probe") / "R5_hours_open.html").write_text(page.content(), encoding="utf-8")
            break
    ctx.close()
