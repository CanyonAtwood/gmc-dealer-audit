"""Step 3 checks: loading, no duplicates, new dealers, atomic claims, leases, retries, resume."""
import csv
import shutil
import threading
import time
from pathlib import Path

import pytest

from audit import db

DEALERS = Path(__file__).resolve().parent.parent / "data" / "audit_dealers.csv"


@pytest.fixture
def con(tmp_path):
    c = db.connect(tmp_path / "t.db")
    db.load_dealers(c, DEALERS)
    return c


def test_load_creates_20_pending_jobs(con):
    assert db.status_counts(con) == {"pending": 20, "in_progress": 0, "done": 0, "failed": 0, "total": 20}


def test_loading_twice_never_duplicates(con):
    r = db.load_dealers(con, DEALERS)
    assert r["added"] == [] and r["already_loaded"] == 20
    assert db.status_counts(con)["total"] == 20


def test_adding_two_rows_adds_two_jobs_without_code_changes(con, tmp_path):
    copy = tmp_path / "plus2.csv"
    shutil.copy(DEALERS, copy)
    rows = list(csv.DictReader(open(copy, encoding="utf-8")))
    with open(copy, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        for i in (1, 2):
            w.writerow({**rows[0], "gm_dealer_id": f"TEST{i}", "dealer_name": f"TEST DEALER {i}"})
    r = db.load_dealers(con, copy)
    assert sorted(r["added"]) == ["TEST1", "TEST2"]
    assert db.status_counts(con)["pending"] == 22


def test_rows_missing_required_fields_are_rejected_not_loaded(con, tmp_path):
    bad = tmp_path / "bad.csv"
    rows = list(csv.DictReader(open(DEALERS, encoding="utf-8")))
    with open(bad, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerow({**rows[0], "gm_dealer_id": "BAD1", "address": ""})
    r = db.load_dealers(con, bad)
    assert r["added"] == [] and r["rejected"][0]["missing"] == ["address"]


def test_parallel_workers_never_claim_the_same_dealer(tmp_path):
    path = tmp_path / "p.db"
    db.load_dealers(db.connect(path), DEALERS)
    claimed, lock = [], threading.Lock()

    def worker(n):
        c = db.connect(path)            # each worker has its own connection, like real processes
        while (job := db.claim_job(c, f"w{n}")) is not None:
            with lock:
                claimed.append(job["dealer"]["dealer_id"])

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(claimed) == 20 and len(set(claimed)) == 20


def test_resume_skips_done_jobs(con):
    done = set()
    for _ in range(5):
        j = db.claim_job(con, "w1")
        db.complete_job(con, j["dealer"]["dealer_id"], j["attempt_id"], "w1")
        done.add(j["dealer"]["dealer_id"])
    # "restart": a fresh worker claims everything left
    rest = []
    while (j := db.claim_job(con, "w2")) is not None:
        rest.append(j["dealer"]["dealer_id"])
    assert len(rest) == 15 and done.isdisjoint(rest)


def test_dead_worker_lease_expires_and_job_is_reclaimed(con):
    j = db.claim_job(con, "dead_worker", lease_sec=0.1)
    time.sleep(0.2)
    j2 = db.claim_job(con, "qa_worker", role="qa")   # QA workers handle retries
    assert j2["dealer"]["dealer_id"] == j["dealer"]["dealer_id"] and j2["attempt_no"] == 2
    hist = db.exception_history(con)
    assert hist[0]["outcome"] == "abandoned" and hist[0]["error_type"] == "lease_expired"


def test_failures_retry_then_give_up_with_full_history(con):
    did = None
    for n in range(1, 4):
        j = db.claim_job(con, "w1") if did is None else _claim_specific(con, did)
        did = j["dealer"]["dealer_id"]
        decision = db.fail_attempt(con, did, j["attempt_id"], "w1", "timeout", f"boom {n}")
    assert decision == "gave up after 3 attempts"
    assert con.execute("SELECT status FROM jobs WHERE dealer_id=?", (did,)).fetchone()[0] == "failed"
    hist = [h for h in db.exception_history(con) if h["dealer_id"] == did]
    assert [h["retry_decision"] for h in hist] == [
        "requeued for attempt 2 of 3", "requeued for attempt 3 of 3", "gave up after 3 attempts"]


def test_qa_worker_only_takes_retries(con):
    assert db.claim_job(con, "qa1", role="qa") is None          # nothing has failed yet
    j = db.claim_job(con, "w1")
    db.fail_attempt(con, j["dealer"]["dealer_id"], j["attempt_id"], "w1", "challenge_page", "sorry page")
    q = db.claim_job(con, "qa1", role="qa")
    assert q["dealer"]["dealer_id"] == j["dealer"]["dealer_id"]


def _claim_specific(con, did):
    """Keep claiming until we get the dealer under test (other dealers are completed)."""
    while True:
        j = db.claim_job(con, "w1")
        if j["dealer"]["dealer_id"] == did:
            return j
        db.complete_job(con, j["dealer"]["dealer_id"], j["attempt_id"], "w1")



def test_release_jobs_of_a_dead_worker_requeues_and_logs_abandoned(con):
    a = db.claim_job(con, "w1")
    b = db.claim_job(con, "w2")
    released = db.release_jobs(con, "worker_died", "exit code 1", "w1")
    assert released == [a["dealer"]["dealer_id"]]
    st = dict(con.execute("SELECT dealer_id, status FROM jobs WHERE dealer_id IN (?,?)",
                          (a["dealer"]["dealer_id"], b["dealer"]["dealer_id"])).fetchall())
    assert st[a["dealer"]["dealer_id"]] == "pending" and st[b["dealer"]["dealer_id"]] == "in_progress"
    h = db.exception_history(con)[0]
    assert h["outcome"] == "abandoned" and h["error_type"] == "worker_died"


def test_new_run_releases_orphans_from_a_killed_run(con):
    for w in ("w1", "w2", "w3"):
        db.claim_job(con, w)
    assert len(db.release_jobs(con, "interrupted", "previous run stopped")) == 3
    assert db.status_counts(con)["in_progress"] == 0


def test_shared_google_pacing_spaces_out_navigations(con):
    waits = [db.reserve_nav_slot(con, 1.0) for _ in range(4)]
    assert waits[0] < 0.05 and 2.9 < waits[3] < 3.1      # 4th caller waits ~3 s behind the 1st


def test_work_remaining_by_role(con):
    assert db.work_remaining(con, "collector")["pending_for_role"] == 20
    assert db.work_remaining(con, "qa")["pending_for_role"] == 0



def test_ctrl_c_inside_a_write_rolls_back_and_leaves_no_open_transaction(con):
    import pytest
    with pytest.raises(KeyboardInterrupt):
        with db.locked(con):
            con.execute("UPDATE jobs SET status='done'")
            raise KeyboardInterrupt
    assert not con.in_transaction
    assert db.status_counts(con)["done"] == 0                       # the half-done write was rolled back
    assert db.release_jobs(con, "interrupted", "x") == []           # and the next write works
