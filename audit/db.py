"""
SQLite job tracking database (Step 3 of PLAN.md).

This database is the tool's memory. It records:
  - which dealers we're auditing        (dealers)
  - which dealers are done / in progress (jobs)
  - every try, including failures       (attempts)   <- the exception history
  - Google profiles found per dealer    (profiles)   <- filled in Steps 4-5
  - the 6 fields per profile            (fields)     <- filled in Step 5
  - saved proof files and hashes        (evidence_files) <- filled in Step 6

Key ideas:
  * Resume:      `run` only claims jobs that aren't done, so restarting never repeats finished work.
  * No doubles:  claiming a job happens inside one locked transaction, so two workers can
                 never grab the same dealer.
  * Leases:      a claimed job carries a "lease" (an expiry time). If a worker dies, the lease runs
                 out and another worker picks the job up. The dead attempt is logged as abandoned.
  * New dealers: `load` only adds dealers it hasn't seen, so adding rows to the CSV is enough.
"""
import csv
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

REQUIRED_COLUMNS = ["gm_dealer_id", "dealer_name", "address", "city", "state", "zip"]
DEFAULT_LEASE_SEC = 300
DEFAULT_MAX_ATTEMPTS = 3

SCHEMA = """
CREATE TABLE IF NOT EXISTS dealers (
    dealer_id        TEXT PRIMARY KEY,          -- GM dealer ID from gmc.com
    dealer_name      TEXT NOT NULL,
    address          TEXT NOT NULL,
    city             TEXT NOT NULL,
    state            TEXT NOT NULL,
    zip              TEXT NOT NULL,
    source_row_json  TEXT NOT NULL,             -- the full CSV row, unchanged
    source_csv_sha256 TEXT NOT NULL,            -- fingerprint of the CSV it came from
    loaded_utc       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    dealer_id         TEXT PRIMARY KEY REFERENCES dealers(dealer_id),
    status            TEXT NOT NULL CHECK (status IN ('pending','in_progress','done','failed')),
    worker_id         TEXT,
    lease_expires_utc TEXT,
    attempt_count     INTEGER NOT NULL DEFAULT 0,
    max_attempts      INTEGER NOT NULL,
    last_error        TEXT,
    final_disposition TEXT,                     -- plain-English outcome once done/failed
    updated_utc       TEXT NOT NULL,
    completed_utc     TEXT
);

CREATE TABLE IF NOT EXISTS attempts (
    attempt_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    dealer_id      TEXT NOT NULL REFERENCES dealers(dealer_id),
    attempt_no     INTEGER NOT NULL,
    worker_id      TEXT NOT NULL,
    worker_role    TEXT NOT NULL,               -- 'collector' or 'qa'
    started_utc    TEXT NOT NULL,
    ended_utc      TEXT,
    outcome        TEXT,                        -- success / error / abandoned
    error_type     TEXT,                        -- timeout, browser_crash, challenge_page, layout_changed, lease_expired ...
    error_message  TEXT,
    retry_decision TEXT                         -- what we decided to do next, and why
);

CREATE TABLE IF NOT EXISTS profiles (
    profile_pk        INTEGER PRIMARY KEY AUTOINCREMENT,
    dealer_id         TEXT NOT NULL REFERENCES dealers(dealer_id),
    google_profile_id TEXT NOT NULL,            -- cid:<n> (or place_id:/kg: when no CID)
    attempt_id        INTEGER REFERENCES attempts(attempt_id),
    belongs           INTEGER NOT NULL,         -- 1 = attributed to this dealer, 0 = rejected candidate
    role              TEXT,                     -- primary / department / brand / possible_duplicate
    discovery_route   TEXT,                     -- how we found it (maps_name, maps_address, sweep ...)
    google_name       TEXT,
    google_address    TEXT,
    google_category   TEXT,
    ids_json          TEXT,                     -- every Google ID seen (cid, feature_id, place_id, kg_mid, lat/lon)
    attribution_json  TEXT,                     -- why it was (or wasn't) attributed: distance, address, name words
    business_status   TEXT,                     -- operational_or_not_stated / permanently_closed / temporarily_closed
    website_check_json TEXT,                    -- redirect chain + final destination of the listed website
    extraction_json   TEXT,                     -- layout_suspect flag, hours-pane sections
    evidence_json     TEXT,                     -- evidence folders for this profile (overview, fields, website)
    source_url        TEXT,
    collected_utc     TEXT,
    UNIQUE (dealer_id, google_profile_id)
);

CREATE TABLE IF NOT EXISTS observations (     -- what each discovery route actually saw
    obs_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    dealer_id       TEXT NOT NULL REFERENCES dealers(dealer_id),
    attempt_id      INTEGER REFERENCES attempts(attempt_id),
    route           TEXT NOT NULL,              -- google_search / maps_name / maps_address / maps_phone / sweep:* / open_place
    query           TEXT,
    url             TEXT,
    http_status     INTEGER,
    outcome         TEXT NOT NULL,              -- ok / challenge_page / consent_interstitial / timeout / no_results / no_business_panel / error
    detail          TEXT,
    candidates_json TEXT,
    observed_utc    TEXT NOT NULL,
    evidence_dir    TEXT                        -- folder (under the evidence root) holding the page + screenshot
);

CREATE TABLE IF NOT EXISTS fields (
    profile_pk      INTEGER NOT NULL REFERENCES profiles(profile_pk),
    field_name      TEXT NOT NULL,              -- name/address/phone/website/category/hours
    status          TEXT NOT NULL CHECK (status IN
                        ('displayed','explicitly_missing','not_observed','collection_failure')),
    value           TEXT,
    supporting_text TEXT,
    PRIMARY KEY (profile_pk, field_name)
);

CREATE TABLE IF NOT EXISTS field_revisions (  -- corrections made after collection, e.g. after an extractor fix
    revision_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_pk       INTEGER NOT NULL REFERENCES profiles(profile_pk),
    dealer_id        TEXT NOT NULL,
    google_profile_id TEXT NOT NULL,
    field_name       TEXT NOT NULL,
    old_status       TEXT NOT NULL,
    new_status       TEXT NOT NULL,
    old_support_json TEXT,
    new_support_json TEXT,
    reason           TEXT NOT NULL,
    code_commit      TEXT,                      -- git commit of the extractor that produced the new reading
    source_evidence  TEXT NOT NULL,             -- JSON list of the saved evidence folders re-read
    new_evidence_dir TEXT,                      -- write-once folder holding the re-read result
    revised_utc      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS nav_pacing (       -- one shared schedule for Google navigations, across ALL workers
    id       INTEGER PRIMARY KEY CHECK (id = 1),
    next_ts  REAL NOT NULL                      -- unix time when the next Google navigation may start
);

CREATE TABLE IF NOT EXISTS evidence_files (
    evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dealer_id   TEXT NOT NULL REFERENCES dealers(dealer_id),
    attempt_id  INTEGER REFERENCES attempts(attempt_id),
    google_profile_id TEXT,
    kind        TEXT NOT NULL,                  -- html / screenshot / extracted / meta
    path        TEXT NOT NULL UNIQUE,
    sha256      TEXT NOT NULL,
    bytes       INTEGER NOT NULL,
    created_utc TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _utc_plus(seconds: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def connect(db_path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, timeout=30, isolation_level=None)  # we manage transactions
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")      # many readers + one writer at a time, safe for workers
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    _migrate(con)
    con.executescript(SCHEMA)
    return con


def _migrate(con):
    """Step 4 widened the (still empty) profiles table. Rebuild it if it's the old, empty shape."""
    cols = [r[1] for r in con.execute("PRAGMA table_info(profiles)")]
    if cols and "belongs" not in cols:
        if con.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] == 0:
            con.execute("DROP TABLE profiles")
        else:
            raise RuntimeError("profiles table has old shape and data; migrate manually")
    # Step 5 added columns: add them to existing databases without losing rows
    cols = [r[1] for r in con.execute("PRAGMA table_info(profiles)")]
    for col in ("business_status", "website_check_json", "extraction_json", "evidence_json"):
        if cols and col not in cols:
            con.execute(f"ALTER TABLE profiles ADD COLUMN {col} TEXT")
    ocols = [r[1] for r in con.execute("PRAGMA table_info(observations)")]
    if ocols and "evidence_dir" not in ocols:
        con.execute("ALTER TABLE observations ADD COLUMN evidence_dir TEXT")


@contextmanager
def locked(con):
    """A write transaction that takes the lock up front, so check-then-update can't race."""
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
        con.execute("COMMIT")
    except BaseException:                 # BaseException: Ctrl+C (KeyboardInterrupt) must roll back too
        if con.in_transaction:
            con.execute("ROLLBACK")
        raise


# ---------------------------------------------------------------- load
def load_dealers(con, csv_path, max_attempts=DEFAULT_MAX_ATTEMPTS) -> dict:
    """Add any new dealers from the CSV. Dealers already loaded are left untouched."""
    csv_path = Path(csv_path)
    csv_sha = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    with open(csv_path, encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))

    result = {"csv": str(csv_path), "csv_sha256": csv_sha, "rows": len(rows),
              "added": [], "already_loaded": 0, "rejected": []}
    now = utc_now()
    with locked(con):
        for i, row in enumerate(rows, start=2):        # row 1 is the header
            missing = [c for c in REQUIRED_COLUMNS if not (row.get(c) or "").strip()]
            if missing:
                result["rejected"].append({"csv_line": i, "missing": missing})
                continue
            did = row["gm_dealer_id"].strip()
            if con.execute("SELECT 1 FROM dealers WHERE dealer_id=?", (did,)).fetchone():
                result["already_loaded"] += 1
                continue
            con.execute(
                "INSERT INTO dealers VALUES (?,?,?,?,?,?,?,?,?)",
                (did, row["dealer_name"].strip(), row["address"].strip(), row["city"].strip(),
                 row["state"].strip(), row["zip"].strip(), json.dumps(row, sort_keys=True),
                 csv_sha, now))
            con.execute(
                "INSERT INTO jobs (dealer_id, status, max_attempts, updated_utc) "
                "VALUES (?, 'pending', ?, ?)", (did, max_attempts, now))
            result["added"].append(did)
    return result


# ---------------------------------------------------------------- claim / finish
def claim_job(con, worker_id, role="collector", lease_sec=DEFAULT_LEASE_SEC, only_dealer=None):
    """
    Atomically give this worker one job, or None if there's nothing to do.

    collector workers: new work first (fewest attempts first)
    qa workers:        only jobs that already failed at least once (retries)
    Either role also takes over jobs whose lease ran out (the worker died).
    """
    now = utc_now()
    with locked(con):
        # 1) Close out any attempts whose worker died (lease expired), so history stays complete.
        expired = con.execute(
            "SELECT dealer_id, worker_id FROM jobs "
            "WHERE status='in_progress' AND lease_expires_utc < ?", (now,)).fetchall()
        for job in expired:
            con.execute(
                "UPDATE attempts SET ended_utc=?, outcome='abandoned', error_type='lease_expired', "
                "error_message=?, retry_decision='requeued: worker stopped responding' "
                "WHERE dealer_id=? AND ended_utc IS NULL",
                (now, f"worker {job['worker_id']} lease expired", job["dealer_id"]))
            con.execute(
                "UPDATE jobs SET status='pending', worker_id=NULL, lease_expires_utc=NULL, "
                "last_error='lease_expired', updated_utc=? WHERE dealer_id=?",
                (now, job["dealer_id"]))

        # 2) Pick a job for this worker's role.
        where = "status='pending' AND attempt_count < max_attempts"
        params = []
        if role == "qa":
            where += " AND attempt_count > 0"
        if only_dealer:
            where += " AND dealer_id = ?"
            params.append(only_dealer)
        job = con.execute(
            f"SELECT * FROM jobs WHERE {where} ORDER BY attempt_count, dealer_id LIMIT 1", params).fetchone()
        if job is None:
            return None

        attempt_no = job["attempt_count"] + 1
        con.execute(
            "UPDATE jobs SET status='in_progress', worker_id=?, lease_expires_utc=?, "
            "attempt_count=?, updated_utc=? WHERE dealer_id=?",
            (worker_id, _utc_plus(lease_sec), attempt_no, now, job["dealer_id"]))
        cur = con.execute(
            "INSERT INTO attempts (dealer_id, attempt_no, worker_id, worker_role, started_utc) "
            "VALUES (?,?,?,?,?)", (job["dealer_id"], attempt_no, worker_id, role, now))
        dealer = con.execute("SELECT * FROM dealers WHERE dealer_id=?", (job["dealer_id"],)).fetchone()
        return {"dealer": dict(dealer), "attempt_id": cur.lastrowid, "attempt_no": attempt_no}


def renew_lease(con, dealer_id, worker_id, lease_sec=DEFAULT_LEASE_SEC) -> bool:
    """Heartbeat: a live worker pushes its lease out. Returns False if it lost the job."""
    with locked(con):
        cur = con.execute(
            "UPDATE jobs SET lease_expires_utc=?, updated_utc=? "
            "WHERE dealer_id=? AND worker_id=? AND status='in_progress'",
            (_utc_plus(lease_sec), utc_now(), dealer_id, worker_id))
        return cur.rowcount == 1


def complete_job(con, dealer_id, attempt_id, worker_id, disposition="audit completed"):
    now = utc_now()
    with locked(con):
        con.execute(
            "UPDATE attempts SET ended_utc=?, outcome='success', retry_decision='none needed' "
            "WHERE attempt_id=?", (now, attempt_id))
        con.execute(
            "UPDATE jobs SET status='done', worker_id=NULL, lease_expires_utc=NULL, "
            "final_disposition=?, updated_utc=?, completed_utc=? "
            "WHERE dealer_id=? AND worker_id=?", (disposition, now, now, dealer_id, worker_id))


def fail_attempt(con, dealer_id, attempt_id, worker_id, error_type, error_message):
    """Record a failed try. Requeue if attempts remain, otherwise mark the job failed."""
    now = utc_now()
    with locked(con):
        job = con.execute("SELECT attempt_count, max_attempts FROM jobs WHERE dealer_id=?",
                          (dealer_id,)).fetchone()
        retry = job["attempt_count"] < job["max_attempts"]
        decision = (f"requeued for attempt {job['attempt_count'] + 1} of {job['max_attempts']}"
                    if retry else f"gave up after {job['max_attempts']} attempts")
        con.execute(
            "UPDATE attempts SET ended_utc=?, outcome='error', error_type=?, error_message=?, "
            "retry_decision=? WHERE attempt_id=?",
            (now, error_type, str(error_message)[:2000], decision, attempt_id))
        con.execute(
            "UPDATE jobs SET status=?, worker_id=NULL, lease_expires_utc=NULL, last_error=?, "
            "final_disposition=?, updated_utc=?, completed_utc=? WHERE dealer_id=? AND worker_id=?",
            ("pending" if retry else "failed", error_type,
             None if retry else f"collection failed: {error_type}",
             now, None if retry else now, dealer_id, worker_id))
        return decision


def release_jobs(con, error_type, message, worker_id=None):
    """
    Put in-progress jobs back in the queue and close their open attempts as 'abandoned'.
      worker_id given -> only that worker's jobs (it exited / was killed)
      worker_id None  -> every in-progress job (start of a new run: nobody can still be working on them)
    Returns the dealer IDs released. Evidence already saved for those attempts is kept.
    """
    now = utc_now()
    with locked(con):
        q, params = "SELECT dealer_id, worker_id FROM jobs WHERE status='in_progress'", []
        if worker_id:
            q += " AND worker_id=?"
            params.append(worker_id)
        rows = con.execute(q, params).fetchall()
        for r in rows:
            con.execute(
                "UPDATE attempts SET ended_utc=?, outcome='abandoned', error_type=?, error_message=?, "
                "retry_decision='requeued: attempt was cut off; finished work and evidence kept' "
                "WHERE dealer_id=? AND ended_utc IS NULL",
                (now, error_type, f"{message} (worker {r['worker_id']})", r["dealer_id"]))
            con.execute(
                "UPDATE jobs SET status='pending', worker_id=NULL, lease_expires_utc=NULL, last_error=?, "
                "updated_utc=? WHERE dealer_id=?", (error_type, now, r["dealer_id"]))
        return [r["dealer_id"] for r in rows]


def reserve_nav_slot(con, min_interval_sec: float) -> float:
    """Book the next Google navigation slot shared by all workers; returns seconds to wait first."""
    import time as _t
    with locked(con):
        row = con.execute("SELECT next_ts FROM nav_pacing WHERE id=1").fetchone()
        now = _t.time()
        slot = max(now, row["next_ts"] if row else now)
        con.execute("INSERT INTO nav_pacing (id, next_ts) VALUES (1, ?) "
                    "ON CONFLICT(id) DO UPDATE SET next_ts=excluded.next_ts", (slot + min_interval_sec,))
    return max(0.0, slot - now)


def work_remaining(con, role="collector") -> dict:
    """What's left: pending jobs this role may take, and jobs still in progress elsewhere."""
    retry_only = " AND attempt_count > 0" if role == "qa" else ""
    pending = con.execute(f"SELECT COUNT(*) FROM jobs WHERE status='pending' AND attempt_count < max_attempts{retry_only}").fetchone()[0]
    in_prog = con.execute("SELECT COUNT(*) FROM jobs WHERE status='in_progress'").fetchone()[0]
    return {"pending_for_role": pending, "in_progress": in_prog}


# ---------------------------------------------------------------- discovery results
def add_observation(con, dealer_id, attempt_id, obs):
    with locked(con):
        con.execute(
            "INSERT INTO observations (dealer_id, attempt_id, route, query, url, http_status, outcome, "
            "detail, candidates_json, observed_utc, evidence_dir) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (dealer_id, attempt_id, obs["route"], obs.get("query"), obs.get("url"), obs.get("http_status"),
             obs["outcome"], json.dumps(obs.get("detail")) if obs.get("detail") is not None else None,
             json.dumps(obs.get("candidates", [])), obs.get("observed_utc") or utc_now(),
             obs.get("evidence_dir")))


def upsert_profile(con, dealer_id, attempt_id, p):
    """Insert or refresh one Google profile for a dealer (a re-run updates, never duplicates)."""
    with locked(con):
        con.execute(
            "INSERT INTO profiles (dealer_id, google_profile_id, attempt_id, belongs, role, discovery_route, "
            "google_name, google_address, google_category, ids_json, attribution_json, source_url, collected_utc, "
            "evidence_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(dealer_id, google_profile_id) DO UPDATE SET attempt_id=excluded.attempt_id, "
            "belongs=excluded.belongs, role=excluded.role, discovery_route=excluded.discovery_route, "
            "google_name=excluded.google_name, google_address=excluded.google_address, "
            "google_category=excluded.google_category, ids_json=excluded.ids_json, "
            "attribution_json=excluded.attribution_json, source_url=excluded.source_url, "
            "collected_utc=excluded.collected_utc, evidence_json=excluded.evidence_json",
            (dealer_id, p["google_profile_id"], attempt_id, int(p["belongs"]), p.get("role"), p.get("route"),
             p.get("name"), p.get("address"), p.get("category"), json.dumps(p.get("ids", {})),
             json.dumps(p.get("attribution", {})), p.get("url"), utc_now(),
             json.dumps(p.get("evidence", []))))


def save_extraction(con, dealer_id, google_profile_id, ext, website_check):
    """Store the 6 fields (one row each) + status + website check for one profile."""
    with locked(con):
        pk = con.execute("SELECT profile_pk FROM profiles WHERE dealer_id=? AND google_profile_id=?",
                         (dealer_id, google_profile_id)).fetchone()[0]
        for name, f in ext["fields"].items():
            con.execute(
                "INSERT INTO fields (profile_pk, field_name, status, value, supporting_text) VALUES (?,?,?,?,?) "
                "ON CONFLICT(profile_pk, field_name) DO UPDATE SET status=excluded.status, "
                "value=excluded.value, supporting_text=excluded.supporting_text",
                (pk, name, f["status"], json.dumps(f["value"]) if f["value"] is not None else None,
                 json.dumps({"support": f["supporting_text"], "note": f["note"]})))
        con.execute(
            "UPDATE profiles SET business_status=?, website_check_json=?, extraction_json=? WHERE profile_pk=?",
            (ext["status"]["business_status"], json.dumps(website_check),
             json.dumps({"layout_suspect": ext["layout_suspect"], "hours_sections": ext["hours_sections"],
                         "status": ext["status"]}), pk))


def fields_for(con, profile_pk):
    return {r["field_name"]: dict(r) for r in con.execute("SELECT * FROM fields WHERE profile_pk=?", (profile_pk,))}


def profiles_for(con, dealer_id):
    return [dict(r) for r in con.execute(
        "SELECT * FROM profiles WHERE dealer_id=? ORDER BY belongs DESC, role, profile_pk", (dealer_id,))]


# ---------------------------------------------------------------- reporting helpers
def status_counts(con) -> dict:
    counts = {s: 0 for s in ("pending", "in_progress", "done", "failed")}
    for r in con.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status"):
        counts[r["status"]] = r["n"]
    counts["total"] = sum(counts.values())
    return counts


def exception_history(con):
    return [dict(r) for r in con.execute(
        "SELECT a.attempt_id, a.dealer_id, d.dealer_name, a.attempt_no, a.worker_id, a.worker_role, "
        "a.started_utc, a.ended_utc, a.outcome, a.error_type, a.error_message, a.retry_decision, "
        "j.status AS job_status, j.final_disposition "
        "FROM attempts a JOIN dealers d USING (dealer_id) JOIN jobs j USING (dealer_id) "
        "WHERE a.outcome IN ('error','abandoned') ORDER BY a.attempt_id")]
