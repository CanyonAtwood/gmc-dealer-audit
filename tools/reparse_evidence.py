"""
Re-read the 6 fields from the SAVED Google pages with the current extractor, and compare with what
the database holds. Used after an extractor fix (e.g. the 'Add hours' prompt) so corrections come
only from evidence already collected, with no new browsing.

  python tools/reparse_evidence.py              # dry run: report differences, change nothing
  python tools/reparse_evidence.py --apply      # (Step F2) write corrections + revision log + new evidence

Pages used per profile (from its evidence folders):
  *_overview/page.html  -> name, address, phone, website, category, 'Add ...' prompts, status
  *_fields/page.html    -> weekly hours (saved with the hours pane open)
Pages are loaded offline: JavaScript off, every network request blocked.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from playwright.sync_api import sync_playwright  # noqa: E402

from audit import extract  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--db", default=str(ROOT / "state" / "audit.db"))
ap.add_argument("--evidence", default=str(ROOT / "evidence"))
ap.add_argument("--apply", action="store_true")
a = ap.parse_args()

con = sqlite3.connect(a.db)
con.row_factory = sqlite3.Row
EV = Path(a.evidence)

profiles = [dict(r) for r in con.execute("""
    SELECT p.*, d.dealer_name FROM profiles p JOIN dealers d USING (dealer_id)
    WHERE p.belongs = 1 AND p.attempt_id = (
        SELECT MAX(attempt_id) FROM attempts a WHERE a.dealer_id = p.dealer_id AND a.outcome = 'success')
    ORDER BY d.dealer_name, p.profile_pk""")]


def stored_fields(pk):
    out = {}
    for r in con.execute("SELECT * FROM fields WHERE profile_pk=?", (pk,)):
        out[r["field_name"]] = {"status": r["status"], "value": json.loads(r["value"]) if r["value"] else None,
                                "support": json.loads(r["supporting_text"] or "{}")}
    return out


def comparable(field, v):
    """Value used to decide 'same reading' (hours: the by_day map; others: the value itself)."""
    if v is None:
        return None
    if field == "hours" and isinstance(v, dict):
        return v.get("by_day")
    return v


results, problems = [], []
with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(java_script_enabled=False)
    ctx.route("**/*", lambda r: r.abort())
    page = ctx.new_page()
    for prof in profiles:
        dirs = json.loads(prof["evidence_json"] or "[]")
        # folder names are cut to 40 characters, so use the full label saved in each folder's meta.json
        labels = {d: json.loads((EV / d / "meta.json").read_text(encoding="utf-8")).get("label", "")
                  for d in dirs if (EV / d / "meta.json").exists()}
        ov = next((d for d, lab in labels.items() if lab.endswith("_overview")), None)
        fl = next((d for d, lab in labels.items() if lab.endswith("_fields")), None)
        if not ov or not fl:
            problems.append(f"{prof['google_name']}: evidence folders missing ({dirs})")
            continue
        page.set_content((EV / ov / "page.html").read_text(encoding="utf-8"), wait_until="domcontentloaded")
        overview = extract.read_overview(page)
        prompts = extract._add_prompts(page)
        page.set_content((EV / fl / "page.html").read_text(encoding="utf-8"), wait_until="domcontentloaded")
        name = overview["name"]["value"] if overview["name"]["status"] == "displayed" else prof["google_name"]
        hours, _ = extract.hours_field(page, name or "", prompts.get("hours"))
        new = {**overview, "hours": hours}
        old = stored_fields(prof["profile_pk"])
        for f in extract.FIELDS:
            o, n = old.get(f, {}), new[f]
            same_status = o.get("status") == n["status"]
            same_value = comparable(f, o.get("value")) == comparable(f, n["value"])
            results.append({"dealer": prof["dealer_name"], "profile": prof["google_name"], "pk": prof["profile_pk"],
                            "gid": prof["google_profile_id"], "field": f, "old": o.get("status"), "new": n["status"],
                            "same_status": same_status, "same_value": same_value, "new_field": n,
                            "evidence": ov if f != "hours" else f"{ov} + {fl}"})
    browser.close()

changed = [r for r in results if not (r["same_status"] and r["same_value"])]
displayed_old = [r for r in results if r["old"] == "displayed"]
displayed_same = [r for r in displayed_old if r["same_status"] and r["same_value"]]
print(f"profiles re-read: {len(profiles)} | field readings: {len(results)}")
print(f"previously 'displayed' values reproduced identically: {len(displayed_same)}/{len(displayed_old)}")
print(f"status counts stored : {dict(sorted({s: sum(1 for r in results if r['old'] == s) for s in {r['old'] for r in results}}.items()))}")
print(f"status counts re-read: {dict(sorted({s: sum(1 for r in results if r['new'] == s) for s in {r['new'] for r in results}}.items()))}")
print(f"\nDIFFERENCES ({len(changed)}):")
for r in changed:
    n = r["new_field"]
    print(f"  {r['dealer'][:28]:<28} | {r['profile'][:34]:<34} | {r['field']:<8} {r['old']} -> {r['new']}"
          f"{'' if r['same_value'] or r['old'] != r['new'] else '  (value differs)'}")
    print(f"      proof: {n['supporting_text']!r} ({n['note']})  in {r['evidence']}")
if problems:
    print("\nPROBLEMS:", *problems, sep="\n  ")
if not a.apply:
    print("\n(dry run: nothing written)")
    sys.exit(0)
if problems:
    sys.exit("not applying: fix the problems above first")
if any(r["old"] == "displayed" and not (r["same_status"] and r["same_value"]) for r in results):
    sys.exit("not applying: a previously displayed value would change; investigate first")

# ------------------------------------------------------------------------------------------------ apply
import subprocess  # noqa: E402
from datetime import datetime, timezone  # noqa: E402

from audit import db as DB, evidence as E  # noqa: E402

commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
dirty = subprocess.run(["git", "status", "--porcelain", "audit/"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
if dirty:
    sys.exit("not applying: audit/ has uncommitted changes, so the code version could not be recorded honestly")
REASON = ("Extractor fix: Google's 'Add …' prompts rendered as role=button elements without aria-label, with a "
          "leading icon glyph, or worded 'Add place's phone number' were not recognised, so the field was recorded "
          "not_observed instead of explicitly_missing. Re-read from the saved Google page of the original attempt; "
          "no new browsing.")
stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
dbc = DB.connect(a.db)                                   # creates field_revisions if needed
manifest = {}
for line in (EV / E.MANIFEST).read_text(encoding="utf-8").splitlines():
    if line.strip():
        rec = json.loads(line)
        manifest[rec["path"]] = rec["sha256"]

by_profile = {}
for r in changed:
    by_profile.setdefault(r["pk"], []).append(r)
for pk, rs in by_profile.items():
    prof = next(p for p in profiles if p["profile_pk"] == pk)
    src_dirs = sorted({d.strip() for r in rs for d in r["evidence"].split("+")})
    w = E.EvidenceWriter(dbc, EV, prof["dealer_id"], prof["attempt_id"], 0)
    w.dir = EV / str(prof["dealer_id"]) / f"reparse_{stamp}_commit_{commit}"
    folder = w.dir / f"profile_{prof['profile_pk']}_{E._slug(prof['google_name'], 30)}"
    folder.mkdir(parents=True, exist_ok=False)
    reread = {r["field"]: r["new_field"] for r in rs}
    f1 = w._write(folder, "extracted.json", json.dumps({"fields": reread}, indent=1, ensure_ascii=False).encode("utf-8"),
                  "extracted", prof["google_profile_id"])
    sources = {f"{d}/page.html": manifest.get(f"{d}/page.html") for d in src_dirs}
    meta = {"dealer_id": prof["dealer_id"], "google_profile_id": prof["google_profile_id"], "label": "reparse",
            "reason": REASON, "code_commit": commit, "collected_utc": E.utc_now(),
            "re_read_from": sources, "changes": [{"field": r["field"], "old_status": r["old"], "new_status": r["new"]}
                                                 for r in rs],
            "files": {"extracted.json": f1["sha256"]}}
    w._write(folder, "meta.json", json.dumps(meta, indent=1, ensure_ascii=False).encode("utf-8"), "meta",
             prof["google_profile_id"])
    rel = folder.relative_to(EV).as_posix()
    with DB.locked(dbc):
        for r in rs:
            old = dbc.execute("SELECT * FROM fields WHERE profile_pk=? AND field_name=?", (pk, r["field"])).fetchone()
            n = r["new_field"]
            new_support = json.dumps({"support": n["supporting_text"], "note": n["note"]})
            dbc.execute("UPDATE fields SET status=?, value=?, supporting_text=? WHERE profile_pk=? AND field_name=?",
                        (n["status"], json.dumps(n["value"]) if n["value"] is not None else None, new_support,
                         pk, r["field"]))
            dbc.execute(
                "INSERT INTO field_revisions (profile_pk, dealer_id, google_profile_id, field_name, old_status, "
                "new_status, old_support_json, new_support_json, reason, code_commit, source_evidence, "
                "new_evidence_dir, revised_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (pk, prof["dealer_id"], prof["google_profile_id"], r["field"], old["status"], n["status"],
                 old["supporting_text"], new_support, REASON, commit, json.dumps(src_dirs), rel, DB.utc_now()))
        ev_list = json.loads(prof["evidence_json"] or "[]") + [rel]
        dbc.execute("UPDATE profiles SET evidence_json=? WHERE profile_pk=?", (json.dumps(ev_list), pk))
    print(f"applied {len(rs)} correction(s) to {prof['google_name']} -> evidence {rel}")
print(f"\nAPPLIED {len(changed)} correction(s) to {len(by_profile)} profile(s); code commit {commit}")
