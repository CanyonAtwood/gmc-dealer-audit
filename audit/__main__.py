"""
Command-line entry point.  Run from the project folder:

    python -m audit login     sign in to Google once (unlocks full Maps view)
    python -m audit load      read data/audit_dealers.csv into the job database
    python -m audit run       collect Google profiles with visible browsers
    python -m audit status    show job progress and exceptions
    python -m audit verify    re-check SHA-256 hashes of every evidence file
    python -m audit report    build the Excel workbook
"""
import argparse
import sys
from pathlib import Path

from . import __version__, config, db


def cmd_load(args):
    con = db.connect(args.db)
    r = db.load_dealers(con, args.csv)
    print(f"[load] {r['csv']}")
    print(f"  csv sha256     : {r['csv_sha256']}")
    print(f"  rows in csv    : {r['rows']}")
    print(f"  newly added    : {len(r['added'])} {r['added'] if r['added'] else ''}")
    print(f"  already loaded : {r['already_loaded']}  (skipped, never duplicated)")
    if r["rejected"]:
        print(f"  REJECTED rows  : {r['rejected']}")
    print(f"  jobs now       : {db.status_counts(con)}")


def cmd_login(args):
    """Open ORDINARY Chrome (not automated) on the master profile so a person can sign in."""
    import subprocess
    from .browser import MASTER_PROFILE
    MASTER_PROFILE.mkdir(parents=True, exist_ok=True)
    chrome = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
    print("  Opening ordinary Chrome on the master profile. Sign in to Google, then close ALL")
    print("  of that Chrome's windows. (Automation is not attached, so Google allows the sign-in.)")
    subprocess.run([chrome, f"--user-data-dir={MASTER_PROFILE}", "https://accounts.google.com"])
    print("  Chrome closed. Now run:  python -m audit check-session")


def cmd_check_session(args):
    """Open the tool's own (automated) Chrome on a worker copy and confirm full Maps view."""
    import json
    from playwright.sync_api import sync_playwright
    from .browser import check_session, open_worker_context
    with sync_playwright() as p:
        ctx = open_worker_context(p, "check")
        r = check_session(ctx)
        ctx.close()
    print(json.dumps({k: v for k, v in r.items() if k != "command_line"}, indent=2))
    ok = r["signed_in"] and not r["limited_view"] and r["extensions_disabled"]
    print("SESSION OK" if ok else "SESSION NOT READY")
    return 0 if ok else 1


def evidence_root(args) -> Path:
    """Default evidence folder: ./evidence for the main database, <db>_evidence next to any other db."""
    if args.evidence:
        return Path(args.evidence)
    if Path(args.db).resolve() == Path(config.DB_PATH).resolve():
        return config.EVIDENCE_DIR
    return Path(args.db).with_name(Path(args.db).stem + "_evidence")


def cmd_run(args):
    """Single dealer / limited debug runs go in-process; everything else goes through the supervisor."""
    root = evidence_root(args)
    root.mkdir(parents=True, exist_ok=True)
    print(f"[run] evidence -> {root}")
    if args.dealer or args.limit:
        from .worker import run_worker
        n = run_worker(args.db, root, worker_id="w1", only_dealer=args.dealer, limit=args.limit,
                       crash_after=args.crash_after)
        print(f"[run] processed {n} job(s); jobs now: {db.status_counts(db.connect(args.db))}")
        return 0
    from .supervisor import supervise
    try:
        supervise(args.db, root, workers=args.workers, qa_workers=args.qa_workers,
                  crash_after=args.crash_after, max_restarts=args.max_restarts)
    except KeyboardInterrupt:
        return 130
    return 0


def cmd_worker(args):
    """Internal: one worker process, started by the supervisor."""
    from .worker import run_worker
    try:
        run_worker(args.db, evidence_root(args), worker_id=args.id, role=args.role,
                   crash_after=args.crash_after)
    except KeyboardInterrupt:
        # By now the worker has already put its dealer back in the queue (committed to the database).
        # Ctrl+C also reached Playwright's browser driver, so a normal interpreter shutdown would print
        # "Future exception was never retrieved / Connection closed while reading from the driver"
        # noise. Exit immediately instead; nothing is left unsaved.
        import os
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(130)
    return 0


def cmd_status(args):
    print(f"GMC dealer audit v{__version__}")
    print(f"  default dealer list : {config.DEALERS_CSV}  exists={config.DEALERS_CSV.exists()}")
    print(f"  database    : {args.db}  exists={Path(args.db).exists()}")
    print(f"  evidence    : {evidence_root(args)}")
    print(f"  reports     : {config.REPORTS_DIR}")
    from .browser import master_ready
    print(f"  google login: {'master profile ready' if master_ready() else 'NOT ready (run: python -m audit login)'}")
    if not Path(args.db).exists():
        print("  (no database yet: run `python -m audit load` first)")
        return
    con = db.connect(args.db)
    c = db.status_counts(con)
    print(f"  jobs        : {c['total']} total | pending {c['pending']} | in progress "
          f"{c['in_progress']} | done {c['done']} | failed {c['failed']}")
    if args.exceptions:
        hist = db.exception_history(con)
        print(f"  exceptions  : {len(hist)}")
        for e in hist:
            msg = e["error_message"] or ""
            if not args.full:                     # one clean line; full traceback stays in the database
                msg = msg.strip().splitlines()[0][:140] if msg.strip() else ""
            print(f"    #{e['attempt_id']} {e['dealer_name']} | attempt {e['attempt_no']} on {e['worker_id']} ({e['worker_role']})")
            print(f"        what failed : {e['outcome']} / {e['error_type']} - {msg}")
            print(f"        decision    : {e['retry_decision']}")
            print(f"        final status: job {e['job_status']}" + (f" ({e['final_disposition']})" if e['final_disposition'] else ""))


def cmd_verify(args):
    from . import evidence
    root = Path(args.path) if args.path else evidence_root(args)
    main_root = evidence_root(args).resolve()
    con = db.connect(args.db) if (root.resolve() == main_root and Path(args.db).exists()) else None
    r = evidence.verify(root, con)
    if r.get("error"):
        print(f"[verify] {r['error']}")
        return 1
    print(f"[verify] {r['root']}")
    print(f"  files listed in manifest : {r['files_listed']}")
    print(f"  OK (hash matches)        : {r['ok']}")
    for m in r["modified"]:
        print(f"  MODIFIED : {m['path']}\n             expected {m['expected']}\n             actual   {m['actual']}")
    for m in r["missing"]:
        print(f"  MISSING  : {m}")
    for m in r["unlisted"]:
        print(f"  UNLISTED : {m}")
    for m in r["db_mismatch"]:
        print(f"  DB MISMATCH: {m['path']} ({m['problem']})")
    print(f"  cross-checked with database: {'yes' if con else 'no (folder is not this database' + chr(39) + 's evidence root)'}")
    print("  RESULT: " + ("PASS - all evidence intact" if r["passed"] else "FAIL - integrity problems found"))
    return 0 if r["passed"] else 1


def cmd_findings(args):
    from .findings import all_findings
    con = db.connect(args.db)
    rows = all_findings(con)
    print(f"{'dealer':<36}{'st':<4}{'audit status':<14}{'profile health':<17}{'prof':>5}{'high':>6}{'med':>5}{'low':>5}{'review':>8}")
    for r in rows:
        print(f"{r['dealer_name'][:35]:<36}{r['state']:<4}{r['audit_status']:<14}{r['profile_health']:<17}"
              f"{r['profiles_attributed']:>5}{r['counts']['high']:>6}{r['counts']['medium']:>5}{r['counts']['low']:>5}"
              f"{len(r['review_items']):>8}")
    if args.detail:
        for r in rows:
            if args.dealer and r["dealer_id"] != args.dealer:
                continue
            print()
            print(f"== {r['dealer_name']} ({r['city']}, {r['state']}) | audit: {r['audit_status']} | health: {r['profile_health']}")
            for f in r["findings"]:
                print(f"   [{f['severity'].upper():<6}] {f['kind']:<26} {f['profile_name'] or '-'}")
                print(f"            {f['detail']}")
                print(f"            -> {f['recommended_action']}")
            for item in r["review_items"]:
                print(f"   [REVIEW] {item}")


def cmd_report(args):
    from . import report
    if args.check:
        r = report.check_workbook(args.check)
        print(f"[report --check] {args.check}")
        print(f"  chunks             : {r['chunks']}  ({r['chars']} characters)")
        print(f"  stored SHA-256     : {r['stored_sha256']}")
        print(f"  rebuilt SHA-256    : {r['rebuilt_sha256']}")
        print(f"  valid JSON         : {r['valid_json']}  ({r['dealers_in_json']} dealers)")
        if args.extract:
            Path(args.extract).write_text(r["json"], encoding="utf-8")
            print(f"  rebuilt JSON saved : {args.extract}")
        print("  RESULT: " + ("PASS - JSON rebuilt exactly" if r["passed"] else "FAIL - JSON does not match"))
        return 0 if r["passed"] else 1
    con = db.connect(args.db)
    root = evidence_root(args)
    out = Path(args.out) if args.out else (
        config.REPORTS_DIR / "gmc_dealer_audit.xlsx" if Path(args.db).resolve() == Path(config.DB_PATH).resolve()
        else Path(args.db).with_name(Path(args.db).stem + "_report.xlsx"))
    data = report.build_report_data(con, root)
    r = report.write_workbook(data, out)
    print(f"[report] {r['path']}")
    print(f"  dealers {r['dealers']} | profiles {r['profiles']} | findings {r['findings']} | evidence files {r['evidence_files']}")
    print(f"  embedded JSON: {r['json_chars']} chars in {r['chunks']} chunk(s), SHA-256 {r['json_sha256']}")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="python -m audit",
                                description="Audit Google Business Profiles for GMC dealers.")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--db", default=str(config.DB_PATH), help="job database path")
    p.add_argument("--evidence", default=None, help="evidence root (default: ./evidence, or <db>_evidence for other dbs)")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("load", help="load dealers from CSV into the job database")
    s.add_argument("--csv", default=str(config.DEALERS_CSV), help="dealer list CSV")
    s.set_defaults(func=cmd_load)

    s = sub.add_parser("login", help="open ordinary Chrome to sign in to Google once (unlocks full Maps view)")
    s.set_defaults(func=cmd_login)

    s = sub.add_parser("check-session", help="confirm the tool's Chrome is signed in with full Maps view")
    s.set_defaults(func=cmd_check_session)

    s = sub.add_parser("run", help="collect Google profiles with visible browsers")
    s.add_argument("--workers", default=str(config.DEFAULT_WORKERS),
                   help="total parallel browsers (a number, or 'auto' to size from RAM/CPU)")
    s.add_argument("--qa-workers", type=int, default=0,
                   help="how many of the workers are reserved for QA/retries (they only take failed jobs)")
    s.add_argument("--max-restarts", type=int, default=3, help="restarts allowed per worker process")
    s.add_argument("--dealer", default=None, help="only process this GM dealer ID")
    s.add_argument("--limit", type=int, default=None, help="stop after N dealers")
    s.add_argument("--crash-after", type=int, default=None,
                   help="demo only: force a browser crash after N dealers")
    s.set_defaults(func=cmd_run)

    s = sub.add_parser("worker", help=argparse.SUPPRESS)        # internal, used by the supervisor
    s.add_argument("--id", required=True)
    s.add_argument("--role", choices=["collector", "qa"], default="collector")
    s.add_argument("--crash-after", type=int, default=None)
    s.set_defaults(func=cmd_worker)

    s = sub.add_parser("status", help="show job progress")
    s.add_argument("--exceptions", action="store_true", help="show the exception history (what failed, decision, final status)")
    s.add_argument("--full", action="store_true", help="with --exceptions: include full error tracebacks")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("verify", help="re-check SHA-256 of every evidence file")
    s.add_argument("--path", default=None, help="evidence folder to check (default: this database's evidence root)")
    s.set_defaults(func=cmd_verify)

    s = sub.add_parser("findings", help="per-dealer audit status, profile health and findings")
    s.add_argument("--detail", action="store_true", help="list every finding and review item")
    s.add_argument("--dealer", default=None, help="with --detail: only this GM dealer ID")
    s.set_defaults(func=cmd_findings)

    s = sub.add_parser("report", help="build the Excel workbook")
    s.add_argument("--out", default=None, help="workbook path (default: reports/gmc_dealer_audit.xlsx, or <db>_report.xlsx)")
    s.add_argument("--check", default=None, metavar="XLSX", help="rebuild the embedded JSON from a workbook and verify its SHA-256")
    s.add_argument("--extract", default=None, metavar="JSON", help="with --check: also save the rebuilt JSON here")
    s.set_defaults(func=cmd_report)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
