"""
Supervisor for parallel workers (Step 7).

    python -m audit run --workers 3 --qa-workers 1

* Starts N collector workers and K QA/retry workers, each as its OWN PROCESS with its OWN visible
  Chrome and its OWN copy of the signed-in profile (see browser.py). One worker crashing can't take
  the others down.
* Workers share only the SQLite job database (WAL mode, atomic claims, leases) and one Google
  pacing schedule (db.reserve_nav_slot), so adding workers never multiplies the request rate.
* Start of a run: any job still marked in_progress belongs to a run that was stopped or killed, so
  it is put back in the queue and the cut-off attempt is logged as 'interrupted'. Finished dealers
  are never repeated (resume).
* A worker process that dies has its job released at once (no need to wait for its lease to run
  out) and is restarted, up to --max-restarts times.
* Ctrl+C: every worker puts its current dealer back in the queue and exits cleanly.
"""
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

from . import db

GB = 1024 ** 3
RAM_PER_WORKER_GB = 0.75          # one visible Chrome on Google Maps, measured roughly 0.5-1 GB
CPU_PER_WORKER = 0.5              # Maps rendering is bursty; about 2 workers per core


def total_ram_gb() -> float:
    try:
        class MEMSTAT(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MEMSTAT()
        m.dwLength = ctypes.sizeof(MEMSTAT)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullTotalPhys / GB
    except Exception:
        try:
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / GB
        except Exception:
            return 8.0


def hardware_capacity() -> dict:
    ram, cpus = total_ram_gb(), os.cpu_count() or 2
    usable_ram = max(ram - 4, 1)                  # leave ~4 GB for Windows, VS Code, etc.
    by_ram = int(usable_ram / RAM_PER_WORKER_GB)
    by_cpu = int(cpus / CPU_PER_WORKER)
    return {"ram_gb": round(ram, 1), "cpus": cpus, "max_by_ram": by_ram, "max_by_cpu": by_cpu,
            "max_workers": max(1, min(by_ram, by_cpu))}


def plan_workers(workers, qa_workers, log=print) -> tuple[int, int]:
    """Resolve '--workers auto' and warn when the request exceeds what this machine can run."""
    cap = hardware_capacity()
    log(f"[supervisor] hardware: {cap['ram_gb']} GB RAM, {cap['cpus']} logical CPUs "
        f"-> about {cap['max_workers']} visible browsers")
    total = cap["max_workers"] if workers == "auto" else int(workers)
    if total > cap["max_workers"]:
        log(f"[supervisor] WARNING: {total} workers requested but this machine fits ~{cap['max_workers']}. "
            f"Running anyway; expect slow pages and timeouts (which are recorded and retried).")
    qa = min(qa_workers, max(total - 1, 0))       # always keep at least one collector
    return total - qa, qa


def supervise(db_path, evidence_root, workers=2, qa_workers=0, crash_after=None, max_restarts=3,
              stagger_sec=4, poll_sec=2, log=print):
    con = db.connect(db_path)
    collectors, qa = plan_workers(workers, qa_workers, log)
    orphans = db.release_jobs(con, "interrupted", "previous run stopped before finishing this dealer")
    if orphans:
        log(f"[supervisor] resume: {len(orphans)} dealer(s) left in progress by an earlier run were "
            f"put back in the queue: {orphans}")
    c = db.status_counts(con)
    log(f"[supervisor] start: {c['done']} done (will be skipped), {c['pending']} pending, {c['failed']} failed; "
        f"{collectors} collector(s) + {qa} QA/retry worker(s)")

    specs = [(f"w{i + 1}", "collector") for i in range(collectors)] + [(f"qa{i + 1}", "qa") for i in range(qa)]
    procs = {}
    interrupted = False

    def start(wid, role, restarts=0, first=False):
        cmd = [sys.executable, "-m", "audit", "--db", str(db_path), "--evidence", str(evidence_root),
               "worker", "--id", wid, "--role", role]
        if first and crash_after is not None and wid == "w1":
            cmd += ["--crash-after", str(crash_after)]
        procs[wid] = (subprocess.Popen(cmd), role, restarts)
        log(f"[supervisor] started {wid} ({role}){' restart #' + str(restarts) if restarts else ''}")

    try:
        for i, (wid, role) in enumerate(specs):
            start(wid, role, first=True)
            if i < len(specs) - 1:
                time.sleep(stagger_sec)           # stagger launches: profile copies + first searches
        while procs:
            time.sleep(poll_sec)
            for wid, (proc, role, restarts) in list(procs.items()):
                rc = proc.poll()
                if rc is None:
                    continue
                del procs[wid]
                released = db.release_jobs(con, "worker_died", f"worker process exited with code {rc}", wid)
                if rc == 0:
                    log(f"[supervisor] {wid} finished (no work left for it)")
                    continue
                log(f"[supervisor] {wid} exited with code {rc}; released {released or 'no'} job(s)")
                left = db.work_remaining(con, role)
                if rc != 130 and restarts < max_restarts and (left["pending_for_role"] or left["in_progress"]):
                    start(wid, role, restarts + 1)
    except KeyboardInterrupt:
        interrupted = True
        log("[supervisor] Ctrl+C: stopping workers (each puts its current dealer back in the queue)...")
        for wid, (proc, _, _) in procs.items():
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
        released = db.release_jobs(con, "interrupted", "stopped by user (Ctrl+C)")
        if released:
            log(f"[supervisor] released {released}")
    c = db.status_counts(con)
    log(f"[supervisor] end: {c}" + ("  (stopped by Ctrl+C; run the same command again to resume)" if interrupted else ""))
    if interrupted:
        raise KeyboardInterrupt           # so `python -m audit run` exits with code 130
    return c
