"""
Re-checks every bug fixed in Step 5 against a FRESH live run (state/verify_fixes.db).
Prints PASS/FAIL per bug, with the evidence it looked at. Exit code 1 if anything fails.
Usage: python tools/verify_bugfixes.py [db_path]
"""
import json
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
db = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "state" / "verify_fixes.db")
c = sqlite3.connect(db)
c.row_factory = sqlite3.Row
results = []


def check(bug, ok, evidence):
    results.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {bug}\n      evidence: {evidence}")


def profiles(dealer_id):
    return [dict(r) for r in c.execute(
        "SELECT * FROM profiles WHERE dealer_id=? AND belongs=1", (dealer_id,))]


def field(profile_pk, name):
    return dict(c.execute("SELECT * FROM fields WHERE profile_pk=? AND field_name=?", (profile_pk, name)).fetchone())


# Bug 1: Huston GMC reported as "no profile" (HWY 27 vs US-27)
h = profiles("117844")
gmc = [p for p in h if p["google_name"] == "Huston GMC"]
check("1. Huston GMC is found (HWY 27 = US-27)",
      bool(gmc), f"{len(h)} attributed profiles; Huston GMC present={bool(gmc)}; "
                 f"reasons={json.loads(gmc[0]['attribution_json'])['reasons'][:2] if gmc else None}")

# Bug 2: Huston Cadillac picked as primary
roles = {p["google_name"]: p["role"] for p in h}
check("2. Huston GMC is primary, Huston Cadillac is a brand listing",
      roles.get("Huston GMC") == "primary" and roles.get("Huston Cadillac") == "brand", roles)

# Bug 3: department hours missed (inline weekly table)
dept = [p for p in profiles("118653") if p["role"] == "department"]
hrs = {p["google_name"]: field(p["profile_pk"], "hours")["status"] for p in dept}
check("3. Covert department profiles have hours displayed",
      len(dept) == 2 and all(s == "displayed" for s in hrs.values()), hrs)

# Bug 4: 'Buick at RICK BOKMAN' marked possible duplicate
b = {p["google_name"]: p["role"] for p in profiles("115799")}
check("4. 'Buick at RICK BOKMAN, INC.' is a brand listing; Rick Bokman Inc is primary",
      b.get("Buick at RICK BOKMAN, INC.") == "brand" and b.get("Rick Bokman Inc") == "primary", b)

# Bug 5: hours-pane section titles had a hidden icon glyph (broke sweep queries)
titles = [s["title"] for p in profiles("118653") for s in json.loads(p["extraction_json"] or "{}").get("hours_sections", [])]
queries = [r[0] for r in c.execute("SELECT query FROM observations WHERE dealer_id='118653' AND route LIKE 'sweep:hours%'")]
clean = all(t and "\n" not in t and t[0].isalnum() for t in titles) and all("\n" not in q for q in queries)
check("5. Hours-pane section titles and sweep queries are clean (no hidden glyph / line breaks)",
      clean and bool(titles), f"titles={sorted(set(titles))}")

# Bug 6: Patriot should be found normally now (no broken selectors in this run)
pat = profiles("331448")
pat_fields = {p["google_name"]: [field(p["profile_pk"], f)["status"] for f in ("address", "phone", "category")] for p in pat}
layout = c.execute("SELECT COUNT(*) FROM observations WHERE dealer_id='331448' AND outcome='layout_changed'").fetchone()[0]
check("6. Normal run (selectors intact): no layout_changed, fields displayed",
      layout == 0 and all(s == ["displayed"] * 3 for s in pat_fields.values()), f"layout_changed={layout}; {pat_fields}")

# Bug 7: privacy - no account identity in anything committed or about to be committed
tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=ROOT,
                           capture_output=True, text=True).stdout.split()
leaks = []
for f in tracked + untracked:
    pth = ROOT / f
    if pth.suffix.lower() in {".html", ".json", ".md", ".py", ".csv", ".txt"} and pth.exists():
        t = pth.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"canyonatwood|canyon atwood|googleusercontent\.com/a[-/]", t, re.I):
            # these files define/test the redaction pattern itself, so they must mention it
            if f not in ("tools/verify_bugfixes.py", "audit/evidence.py", "tests/test_extract.py"):
                leaks.append(f)
check("7. Privacy: no Google account email/name/avatar in any repo file", not leaks,
      f"files scanned={len(tracked) + len(untracked)}; leaks={leaks}")

print(f"\n{sum(results)}/{len(results)} checks passed")
sys.exit(0 if all(results) else 1)
