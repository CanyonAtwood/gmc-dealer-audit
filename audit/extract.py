"""
Read the 6 public fields from an open Google Maps profile (Step 5).

Every field gets exactly ONE status:
  displayed           Google shows a value. We keep the value plus the element's text/HTML as support.
  explicitly_missing  Google shows an "Add ..." prompt for it (e.g. "Add website", "Add hours").
  not_observed        the page loaded but neither a value nor an "Add" prompt was found.
  collection_failure  reading the field itself failed (timeout, page gone, ...).

Only Google's own page is used. A dealer website's phone number or hours are NEVER copied into
these fields. The website check (redirects) is stored separately and doesn't change any field.

Order matters: the hours pane REPLACES the overview panel, so we read name, category, address,
phone and website first, and open hours last.
"""
import re
from urllib.parse import parse_qs, urlparse

FIELDS = ["name", "address", "phone", "website", "category", "hours"]
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Stable hooks observed on live pages (DECISIONS.md D6/D8). Kept in one dict so a changed layout
# is easy to see, and so the layout-change demo can break one on purpose.
SELECTORS = {
    "name": "h1",
    "address": 'button[data-item-id="address"]',
    "phone": 'button[data-item-id^="phone:tel:"]',
    "website": 'a[data-item-id="authority"]',
    "category": 'button[jsaction*="category"]',
    "hours_button": 'button[data-item-id="oh"], [data-item-id="oh"]',
    "hours_day": 'button[data-value][jsaction*="openhours"], button[data-value][aria-label$="Copy open hours"]',
}
# Google words these prompts several ways ("Add website", "Add hours", "Add place's phone number"),
# so: a short label that starts with "Add" and names the field anywhere after it.
ADD_PROMPTS = {
    "address": re.compile(r"^add\b[^.]{0,30}\baddress\b", re.I),
    "phone": re.compile(r"^add\b[^.]{0,30}\bphone\b", re.I),
    "website": re.compile(r"^add\b[^.]{0,30}\bwebsite\b", re.I),
    "hours": re.compile(r"^add\b[^.]{0,30}\bhours\b", re.I),
    "category": re.compile(r"^add\b[^.]{0,30}\bcategor(y|ies)\b", re.I),
}
# Demo / test hook: AUDIT_BREAK_SELECTORS=address,phone replaces those selectors with one that
# matches nothing, to show how a changed Google layout is reported (not_observed + layout_changed).
import os as _os
for _f in filter(None, _os.environ.get("AUDIT_BREAK_SELECTORS", "").split(",")):
    if _f.strip() in SELECTORS:
        SELECTORS[_f.strip()] = "#__deliberately_broken_selector__"

PREFIX = {"address": r"^Address:\s*", "phone": r"^Phone:\s*", "website": r"^Website:\s*"}


def _field(status, value=None, support=None, note=None):
    return {"status": status, "value": value, "supporting_text": support, "note": note}


def _snippet(loc, n=1500):
    try:
        return loc.evaluate("e => e.outerHTML")[:n]
    except Exception:
        return None


def _add_prompts(page) -> dict:
    """Find Google's 'Add website' / 'Add hours' style prompts in the info panel.

    The prompts appear in more than one form: <button aria-label="Add website">, and (under
    "Add missing information") a <div role="button"> with NO aria-label whose visible text is
    "Add hours". So we read aria-label OR visible text of buttons, role=button elements and labelled
    elements. Google's 'suggestHoursEdit' action hook also marks the "Add hours" prompt."""
    found = {}
    labels = page.locator(
        "[role='main'] [aria-label], [role='main'] button, [role='main'] [role='button']"
    ).evaluate_all(
        # The text starts with an icon glyph (e.g. U+E0B0 before "Add place's phone number"). In the LIVE page
        # Google's CSS puts that icon on its own line ("\nAdd …"); offline it's on the same line.
        # So use the whole text with line breaks folded to spaces, then strip the leading non-letters.
        "els => els.map(e => (e.getAttribute('aria-label') || e.textContent || e.innerText || '')"
        ".replace(/\\s+/g, ' ').trim().replace(/^[^A-Za-z0-9]+/, '').trim()).filter(t => t && t.length < 60)")
    for text in labels:
        for field, rx in ADD_PROMPTS.items():
            if field not in found and rx.search(text):
                found[field] = text
    if "hours" not in found:
        hook = page.locator("[role='main'] [jsaction*='suggestHoursEdit']").first
        if hook.count():
            text = re.sub(r"^[^A-Za-z0-9]+", "", " ".join((hook.text_content() or "").split())).strip()
            if ADD_PROMPTS["hours"].search(text):
                found["hours"] = text
    return found


def read_overview(page, selectors=SELECTORS) -> dict:
    """Name, address, phone, website, category: read from the overview panel."""
    out = {}
    try:
        prompts = _add_prompts(page)
    except Exception:
        prompts = {}
    for f in ["name", "address", "phone", "website", "category"]:
        try:
            loc = page.locator(selectors[f]).first
            if loc.count():
                label = loc.get_attribute("aria-label") if f in PREFIX else None
                text = (label or loc.inner_text()).strip()
                value = re.sub(PREFIX.get(f, r"^$"), "", text).strip()
                if f == "website":
                    value = {"label": value, "href": unwrap_google_url(loc.get_attribute("href"))}
                if f == "phone":
                    value = {"display": value, "tel": (loc.get_attribute("data-item-id") or "").replace("phone:tel:", "")}
                out[f] = _field("displayed", value, _snippet(loc))
            elif f in prompts:
                out[f] = _field("explicitly_missing", None, prompts[f], "Google shows an 'Add' prompt")
            else:
                out[f] = _field("not_observed", None, None, f"no element for {selectors[f]!r} and no 'Add' prompt")
        except Exception as e:
            out[f] = _field("collection_failure", None, None, f"{type(e).__name__}: {str(e)[:200]}")
    return out


def read_status(page) -> dict:
    """Closed flags, claimed/unclaimed, and 'Located in' (not among the 6 fields, but audited)."""
    out = {"business_status": "unknown", "claim_status": "not_stated", "located_in": None}
    try:
        head = page.locator("[role='main']").first.inner_text(timeout=5000)[:1500]
        out["business_status"] = "operational_or_not_stated"
        for flag in ("Permanently closed", "Temporarily closed"):
            if flag in head:
                out.update(business_status=flag.lower().replace(" ", "_"), supporting_text=flag)
                break
        claim = page.locator('[data-item-id="merchant"]').first
        if claim.count() and "claim this business" in (claim.inner_text() or "").lower():
            out["claim_status"] = "unclaimed"
            out["claim_support"] = "Google shows 'Claim this business'"
        loc = page.locator('[data-item-id="locatedin"]').first
        if loc.count():
            txt = (loc.get_attribute("aria-label") or loc.inner_text() or "").strip()
            out["located_in"] = re.sub(r"^Located in:\s*", "", txt)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {str(e)[:150]}"
    return out


def open_hours_pane(page, selectors=SELECTORS) -> int:
    """Click/Enter the hours row until the weekly table appears. Returns tries used (0 = no button)."""
    week = page.locator(selectors["hours_day"])
    if week.count() >= 7:
        return 1                      # department profiles show the weekly table inline
    btn = page.locator(selectors["hours_button"]).first
    if not btn.count():
        return 0
    tries = 0
    for how in ("click", "enter", "click", "enter"):
        if week.count() >= 7:
            break
        tries += 1
        try:
            btn.click() if how == "click" else (btn.focus(), page.keyboard.press("Enter"))
            week.nth(6).wait_for(state="attached", timeout=4000)
        except Exception:
            pass
    return max(tries, 1)


def read_hours_sections(page) -> list[dict]:
    """All sections in the open hours pane: [{title, days: ["Monday, 9 AM–8 PM", ...]}]."""
    return page.evaluate("""() => {
        const out = [];
        for (const icon of document.querySelectorAll('[aria-label="Show open hours for the week"]')) {
            const head = icon.closest('[role=button]') || icon.parentElement;
            const lines = head.innerText.split('\\n').map(s => s.trim()).filter(s => /[A-Za-z0-9]/.test(s));
            let box = head.nextElementSibling;
            const days = box ? [...box.querySelectorAll('button[data-value]')].map(b => b.getAttribute('data-value')) : [];
            out.push({title: lines[lines.length - 1] || '', days});
        }
        if (!out.length) {
            const days = [...document.querySelectorAll('table button[data-value]')].map(b => b.getAttribute('data-value'));
            if (days.length) out.push({title: null, days});
        }
        return out;
    }""")


def is_hours_status(title: str) -> bool:
    """'Closed · Opens 9 AM Mon' / 'Open 24 hours' is an hours status line, not a department name."""
    t = (title or "").strip()
    return bool(re.match(r"^(Open|Closed|Closes|Opens)\b", t)) or "·" in t


def hours_field(page, profile_name, add_prompt=None, selectors=SELECTORS) -> tuple[dict, list]:
    """Weekly hours for THIS profile only (department sections belong to other profiles)."""
    try:
        tries = open_hours_pane(page, selectors)
        if tries == 0:
            if add_prompt:
                return _field("explicitly_missing", None, add_prompt, "Google shows an 'Add hours' prompt"), []
            return _field("not_observed", None, None, "no hours row on the profile"), []
        sections = read_hours_sections(page)
        own = next((s for s in sections if s["title"] and s["title"].strip() == profile_name.strip()), None)
        if own is None and sections:
            own = sections[0]
        days = own["days"] if own else []
        by_day = {}
        for d in days:
            day, _, hrs = d.partition(", ")
            if day in DAYS:
                by_day[day] = hrs
        if not by_day:
            return _field("not_observed", None, None, f"hours pane opened after {tries} tries but no day rows"), sections
        missing = [d for d in DAYS if d not in by_day]
        note = "full week" if not missing else f"INCOMPLETE week, missing {missing}"
        return _field("displayed", {"by_day": by_day, "complete_week": not missing},
                      "; ".join(days), f"{note}; pane opened in {tries} tries"), sections
    except Exception as e:
        return _field("collection_failure", None, None, f"{type(e).__name__}: {str(e)[:200]}"), []


def extract_profile(page, selectors=SELECTORS) -> dict:
    """Read all 6 fields + closed status from the profile currently open in `page`."""
    overview = read_overview(page, selectors)
    status = read_status(page)
    name = (overview["name"]["value"] or "") if overview["name"]["status"] == "displayed" else ""
    try:
        add_hours = _add_prompts(page).get("hours")
    except Exception:
        add_hours = None
    hours, sections = hours_field(page, name, add_hours, selectors)
    fields = {**overview, "hours": hours}
    hooks_found = sum(fields[f]["status"] in ("displayed", "explicitly_missing") for f in FIELDS)
    layout_suspect = fields["name"]["status"] == "displayed" and hooks_found <= 2
    return {"fields": fields, "status": status, "hours_sections": sections, "layout_suspect": layout_suspect}


# ------------------------------------------------------------------ website check
def unwrap_google_url(href):
    """Google sometimes wraps links as /url?q=<real>. Return the real destination."""
    if not href:
        return href
    p = urlparse(href)
    if p.netloc.endswith("google.com") and p.path == "/url":
        q = parse_qs(p.query).get("q") or parse_qs(p.query).get("url")
        if q:
            return q[0]
    return href


def registrable(host: str) -> str:
    parts = (host or "").lower().split(".")
    parts = parts[1:] if parts and parts[0] == "www" else parts
    return ".".join(parts[-2:]) if len(parts) >= 2 else ".".join(parts)


def check_website(context, url, gmc_url=None, timeout_ms=30000, writer=None, profile_id=None) -> dict:
    """Open the website Google lists, follow HTTP + JavaScript redirects, and record where it lands.
    The result is stored separately; nothing from the dealer site is copied into Google's fields."""
    if not url:
        return {"checked": False, "reason": "no website displayed on Google"}
    page = context.new_page()
    result = {"checked": True, "listed_url": url, "redirect_chain": []}
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        page.wait_for_timeout(2500)                       # let client-side redirects happen
        if resp:
            chain, r = [], resp.request
            while r is not None:
                chain.append(r.url)
                r = r.redirected_from
            result["redirect_chain"] = list(reversed(chain))
            result["http_status"] = resp.status
        result["final_url"] = page.url
        result["title"] = (page.title() or "")[:200]
        listed, final = registrable(urlparse(url).hostname), registrable(urlparse(page.url).hostname)
        result["listed_domain"], result["final_domain"] = listed, final
        result["redirected"] = page.url.rstrip("/") != url.rstrip("/")
        result["same_domain"] = listed == final
        if gmc_url:
            result["gmc_record_domain"] = registrable(urlparse(gmc_url).hostname)
            result["matches_gmc_record"] = final == result["gmc_record_domain"]
        status = result.get("http_status") or 0
        result["verdict"] = ("broken" if status >= 400 else
                             "ok" if result["same_domain"] else "redirects_to_other_domain")
    except Exception as e:
        result.update({"verdict": "unreachable", "error": f"{type(e).__name__}: {str(e)[:200]}",
                       "final_url": page.url if page.url != "about:blank" else None})
    finally:
        if writer is not None:
            try:
                ev = writer.capture(page, "website_check", meta={"website_check": result}, profile_id=profile_id)
                result["evidence_dir"] = ev["dir"]
            except Exception as e:
                result["evidence_error"] = f"{type(e).__name__}: {str(e)[:150]}"
        page.close()
    return result
