# Progress & Checkpoint Log

Each step in [PLAN.md](../PLAN.md) ends with a checkpoint. This log records when each one passed,
how it was verified, and any problems hit along the way. All times are CST.

| Step | Status | Passed at | Commit message |
|---|---|---|---|
| Pre-work: dealer master list | ✅ | 8:18 PM | Add GMC dealer master list |
| 0 — VS Code environment | ✅ | 8:38 PM | Step 0: environment setup |
| 1 — Lock 20-dealer list | ✅ | 8:44 PM | Step 1: locked audit dealer list |
| 2 — Skeleton + command-line tool | ✅ | 8:56 PM | Step 2: project skeleton and command-line tool |
| 3 — Database + job tracking | ⏳ next | | |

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
