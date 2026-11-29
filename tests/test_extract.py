"""
Step 5 checks: field extraction against REAL captured Google pages (tests/fixtures, account info
redacted) plus small synthetic pages for cases we couldn't capture live (an "Add website" prompt).
Pages are loaded offline: JavaScript is off and all network requests are blocked.
"""
import http.server
import threading
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from audit import evidence, extract

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def offline(browser):
    ctx = browser.new_context(java_script_enabled=False)
    ctx.route("**/*", lambda r: r.abort())
    page = ctx.new_page()
    yield page
    ctx.close()


def load(page, name):
    page.set_content((FIX / name).read_text(encoding="utf-8"), wait_until="domcontentloaded")
    return page


def test_overview_fields_displayed_with_supporting_html(offline):
    f = extract.read_overview(load(offline, "covert_primary_overview.html"))
    assert f["name"] == {**f["name"], "status": "displayed", "value": "Covert Buick GMC"}
    assert f["address"]["status"] == "displayed" and "11750" in f["address"]["value"]
    assert f["phone"]["value"]["tel"] == "+15125186718"
    assert f["website"]["value"]["href"].startswith("https://www.covertbuickgmc.com")
    assert f["category"]["value"] == "GMC dealer"
    assert all(f[k]["supporting_text"] for k in ("name", "address", "phone", "website", "category"))


def test_full_week_read_only_for_this_profile(offline):
    page = load(offline, "covert_primary_hours.html")
    h, sections = extract.hours_field(page, "Covert Buick GMC")
    assert h["status"] == "displayed" and h["value"]["complete_week"]
    assert set(h["value"]["by_day"]) == set(extract.DAYS)
    assert h["value"]["by_day"]["Sunday"] == "Closed"
    titles = [s["title"] for s in sections]
    assert "Covert Buick GMC of Austin Service Center" in titles        # department hours kept separate


def test_real_add_hours_prompt_is_explicitly_missing_and_unclaimed(offline):
    # Real page: Google shows "Add missing information > Add hours" as a <div role="button"> with no
    # aria-label. (An earlier version missed it and reported not_observed; found during the 5-row
    # manual verification.)
    page = load(offline, "bokman_buick_overview.html")
    ext = extract.extract_profile(page)
    h = ext["fields"]["hours"]
    assert h["status"] == "explicitly_missing" and h["supporting_text"] == "Add hours"
    st = extract.read_status(page)
    assert st["claim_status"] == "unclaimed" and st["located_in"] == "Rick Bokman Inc"


def test_add_prompts_are_explicitly_missing(offline):
    offline.set_content("""<div role="main"><h1>Test Motors</h1>
        <button data-item-id="address" aria-label="Address: 1 Main St, Town, TX ">1 Main St</button>
        <button aria-label="Add website">Add website</button>
        <button aria-label="Add hours">Add hours</button></div>""")
    ext = extract.extract_profile(offline)
    f = ext["fields"]
    assert f["website"]["status"] == "explicitly_missing" and f["website"]["supporting_text"] == "Add website"
    assert f["hours"]["status"] == "explicitly_missing"
    assert f["phone"]["status"] == "not_observed"           # no value AND no prompt
    assert f["address"]["status"] == "displayed"


def test_broken_selectors_give_not_observed_and_layout_flag(offline):
    load(offline, "covert_primary_overview.html")
    broken = {**extract.SELECTORS, **{k: "#__broken__" for k in ("address", "phone", "website", "category", "hours_button")}}
    ext = extract.extract_profile(offline, broken)
    assert {ext["fields"][k]["status"] for k in ("address", "phone", "website", "category")} == {"not_observed"}
    assert ext["layout_suspect"] is True


def test_google_redirect_links_are_unwrapped():
    assert extract.unwrap_google_url("https://www.google.com/url?q=https://dealer.example/&sa=U") == "https://dealer.example/"
    assert extract.unwrap_google_url("https://dealer.example/x") == "https://dealer.example/x"


def test_redaction_removes_account_identity_but_not_business_text():
    html = ('<meta name="og-profile-acct" content="someone@gmail.com"><a aria-label="Google Account: Pat Doe '
            '(someone@gmail.com)"></a>["Pat"] <img src="https://lh3.googleusercontent.com/a/ACg8abc=s64">'
            '<div style="background-image: url(&quot;//lh3.googleusercontent.com/a/ACg8xyz=w36&quot;)"></div>'
            '<h1>Patriot Buick GMC</h1>')
    out, rep = evidence.redact_account(html)
    assert "someone@gmail.com" not in out and "Pat Doe" not in out and '"Pat"' not in out
    assert "googleusercontent.com/a/" not in out
    assert "Patriot Buick GMC" in out                       # business data untouched
    assert rep["replacements"] >= 4


def test_website_check_follows_redirect_chain(browser):
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/old":
                self.send_response(301); self.send_header("Location", "/new"); self.end_headers()
            else:
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers()
                self.wfile.write(b"<title>Dealer Home</title>ok")
        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    ctx = browser.new_context()
    try:
        r = extract.check_website(ctx, f"{base}/old", gmc_url=base)
    finally:
        ctx.close(); srv.shutdown()
    assert r["redirect_chain"] == [f"{base}/old", f"{base}/new"]
    assert r["final_url"] == f"{base}/new" and r["redirected"] and r["verdict"] == "ok"
    assert r["title"] == "Dealer Home"



def test_hours_status_line_is_not_a_department_name():
    assert extract.is_hours_status("Closed · Opens 9 AM Mon")
    assert extract.is_hours_status("Open 24 hours")
    assert not extract.is_hours_status("Covert Buick GMC of Austin Service Center")
    assert not extract.is_hours_status("Opelika Chevrolet Buick GMC")


def test_add_prompt_wordings_seen_on_real_pages():
    rx = extract.ADD_PROMPTS
    assert rx["phone"].search("Add place's phone number")          # Team One Chev, Coggin Parts, Spurr Auto Group
    assert rx["phone"].search("Add phone number") and rx["phone"].search("Add a phone")
    assert rx["website"].search("Add website") and rx["hours"].search("Add hours")
    assert rx["hours"].search("Add opening hours")
    for not_a_prompt in ("Add a label", "Add photos & videos", "Add a photo", "Add missing information",
                         "Suggest an edit", "Phone: (512) 518-6718"):
        assert not any(r.search(not_a_prompt) for r in rx.values()), not_a_prompt


def test_add_prompt_with_icon_on_its_own_line_like_the_live_page(offline):
    # Live Google: innerText is "\ue0b0\nAdd place's phone number" (icon on its own line under Google's CSS).
    offline.set_content("""<div role="main"><h1>Parts Dept</h1>
        <div role="button" jsaction="pane.x.suggestPhone"><div style="display:block"><span>\ue0b0</span></div>
             <div style="display:block"><span>Add place's phone number</span></div></div>
        <div role="button" jsaction="pane.x.suggestHoursEdit"><div style="display:block">\ue8b5</div>
             <div style="display:block">Add hours</div></div>
        <div role="button"><div style="display:block">\ue892</div><div style="display:block">Add a label</div></div></div>""")
    found = extract._add_prompts(offline)
    assert found == {"phone": "Add place's phone number", "hours": "Add hours"}
