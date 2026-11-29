# Build Plan: GMC Google Business Profile Audit Tool

**What we're building:** a Python command-line tool, written in VS Code, that opens visible Chrome
windows (Playwright), checks Google Business Profiles for GMC dealers, saves proof, and builds one
Excel report.

**Rule:** every step ends with a **✅ CHECKPOINT**. Don't move on until it passes. If it fails,
fix it first, then re-run the checkpoint.

**Time:** about 0.5 h used so far, about 6–7 h left in the budget. Log every session in `TIME_LOG.md`.

---

## STEP 0: Set up VS Code (0.25 h)

1. Open VS Code → **File → Open Folder** → `C:\Users\canyo\gmc_dealer_audit`
2. Install these VS Code extensions: **Python** (Microsoft), **Pylance**, and optionally **Excel Viewer** and **SQLite Viewer**
3. Open the terminal (**Ctrl + `**) and run:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install playwright openpyxl requests pytest
   playwright install chromium
   pip freeze > requirements.txt
   ```
4. Press **Ctrl+Shift+P → "Python: Select Interpreter"** and pick `.venv`

**✅ CHECKPOINT 0**
- [ ] The terminal prompt starts with `(.venv)`
- [ ] `python -c "import playwright, openpyxl; print('ok')"` prints `ok`
- [ ] `python -c "from playwright.sync_api import sync_playwright as p; b=p().start().chromium.launch(headless=False); input('Chrome open? Enter'); b.close()"` opens a visible Chrome window
- [ ] Commit: `Step 0: environment setup`

---

## STEP 1: Lock the 20-dealer list (0.25 h)

1. Script `select_dealers.py`: pick 20 dealers from 5 states (4 each) with a fixed random seed,
   mixing big-city, small-town, and combined "Buick GMC" stores
2. Save `data/audit_dealers.csv` and `data/audit_dealers.sha256`
3. Commit **before** any Google collection. The commit time is the proof

**✅ CHECKPOINT 1**
- [ ] The CSV has exactly 20 rows and at least 5 distinct states
- [ ] Every row has a dealer ID, name, address, city, state and ZIP (no blanks)
- [ ] Running the script again produces an identical file (same hash)
- [ ] Commit: `Step 1: locked audit dealer list`

---

## STEP 2: Project skeleton and command-line tool (0.5 h)

1. Create the folders:
   ```
   audit/            code (__main__.py, db.py, worker.py, extract.py, evidence.py, findings.py, report.py)
   evidence/         saved proof files
   state/audit.db    SQLite tracking database
   reports/          Excel output
   tests/            pytest tests
   ```
2. Commands: `python -m audit load | run | status | verify | report`
3. Add `.vscode/launch.json` so each command can be run or debugged from VS Code's Run panel (F5)

**✅ CHECKPOINT 2**
- [ ] `python -m audit --help` lists all 5 commands
- [ ] F5 in VS Code runs `status` without errors
- [ ] Commit: `Step 2: project skeleton`

---

## STEP 3: Database and job tracking (0.75 h)

1. SQLite tables:
   - `dealers`
   - `jobs`: status `pending / in_progress / done / failed`, worker, lease expiry
   - `attempts`: UTC start/end, worker, error type, message, retry decision
   - `profiles`
   - `fields`
   - `evidence_files`: path and SHA-256
2. `load` reads `data/audit_dealers.csv` → dealers and jobs. Running it twice must not create duplicates
3. Job claiming is atomic, so two workers can never take the same dealer
4. A job whose worker died gets picked up again once its lease expires

**✅ CHECKPOINT 3**
- [ ] `python -m audit load`, then `status` shows 20 pending
- [ ] Running `load` a second time still shows 20, not 40
- [ ] Add 2 rows to a **test copy** of the CSV and load it: 22 pending, with **no code changes**
- [ ] `pytest tests/test_db.py` passes: atomic claim, lease expiry, no duplicates
- [ ] Commit: `Step 3: state database + job queue`

---

## STEP 4: One browser, one dealer (1.0 h)

1. `worker.py` opens a **visible** Chrome window and searches Google for `"<name> <city> <state>"`
2. Finds the business panel, opens the Google Maps profile, and reads the place ID / CID from the URL
3. Waits for specific page elements (no fixed sleeps)
4. Block detection: a `/sorry/` URL, "unusual traffic" text or a reCAPTCHA frame is recorded as `challenge_page`, even with HTTP 200
5. Backup search routes: Maps search by name → address → phone
6. Brand and department sweep: Maps searches for "GMC" / "Buick GMC" / "service" / "parts" near the address

**✅ CHECKPOINT 4**
- [ ] Run against 1 dealer: you can watch Chrome open, search, and land on the right Maps profile
- [ ] The place ID is saved in `profiles`
- [ ] Simulate a block (point the tool at `https://www.google.com/sorry/index`): recorded as `challenge_page`, **not** "no profile"
- [ ] A dealer with 2+ listings (for example Sales and Service) shows up as **separate** profiles
- [ ] Commit: `Step 4: single-dealer browser collection`

---

## STEP 5: Read the 6 fields (1.0 h)

1. Read the name, address, phone, website, category and weekly hours, using stable element labels (aria-label / data-item-id)
2. Each field gets exactly one status: `displayed` / `explicitly_missing` / `not_observed` / `collection_failure`
3. Save the supporting text or element HTML for every field
4. Hours count as complete only if all 7 days are shown
5. Record permanently or temporarily closed flags
6. Website check: follow the redirects, record the chain and the final address, and check the domain
7. **Never** fill a Google field with data from the dealer's website or from GMC's data

**✅ CHECKPOINT 5**
- [ ] For 3 dealers, open the saved evidence and compare it by eye with the live Google page: all 6 fields match
- [ ] Find or force a profile missing hours or a website: it shows `explicitly_missing`, not `not_observed`
- [ ] Break a selector on purpose: the fields show `not_observed` and the job is flagged `layout_changed` with a screenshot
- [ ] The website check shows the full redirect chain, for example `http://x.com → https://www.x.com/`
- [ ] `pytest tests/test_extract.py` passes against saved HTML samples
- [ ] Commit: `Step 5: field extraction`

---

## STEP 6: Evidence store and hashing (0.5 h)

1. Each attempt saves `page.html`, `screenshot.png`, `extracted.json` and `meta.json` (URL, UTC time, dealer ID, profile ID, attempt number)
2. Files are written once and never overwritten. SHA-256 goes into the database and `manifest.json`
3. Evidence is saved **before** a job is marked done
4. `verify` recomputes every hash and lists any file that doesn't match

**✅ CHECKPOINT 6**
- [ ] Every evidence folder has all 4 files plus a manifest entry
- [ ] `python -m audit verify` reports all OK
- [ ] On a **copy** of the evidence folder, change one character in a file, then run `verify --path <copy>`: **that file is flagged**
- [ ] Commit: `Step 6: evidence + integrity`

---

## STEP 7: Parallel workers and crash recovery (0.75 h)

1. `run --workers N` starts N worker processes, and a supervisor restarts any that die
2. Retries for timeouts, browser crashes and challenge pages, with backoff and a maximum number of attempts
3. A `--crash-after N` option for the demo
4. Write the 18-worker design: 14 collection workers plus 4 QA/retry workers, WAL-mode SQLite or Postgres, per-worker browser profiles and rate limits, about 0.5–1 GB of memory per browser

**✅ CHECKPOINT 7**
- [ ] `run --workers 3` shows 3 Chrome windows working on different dealers
- [ ] **Stop/resume:** press Ctrl+C after about 5 dealers, run again: completed dealers are **skipped**
- [ ] **Crash:** kill a Chrome window by hand: the worker recovers, the job is retried, and the evidence saved earlier is still there and still passes `verify`
- [ ] The `attempts` table shows the failure, the retry and the final outcome
- [ ] Commit: `Step 7: parallel + recovery`

---

## STEP 8: Findings rules (0.5 h)

1. Per dealer: profile found / not found after all routes / blocked, missing fields, duplicates, closed listings, conflicts with GMC's official data
2. Two separate statuses:
   - **Audit status:** Completed / Partial / Failed
   - **Profile health:** OK / Gaps found / Needs attention
3. A recommended action for each finding

**✅ CHECKPOINT 8**
- [ ] A dealer whose audit is complete but which is missing hours shows **Audit = Completed** and **Health = Gaps found**
- [ ] A blocked dealer shows **Audit = Failed/Partial**, never "no profile"
- [ ] `pytest tests/test_findings.py` passes
- [ ] Commit: `Step 8: findings engine`

---

## STEP 9: Excel report (0.75 h)

Sheets:
1. **Summary**
2. **Dealers**
3. **Profiles**
4. **Fields**
5. **Evidence:** URLs, UTC times, SHA-256
6. **Exceptions**
7. **JSON:** split into numbered cells of up to 30,000 characters, plus the SHA-256 of the whole JSON

**✅ CHECKPOINT 9**
- [ ] The workbook opens in Excel without repair warnings
- [ ] All 20 dealers are present, with one Profiles row per Google profile
- [ ] Rebuild the JSON by joining the JSON-sheet cells in order: its SHA-256 matches the stored hash
- [ ] Commit: `Step 9: Excel report`

---

## STEP 10: Full live run (0.5 h)

1. Clean state → `load` → `run --workers 2` → `verify` → `report`

**✅ CHECKPOINT 10**
- [ ] All 20 jobs are `done` or `failed`, each with an explained outcome
- [ ] `verify` reports all OK
- [ ] Report saved in `reports/` and committed

---

## FINAL CHECKS: Test every requirement

Run them all in order and record pass/fail in `TEST_RESULTS.md`.

### A. Audit scope
- [ ] A1. 20 dealers, at least 5 states, list committed before the first collection (compare commit times)
- [ ] A2. Every dealer has a profile existence result (found / not found / blocked)
- [ ] A3. Brand and department listings appear as separate profiles
- [ ] A4. All 6 fields have a status for every profile
- [ ] A5. Missing, conflicting and unavailable information is listed per dealer
- [ ] A6. Duplicate and closed listings are flagged
- [ ] A7. No profile's data has been merged with another's (check the 2-profile dealers)

### B. Browser collection
- [ ] B1. Visible browsers are used (watch it run)
- [ ] B2. Searches go to Google directly (check the evidence URLs)
- [ ] B3. JavaScript-rendered content was captured (hours are present)
- [ ] B4. Website redirects are recorded with the final destination
- [ ] B5. `--workers 1` and `--workers 3` both work
- [ ] B6. Timeout: set the timeout to 1 ms, then check that the error is recorded and retried
- [ ] B7. Browser crash recovery
- [ ] B8. Layout change: a broken selector gives `layout_changed`, not a false "missing"
- [ ] B9. An interrupted run resumes
- [ ] B10. A challenge page with HTTP 200 is recorded as `challenge_page`
- [ ] B11. A failed request leads to the backup route being tried, never to a "does not exist" conclusion
- [ ] B12. The 18-worker design write-up is in the README

### C. Evidence
- [ ] C1. Every finding has a dealer ID and a profile ID
- [ ] C2. Source URL and UTC timestamp on every record
- [ ] C3. Raw page evidence saved (HTML and screenshot)
- [ ] C4. Every parsed field has its supporting text
- [ ] C5. Attempt history is complete
- [ ] C6. Every evidence file has a SHA-256
- [ ] C7. All 4 field statuses actually appear in the data
- [ ] C8. Search the data: no Google field comes from the dealer website or GMC data

### D. Excel report
- [ ] D1. One workbook with all 20 dealers
- [ ] D2. Summary and remaining review items
- [ ] D3. Dealer findings and actions
- [ ] D4. Separate profile details
- [ ] D5. URLs, timestamps and hashes
- [ ] D6. The JSON is embedded and rebuilds exactly (hash match)
- [ ] D7. Audit status and profile health are separate columns

### E. Reliability demo (rehearse each one live)
- [ ] E1. Stop and resume with no repeated work
- [ ] E2. Forced browser failure, recovered with no lost evidence
- [ ] E3. Add 2 dealers to the CSV and process them with no code edits
- [ ] E4. Check 5 report rows by hand against their evidence files
- [ ] E5. Tamper with a test copy: `verify` catches it
- [ ] E6. Full exception history (Exceptions sheet plus `status --exceptions`)

### F. Handoff
- [ ] F1. README: setup, usage, architecture, 18-worker design, limitations
- [ ] F2. `TIME_LOG.md` total recorded
- [ ] F3. `DECISIONS.md` up to date
- [ ] F4. Fresh clone → setup → run works on a clean folder
- [ ] F5. Final commit pushed

---

**Biggest risk:** Google blocking automated searches. The way to reduce it is slow pacing, 2–3 workers and visible browsers, while recording every block honestly. The challenge rewards **accurate reporting** of blocks over avoiding them.
