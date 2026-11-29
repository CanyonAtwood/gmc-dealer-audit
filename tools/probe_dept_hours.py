"""Probe: how does a department profile show its hours?"""
import re, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from audit.browser import open_worker_context
with sync_playwright() as p:
    ctx = open_worker_context(p, "probe")
    page = ctx.new_page()
    page.goto("https://www.google.com/maps?cid=" + (sys.argv[1] if len(sys.argv) > 1 else "9341191035487761774") + "&hl=en")
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=30000)
    page.wait_for_selector("h1", timeout=15000); page.wait_for_timeout(4000)
    page.screenshot(path="state/probe/cid_" + (sys.argv[1] if len(sys.argv) > 1 else "x") + ".png")
    print("data-item-ids:", page.locator("[data-item-id]").evaluate_all("els=>els.map(e=>e.getAttribute('data-item-id'))"))
    print("hour-ish labels:", page.locator("[aria-label]").evaluate_all(
        "els=>els.map(e=>e.getAttribute('aria-label')).filter(a=>/hour|Open|Closed|AM|PM/.test(a)).slice(0,15)"))
    ctx.close()
