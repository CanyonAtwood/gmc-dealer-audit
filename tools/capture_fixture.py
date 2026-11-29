"""
Capture a real signed-in Maps profile as test fixtures (account identity redacted):
  tests/fixtures/<name>_overview.html   the profile as first shown
  tests/fixtures/<name>_hours.html      after the hours pane is opened (main-profile only)
Usage: python tools/capture_fixture.py <cid> <name>
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright

from audit import extract
from audit.browser import open_worker_context
from audit.evidence import account_identities, redact_account

cid, name = sys.argv[1], sys.argv[2]
out = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
with sync_playwright() as p:
    ctx = open_worker_context(p, "fixture")
    page = ctx.new_page()
    page.goto(f"https://www.google.com/maps?cid={cid}&hl=en")
    page.wait_for_url(re.compile(r"/maps/place/"), timeout=30000)
    page.wait_for_selector("h1", timeout=15000)
    page.wait_for_timeout(3000)
    html = page.content()
    ids = account_identities(html)
    red, rep = redact_account(html)
    (out / f"{name}_overview.html").write_text(red, encoding="utf-8")
    print("overview redaction:", rep)
    if extract.open_hours_pane(page) and page.locator('[data-item-id="oh"]').count() == 0:
        red, rep = redact_account(page.content(), ids)
        (out / f"{name}_hours.html").write_text(red, encoding="utf-8")
        print("hours redaction:", rep)
    ctx.close()
for f in out.glob(f"{name}_*.html"):
    t = f.read_text(encoding="utf-8")
    leaks = [i for i in ids if i in t]
    print(f.name, len(t), "LEAK" if leaks else "clean")
