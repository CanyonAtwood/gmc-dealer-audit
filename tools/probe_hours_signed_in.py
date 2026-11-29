"""R5 probe: signed-in worker browser opens the hours pane and reads all 7 days + department entries."""
import re, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from audit.browser import open_worker_context, maps_search_url, DAYS
out = Path("state/probe")
with sync_playwright() as p:
    ctx = open_worker_context(p, "probe")
    page = ctx.new_page()
    page.goto(maps_search_url("Covert Buick GMC Austin TX"))
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=20000)
    page.wait_for_selector('button[data-item-id="oh"], [data-item-id="oh"]', timeout=15000)
    page.wait_for_timeout(1500)
    page.locator('[data-item-id="oh"]').first.click()
    page.wait_for_timeout(4000); page.screenshot(path=str(out / "R5_after_click.png"))
    print("OH ELEMENTS:", page.locator("[data-item-id=\"oh\"]").evaluate_all("els=>els.map(e=>e.tagName+' '+(e.getAttribute('aria-label')||''))"))
    print("Wednesday in text:", "Wednesday" in page.inner_text("body"))
    raise SystemExit
    page.wait_for_timeout(1000)
    page.screenshot(path=str(out / "R5_hours_pane.png"))
    h = page.content(); (out / "R5_hours_pane.html").write_text(h, encoding="utf-8")
    rows = page.locator("table tr").evaluate_all(
        "trs => trs.map(tr => [...tr.querySelectorAll('td')].map(td => td.innerText.trim()))")
    print("TABLE ROWS:", json.dumps([r for r in rows if r and any(d in r[0] for d in DAYS)], ensure_ascii=False))
    labels = page.locator("[aria-label]").evaluate_all(
        "els => els.map(e => e.getAttribute('aria-label')).filter(a => /day/.test(a)).slice(0, 12)")
    print("DAY ARIA-LABELS:", json.dumps(labels, ensure_ascii=False))
    for m in list(re.finditer("Wednesday", h))[:1]:
        i = m.start(); print("HTML:", re.sub(r"\s+", " ", h[max(0, i-600):i+200]))
    ctx.close()
