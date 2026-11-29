"""Step 8 checks: audit status vs profile health, findings, and GMC data used only for comparison."""
import json

import pytest

from audit import db, findings

FULL_WEEK = {d: "9 AM–6 PM" for d in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]}


@pytest.fixture
def con(tmp_path):
    c = db.connect(tmp_path / "f.db")
    return c


def add_dealer(con, did="D1", name="TEST BUICK GMC", sales="512-555-0100", website="https://www.testgmc.com"):
    src = {"gm_dealer_id": did, "dealer_name": name, "address": "100 MAIN ST", "city": "Austin", "state": "TX",
           "zip": "78701", "sales_phone": sales, "service_phone": "", "website": website,
           "latitude": "30.0", "longitude": "-97.0"}
    con.execute("INSERT INTO dealers VALUES (?,?,?,?,?,?,?,?,?)",
                (did, name, "100 MAIN ST", "Austin", "TX", "78701", json.dumps(src), "x", "t"))
    con.execute("INSERT INTO jobs (dealer_id, status, max_attempts, updated_utc) VALUES (?, 'pending', 3, 't')", (did,))


def finish(con, did="D1", fail=None):
    j = db.claim_job(con, "w1", only_dealer=did)
    if fail:
        for _ in range(3):
            db.fail_attempt(con, did, j["attempt_id"], "w1", fail, "blocked")
            j = db.claim_job(con, "w1", only_dealer=did)
            if j is None:
                break
        return None
    return j


def add_profile(con, did, aid, name="Test Buick GMC", role="primary", fields=None, claim="not_stated",
                website_verdict="ok", final_domain="testgmc.com", phone="+15125550100", status="operational_or_not_stated",
                address="100 Main St, Austin, TX 78701"):
    pid = f"cid:{abs(hash(name)) % 10**9}"
    db.upsert_profile(con, did, aid, {"google_profile_id": pid, "belongs": True, "role": role, "route": "maps_name",
                                      "name": name, "address": address, "category": "GMC dealer", "ids": {},
                                      "attribution": {"same_address": True, "reasons": ["same street address"]},
                                      "url": "https://maps/x", "evidence": ["D1/attempt_01/03_profile"]})
    f = {"name": ("displayed", name), "address": ("displayed", address),
         "phone": ("displayed", {"display": "(512) 555-0100", "tel": phone}),
         "website": ("displayed", {"href": "https://www." + final_domain}),
         "category": ("displayed", "GMC dealer"),
         "hours": ("displayed", {"by_day": FULL_WEEK, "complete_week": True})}
    f.update(fields or {})
    ext = {"fields": {k: {"status": st, "value": v, "supporting_text": "Add hours" if st == "explicitly_missing" else "x",
                          "note": "n"} for k, (st, v) in f.items()},
           "status": {"business_status": status, "claim_status": claim}, "hours_sections": [], "layout_suspect": False}
    wc = {"checked": True, "verdict": website_verdict, "listed_url": "https://www." + final_domain,
          "final_url": "https://www." + final_domain, "final_domain": final_domain,
          "gmc_record_domain": "testgmc.com", "matches_gmc_record": final_domain == "testgmc.com", "http_status": 200}
    db.save_extraction(con, did, pid, ext, wc)


def test_completed_review_with_missing_hours_is_completed_and_gaps_found(con):
    add_dealer(con); j = finish(con)
    add_profile(con, "D1", j["attempt_id"], fields={"hours": ("explicitly_missing", None)})
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    assert r["audit_status"] == "Completed" and r["profile_health"] == "Gaps found"
    f = [x for x in r["findings"] if x["kind"] == "field_missing"][0]
    assert "hours" in f["recommended_action"] and f["evidence_dirs"]


def test_blocked_dealer_is_failed_audit_with_unknown_health_never_no_profile(con):
    add_dealer(con); finish(con, fail="all_routes_failed")
    r = findings.dealer_findings(con, "D1")
    assert r["audit_status"] == "Failed" and r["profile_health"] == "Unknown"
    assert not any(f["kind"] == "no_profile" for f in r["findings"])
    assert r["review_items"]


def test_no_profile_after_completed_routes_is_needs_attention(con):
    add_dealer(con); j = finish(con)
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    assert r["audit_status"] == "Completed" and r["profile_health"] == "Needs attention"
    assert r["findings"][0]["kind"] == "no_profile"


def test_clean_dealer_is_ok(con):
    add_dealer(con); j = finish(con)
    add_profile(con, "D1", j["attempt_id"])
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    assert (r["audit_status"], r["profile_health"], r["findings"]) == ("Completed", "OK", [])


def test_layout_change_makes_audit_partial(con):
    add_dealer(con); j = finish(con)
    add_profile(con, "D1", j["attempt_id"], fields={"address": ("not_observed", None)})
    db.add_observation(con, "D1", j["attempt_id"], {"route": "extract", "outcome": "layout_changed"})
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    assert r["audit_status"] == "Partial"
    assert any("layout" in i for i in r["review_items"])


def test_phone_conflict_uses_gmc_only_for_comparison(con):
    add_dealer(con, sales="512-555-9999"); j = finish(con)
    add_profile(con, "D1", j["attempt_id"])
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    c = [f for f in r["findings"] if f["kind"] == "conflict_phone"][0]
    assert "Google shows (512) 555-0100" in c["detail"] and "comparison only" in c["detail"]
    # the stored Google phone field is still Google's number, never GMC's
    v = json.loads(con.execute("SELECT value FROM fields WHERE field_name='phone'").fetchone()[0])
    assert v["tel"] == "+15125550100"


def test_closed_primary_and_unclaimed_brand(con):
    add_dealer(con); j = finish(con)
    add_profile(con, "D1", j["attempt_id"], status="permanently_closed")
    add_profile(con, "D1", j["attempt_id"], name="Buick at Test", role="brand", claim="unclaimed")
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    kinds = {(f["kind"], f["severity"]) for f in r["findings"]}
    assert ("permanently_closed", "high") in kinds and ("unclaimed", "low") in kinds
    assert r["profile_health"] == "Needs attention"


def test_website_redirect_is_low_with_final_url_in_action(con):
    add_dealer(con); j = finish(con)
    add_profile(con, "D1", j["attempt_id"], website_verdict="redirects_to_other_domain")
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    r = findings.dealer_findings(con, "D1")
    f = [x for x in r["findings"] if x["kind"] == "website_redirect"][0]
    assert f["severity"] == "low" and "https://www.testgmc.com" in f["recommended_action"]



def test_name_word_order_is_not_a_difference(con):
    add_dealer(con, name="CHEVROLET GMC OF SANGER"); j = finish(con)
    add_profile(con, "D1", j["attempt_id"], name="Sanger Chevrolet GMC")
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    assert not any(f["kind"] == "name_differs" for f in findings.dealer_findings(con, "D1")["findings"])



def test_dealer_without_a_job_is_not_started_not_a_crash(con):
    add_dealer(con)
    con.execute("DELETE FROM jobs")
    r = findings.dealer_findings(con, "D1")
    assert r["audit_status"] == "Not started" and r["profile_health"] == "Unknown"
