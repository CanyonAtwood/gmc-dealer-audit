# Progress & Checkpoint Log

Each step in [PLAN.md](../PLAN.md) ends with a checkpoint. This log records when each one passed,
how it was verified, and any problems hit along the way. All times are CST.

| Step | Status | Passed at | Commit message |
|---|---|---|---|
| Pre-work: dealer master list | ✅ | 8:18 PM | Add GMC dealer master list |
| 0 — VS Code environment | ✅ | 8:38 PM | Step 0: environment setup |
| 1 — Lock 20-dealer list | ✅ | 8:44 PM | Step 1: locked audit dealer list |
| 2 — Skeleton + command-line tool | ✅ | 8:56 PM | Step 2: project skeleton and command-line tool |
| 3 — Database + job tracking | ✅ | 8:59 PM | Step 3: SQLite job database, load + status |
| 4 — One browser, one dealer | ⏳ next | | |

---

## Step 0 — VS Code environment
- Python 3.12.10 in `.venv`; Playwright 1.65.2, openpyxl, requests and pytest. Exact versions are in `requirements.txt`.
- ✅ The packages import cleanly (`ok`).
- ✅ A visible Chromium window launched and loaded example.com.

## Step 1 — Locked dealer list
- 20 dealers in 5 states (TX, CA, MI, FL, NY), 2 metro and 2 outside-metro per state, seed `20261128`.
- ✅ 20 rows, 5 states, no blank required fields, 20 unique dealer IDs.
- ✅ Running the script again gives an identical file (same SHA-256).
- ✅ Committed before any Google collection.

## Step 2 — Skeleton and command-line tool
- ✅ `python -m audit --help` lists load / run / status / verify / report.
- ✅ `pytest`: 2 of 2 passed.
- ✅ F5 → "audit: status" runs in the VS Code debugger:

  ![Step 2 F5 status pass](checkpoints/step2_f5_status_pass.png)

**Problem hit and resolved:** the first F5 run showed a long error trace ending in
`KeyboardInterrupt`, along with an "Invalid Python interpreter" pop-up.
- **Cause:** VS Code's debugger was interrupted while starting up for the first time. Every file
  in the trace belonged to Python itself or to the debugger add-on; none were project code.
- **Result:** the second F5 run worked. No code changes were needed.

## Step 3 — Database and job tracking
- `audit/db.py` holds 6 SQLite tables: dealers, jobs, attempts, profiles, fields, evidence_files.
  It runs in WAL mode so several workers can share it safely.
- Jobs are claimed inside a locked transaction (`BEGIN IMMEDIATE`), so two workers can never take
  the same dealer.
- Every claim gets a **lease** (an expiry time). If a worker dies, the lease runs out, the dead
  attempt is logged as `abandoned / lease_expired`, and the job goes back in the queue.
- Failures are retried up to 3 times. Each attempt's retry decision is recorded, for example
  "requeued for attempt 2 of 3" or "gave up after 3 attempts", which builds the exception history.
- **QA role:** QA workers only take jobs that have already been tried at least once. This is the
  basis of the "4 reserved for QA and retries" design.

**✅ Checkpoint 3**
- ✅ `python -m audit load` → 20 pending (the CSV's SHA-256 is recorded with every dealer).
- ✅ Running `load` again → 0 added, 20 already loaded (no duplicates).
- ✅ A test copy of the CSV with 2 more dealers (#1 Cochran Buick GMC in OH, Brotherton Buick GMC
  in WA) → **22 pending, with no code changes**.
- ✅ `pytest`: 11 of 11 passed. That covers atomic claiming with 8 parallel workers, resume skipping
  finished jobs, lease expiry and reclaim, retry-then-give-up with full history, the QA role, and
  rejecting incomplete rows.
- ✅ `python -m audit status` in the VS Code terminal shows 20 pending:

  ![Step 3 status 20 pending](checkpoints/step3_status_20_pending.png)

**Problem hit and resolved:** the first test run had 1 failure, in the lease-expiry test. The test
expected an ordinary worker to pick up the reclaimed job straight away, but by design ordinary
workers take untried dealers first and QA workers take retries. The test was corrected to use a QA
worker; the database code did not change.
