"""
Everything that touches Google pages (Step 4). Each function returns what it OBSERVED. It never
guesses, and a failure is reported as a failure rather than as "nothing exists".

Observed facts this module relies on (DECISIONS.md D6, D8):
  * Google Search can answer with a reCAPTCHA page at /sorry/... while the HTTP status is 200.
  * Maps place URLs carry stable IDs: !1s0x<hex>:0x<hex> (the 2nd hex is the CID),
    !16s/g/<mid>, sometimes !19sChIJ... (the place ID), and !3d<lat>!4d<lon>.
  * Profile fields use data-item-id hooks: address, authority (website), phone:tel:..., oh (hours).
  * Maps never goes network-idle, so we always wait for specific elements or URLs.
"""
import re
import time
from urllib.parse import quote_plus, unquote

from playwright.sync_api import TimeoutError as PWTimeout

import os as _os
# Demo / test hook: AUDIT_NAV_TIMEOUT_MS=1 makes every navigation time out, to show that timeouts are
# recorded per route and retried (and never reported as "no profile").
NAV_TIMEOUT_MS = int(_os.environ.get("AUDIT_NAV_TIMEOUT_MS", "30000"))
PACE_SEC = 2.0        # polite pause after each Google navigation (configurable)


# ------------------------------------------------------------------ challenge detection
CHALLENGE_TEXT = ("unusual traffic from your computer network", "detected unusual traffic",
                  "not a robot", "our systems have detected")


def detect_challenge(url: str, html: str) -> dict | None:
    """Return details if this page is a Google block/challenge, whatever the HTTP status was."""
    u = (url or "").lower()
    h = (html or "").lower()
    reasons = []
    if "/sorry/" in u or "google.com/sorry" in u:
        reasons.append("url:/sorry/")
    if "consent.google." in u:
        reasons.append("url:consent_interstitial")
    if "recaptcha" in h and ("g-recaptcha" in h or "recaptcha/api" in h or "recaptcha/enterprise" in h):
        reasons.append("html:recaptcha")
    for t in CHALLENGE_TEXT:
        if t in h:
            reasons.append(f"text:{t}")
    if not reasons:
        return None
    kind = "consent_interstitial" if reasons == ["url:consent_interstitial"] else "challenge_page"
    return {"kind": kind, "reasons": reasons}


# ------------------------------------------------------------------ IDs from Maps URLs
def parse_place_ids(url: str) -> dict:
    u = unquote(url or "")
    out = {}
    m = re.search(r"!1s(0x[0-9a-f]+):(0x[0-9a-f]+)", u)
    if m:
        out["feature_id"] = f"{m.group(1)}:{m.group(2)}"
        out["cid"] = str(int(m.group(2), 16))
    m = re.search(r"!16s(/g/[A-Za-z0-9_]+|/m/[A-Za-z0-9_]+)", u)
    if m:
        out["kg_mid"] = m.group(1)
    m = re.search(r"!19s(ChIJ[A-Za-z0-9_-]+)", u)
    if m:
        out["place_id"] = m.group(1)
    m = re.search(r"!3d(-?\d+\.\d+)!4d(-?\d+\.\d+)", u)
    if m:
        out["lat"], out["lon"] = float(m.group(1)), float(m.group(2))
    return out


def profile_key(ids: dict) -> str | None:
    """The identifier we use for a Google profile: CID first, then place ID / KG id."""
    if ids.get("cid"):
        return f"cid:{ids['cid']}"
    if ids.get("place_id"):
        return f"place_id:{ids['place_id']}"
    if ids.get("kg_mid"):
        return f"kg:{ids['kg_mid']}"
    return None


# ------------------------------------------------------------------ navigation helpers
# Set by the worker: called before every Google navigation so ALL workers share one pace
# (see db.reserve_nav_slot). None = only the per-worker PACE_SEC applies.
before_nav = None


def _goto(page, url):
    """Navigate and return (http_status, final_url, html, challenge). Raises on timeout."""
    if before_nav is not None:
        before_nav()
    resp = page.goto(url, wait_until="domcontentloaded", timeout=NAV_TIMEOUT_MS)
    status = resp.status if resp else None
    try:
        html = page.content()
    except Exception:
        html = ""
    return status, page.url, html, detect_challenge(page.url, html)


def _observation(route, query, url, status=None, outcome="ok", detail=None, candidates=None):
    return {"route": route, "query": query, "url": url, "http_status": status, "outcome": outcome,
            "detail": detail, "candidates": candidates or [],
            "observed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}


# ------------------------------------------------------------------ route: Google Search
def google_search(page, query: str) -> dict:
    url = f"https://www.google.com/search?q={quote_plus(query)}&hl=en&gl=us"
    status, final, html, ch = _goto(page, url)
    time.sleep(PACE_SEC)
    if ch:
        return _observation("google_search", query, final, status, ch["kind"], ch["reasons"])
    # Maps links / local IDs that the Search page exposes for businesses
    cands, seen = [], set()
    for m in re.finditer(r'(?:ludocid|cid)=(\d{6,})', html):
        if m.group(1) not in seen:
            seen.add(m.group(1))
            cands.append({"name": None, "url": f"https://www.google.com/maps?cid={m.group(1)}&hl=en",
                          "ids": {"cid": m.group(1)}})
    outcome = "ok" if cands else "no_business_panel"
    return _observation("google_search", query, final, status, outcome, None, cands[:5])


# ------------------------------------------------------------------ route: Maps search
def maps_search(page, query: str, route: str, max_results: int = 6) -> dict:
    url = f"https://www.google.com/maps/search/{quote_plus(query)}?hl=en"
    status, final, html, ch = _goto(page, url)
    if ch:
        time.sleep(PACE_SEC)
        return _observation(route, query, final, status, ch["kind"], ch["reasons"])
    try:
        page.wait_for_function(
            """() => location.pathname.includes('/maps/place/')
                     || document.querySelector('div[role="feed"]')
                     || /can't find|No results/i.test(document.body.innerText)""",
            timeout=NAV_TIMEOUT_MS)
    except PWTimeout:
        return _observation(route, query, page.url, status, "timeout", "no place, list or no-result message")
    time.sleep(PACE_SEC)
    if "/maps/place/" in page.url:
        page.wait_for_selector("h1", timeout=15000)
        return _observation(route, query, page.url, status, "ok", "single_place",
                            [{"name": page.locator("h1").first.inner_text().strip(),
                              "url": page.url, "ids": parse_place_ids(page.url)}])
    links = page.locator("div[role='feed'] a[href*='/maps/place/']").evaluate_all(
        "els => els.map(e => ({name: e.getAttribute('aria-label'), url: e.href}))")
    cands, seen = [], set()
    for l in links:
        ids = parse_place_ids(l["url"])
        k = profile_key(ids)
        if k and k not in seen:
            seen.add(k)
            cands.append({"name": l["name"], "url": l["url"], "ids": ids})
    outcome = "ok" if cands else "no_results"
    return _observation(route, query, page.url, status, outcome, "result_list", cands[:max_results])


# ------------------------------------------------------------------ open one profile
def open_place(page, url: str) -> dict:
    """Open a Maps profile and read just enough to decide whether it belongs to the dealer.
    (The full 6-field extraction with evidence is Step 5.)"""
    status, final, html, ch = _goto(page, url)
    if ch:
        time.sleep(PACE_SEC)
        return {"ok": False, "outcome": ch["kind"], "detail": ch["reasons"], "url": final}
    try:
        page.wait_for_url(re.compile(r"/maps/place/"), timeout=NAV_TIMEOUT_MS)
        page.wait_for_selector("h1", timeout=15000)
    except PWTimeout:
        return {"ok": False, "outcome": "timeout", "detail": "place page did not render", "url": page.url}
    time.sleep(PACE_SEC)

    def attr(sel, name="aria-label"):
        loc = page.locator(sel).first
        return loc.get_attribute(name) if loc.count() else None

    address = attr('button[data-item-id="address"]')
    category = page.locator('button[jsaction*="category"]').first
    return {
        "ok": True, "outcome": "ok", "url": page.url, "http_status": status,
        "ids": parse_place_ids(page.url),
        "name": page.locator("h1").first.inner_text().strip(),
        "address": re.sub(r"^Address:\s*", "", address or "").strip() or None,
        "category": category.inner_text().strip() if category.count() else None,
        "website": re.sub(r"^Website:\s*", "", attr('a[data-item-id="authority"]') or "").strip() or None,
        "phone": re.sub(r"^Phone:\s*", "", attr('button[data-item-id^="phone:tel:"]') or "").strip() or None,
    }


def hours_pane_sections(page) -> list[str]:
    """On an open place, open the hours pane and list its section titles (main + departments)."""
    btn = page.locator('button[data-item-id="oh"]')
    if not btn.count():
        return []
    week = page.locator('button[data-value][jsaction*="openhours"]')
    for how in ("click", "enter", "click", "enter"):
        if week.count() >= 7:
            break
        try:
            btn.click() if how == "click" else (btn.focus(), page.keyboard.press("Enter"))
            week.nth(6).wait_for(state="attached", timeout=4000)
        except Exception:
            pass
    raw = page.locator('[aria-label="Show open hours for the week"]').evaluate_all(
        "els => els.map(e => (e.closest('[role=button]') || e.parentElement).innerText)")
    # innerText starts with an icon glyph on its own line; keep the last real line (the title)
    titles = []
    for t in raw:
        lines = [ln.strip() for ln in t.splitlines() if ln.strip() and any(ch.isalnum() for ch in ln)]
        if lines:
            titles.append(lines[-1])
    return titles
