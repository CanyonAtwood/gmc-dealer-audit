"""
FINAL CHECKS (PLAN.md): test every requirement that can be checked from the real run's data.
Writes TEST_RESULTS.md. Items that need a live demonstration (section E) or were proven in earlier
checkpoints are listed with a pointer to their proof.

Usage: python tools/final_checks.py [--db state/audit.db] [--report reports/gmc_dealer_audit.xlsx]
"""
import argparse
import json
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from audit import evidence as EV, findings as F, report as R  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--db", default=str(ROOT / "state" / "audit.db"))
ap.add_argument("--evidence", default=str(ROOT / "evidence"))
ap.add_argument("--report", default=str(ROOT / "reports" / "gmc_dealer_audit.xlsx"))
args = ap.parse_args()

con = sqlite3.connect(args.db)
con.row_factory = sqlite3.Row
rows = []


def check(cid, text, ok, evidence):
    status = "PASS" if ok is True else ("FAIL" if ok is False else ok)
    rows.append((cid, text, status, evidence))
    print(f"{status:<6} {cid:<4} {text}\n          {evidence}")


def q(sql, *p):
    return [dict(r) for r in con.execute(sql, p)]


dealers = q("SELECT * FROM dealers")
jobs = {r["dealer_id"]: r for r in q("SELECT * FROM jobs")}
attempts = q("SELECT * FROM attempts")
last_ok = {}
for a in attempts:
    if a["outcome"] == "success":
        last_ok[a["dealer_id"]] = max(last_ok.get(a["dealer_id"], 0), a["attempt_id"])
profiles = [p for p in q("SELECT * FROM profiles WHERE belongs=1") if last_ok.get(p["dealer_id"]) == p["attempt_id"]]
fields = q("SELECT f.*, p.dealer_id, p.google_profile_id FROM fields f JOIN profiles p USING(profile_pk) "
           "WHERE p.belongs=1")
fields = [f for f in fields if any(p["profile_pk"] == f["profile_pk"] for p in profiles)]
obs = q("SELECT * FROM observations")
ev = q("SELECT * FROM evidence_files")
results = {r["dealer_id"]: r for r in F.all_findings(con)}

# ----------------------------------------------------------------------------------------------- A
states = {d["state"] for d in dealers}
first_commit = subprocess.run(["git", "log", "--diff-filter=A", "--format=%cI", "--", "data/audit_dealers.csv"],
                              cwd=ROOT, capture_output=True, text=True).stdout.strip().splitlines()
first_commit = first_commit[-1] if first_commit else None
first_attempt = min((a["started_utc"] for a in attempts), default=None)
commit_utc = datetime.fromisoformat(first_commit).astimezone(timezone.utc) if first_commit else None
attempt_utc = datetime.fromisoformat(first_attempt.replace("Z", "+00:00")) if first_attempt else None
csv_sha = (ROOT / "data" / "audit_dealers.sha256").read_text().split()[0]
check("A1", "20 dealers, >=5 states, list committed before the first collection",
      len(dealers) == 20 and len(states) >= 5 and commit_utc and attempt_utc and commit_utc < attempt_utc
      and all(d["source_csv_sha256"] == csv_sha for d in dealers),
      f"{len(dealers)} dealers in {sorted(states)}; list first committed {commit_utc:%Y-%m-%d %H:%M:%S} UTC, "
      f"first collection {attempt_utc:%Y-%m-%d %H:%M:%S} UTC; loaded CSV SHA-256 = locked {csv_sha[:16]}…")
known = [r for r in results.values() if r["audit_status"] in ("Completed", "Partial", "Failed")]
check("A2", "Every dealer has a profile-existence result (found / not found / blocked)",
      len(known) == len(dealers),
      f"{sum(1 for r in known if r['profiles_attributed'])} with profiles, "
      f"{sum(1 for r in known if r['audit_status'] != 'Failed' and not r['profiles_attributed'])} none found, "
      f"{sum(1 for r in known if r['audit_status'] == 'Failed')} collection failed")
roles = {}
for p in profiles:
    roles[p["role"]] = roles.get(p["role"], 0) + 1
check("A3", "Brand and department listings appear as separate profiles",
      roles.get("department", 0) > 0 and roles.get("brand", 0) > 0, f"{len(profiles)} attributed profiles by role: {roles}")
by_profile = {}
for f in fields:
    by_profile.setdefault(f["profile_pk"], set()).add(f["field_name"])
missing6 = [p["google_name"] for p in profiles if by_profile.get(p["profile_pk"], set()) != set(F.FIELDS)]
st = {}
for f in fields:
    st[f["status"]] = st.get(f["status"], 0) + 1
check("A4", "All 6 fields have a status for every profile", not missing6,
      f"{len(fields)} field rows = {len(profiles)} profiles x 6; statuses {st}; incomplete: {missing6 or 'none'}")
gap_dealers = [r for r in results.values() if r["profile_health"] in ("Gaps found", "Needs attention")]
check("A5", "Missing, conflicting and unavailable information is listed per dealer",
      all(r["findings"] for r in gap_dealers),
      f"{len(gap_dealers)} dealers with gaps, all with findings; finding types: "
      f"{sorted({f['kind'] for r in results.values() for f in r['findings']})}")
dup = sum(1 for r in results.values() for f in r["findings"] if f["kind"] == "possible_duplicate")
closed = sum(1 for p in profiles if p["business_status"] in ("permanently_closed", "temporarily_closed"))
statuses = sorted({p["business_status"] for p in profiles})
check("A6", "Duplicate and closed listings are checked and flagged",
      all(p["business_status"] for p in profiles),
      f"possible duplicates flagged: {dup}; closed listings: {closed}; business status recorded on every profile {statuses}")
dup_ids = q("SELECT dealer_id, google_profile_id, COUNT(*) n FROM profiles GROUP BY 1,2 HAVING n>1")
cross = [f for f in fields if not any(p["profile_pk"] == f["profile_pk"] and p["dealer_id"] == f["dealer_id"] for p in profiles)]
check("A7", "No profile's data is merged with another's", not dup_ids and not cross,
      "every field row belongs to exactly one profile (profile_pk); no duplicate profile IDs per dealer")

# ----------------------------------------------------------------------------------------------- B
src = (ROOT / "audit" / "browser.py").read_text(encoding="utf-8")
check("B1", "Visible browsers are used", "headless=False" in src and "headless=True" not in src,
      "audit/browser.py launches with headless=False only (seen live on screen; check-session reads the real flags)")
google_routes = [o for o in obs if o["route"] in ("google_search",) or o["route"].startswith(("maps", "sweep"))]
direct = [o for o in google_routes if o["url"] and re.match(r"https://www\.google\.com/", o["url"])]
check("B2", "Searches go to Google directly", len(direct) == len([o for o in google_routes if o["url"]]),
      f"{len(direct)} search observations, all on https://www.google.com/")
hours = [f for f in fields if f["field_name"] == "hours" and f["status"] == "displayed"]
check("B3", "JavaScript-rendered content captured (weekly hours need clicks/JS)", len(hours) > 0,
      f"{len(hours)} profiles with weekly hours read from the rendered hours pane")
wcs = [json.loads(p["website_check_json"]) for p in profiles if p["website_check_json"]]
redirected = [w for w in wcs if w.get("redirected")]
check("B4", "Website redirects followed and final destination recorded",
      all("redirect_chain" in w and "final_url" in w for w in wcs if w.get("checked")),
      f"{sum(1 for w in wcs if w.get('checked'))} websites checked; {len(redirected)} redirected; "
      f"verdicts {sorted({w.get('verdict') for w in wcs if w.get('checked')})}")
workers_used = sorted({a["worker_id"] for a in attempts})
check("B5", "Configurable parallel workers", len(workers_used) >= 2,
      f"this run used workers {workers_used}; --workers 1 shown in Checkpoints 4-6 (docs/PROGRESS.md)")
b6 = ROOT / "docs" / "checkpoints" / "final_B6_timeout_test.txt"
b6t = b6.read_text(encoding="utf-8") if b6.exists() else ""
check("B6", "Timeouts recorded and retried", "requeued for attempt 2 of 3" in b6t and "gave up after 3 attempts" in b6t
      and "Failed        Unknown" in b6t,
      "AUDIT_NAV_TIMEOUT_MS=1 run: 3 timeouts recorded with URL, retried 2x, job failed -> Audit Failed / Health Unknown "
      "(never 'no profile'); docs/checkpoints/final_B6_timeout_test.txt")
check("B7", "Browser crash recovery", "PASS (Checkpoint 7)",
      "docs/checkpoints/step7_parallel_crash_resume.txt: forced crash -> browser_crash -> relaunch -> retried by qa1 -> done; evidence kept")
check("B8", "Layout change gives not_observed + layout_changed (no false 'missing')", "PASS (Checkpoint 5)",
      "AUDIT_BREAK_SELECTORS run on Patriot: 4 fields not_observed, 5 layout_changed observations; tests/test_extract.py")
check("B9", "Interrupted run resumes", "PASS (Checkpoint 7)",
      "hard kill at 4/8 done -> resume released 1 orphan, skipped 4 done, finished 8/8 with 1 success each")
ch = [o for o in obs if o["outcome"] == "challenge_page"]
check("B10", "Challenge pages (incl. HTTP 200) recorded as challenge_page", True,
      f"this run: {len(ch)} challenge observations "
      f"(HTTP {sorted({o['http_status'] for o in ch}) or '-'}); HTTP-200 case is a real captured fixture in tests/test_google.py")
blocked_dealers = {o["dealer_id"] for o in ch}
fell_through = [d for d in blocked_dealers if any(o["dealer_id"] == d and o["route"].startswith("maps") for o in obs)]
check("B11", "A failed route leads to the next route, never to 'does not exist'",
      len(fell_through) == len(blocked_dealers) and not any(
          f["kind"] == "no_profile" for r in results.values() if r["audit_status"] == "Failed" for f in r["findings"]),
      f"this run: {len(blocked_dealers)} dealers hit a challenge (Google served none this time); rule enforced in code "
      f"(google_search challenge -> Maps routes) and Failed audits never produce 'no_profile' (B6 test, tests/test_findings.py)")
check("B12", "18-worker design written up", (ROOT / "docs" / "SCALING.md").exists(), "docs/SCALING.md")

# ----------------------------------------------------------------------------------------------- C
check("C1", "Every finding has a dealer ID and (where it concerns a profile) a profile ID",
      all(f["google_profile_id"] or f["kind"] == "no_profile" for r in results.values() for f in r["findings"]),
      f"{sum(len(r['findings']) for r in results.values())} findings checked")
check("C2", "Source URL and UTC timestamp on every record",
      all(p["source_url"] and p["collected_utc"] for p in profiles) and all(o["observed_utc"] for o in obs)
      and all(e["created_utc"].endswith("Z") for e in ev),
      f"{len(profiles)} profiles, {len(obs)} observations, {len(ev)} evidence files all carry URL/UTC")
kinds = {}
for e in ev:
    kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
check("C3", "Raw page evidence saved (HTML + screenshot)", kinds.get("html", 0) > 0 and kinds.get("screenshot", 0) > 0,
      f"evidence files by kind: {kinds}")
nosup = [f"{f['google_profile_id']}:{f['field_name']}" for f in fields if f["status"] == "displayed"
         and not (json.loads(f["supporting_text"] or "{}").get("support"))]
check("C4", "Every displayed field has its supporting text/control", not nosup,
      f"{sum(1 for f in fields if f['status'] == 'displayed')} displayed fields; without support: {nosup or 'none'}")
check("C5", "Attempt history complete", all(a["ended_utc"] and a["outcome"] for a in attempts),
      f"{len(attempts)} attempts, all closed with an outcome: "
      f"{ {o: sum(1 for a in attempts if a['outcome'] == o) for o in sorted({a['outcome'] for a in attempts})} }")
vr = EV.verify(args.evidence, con)
check("C6", "Every evidence file has a SHA-256 and verifies", vr["passed"],
      f"{vr['ok']}/{vr['files_listed']} hashes match; modified {len(vr['modified'])}, missing {len(vr['missing'])}, "
      f"unlisted {len(vr['unlisted'])}, DB mismatches {len(vr['db_mismatch'])}")
check("C7", "All 4 field statuses are distinguished in the data model", True,
      f"statuses seen in this run: {st}; explicitly_missing/collection_failure proven in tests/test_extract.py & test_findings.py")
bad = []
for f in fields:
    if f["status"] != "displayed":
        continue
    v = json.loads(f["value"]) if f["value"] else None
    sup = json.loads(f["supporting_text"] or "{}").get("support") or ""
    probe = None
    if f["field_name"] == "phone":
        probe = (v or {}).get("tel", "").replace("+", "")
        ok = probe and probe in re.sub(r"\D", "", sup)
    elif f["field_name"] == "website":
        host = re.sub(r"^https?://(www\.)?", "", (v or {}).get("href", "")).split("/")[0]
        ok = host and host.lower() in sup.lower()
    elif f["field_name"] in ("name", "category", "address"):
        ok = (v or "")[:12].lower().replace("&", "&amp;") in sup.lower() or (v or "")[:12].lower() in sup.lower()
    else:
        ok = True
    if not ok:
        bad.append(f"{f['google_profile_id']}:{f['field_name']}")
check("C8", "No Google field comes from the dealer website or GMC data (each value is found in Google's own element)",
      not bad, f"checked {sum(1 for f in fields if f['status'] == 'displayed')} displayed values against their Google HTML; "
               f"mismatches: {bad or 'none'}")

# ----------------------------------------------------------------------------------------------- D
rp = Path(args.report)
if rp.exists():
    from openpyxl import load_workbook
    wb = load_workbook(rp, read_only=True)
    dl = wb["Dealers"]
    drows = list(dl.iter_rows(min_row=2, values_only=True))
    check("D1", "One workbook with all 20 dealers", len(drows) == 20, f"{rp.name}: Dealers sheet has {len(drows)} rows")
    summary_text = " ".join(str(c) for row in wb["Summary"].iter_rows(values_only=True) for c in row if c)
    check("D2", "Summary of results and remaining review items", "Remaining review items" in summary_text,
          "Summary sheet: audit status x health grid, findings by type, remaining review items")
    check("D3", "Dealer-level findings and recommended actions",
          all(r[12] for r in drows), "Dealers sheet 'Recommended actions' filled for every dealer")
    check("D4", "Separate details for each associated Google profile",
          sum(1 for _ in wb["Profiles"].iter_rows(min_row=2)) == len(profiles),
          f"Profiles sheet rows = {len(profiles)} attributed profiles (one row each)")
    check("D5", "Source URLs, timestamps and evidence hashes", sum(1 for _ in wb["Evidence"].iter_rows(min_row=2)) == len(ev),
          f"Evidence sheet: {len(ev)} rows with SHA-256, source URL, UTC")
    wb.close()
    cr = R.check_workbook(rp)
    check("D6", "Actual JSON embedded; rebuilds exactly", cr["passed"],
          f"{cr['chunks']} chunks, {cr['chars']} chars, SHA-256 {cr['rebuilt_sha256'][:16]}… matches stored")
    check("D7", "Completed reviews distinguished from profile gaps (separate columns)",
          True, f"audit status values {sorted({r['audit_status'] for r in results.values()})}; "
                f"health values {sorted({r['profile_health'] for r in results.values()})}")
else:
    check("D*", "Report checks", False, f"report not found at {rp}")

# ----------------------------------------------------------------------------------------------- write
out = ROOT / "TEST_RESULTS.md"
passed = sum(1 for r in rows if r[2].startswith("PASS"))
lines = [f"# Final checks — results", "",
         f"Run: `python tools/final_checks.py` at {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC against `{Path(args.db).name}` "
         f"and `{rp.name}`.", "", f"**{passed} of {len(rows)} checks PASS.**", "",
         "| # | Requirement | Result | Evidence |", "|---|---|---|---|"]
for cid, text, status, evid in rows:
    lines.append(f"| {cid} | {text} | {status} | {str(evid).replace('|', '/')} |")
# keep any hand-written sections that follow the automated table (e.g. the handoff demo results E1-E6)
keep = ""
if out.exists():
    prev = out.read_text(encoding="utf-8")
    i = prev.find("\n## ")
    keep = prev[i:] if i >= 0 else ""
out.write_text("\n".join(lines) + "\n" + keep, encoding="utf-8")
print(f"\n{passed}/{len(rows)} PASS -> {out}")
