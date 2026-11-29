"""
Trace one report row back to its evidence, for manual verification (handoff demo item 4).

    python tools/trace_row.py --sheet Profiles --row 7 --look "(512) 518-6718" --open
    python tools/trace_row.py --sheet Findings --row 12 --look "Claim this business"

1. reads that row from the Excel report
2. finds its evidence folder(s)  (Fields rows use the matching Profiles row's folders)
3. recomputes SHA-256 of every file there and compares with the report's Evidence sheet AND manifest.jsonl
4. searches the saved page (page.html / meta.json / extracted.json) for --look and prints the context
5. --open shows the screenshots so a person can confirm with their own eyes
"""
import argparse
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parent.parent
ap = argparse.ArgumentParser()
ap.add_argument("--report", default=str(ROOT / "reports" / "gmc_dealer_audit.xlsx"))
ap.add_argument("--evidence", default=str(ROOT / "evidence"))
ap.add_argument("--sheet", required=True)
ap.add_argument("--row", type=int, required=True, help="Excel row number (row 1 is the header)")
ap.add_argument("--look", default=None, help="text to find in the evidence (default: a sensible value from the row)")
ap.add_argument("--open", action="store_true", help="open the GOOGLE screenshot(s) of this row (profile / candidate pages)")
ap.add_argument("--open-all", action="store_true", help="also open the dealer-website screenshot")
a = ap.parse_args()

wb = load_workbook(a.report, read_only=True)


def sheet_rows(name):
    ws = wb[name]
    rows = list(ws.iter_rows(values_only=True))
    return list(rows[0]), rows[1:]


hdr, rows = sheet_rows(a.sheet)
row = dict(zip(hdr, rows[a.row - 2]))
print(f"== {a.sheet} row {a.row}")
for k, v in row.items():
    if v not in (None, "") and k not in ("Supporting text / control (HTML)",):
        text = str(v)
        if "\n" in text:                              # multi-line cells (e.g. evidence folders): print every line
            lines = text.split("\n")
            print(f"   {k:<32} {lines[0]}")
            for extra in lines[1:]:
                print(f"   {'':<32} {extra}")
        else:
            print(f"   {k:<32} {text[:150]}{'…' if len(text) > 150 else ''}")

# ---- evidence folders for this row
folders = []
for col in ("Evidence folders", "Evidence folder"):
    if row.get(col):
        folders += [f for f in str(row[col]).split("\n") if f.strip()]
if not folders and row.get("Google profile ID"):                         # e.g. a Fields row
    ph, prow = sheet_rows("Profiles")
    for r in prow:
        r = dict(zip(ph, r))
        if r["Google profile ID"] == row["Google profile ID"] and r["GM dealer ID"] == row["GM dealer ID"]:
            folders = [f for f in str(r["Evidence folders"]).split("\n") if f.strip()]
            print(f"   (evidence folders taken from the Profiles row for {row['Google profile ID']})")
print(f"\n== evidence folders ({len(folders)})")

# ---- hashes: recompute vs report Evidence sheet vs manifest
eh, erows = sheet_rows("Evidence")
report_hash = {dict(zip(eh, r))["Path (under evidence folder)"]: dict(zip(eh, r))["SHA-256"] for r in erows}
manifest = {}
mpath = Path(a.evidence) / "manifest.jsonl"
for line in mpath.read_text(encoding="utf-8").splitlines():
    if line.strip():
        rec = json.loads(line)
        manifest[rec["path"]] = rec["sha256"]
all_ok = True
for folder in folders:
    print(f"   {folder}")
    for f in sorted((Path(a.evidence) / folder).iterdir()):
        rel = f.relative_to(a.evidence).as_posix()
        actual = hashlib.sha256(f.read_bytes()).hexdigest()
        ok = actual == report_hash.get(rel) == manifest.get(rel)
        all_ok &= ok
        print(f"      {'OK  ' if ok else 'BAD '} {f.name:<16} sha256 {actual[:20]}…  "
              f"(report {'=' if actual == report_hash.get(rel) else '≠'}, manifest {'=' if actual == manifest.get(rel) else '≠'})")
print(f"   hash check: {'ALL MATCH' if all_ok else 'MISMATCH FOUND'}")

# ---- find the reported value in the saved Google page / meta
look = a.look
if not look:
    for k in ("Phone (Google)", "Value (as displayed on Google)", "Google name", "Detail"):
        if row.get(k):
            look = str(row[k]).split(";")[0][:40]
            break
print(f"\n== looking for: {look!r}")
found = 0
for folder in folders:
    for name in ("page.html", "meta.json", "extracted.json"):
        p = Path(a.evidence) / folder / name
        if not p.exists():
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if name == "page.html":
            text = html.unescape(re.sub(r"<[^>]+>", " ", text))
            text = re.sub(r"\s+", " ", text)
        for m in list(re.finditer(re.escape(look), text, re.I))[:2]:
            found += 1
            ctx = text[max(0, m.start() - 90): m.end() + 90].replace("\n", " ")
            print(f"   FOUND in {folder}/{name}:\n      …{ctx}…")
print(f"   {'value FOUND in the saved evidence' if found else 'value NOT found in the saved evidence'} ({found} match(es))")

if a.open or a.open_all:
    print("\n== screenshots")
    for folder in folders:
        png = Path(a.evidence) / folder / "screenshot.png"
        meta = Path(a.evidence) / folder / "meta.json"
        label = json.loads(meta.read_text(encoding="utf-8")).get("label", "") if meta.exists() else ""
        is_site = label == "website_check"
        kind = "DEALER WEBSITE (not Google)" if is_site else "GOOGLE MAPS page"
        if not png.exists():
            continue
        if is_site and not a.open_all:
            print(f"   skipped  {kind}: {folder}  (use --open-all to see it)")
            continue
        os.startfile(png)
        print(f"   opened   {kind}: {png}")
sys.exit(0 if (all_ok and found) else 1)
