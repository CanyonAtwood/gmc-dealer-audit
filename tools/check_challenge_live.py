"""Checkpoint 4: point the tool's real browser at Google's challenge page and show how it's recorded."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from playwright.sync_api import sync_playwright
from audit import google
from audit.browser import open_worker_context
with sync_playwright() as p:
    ctx = open_worker_context(p, "challenge_test")
    page = ctx.new_page()
    status, final, html, ch = google._goto(page, "https://www.google.com/sorry/index?continue=https://www.google.com/search%3Fq%3Dtest")
    print(json.dumps({"http_status": status, "final_url": final[:90], "recorded_as": ch}, indent=1))
    ctx.close()
