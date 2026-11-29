"""
Browser launching in one place, so login, workers and probes all behave the same way.

* Always visible (headless=False), as the challenge requires.
* Uses the installed Google Chrome when present (channel="chrome"). Google's sign-in page often
  refuses Playwright's bundled Chromium, and real Chrome renders Maps the same way a person sees it.
* The Google login is saved once by `python -m audit login` to state/google_auth.json and loaded into
  each worker's own context. Workers never share one browser profile, so they can run in parallel.
"""
import re
from pathlib import Path
from urllib.parse import quote_plus

from . import config

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
VIEWPORT = {"width": 1366, "height": 900}


def launch(p):
    """Start a visible browser: installed Chrome if possible, otherwise bundled Chromium."""
    try:
        return p.chromium.launch(channel="chrome", headless=False)
    except Exception:
        return p.chromium.launch(headless=False)


def new_context(browser, use_login=True):
    kwargs = {"locale": "en-US", "viewport": VIEWPORT, "timezone_id": "America/Chicago"}
    if use_login and config.AUTH_STATE.exists():
        kwargs["storage_state"] = str(config.AUTH_STATE)
    return browser.new_context(**kwargs)


def maps_search_url(query: str) -> str:
    return f"https://www.google.com/maps/search/{quote_plus(query)}?hl=en"


def is_limited_view(page) -> bool:
    try:
        return "limited view of Google Maps" in page.inner_text("body", timeout=3000)
    except Exception:
        return False


def interactive_login():
    """Open a visible Chrome window, let the user sign in, then save the session for the workers."""
    from playwright.sync_api import sync_playwright

    config.STATE_DIR.mkdir(parents=True, exist_ok=True)
    profile = config.STATE_DIR / "browser_profiles" / "login"
    with sync_playwright() as p:
        try:
            ctx = p.chromium.launch_persistent_context(str(profile), channel="chrome", headless=False,
                                                       locale="en-US", viewport=VIEWPORT)
        except Exception:
            ctx = p.chromium.launch_persistent_context(str(profile), headless=False,
                                                       locale="en-US", viewport=VIEWPORT)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto("https://accounts.google.com/ServiceLogin?hl=en&continue=https://www.google.com/maps?hl=en")
        print("\n  A Chrome window is open. Sign in to Google there.")
        print("  (A secondary Google account is recommended.)")
        input("  When Google Maps shows you as signed in, come back here and press Enter... ")

        # check the full view is unlocked on a known place before saving
        page.goto(maps_search_url("Covert Buick GMC Austin TX"))
        try:
            page.wait_for_url(re.compile(r"/maps/place/"), timeout=20000)
            page.wait_for_timeout(2500)
        except Exception:
            pass
        limited = is_limited_view(page)
        ctx.storage_state(path=str(config.AUTH_STATE))
        ctx.close()
    print(f"  saved login -> {config.AUTH_STATE}")
    print("  full Maps view:", "NO (still limited, try signing in again)" if limited else "YES")
    return not limited
