# Build Plan: GMC Google Business Profile Audit Tool

**Stack:** Python with Playwright (visible Chromium windows), SQLite to track the work, plain files for evidence, and openpyxl for the Excel report.
**Time:** about 0.5 h used so far, about 6–7 h left in the budget.

---

## Phase 0: Lock the input list (0.25 h)
1. Pick 20 dealers from 5 states with a fixed random seed, and save them to `data/audit_dealers.csv`.
2. Save the file's SHA-256 hash and commit to Git. The commit time proves the list was locked before collection.
3. **Rule:** the tool reads dealers only from this CSV. Adding 2 dealers then just means adding 2 rows, with no code changes (demo item 3).

## Phase 1: Project skeleton and state database (0.75 h)
1. Folder layout: `audit/` (code), `evidence/` (saved files), `state/audit.db`, `reports/`.
2. SQLite tables:
   - `dealers`: loaded from the CSV
   - `jobs`: one per dealer, with status `pending → in_progress → done / failed`, which worker holds it, and a lease expiry time
   - `attempts`: every try, with UTC start/end, worker, error type and message, and the retry decision
   - `profiles`: each Google profile found, kept separate per profile
   - `fields`: 6 rows per profile, each with a status and the supporting text
   - `evidence_files`: path and SHA-256 for every saved file
3. A command-line tool with these commands: `load`, `run`, `verify`, `report`, `status`.
4. **Resume rule:** `run` only picks jobs that aren't `done`. A job whose worker died gets picked up again once its lease expires (demo item 1).

## Phase 2: Browser worker (1.5 h)
1. Each worker process opens its own **visible** browser and takes jobs from SQLite one at a time.
2. **Finding profiles, in order:**
   1. Google Search for `"<dealer name> <city> <state>"` and read the business panel.
   2. Google Maps search for the same text.
   3. Maps searches for the address and for the phone number.
   4. A Maps search for "GMC" / "Buick GMC" / "service" / "parts" near the address, to catch separate brand or department listings.
3. **Waits:** wait for specific page elements (for example the place panel heading), not fixed sleeps.
4. **Detecting blocks:** a `/sorry/` URL, "unusual traffic" text or a reCAPTCHA frame is recorded as `challenge_page`, even when the HTTP status is 200. It is never recorded as "no profile". After a block, the tool tries the next search route.
5. **Profile ID:** take the Google place ID / CID from the Maps URL, so each profile has a stable ID.
6. **Error handling:** timeouts get retried with backoff. A crashed browser is detected, relaunched, and the job retried. If an expected element is missing (a changed layout), the job is marked `layout_changed` with a screenshot saved, rather than reporting a missing field.

## Phase 3: Reading the 6 fields (1.0 h)
1. From each Maps place panel, read the **name, address, phone, website, category and weekly hours**, using stable element labels (aria-label / data-item-id) rather than fragile CSS classes.
2. Each field gets exactly one status:
   - `displayed`: the value is shown, with the supporting text saved
   - `explicitly_missing`: Google shows a prompt such as "Add hours" or "Add website"
   - `not_observed`: the page loaded but the field couldn't be found
   - `collection_failure`: the page never loaded properly
3. Hours count as complete only if all 7 days are shown.
4. Also record "Permanently closed" or "Temporarily closed" flags.
5. **Website check:** open the website listed on Google, record the full redirect chain and final address, and check that the final domain plausibly belongs to the dealer. Nothing from the dealer's website is ever written into a Google field.

## Phase 4: Evidence store (0.5 h)
1. Every attempt saves `page.html`, `screenshot.png`, `extracted.json` and `meta.json` (source URL, UTC timestamp, dealer ID, profile ID, attempt number).
2. Files are written once and never overwritten. Each gets a SHA-256 hash stored in the database and in `manifest.json`.
3. Evidence is written **before** a job is marked done, so a crash can't lose it (demo item 2).
4. `verify` recomputes every hash and reports any file that doesn't match (demo item 5).

## Phase 5: Findings rules (0.5 h)
1. Per dealer:
   - Was a profile found, not found after all routes, or blocked?
   - Which fields are missing?
   - Duplicates: same address and category with different place IDs.
   - Closed listings.
   - Conflicts with GMC's official data (phone, address, website), flagged as "conflict". The official data is never copied into a Google field.
2. **Two separate status columns:**
   - **Audit status:** Completed / Partial / Failed. This says whether we finished checking.
   - **Profile health:** OK / Gaps found / Needs attention. This says what we found.
3. A recommended action for each finding, for example "Add full weekly hours" or "Merge or remove duplicate listing".

## Phase 6: Excel report (0.75 h)
Sheets:
1. **Summary:** totals and the remaining review items
2. **Dealers:** one row per dealer, with findings and actions
3. **Profiles:** one row per Google profile, never merged
4. **Fields:** dealer × profile × field, with status and supporting text
5. **Evidence:** URLs, UTC timestamps, SHA-256 hashes
6. **Exceptions:** what failed, what was retried, and the final outcome (demo item 6)
7. **JSON:** the full JSON split into numbered cells of up to 30,000 characters (Excel's cell limit is 32,767), plus the SHA-256 of the whole JSON so it can be rebuilt and checked exactly

## Phase 7: Parallel workers and the 18-worker design (0.5 h)
1. `run --workers N` starts N worker processes, and a supervisor restarts any that die.
2. **18-worker design (write-up):**
   - 14 collection workers plus 4 QA/retry workers.
   - The QA workers only take failed or flagged jobs, or a random sample for re-checking.
   - SQLite in WAL mode with atomic job claiming, or Postgres when running on several machines.
   - Per-worker browser profiles and rate limits.
   - Sized at about 0.5–1 GB of memory per visible browser.
3. Live Google runs use a small N (2–3) to avoid getting blocked.

## Phase 8: Demo prep and documentation (0.75 h)
1. Fault injection: a `--crash-after N` option, or killing a browser process by hand mid-run.
2. A tamper test on a copy of the evidence folder, then `verify`.
3. A rehearsal script for all 6 demo items.
4. README, DECISIONS and TIME_LOG updates, with a commit after each phase.

---

**Biggest risk:** Google blocking automated searches. The way to reduce it is slow pacing, few workers and visible browsers, while recording every block honestly. The challenge cares more about reporting blocks accurately than about avoiding them.
