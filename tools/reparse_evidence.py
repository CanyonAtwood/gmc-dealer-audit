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
