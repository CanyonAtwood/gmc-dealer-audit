"""
Prepare fresh demo copies for the handoff (docs/DEMO_SCRIPT.md). The real database, evidence and
report are only READ here, never changed.

  python tools/make_demo_copy.py                 # state/demo/demo.db + evidence + dealers.csv (20 done)
  python tools/make_demo_copy.py --print-rows    # the 2 extra dealer rows to paste (from GMC's official list)
  python tools/make_demo_copy.py --stop-resume   # state/demo/stop_resume.db: fresh 6-dealer queue
  python tools/make_demo_copy.py --crash         # state/demo/crash.db: fresh 4-dealer queue
  python tools/make_demo_copy.py --tamper        # state/demo/tampered_evidence: copy with ONE digit changed
"""
import argparse
import csv
import io
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from audit import db, evidence  # noqa: E402

DEMO = ROOT / "state" / "demo"
EXTRA = ["#1 COCHRAN BUICK GMC", "BROTHERTON BUICK GMC"]          # OH + WA: states not in the audit
STOP_RESUME_ROWS = range(9, 15)                                   # 6 dealers from the audit list
CRASH_ROWS = range(15, 19)                                        # 4 dealers from the audit list


def audit_rows():
    with open(ROOT / "data" / "audit_dealers.csv", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def extra_rows():
    cols = list(audit_rows()[0].keys())
    with open(ROOT / "data" / "gmc_dealers_all.csv", encoding="utf-8") as f:
        allr = list(csv.DictReader(f))
    out = []
    for name in EXTRA:
        r = next(x for x in allr if x["dealer_name"] == name)
        out.append({**{c: "" for c in cols}, **{c: r[c] for c in cols if c in r},
                    "selection_stratum": "added_for_demo", "multi_brand": "False"})
    return cols, out


def fresh_queue(name, rows):
    path = DEMO / f"{name}.db"
    for p in [path, Path(str(path) + "-wal"), Path(str(path) + "-shm")]:
        p.unlink(missing_ok=True)
    shutil.rmtree(DEMO / f"{name}_evidence", ignore_errors=True)
    src = audit_rows()
    csv_path = DEMO / f"{name}_dealers.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(src[0].keys()))
        w.writeheader()
        w.writerows(src[i] for i in rows)
    r = db.load_dealers(db.connect(path), csv_path)
    print(f"{path.relative_to(ROOT)}: {len(r['added'])} pending -> "
          + ", ".join(src[i]["dealer_name"] for i in rows))


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--print-rows", action="store_true")
    g.add_argument("--stop-resume", action="store_true")
    g.add_argument("--crash", action="store_true")
    g.add_argument("--tamper", action="store_true")
    a = ap.parse_args()
    DEMO.mkdir(parents=True, exist_ok=True)

    if a.print_rows:
        cols, rows = extra_rows()
        buf = io.StringIO()
        csv.DictWriter(buf, fieldnames=cols, lineterminator="\n").writerows(rows)
        print(buf.getvalue(), end="")
        return
    if a.stop_resume:
        return fresh_queue("stop_resume", STOP_RESUME_ROWS)
    if a.crash:
        return fresh_queue("crash", CRASH_ROWS)
    if a.tamper:
        # Test copy of ONE dealer's evidence (Covert Buick GMC) plus its manifest lines. Copying and
        # re-reading all 414 MB is slow on a first read (antivirus scans every new file); one dealer
        # verifies in seconds and shows exactly the same integrity check.
        src, dst = ROOT / "evidence", DEMO / "tampered_evidence"
        shutil.rmtree(dst, ignore_errors=True)
        shutil.copytree(src / "118653", dst / "118653")
        lines = [ln for ln in (src / evidence.MANIFEST).read_text(encoding="utf-8").splitlines()
                 if '"path": "118653/' in ln]
        (dst / evidence.MANIFEST).write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"test copy: {len(lines)} evidence files of dealer 118653 (Covert Buick GMC) + their manifest lines")
        target = sorted(dst.glob("118653/*/*_profile_Covert_Buick_GMC_fields/extracted.json"))[0]
        t = target.read_text(encoding="utf-8")
        target.write_text(t.replace("(512) 518-6718", "(512) 518-6719", 1), encoding="utf-8")
        print(f"changed one digit in {target.relative_to(ROOT)}: (512) 518-6718 -> (512) 518-6719")
        return

    # default: full demo copy of the real run (evidence in <db>_evidence, the default for that db)
    shutil.rmtree(DEMO / "demo_evidence", ignore_errors=True)
    for p in DEMO.glob("demo.db*"):
        p.unlink()
    src = sqlite3.connect(ROOT / "state" / "audit.db")
    dst = sqlite3.connect(DEMO / "demo.db")
    src.backup(dst)
    dst.close()
    src.close()
    shutil.copytree(ROOT / "evidence", DEMO / "demo_evidence", ignore=shutil.ignore_patterns(".gitkeep"))
    shutil.copy(ROOT / "data" / "audit_dealers.csv", DEMO / "dealers.csv")
    con = db.connect(DEMO / "demo.db")
    v = evidence.verify(DEMO / "demo_evidence", con)
    done = db.status_counts(con)["done"]
    print(f"demo copy ready: {done} done, {v['ok']}/{v['files_listed']} evidence files verified "
          f"({'PASS' if v['passed'] else 'FAIL'}) in {DEMO.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
