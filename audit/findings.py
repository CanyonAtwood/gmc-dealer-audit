"""
Turn collected data into findings and recommended actions (Step 8).

Two SEPARATE verdicts per dealer (the challenge: "distinguish completed audit reviews from actual
business-profile gaps; a completed review can still identify missing information"):

  audit_status    did WE finish checking?      Completed / Partial / Failed / Not started
  profile_health  what did we FIND on Google?  OK / Gaps found / Needs attention / Unknown
                  (Unknown whenever the audit didn't complete: we never guess)

GMC's own dealer record (the official list) is used only for COMPARISON. A difference is reported
as a conflict. GMC or dealer-website data is never presented as something Google displays.
"""
import json
import re

from . import match
from .extract import DAYS

FIELDS = ["name", "address", "phone", "website", "category", "hours"]
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
FAIL_OUTCOMES = {"challenge_page", "consent_interstitial", "timeout", "error"}

ACTIONS = {
    "no_profile": "Search Google Maps by hand to confirm; if none exists, create and verify a Google Business Profile for the dealership.",
    "permanently_closed": "Confirm the store is open; if so, ask Google Business Profile support to reinstate the listing.",
    "temporarily_closed": "If the store is open, remove the 'temporarily closed' status in Google Business Profile.",
    "possible_duplicate": "Review both listings; keep the verified one and request removal or merge of the duplicate.",
    "field_missing": "Add the missing {field} in Google Business Profile (Google shows an 'Add' prompt).",
    "field_not_observed": "Check the listing by hand: {field} was not shown on Google and no 'Add' prompt was seen.",
    "hours_incomplete": "Complete the weekly hours in Google Business Profile (missing: {days}).",
    "unclaimed": "Claim and verify this listing so the dealership controls its information.",
    "website_redirect": "Update the listed website to the final destination ({final}) to avoid a redirect.",
    "website_broken": "Fix the listed website: it {problem}.",
    "conflict_phone": "Confirm the correct phone number and align Google with the dealer record.",
    "conflict_address": "Confirm the correct address and align Google with the dealer record.",
    "conflict_website": "Confirm the official website and align Google with the dealer record.",
    "name_differs": "Confirm the public business name; align Google and GMC records if one is outdated.",
    "department_address_differs": "Confirm this department's address; it differs from the main store's.",
}


def _j(s, default=None):
    try:
        return json.loads(s) if s else default
    except Exception:
        return default


def _digits(s):
    d = re.sub(r"\D", "", s or "")
    return d[-10:] if len(d) >= 10 else d


def _name_words(s):
    return [w for w in match.words(s) if w not in {"INC", "LLC", "CO", "CORP", "THE", "OF"}]


def _finding(kind, severity, profile=None, detail="", evidence=None, **fmt):
    return {
        "kind": kind, "severity": severity,
        "google_profile_id": profile["google_profile_id"] if profile else None,
        "profile_name": profile["google_name"] if profile else None,
        "role": profile["role"] if profile else None,
        "detail": detail,
        "recommended_action": ACTIONS.get(kind, "Review.").format(**fmt) if fmt else ACTIONS.get(kind, "Review."),
        "evidence_dirs": evidence if evidence is not None else (_j(profile["evidence_json"], []) if profile else []),
    }


def dealer_findings(con, dealer_id) -> dict:
    d = dict(con.execute("SELECT * FROM dealers WHERE dealer_id=?", (dealer_id,)).fetchone())
    src = _j(d["source_row_json"], {})
    job_row = con.execute("SELECT * FROM jobs WHERE dealer_id=?", (dealer_id,)).fetchone()
    job = dict(job_row) if job_row else {"status": "not_queued", "attempt_count": 0, "last_error": None,
                                         "final_disposition": "dealer is on the list but has no collection job"}
    attempts = [dict(r) for r in con.execute("SELECT * FROM attempts WHERE dealer_id=? ORDER BY attempt_id", (dealer_id,))]
    last_ok = next((a["attempt_id"] for a in reversed(attempts) if a["outcome"] == "success"), None)
    obs = [dict(r) for r in con.execute("SELECT * FROM observations WHERE dealer_id=? AND attempt_id IS ? ORDER BY obs_id",
                                        (dealer_id, last_ok))] if last_ok else []
    # only profiles confirmed by the LATEST successful attempt (an older attempt's results can be stale)
    profs = [dict(r) for r in con.execute(
        "SELECT * FROM profiles WHERE dealer_id=? AND belongs=1 AND attempt_id IS ? ORDER BY CASE role WHEN 'primary' THEN 0 "
        "WHEN 'possible_duplicate' THEN 1 WHEN 'brand' THEN 2 ELSE 3 END, profile_pk", (dealer_id, last_ok))]
    rejected = con.execute("SELECT COUNT(*) FROM profiles WHERE dealer_id=? AND belongs=0 AND attempt_id IS ?",
                           (dealer_id, last_ok)).fetchone()[0]
    for p in profs:
        p["fields"] = {r["field_name"]: {**dict(r), "value": _j(r["value"]), "support": _j(r["supporting_text"], {})}
                       for r in con.execute("SELECT * FROM fields WHERE profile_pk=?", (p["profile_pk"],))}
        p["website_check"] = _j(p["website_check_json"], {})
        p["extraction"] = _j(p["extraction_json"], {})
        p["status"] = p["extraction"].get("status", {})

    findings, review = [], []

    # ------------------------------------------------------------ audit status
    if job["status"] == "not_queued":
        audit_status = "Not started"
        review.append("Dealer has no collection job (run `python -m audit load`).")
    elif job["status"] in ("pending", "in_progress"):
        audit_status = "Not started" if not attempts else "In progress"
    elif job["status"] == "failed":
        audit_status = "Failed"
        review.append(f"Collection failed after {job['attempt_count']} attempts ({job['last_error']}); re-run needed.")
    else:
        audit_status = "Completed"
        layout = [o for o in obs if o["outcome"] == "layout_changed"]
        failures = [f"{p['google_name']}: {f}" for p in profs for f, v in p["fields"].items()
                    if v["status"] == "collection_failure"]
        incomplete_fields = [p["google_name"] for p in profs if len(p["fields"]) < len(FIELDS)]
        if layout or failures or incomplete_fields:
            audit_status = "Partial"
            if layout:
                review.append(f"Possible Google layout change on {len(layout)} page(s); re-check selectors and re-run.")
            if failures:
                review.append(f"Field read failures: {', '.join(failures)}.")
            if incomplete_fields:
                review.append(f"Fields not collected for: {', '.join(incomplete_fields)}.")
        blocked = [o for o in obs if o["outcome"] in FAIL_OUTCOMES]
        if blocked:
            review.append("Routes blocked or timed out (recorded, other routes used): "
                          + ", ".join(sorted({f"{o['route']}={o['outcome']}" for o in blocked})) + ".")

    # ------------------------------------------------------------ profile findings
    if audit_status in ("Completed", "Partial"):
        if not profs:
            findings.append(_finding("no_profile", "high", None,
                                     "No Google profile could be attributed to this dealer after all discovery routes "
                                     f"({len(obs)} observations, {rejected} candidate(s) rejected with reasons).",
                                     evidence=[o["evidence_dir"] for o in obs if o.get("evidence_dir")]))
        primary = next((p for p in profs if p["role"] == "primary"), None)
        for p in profs:
            main = p["role"] == "primary"
            sev_missing = "medium" if main else "low"     # high is kept for: no profile, closed, broken site
            for f in FIELDS:
                v = p["fields"].get(f)
                if not v:
                    continue
                if v["status"] == "explicitly_missing":
                    findings.append(_finding("field_missing", sev_missing, p, f"{f}: Google shows '{v['support'].get('support')}'.", field=f))
                elif v["status"] == "not_observed":
                    findings.append(_finding("field_not_observed", "medium" if main else "low", p,
                                             f"{f}: {v['support'].get('note')}", field=f))
                    review.append(f"Confirm by hand: {f} not observed on '{p['google_name']}'.")
            hrs = p["fields"].get("hours", {})
            if hrs.get("status") == "displayed" and not (hrs.get("value") or {}).get("complete_week", True):
                missing = [day for day in DAYS if day not in (hrs["value"].get("by_day") or {})]
                findings.append(_finding("hours_incomplete", sev_missing, p, f"Weekly hours incomplete: missing {missing}.",
                                         days=", ".join(missing)))
            bs = p.get("business_status")
            if bs in ("permanently_closed", "temporarily_closed"):
                findings.append(_finding(bs, "high", p, f"Google marks this listing {bs.replace('_', ' ')}."))
            if p["status"].get("claim_status") == "unclaimed":
                findings.append(_finding("unclaimed", "medium" if main else "low", p, "Google shows 'Claim this business'."))
            if p["role"] == "possible_duplicate":
                findings.append(_finding("possible_duplicate", "medium", p,
                                         f"A second primary-looking listing at the dealer's site "
                                         f"({'; '.join(_j(p['attribution_json'], {}).get('reasons', [])[:2])})."))
                review.append(f"Decide whether '{p['google_name']}' is a duplicate of the primary listing.")
            wc = p["website_check"]
            if wc.get("checked"):
                if wc.get("verdict") in ("broken", "unreachable"):
                    problem = f"returns HTTP {wc.get('http_status')}" if wc.get("verdict") == "broken" else f"could not be reached ({wc.get('error', '')[:80]})"
                    findings.append(_finding("website_broken", "high" if main else "medium", p,
                                             f"{wc.get('listed_url')} {problem}.", problem=problem))
                elif wc.get("verdict") == "redirects_to_other_domain":
                    findings.append(_finding("website_redirect", "low", p,
                                             f"{wc.get('listed_url')} redirects to {wc.get('final_url')}.", final=wc.get("final_url")))
            # department/brand at a different street address than the main store
            if not main and primary:
                if match.street_key(p["google_address"]) != match.street_key(primary["google_address"]) and p["google_address"]:
                    findings.append(_finding("department_address_differs", "low", p,
                                             f"'{p['google_address']}' vs main store '{primary['google_address']}'."))
            # attribution made on the weaker rule -> human check
            att = _j(p["attribution_json"], {})
            if match.street_key(p["google_address"]) != match.street_key(d["address"]):
                review.append(f"Attribution check: '{p['google_name']}' matched without an exact address match "
                              f"({'; '.join(att.get('reasons', [])[:2])}).")

        # ------------------------------------------------------------ conflicts with GMC's record (comparison only)
        if primary:
            gphone = (primary["fields"].get("phone", {}).get("value") or {}).get("tel") if primary["fields"].get("phone", {}).get("status") == "displayed" else None
            gmc_phones = {_digits(src.get("sales_phone")), _digits(src.get("service_phone"))} - {""}
            if gphone and gmc_phones and _digits(gphone) not in gmc_phones:
                findings.append(_finding("conflict_phone", "medium", primary,
                                         f"Google shows {primary['fields']['phone']['value']['display']}; GMC dealer record has "
                                         f"sales {src.get('sales_phone') or '-'} / service {src.get('service_phone') or '-'}. "
                                         "(GMC data is shown for comparison only.)"))
            if match.street_key(primary["google_address"]) != match.street_key(d["address"]):
                findings.append(_finding("conflict_address", "medium", primary,
                                         f"Google: '{primary['google_address']}'; GMC record: '{d['address']}, {d['city']}, {d['state']} {d['zip']}'."))
            wc = primary["website_check"]
            if wc.get("checked") and wc.get("gmc_record_domain") and not wc.get("matches_gmc_record"):
                findings.append(_finding("conflict_website", "medium", primary,
                                         f"Google's website ends at {wc.get('final_domain')}; GMC record has {wc.get('gmc_record_domain')}."))
            if set(_name_words(primary["google_name"])) != set(_name_words(d["dealer_name"])):
                findings.append(_finding("name_differs", "low", primary,
                                         f"Google: '{primary['google_name']}'; GMC record: '{d['dealer_name']}'."))

    # ------------------------------------------------------------ profile health
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], f["kind"]))
    if audit_status not in ("Completed", "Partial"):
        health = "Unknown"
    elif any(f["severity"] == "high" for f in findings):
        health = "Needs attention"
    elif findings:
        health = "Gaps found"
    else:
        health = "OK"

    return {
        "dealer_id": dealer_id, "dealer_name": d["dealer_name"], "city": d["city"], "state": d["state"],
        "audit_status": audit_status, "profile_health": health,
        "job_status": job["status"], "final_disposition": job["final_disposition"],
        "attempts": len(attempts), "profiles_attributed": len(profs), "candidates_rejected": rejected,
        "roles": {r: sum(1 for p in profs if p["role"] == r) for r in sorted({p["role"] for p in profs})},
        "findings": findings, "review_items": list(dict.fromkeys(review)),
        "counts": {s: sum(1 for f in findings if f["severity"] == s) for s in ("high", "medium", "low")},
    }


def all_findings(con) -> list[dict]:
    return [dealer_findings(con, r[0]) for r in con.execute("SELECT dealer_id FROM dealers ORDER BY state, dealer_name")]
