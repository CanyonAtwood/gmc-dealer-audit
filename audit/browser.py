"""
Browser launching in one place, so workers, checks and probes all behave the same way.

Why it works like this (see DECISIONS.md D6-D8):
* Always visible (headless=False), as the challenge requires.
* Google refuses to sign in a browser that automation is driving. So a person signs in ONCE, by
  hand, in ordinary Chrome using the profile folder state/browser_profiles/google_master.
* The tool never opens that master profile itself. Each worker gets its OWN COPY
  (state/browser_profiles/worker_<id>), because one Chrome profile can't be opened by two
  browsers at once. That's what makes parallel workers possible.
* Extensions are disabled on every run (Playwright passes --disable-extensions). check_session()
  proves it by reading the real command line from chrome://version, so it's on record.
"""
import re
import shutil
from pathlib import Path
from urllib.parse import quote_plus

from . import config

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
VIEWPORT = {"width": 1366, "height": 900}
PROFILES_DIR = config.STATE_DIR / "browser_profiles"
MASTER_PROFILE = PROFILES_DIR / "google_master"

# Big caches that aren't needed in a worker copy (skipping them keeps copies fast and small).
_SKIP = shutil.ignore_patterns("Cache", "Code Cache", "GPUCache", "GrShaderCache", "ShaderCache",
                               "GraphiteDawnCache", "DawnCache", "Service Worker", "Crashpad",
                               "component_crx_cache", "OptimizationHints", "Safe Browsing",
                               "SingletonLock", "SingletonCookie", "SingletonSocket", "lockfile",
                               "Extensions")


def master_ready() -> bool:
    return (MASTER_PROFILE / "Local State").exists() and (MASTER_PROFILE / "Default").exists()


def prepare_worker_profile(worker_id: str, refresh: bool = True, generation: int = 0) -> Path:
    """Fresh copy of the signed-in master profile for this worker.
    After a browser crash the worker relaunches on a NEW copy (generation 1, 2, ...): a crashed
    Chrome can leave lock files behind that would stop a relaunch on the old folder."""
    if not master_ready():
        raise RuntimeError(
            "No signed-in master profile. Sign in once by hand, see README 'Google sign-in'.")
    dest = PROFILES_DIR / (f"worker_{worker_id}" + (f"_g{generation}" if generation else ""))
    if dest.exists() and refresh:
        shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(MASTER_PROFILE, dest, ignore=_SKIP, dirs_exist_ok=True)
    return dest


def open_worker_context(p, worker_id: str, refresh_profile: bool = True, generation: int = 0):
    """Visible installed Chrome on this worker's own profile copy. Returns a persistent context."""
    profile = prepare_worker_profile(worker_id, refresh_profile, generation)
    return p.chromium.launch_persistent_context(
        str(profile), channel="chrome", headless=False, locale="en-US",
        viewport=VIEWPORT, timezone_id="America/Chicago",
        args=["--disable-extensions"])           # explicit, on top of Playwright's default


def maps_search_url(query: str) -> str:
    return f"https://www.google.com/maps/search/{quote_plus(query)}?hl=en"


def is_limited_view(page) -> bool:
    try:
        return "limited view of Google Maps" in page.inner_text("body", timeout=3000)
    except Exception:
        return False


def check_session(ctx) -> dict:
    """Record the browser's real launch flags and whether Maps gives the full (signed-in) view."""
    page = ctx.new_page()
    page.goto("chrome://version")
    cmdline = page.locator("#command_line").inner_text()
    version = page.locator("#version").inner_text() if page.locator("#version").count() else ""
    page.goto(maps_search_url("Covert Buick GMC Austin TX"))
    try:
        page.wait_for_url(re.compile(r"/maps/place/"), timeout=20000)
        page.wait_for_selector("h1", timeout=10000)
        page.wait_for_timeout(2000)
    except Exception:
        pass
    signed_in = page.locator('a[aria-label^="Google Account"]').count() > 0
    limited = is_limited_view(page)
    page.close()
    return {
        "chrome_version": version.strip(),
        "extensions_disabled": "--disable-extensions" in cmdline,
        "automation_flags": [f for f in ("--enable-automation", "--remote-debugging-pipe",
                                         "--no-sandbox") if f in cmdline],
        "signed_in": signed_in,
        "limited_view": limited,
        "command_line": cmdline,
    }
