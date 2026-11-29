"""
Live probe: how do Google's 'Add …' prompts come through in the tool's real (signed-in) browser?
Usage: python tools/probe_add_prompts.py <cid> [<cid> ...]
Prints the raw innerText / textContent of every element in the info panel whose text contains 'Add ',
and what extract._add_prompts() detects.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright  # noqa: E402

from audit import extract  # noqa: E402
from audit.browser import open_worker_context  # noqa: E402

with sync_playwright() as p:
    ctx = open_worker_context(p, "probe")
    page = ctx.new_page()
    for cid in sys.argv[1:]:
        page.goto(f"https://www.google.com/maps?cid={cid}&hl=en")
        page.wait_for_url(re.compile(r"/maps/place/"), timeout=30000)
        page.wait_for_selector("h1", timeout=15000)
        page.wait_for_timeout(3000)
        print(f"== {page.locator('h1').first.inner_text()}  (cid {cid})")
        raw = page.locator("[role='main'] [role='button'], [role='main'] button").evaluate_all(
            "els => els.filter(e => /Add /.test(e.textContent || '')).map(e => ({"
            "tag: e.tagName, aria: e.getAttribute('aria-label'), inner: e.innerText, text: e.textContent}))")
        for r in raw:
            print("   ", json.dumps(r, ensure_ascii=True))
        print("   _add_prompts() ->", extract._add_prompts(page))
    ctx.close()
