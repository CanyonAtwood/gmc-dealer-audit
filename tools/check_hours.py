"""R5/R6 check: a worker (own profile copy) opens a place and reads the full week + department sections.
Usage: python tools/check_hours.py <worker_id> "<maps query>"
"""
import re, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from audit.browser import open_worker_context, maps_search_url, is_limited_view

wid, query = sys.argv[1], sys.argv[2]
t0 = time.time()
with sync_playwright() as p:
    ctx = open_worker_context(p, wid)
    page = ctx.new_page()
    page.goto(maps_search_url(query))
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=30000)
    btn = page.locator('button[data-item-id="oh"]')
    btn.wait_for(timeout=20000)
    week = page.locator('button[data-value][jsaction*="openhours"]')
    for attempt, how in enumerate(["click", "enter", "click", "enter"], 1):
        if week.count() >= 7:
            break
        btn.click() if how == "click" else (btn.focus(), page.keyboard.press("Enter"))
        try:
            week.nth(6).wait_for(state="attached", timeout=4000)
        except Exception:
            pass
    main_week = page.locator('table').first.locator('button[data-value]').evaluate_all(
        "bs => bs.map(b => b.getAttribute('data-value'))")
    sections = page.locator('[aria-label="Show open hours for the week"]').evaluate_all(
        "els => els.map(e => e.closest('[role=button]').innerText.trim())")
    print(json.dumps({"worker": wid, "query": query, "url": page.url[:120], "limited_view": is_limited_view(page),
                      "opened_with_attempts": attempt, "main_week": main_week,
                      "department_sections": sections, "seconds": round(time.time() - t0, 1)}, ensure_ascii=False, indent=1))
    ctx.close()
