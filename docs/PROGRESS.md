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
| 4 — One browser, one dealer | ✅ | 9:39 PM | Step 4: discovery worker |
| 5 — Read the 6 fields | ✅ | 10:00 PM | Step 5: field extraction |
| 6 — Evidence store + hashing | ✅ | 10:15 PM | Step 6: evidence store + integrity verification |
| 7 — Parallel workers + crash recovery | ✅ | 10:38 PM | Step 7: supervisor, parallel workers, crash recovery, resume |
| 8 — Findings rules | ✅ | 10:48 PM | Step 8: findings engine |
| 9 — Excel report | ✅ | 10:55 PM | Step 9: Excel report with embedded JSON |
| 10 — Full live run (20 dealers) | ✅ | 11:28 PM | Step 10: full 20-dealer run, report, final checks 34/34 |
| Final checks | ✅ 34/34 | 11:28 PM | see TEST_RESULTS.md |
| Demo rehearsal (section E) | ✅ E1–E6 | 12:53 AM | see checkpoints/demo_rehearsal.md and DEMO_SCRIPT.md |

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

## Step 4 — One browser, one dealer (in progress)

Probe findings are in DECISIONS.md D6: the Search reCAPTCHA arrives with HTTP 200, Maps works, the
place IDs are in the URL, the selectors are stable, and Maps shows a signed-out "limited view" that
hides the weekly hours.

### ✅ Resolved issue: Google sign-in rejected (9:09 PM CST)

Signing in through the tool's browser failed with *"Couldn't sign you in. This browser or app may not
be secure."* Google blocks sign-in on automation-controlled browsers. Details are in DECISIONS.md D7.

![Google sign-in rejected](checkpoints/step4_google_signin_rejected.png)

**Resolution plan (each step has a checkpoint):**

| # | Step | ✅ Checkpoint |
|---|---|---|
| R1 | Delete the failed attempt's profile `state/browser_profiles/login`. | The folder is gone. |
| R2 | Open **ordinary Chrome, not controlled by Playwright**, with a separate profile folder `state/browser_profiles/google_master`, and sign in by hand. | Sign-in succeeds and no "rejected" page appears. |
| R3 | In that same ordinary Chrome window, open Covert Buick GMC on Maps by hand and click "See more hours". | All 7 days are shown and there is no "limited view" notice. |
| R4 | Close that Chrome window completely. | No Chrome window is using that profile folder. |
| R5 | Change `audit/browser.py` so the tool **reuses** the signed-in profile (`launch_persistent_context` on that folder) instead of signing in itself. | The tool's Chrome opens Maps signed in, and the probe reads all 7 days of hours. |
| R6 | Parallel workers: each worker gets its **own copy** of the signed-in profile (a Chrome profile can't be opened by two browsers at once). | 2 workers both open Maps in full view at the same time. |
| R7 | **Fallback A:** if R5 still gets limited view, connect Playwright to an ordinary Chrome window that you start yourself (CDP connect on a custom profile folder). | Full view through the connected browser. |
| R8 | **Fallback B:** if Google still blocks it, stay signed out and record hours as `not_observed` with the reason `limited_view`, saving today's open/closed status as partial evidence. Document it as a known limitation. | The report clearly shows that hours were not observed and why. |

**Resolution progress**
- ✅ **R1:** removed the failed profile. Stray Chrome and `login` processes from the project folder were stopped first, because they were locking the files.
- ✅ **R2:** ordinary Chrome (not automated) with the profile `state/browser_profiles/google_master`: Google sign-in succeeded.
- ✅ **R2b:** signing in turned on Chrome Sync, which copied the user's extensions into the profile (MetaMask opened its welcome page). Extension sync was turned off and MetaMask removed. The remaining extensions stay installed but are **disabled whenever the tool runs** (Playwright passes `--disable-extensions`); R5 will verify and record this.
- ✅ **R3:** signed-in Maps shows the full week for Covert Buick GMC, with no limited-view notice. The hours panel also lists **department entries**: "Covert Buick GMC of Austin Auto Parts" and "Covert Buick GMC of Austin Service Center".

  ![Signed-in full hours](checkpoints/step4_R3_signed_in_full_hours.png)
- ✅ **R4:** master Chrome closed.
- ✅ **R5:** `python -m audit check-session` → signed in, `limited_view: false`, `extensions_disabled: true`
  (read from `chrome://version`). The tool's own browser read the full week for Covert Buick GMC.
- ✅ **R6:** **2 workers ran in parallel**, each on its own profile copy:

  | Worker | Dealer | Full week | Department sections |
  |---|---|---|---|
  | w1 | Covert Buick GMC (Austin) | ✅ 7 days | Auto Parts, Service Center |
  | w2 | Patriot Buick GMC (Killeen) | ✅ 7 days | Parts Center, Collision Center, Quick Lube, Service Department |

  Early finding: Google shows the Killeen store as **"Ancira Patriot Buick GMC"**, while GMC's list
  says "Patriot Buick GMC". The audit will flag name differences like this.
- R7 and R8 fallbacks were **not needed**.

**Problems hit and resolved during R5:** the hours row sometimes ignores the first click, which
looked like the panel "not opening". The tool now alternates click and Enter, up to 4 tries, and
records how many it took (it took 3 in both R6 runs).

### ✅ Checkpoint 4 (9:39 PM CST)

New modules: `audit/google.py` (page reading, challenge detection, ID parsing), `audit/match.py`
(attribution rules with reasons), `audit/worker.py` (discovery routes, job loop, error
classification). New tables: `observations` (what each route saw) and a wider `profiles` table.

**Live run on Covert Buick GMC, Austin** (`python -m audit --db state/checkpoint4.db run --dealer 118653`):

| Result | Profile | ID | Why |
|---|---|---|---|
| ✅ primary | Covert Buick GMC (GMC dealer) | cid:2598124604039423355 | pin 0.03 mi, same street address |
| ✅ department | Covert Buick GMC of Austin Auto Parts | cid:9341191035487761774 | pin 0.04 mi, same street address |
| ✅ department | Covert Buick GMC of Austin Service Center | cid:5268118702010196403 | pin 0.03 mi, shared name word COVERT |
| ❌ rejected | Covert Buick GMC Bee Cave | cid:2063665652496547318 | 16.7 mi away, different address |
| ❌ rejected | Covert Buick GMC Bee Cave Service & Parts | cid:2599062361882327422 | 16.8 mi away |
| ❌ rejected | Covert Collision Center | cid:3384620902573862217 | 3.8 mi away, different address |

- ✅ Visible Chrome searched Google, then Maps, and landed on the right profile.
- ✅ Profile IDs (CID, plus place ID where Google exposes it) are saved in `profiles`.
- ✅ A dealer with several listings gets **separate profile rows**, never merged.
- ✅ 10 route observations were recorded, and the job was marked done with the disposition
  "3 profile(s): 1 primary, 2 department".
- ✅ **Challenge detection:** forcing the tool's browser onto `google.com/sorry` → `challenge_page`
  (HTTP 429, 4 signals). The real **HTTP-200** CAPTCHA captured earlier is a test fixture (IP
  redacted) and is also detected.
- ✅ `pytest`: 20 of 20 passed (adds tests for challenge detection, ID parsing and attribution rules).

**Problem hit and resolved:** the hours-pane section titles came with a hidden icon glyph on a line
of its own, which put stray line breaks into the sweep queries and stopped the "same as primary"
check from matching. The fix keeps only the last real text line.

## Step 5 — Read the 6 fields (✅ 10:00 PM CST)

`audit/extract.py` reads **name, address, phone, website, category and weekly hours** from each
attributed profile. Each field gets exactly one status: `displayed`, `explicitly_missing`,
`not_observed` or `collection_failure`. The value and the supporting element HTML are both saved.
Also recorded per profile: closed flags, **claimed/unclaimed**, "Located in", and a **website
check** that follows HTTP and JavaScript redirects. The website check is stored separately and
never changes a Google field.

**✅ Checkpoint 5**
- ✅ Live runs on Covert Buick GMC (3 profiles), Huston GMC (4) and Rick Bokman (4): all 6 fields
  were displayed on every profile except one hours row (below).
- ✅ Visual comparison: the saved fields match the screenshots for Covert Buick GMC (hours Sat 9–7,
  Sun closed, Mon–Fri 9–8) and "Buick at RICK BOKMAN, INC." (1019 E State St, Buick dealer,
  (716) 372-8633, rickbokmaninc.com, no hours row).
- ✅ **not_observed vs explicitly_missing:** "Buick at RICK BOKMAN, INC." has no hours row and no
  "Add hours" prompt, so it is `not_observed`. A synthetic page with "Add website" / "Add hours"
  prompts gives `explicitly_missing`. (No live profile with an Add prompt has been found yet.)
- ✅ **Layout change:** `AUDIT_BREAK_SELECTORS=address,phone,website,category` on Patriot Buick GMC
  → those fields `not_observed`, never "missing"; 5 `layout_changed` observations; the working
  fields (name, hours) were still read.
- ✅ **Redirect chain:** Huston GMC Parts Department lists `hustoncadillacbuickgmc.com/service`
  → redirects to `hustongmc.com/service` (matches GMC's record). Verdict `redirects_to_other_domain`.
- ✅ `pytest`: **32 of 32** passed, including extraction against real captured pages (offline, JS
  off, network blocked) and a real HTTP 301 redirect served locally.

**Findings already visible (these feed Step 8):**
- "Buick at RICK BOKMAN, INC." and "Rick Bokman Auto Body" are **unclaimed** ("Claim this business").
- Huston GMC Parts Department's Google address (19510 US-27) differs from the store's (21500 US-27).
- Google names differ from GMC's records (e.g. "Ancira Patriot Buick GMC").

**Problems hit and resolved:**
1. Department profiles showed hours as not observed. **Cause:** department pages show the week
   **inline**, with no "See more hours" button. **Fix:** read the inline table first.
2. **Huston GMC was reported as having no profile, which was wrong.** GMC's list says
   "21500 HWY 27" and Google says "21500 US-27", and GMC's pin is 1.9 mi off. **Fix:** highway
   spellings are normalised (HWY 27 = US-27 = US Highway 27), and a full-name + street-number +
   auto-category match within 5 mi also counts. Tests were added.
3. Huston Cadillac (same site) was chosen as primary and Huston GMC was demoted to "possible
   duplicate". **Fix:** a listing with GMC in its name ranks first for primary; other-brand
   listings (Cadillac, Buick-only, Chevrolet-only) at the site are `brand` listings.
4. "Buick at RICK BOKMAN, INC." was marked "possible duplicate". **Fix:** brand-only names are
   `brand` listings.
5. **Privacy:** signed-in pages contain the Google account's email, name, first name and avatar URL.
   `audit/evidence.py` redacts them before anything is saved, and records the replacement counts.
   The first version missed the standalone first name and the avatar URL; a plain-text search of the
   fixtures caught this and the redaction was widened. A repo-wide search now finds no personal
   info in any committed file.

### ✅ Bug-fix verification (before Step 6)

Fresh live run on a brand-new database (Covert, Huston, Rick Bokman, Patriot), then
`python tools/verify_bugfixes.py` checked each fix automatically. Full output is in
[checkpoints/step5_bugfix_verification.txt](checkpoints/step5_bugfix_verification.txt).

| # | Bug | Result |
|---|---|---|
| 1 | Huston GMC reported as "no profile" (HWY 27 vs US-27) | ✅ PASS: found, "same street address (21500 HWY27)" |
| 2 | Huston Cadillac picked as primary | ✅ PASS: Huston GMC = primary, Huston Cadillac = brand |
| 3 | Department hours missed (inline table) | ✅ PASS: both Covert departments show hours |
| 4 | "Buick at RICK BOKMAN" marked as a duplicate | ✅ PASS: brand listing; Rick Bokman Inc = primary |
| 5 | Hidden glyph in hours-pane section titles | ✅ PASS: titles and sweep queries clean |
| 6 | Normal run has no false layout alarms | ✅ PASS: 0 layout_changed, all fields displayed (5 Patriot profiles) |
| 7 | Privacy: no account identity in repo files | ✅ PASS (after one more fix, below) |

**The verification found one more gap:** the avatar rule only matched `https://lh3.googleusercontent.com/a/…`,
but pages also use protocol-relative `//lh3.googleusercontent.com/a/…`. Two **public reviewers'** avatar
links (not the signed-in account) had survived in a fixture. The rule now matches both forms, the
fixtures were re-cleaned, and the redaction test covers the protocol-relative form. Result: 7 of 7 PASS,
`pytest` 32 of 32.

## Step 6 — Evidence store and hashing (✅ 10:15 PM CST)

`audit/evidence.py` → `EvidenceWriter` saves proof for every attempt under
`<evidence root>/<dealer_id>/attempt_<NN>_id<attempt_id>/<seq>_<what>/`:

| File | What it holds |
|---|---|
| `page.html` | the raw page, with the signed-in account redacted (counts recorded in meta) |
| `screenshot.png` | what the visible browser showed |
| `extracted.json` | parsed fields with supporting text (attributed profiles only) |
| `meta.json` | dealer ID, attempt ID/number, Google profile ID, source URL, UTC timestamp, the observation / attribution / website check, plus the SHA-256 of its sibling files |

When captures happen: after **every route** (challenge pages included), for **every candidate**
(rejected ones too, as proof of why), for the overview and the fields of each attributed profile,
for **every website check**, and on **any error** before the retry. Files are created in exclusive
mode (`xb`), so they are **write-once**. Each SHA-256 goes into the database (`evidence_files`) and
the root `manifest.jsonl`. Database rows link to their proof (`observations.evidence_dir`,
`profiles.evidence_json`). Evidence is saved while collecting, so it always exists **before** a job
is marked done.

`python -m audit verify [--path <folder>]` re-hashes every listed file and reports OK / MODIFIED /
MISSING / UNLISTED. On the main evidence folder it also cross-checks the manifest against the database.

**✅ Checkpoint 6** (live: Covert Buick GMC + Rick Bokman, fresh database)
- ✅ **39 evidence folders, all complete** (page.html + screenshot.png + meta.json); 7 hold
  extracted.json (one per attributed profile); **124 files hashed**.
- ✅ No signed-in account details in any evidence file (searched).
- ✅ `verify` → **124/124 OK, database cross-check OK → PASS**.
- ✅ **Tamper test on a copy:** one character changed in one `extracted.json` → `verify --path <copy>`
  reports exactly that file as **MODIFIED**, with expected and actual hashes, and **exit code 1**.
  The original still passes. Output: [checkpoints/step6_verify_and_tamper.txt](checkpoints/step6_verify_and_tamper.txt)
- ✅ `pytest`: **37 of 37** (adds write-once, DB + manifest agreement, redaction on save, tamper /
  delete / planted-file detection, DB cross-check).

**Small fix:** long profile names were cutting the `_overview` / `_fields` suffix off folder names;
the name part is now shortened instead.

## Step 7 — Parallel workers and crash recovery (✅ 10:38 PM CST)

`audit/supervisor.py` runs `python -m audit run --workers N --qa-workers K`. Each worker is its own
process with its own visible Chrome and its own copy of the signed-in profile. Workers share the
SQLite job database (WAL, atomic claims, leases) and **one Google pacing schedule** (`nav_pacing`),
so adding workers does not multiply the request rate.
- **Resume:** at start, jobs left in progress by a stopped or killed run are put back in the queue
  (attempt logged `interrupted`); done dealers are skipped.
- **Worker death:** the supervisor releases the dead worker's job at once and restarts the worker.
- **Browser crash:** logged `browser_crash`, error evidence saved, **new Chrome on a fresh profile
  copy**, job retried. `--crash-after N` forces a real crash (`chrome://inducebrowsercrashforrealz`).
- **Ctrl+C:** each worker puts its current dealer back in the queue and exits.
- **QA role:** QA workers only take retries.
- **18-worker design:** [SCALING.md](SCALING.md). This laptop (11.8 GB RAM, 8 CPUs) fits ~10
  browsers; 18 needs ~18 GB+ RAM and 9+ cores, or two machines on Postgres.

**✅ Checkpoint 7** (8 dealers, 2 collectors + 1 QA worker). Full proof:
[checkpoints/step7_parallel_crash_resume.txt](checkpoints/step7_parallel_crash_resume.txt)
- ✅ **3 visible Chrome windows** worked on different dealers at once.
- ✅ **Forced browser crash** (`--crash-after 1`): Boulevard GMC attempt 1 → `browser_crash`, w1 relaunched
  Chrome (profile generation 1), and **qa1 retried and completed it** (attempt 2). The 6 evidence files
  from the crashed attempt were kept.
- ✅ **Hard stop:** the whole process tree was killed with `taskkill /T /F` once 4 dealers were done,
  harsher than Ctrl+C. The database showed 4 done, 3 pending, 1 orphaned in progress.
- ✅ **Resume:** the next run reported "1 dealer left in progress by an earlier run put back in the
  queue: ['307007']" and "4 done (will be skipped)". It finished **8/8 done, 0 failed**.
- ✅ **No repeated work:** every dealer has exactly **1 successful attempt**.
- ✅ **Exception history** (`status --exceptions`) shows all 3 problems with what failed, what was
  retried, and the final disposition (job done).
- ✅ `verify`: **536/536 evidence files intact**, database cross-check OK.
- ✅ `pytest`: **42 of 42** (adds dead-worker release, orphan release, shared pacing, role-aware work queue).

**Problems hit and resolved:**
1. **Wrong attribution found in this run:** for Alexander GMC of Oxnard, **"Alexander Hyundai of
   Oxnard"** (same dealer group, next door) was attributed and flagged "possible duplicate". **Fix:**
   a listing whose name or category names a non-GM make (Hyundai, Ford, Toyota, CDJR …) is rejected
   with the reason "different franchise". Test added. A live re-run on a fresh database confirmed it:
   Hyundai rejected; 5 GM profiles kept.
2. A second `browser_crash` (Waxahachie, "Target crashed") was logged in the same seconds as the hard
   kill. Most likely the kill reached Chrome a moment before its worker process. It was handled
   correctly (retried by qa1, completed).
3. **Observation (cause not confirmed):** the first `verify` after the run took over 2 minutes and was
   stopped; repeat runs took 1–8 s. It was the first read of 537 freshly written files, so an
   antivirus scan (McAfee is installed) is the likely cause. No code change was made.

## Step 8 — Findings rules (✅ 10:48 PM CST)

`audit/findings.py` gives each dealer **two separate verdicts**:

| Verdict | Values | Meaning |
|---|---|---|
| **Audit status** | Completed / Partial / Failed / Not started | Did *we* finish checking? Partial = finished, but a field read failed or a layout change was flagged |
| **Profile health** | OK / Gaps found / Needs attention / Unknown | What did we *find*? Unknown whenever the audit didn't complete; we never guess |

Each finding carries a **severity**, the **profile** it applies to, a **detail** sentence, a
**recommended action** and its **evidence folders**. Severity rules: **high** = customers can't
reach the store (no profile, closed listing, broken website on the main listing); **medium** = missing
or not-observed field on the main listing, conflict with GMC's record, possible duplicate, unclaimed
main listing; **low** = issues on department/brand listings, redirects, name wording.
**Review items** list what a person should confirm by hand (not-observed fields, layout warnings,
blocked routes, attributions without an exact address match).

GMC's record (sales/service phone, address, website) is used **only for comparison**: a mismatch is a
`conflict_*` finding that says "GMC data is shown for comparison only", and the stored Google field is
never changed.

**✅ Checkpoint 8**
- ✅ Completed review + missing hours → **Audit = Completed, Health = Gaps found** (test).
- ✅ Blocked dealer → **Audit = Failed, Health = Unknown**, never "no profile" (test).
- ✅ Completed with no profile after all routes → **Needs attention** with a `no_profile` finding (test).
- ✅ `pytest`: **52 of 52** (findings tests cover clean / missing / blocked / layout / conflict / closed / unclaimed / redirect / name order).
- ✅ Live: `python -m audit findings --detail` on the 8-dealer Checkpoint 7 database →
  [checkpoints/step8_findings_8_dealers.txt](checkpoints/step8_findings_8_dealers.txt). Real findings include:
  **Port Lavaca's Parts and Service listings link to pages returning HTTP 404**; **Google phone ≠ GMC record
  at 6 dealers**; **Google website ≠ GMC record** (e.g. Sanger: sangerchevroletbuickgmc.com vs mysangergmc.com;
  Reliable: reliabledealer.com vs reliablebuickgmc.com); Legacy's service/parts links redirect to another domain.

**Problems hit and resolved (found by reading the first live output critically):**
1. **Stale profiles:** a profile found only in an older attempt (e.g. the wrongly attributed Hyundai
   listing) would still count. **Fix:** findings use only profiles confirmed by the dealer's latest
   successful attempt; Alexander GMC was re-collected in the Checkpoint 7 database.
2. **False address conflict (Port Lavaca):** "1501 TX-35" vs "1501 STATE HWY 35 SOUTH". **Fix:** state-code
   routes (TX-35, FL 60, NY-417) are normalised as highways.
3. **False "department address differs" (Covert Service Center):** Google writes "Inside Covert Buick GMC,
   11750 Research Blvd…". **Fix:** the street parser starts at the first comma-separated part beginning with a number.
4. **False "name differs" (Sanger):** same words, different order. **Fix:** names are compared as word sets.
5. **Severity:** a missing field on the main listing was first rated high. It was lowered to medium so that
   "Needs attention" is kept for problems that stop customers reaching the store, matching the plan's
   "Completed + missing hours = Gaps found".

## Step 9 — Excel report (✅ 10:55 PM CST)

`audit/report.py` builds **one data document** and writes every sheet **and** the embedded JSON from
it, so the workbook can't disagree with its own JSON. `python -m audit report` writes the workbook;
`python -m audit report --check <xlsx> [--extract out.json]` rebuilds the JSON from the cells and
checks its SHA-256.

| Sheet | Contents |
|---|---|
| Summary | run details (UTC, dealer-list CSV hash, evidence folder, JSON SHA-256), **audit status × profile health** grid, findings by type and severity, **remaining review items**, how to read the report |
| Dealers | one row per dealer: audit status, profile health (colour-coded), counts, key findings, **recommended actions**, review items, attempts, final disposition |
| Findings | one row per finding: severity, profile, detail, action, evidence folders |
| Profiles | one row per **attributed Google profile** (never merged): the 6 fields as Google displays them, closed/claim status, website check + redirect chain, attribution reasons, source URL, UTC time, evidence |
| Fields | dealer × profile × field: status, value, note, supporting HTML |
| Rejected candidates | lookalike listings ruled out, with the reasons |
| Route observations | every search route and what it returned (challenges, timeouts, results) |
| Attempt history | every attempt: what failed, what was decided, final job status and disposition |
| Evidence | every evidence file: path, SHA-256, bytes, source URL, UTC time |
| JSON | the full JSON in numbered cells of ≤ 30,000 characters + total length + SHA-256 |

**✅ Checkpoint 9** (8-dealer Checkpoint 7 database). Proof: [checkpoints/step9_report_and_json_check.txt](checkpoints/step9_report_and_json_check.txt)
- ✅ Workbook built: 8 dealers, 28 profiles, 21 findings, 613 evidence files; **731,573-character JSON in 25 chunks**.
- ✅ `report --check` → JSON rebuilt from the cells; **SHA-256 matches**, valid JSON with 8 dealers.
- ✅ **Real Excel 16** (via COM) opened it with all 10 sheets. **Excel then re-saved a copy**, and the JSON
  rebuilt from Excel's copy has the **same SHA-256**, so Excel preserved every character.
- ✅ **No formulas anywhere:** text that starts with `=` (e.g. a hostile business name) is stored as text,
  which guards against spreadsheet formula injection from scraped data.
- ✅ `pytest`: **57 of 57** (adds sheet/dealer coverage, exact JSON rebuild across many odd-sized chunks,
  tamper detection on an edited chunk, no-formula guarantee, Excel cell-size limit).

## Step 10 — Full live run (✅ 11:28 PM CST)

- Clean main database; `check-session` → signed in, full view, extensions disabled.
- **The dealer list is unchanged since it was locked:** the loaded CSV's SHA-256 `9908d88d…` equals the
  committed `data/audit_dealers.sha256`.
- `python -m audit run --workers 4 --qa-workers 1` (3 collectors + 1 QA): **20/20 done, 0 failed, every
  dealer on its first attempt, 04:58 → 05:18 UTC (20 minutes)**. Google served **no challenge pages**
  this time.
- `verify` → **1,284/1,284** evidence files intact. `report` → `reports/gmc_dealer_audit.xlsx`:
  **20 dealers, 61 profiles, 61 findings**; embedded JSON **1,575,453 chars in 53 chunks**; `report --check` → exact.
- **Final checks: 34/34 PASS** → [TEST_RESULTS.md](../TEST_RESULTS.md).

**Headline results (20 dealers, 5 states):** every audit **Completed**; every dealer has **Gaps found**,
none rated "Needs attention" (no missing profiles, no closed listings, no broken main websites).
61 attributed profiles: 20 primary, 31 department, 7 brand, **3 possible duplicates**.
Notable real findings: **Port Lavaca's Parts and Service listings link to HTTP 404 pages**; **Baker South
Haven has a second, unclaimed listing "SOUTH HAVEN CHEVROLET BUICK GMC" at the same address whose website
is broken**; **Team One has a second primary-looking listing** at its address; Google phone ≠ GMC record
at many dealers (likely call-tracking numbers, flagged for confirmation); several unclaimed brand and body-shop listings.

**Problems found by reading the real results critically, all fixed and re-verified:**
1. **"Team One Chev" was flagged as a duplicate.** "Chev" wasn't recognised as a Chevrolet brand word.
   Fixed, test added, Team One re-collected (attempt 2): now a `brand` listing.
2. **Wrong attribution: "Todd Wenzel Chevrolet of Hudsonville" was attributed to Baker Buick GMC
   Hudsonville** because the only shared word was the town name. **Fix:** the town name no longer counts
   as a dealer-identifying word, unless the dealer's name has nothing else (e.g. "Chevrolet GMC of Sanger").
   Every stored profile was re-checked against the new rules; only this one changed. Baker Hudsonville
   was re-collected and Todd Wenzel is now rejected.
3. **False address conflicts:** Michigan "M-140" vs "M140 Hwy" (Baker South Haven) and "NY-54" vs
   "State Rt 54" (Simmons Rockwell). Highway parsing was extended; tests added; 0 address conflicts remain.
4. **Shell escaping wrote control characters into the code twice** (`\b` became a backspace). Caught by
   tests; the line was rewritten from a script file, and every code file was scanned for control
   characters (none).
5. **B6 timeout test:** `AUDIT_NAV_TIMEOUT_MS=1` → 3 timeouts recorded with their URL, retried twice,
   job `failed` → Audit **Failed** / Health **Unknown**, never "no profile". The test also showed that
   `findings` crashed on a dealer with no job; it now reports "Not started". Proof:
   [checkpoints/final_B6_timeout_test.txt](checkpoints/final_B6_timeout_test.txt).
6. **Privacy:** all 1,286 real evidence files and the reports were searched for the signed-in
   account's identity: none found.

## Handoff demo rehearsal (✅ 12:53 AM CST)

An outside review (Codex) pointed out that two reliability items had not been demonstrated end to
end: adding 2 dealers had only been *loaded* (Checkpoint 3), never collected or reported, and no
report rows had been verified by hand. All six items were then rehearsed on copies of the real run.
Results: **E1–E6 PASS** → [checkpoints/demo_rehearsal.md](checkpoints/demo_rehearsal.md). The live script is
[DEMO_SCRIPT.md](DEMO_SCRIPT.md), with helpers `tools/make_demo_copy.py`, `tools/trace_row.py` and `tools/ctrlc_demo.py`.

**Real bugs found by rehearsing (fixed, tests added):** Ctrl+C inside a database write left the
transaction open (rollback now covers Ctrl+C); a stopped run exits 130; `status --exceptions` is now
readable; `status` shows the right evidence folder for any database; hours status lines are no longer
treated as department names.

### Bug found during the 5-row manual verification: "Add hours" prompt missed (fixed)

While checking row 4 by hand (Findings row 41, "Buick at RICK BOKMAN, INC."), the saved Google page
text contained "Add missing information … **Add hours**", but the tool had recorded hours as
`not_observed` instead of `explicitly_missing`.
- **Cause 1:** this prompt is a `<div role="button">` with no `aria-label`. The detector only read
  `<button>` elements and elements with an `aria-label`.
- **Cause 2:** its visible text starts with an icon glyph (U+E8B5), so "starts with *Add*" failed.
- **Fix:** `extract._add_prompts` also reads `role="button"` elements by visible text, strips leading
  icon glyphs, and recognises Google's `suggestHoursEdit` action hook as the "Add hours" prompt.
- **The Step 5 test had locked in the wrong answer** (it asserted `not_observed` for this captured
  page). It now asserts `explicitly_missing` with supporting text "Add hours". 64/64 tests pass.
- Confirmed offline on the real run's saved page: hours → `explicitly_missing` ("Add hours"); the other
  5 fields are unchanged.
- **Not yet done (deliberately):** re-checking the other `not_observed` fields from the real run and
  refreshing the report. The delivered report still shows the old status for this profile until then.

### ✅ F1–F2: the "Add …" prompt bug corrected across the real run

- **F1 dry run** re-read all 61 profiles (366 fields) from the saved Google pages offline: **356/356
  displayed values identical**. It found **10** fields recorded `not_observed` that Google actually marks
  with an "Add …" prompt. It also found a **second wording bug**: "Add place's phone number" (3 phone fields).
  The prompt rules now accept "Add …" plus the field name anywhere in a short label; tests cover the real wordings.
- **F2 apply:** 10 corrections on 7 secondary listings (Boulevard Collision Center, Coggin Parts Dept,
  Chevrolet Body Shop, Buick at RICK BOKMAN, Spurr Auto Group, BUICK at TEAM ONE, Team One Chev), each
  logged in `field_revisions` with proof, reason and code commit `1c01123`, and saved as new
  write-once evidence (14 files).
- Re-running the dry run → **0 differences**. `verify` → **1,298/1,298 PASS** (original 1,284 untouched + 14 new).
  Report rebuilt with a **Revisions** sheet; JSON rebuilt exactly; **final checks 34/34**; there are no
  `not_observed` fields left (10 `explicitly_missing`, shown as low-severity `field_missing` findings).
- Also fixed: `final_checks.py` rewrote `TEST_RESULTS.md` from scratch and dropped the E1–E6 section.
  It now keeps hand-written sections.

### ✅ F3–F5, F7 (1:35 AM CST)

- **F3:** release **`v1.1-audit-run`** published (report with Revisions sheet + evidence zip of 1,298 files + checksums);
  the downloaded assets match `SHA256SUMS.txt`, and the zip verified 1,298/1,298 before upload. v1.0 kept and titled **[Superseded]**.
- **F4:** demo row 3 now looks for "Cannot Be Found" (the earlier "404" also matched numbers inside Google's code);
  bonus row added for an `explicitly_missing` field (Fields row 223).
- **F5:** `trace_row.py --open` opens only the **Google Maps** screenshots, labelled (`--open-all` adds the dealer website),
  and multi-line cells print in full. All 6 rows re-traced: ALL MATCH + FOUND.
- **F7:** fresh `git clone` → venv → `pip install -r requirements.txt` → **65/65 tests pass**, `report --check` PASS on the
  committed report; status correctly says the Google login is not set up yet. README now opens with a tested **Quick start**.
- **F6** (Ctrl+C from the VS Code terminal) needs a person at the keyboard. The audit itself stops cleanly on a real Ctrl+C (E2).

## ⏸ Paused — 1:47 AM CST, 2026-11-29 (5 h 47 min used)

Open items for session 2 (details in TIME_LOG.md): (1) the 'Add …' prompt fix doesn't work in **live** runs (Coggin
Parts phone came out `not_observed` in the F6 attempt); (2) F6, Ctrl+C from the VS Code terminal; (3) optional sweep-name
tweak. The delivered report/release (v1.1) is unaffected by (1): its corrections were made from saved evidence.

## Session 2

### ✅ Item 1: 'Add …' prompt fix now works in live runs

- **Cause confirmed live** (`tools/probe_add_prompts.py`): in the real browser the prompt's text is
  `"\ue0b0\nAdd place's phone number"`. Google's CSS puts the icon **on its own line**, and the detector read only the
  first line (just the icon), so it found nothing (`{}`) on both Coggin Parts and Buick at RICK BOKMAN. Offline the
  stylesheets don't load and the icon sits on the same line, which is why the session-1 fix passed offline but not live.
- **Fix:** read the element's whole text with line breaks folded to spaces, then strip the leading icon. Applied to
  both the general scan and the `suggestHoursEdit` hook.
- **Test added** that copies the live layout (icon in its own block). 66/66 tests pass.
- **Proven live:** probe → `{'phone': "Add place's phone number"}` and `{'hours': 'Add hours'}`; a full live run of
  Coggin Buick-GMC → Parts Department `phone=expl` with proof "Add place's phone number"; all other fields on its 4
  profiles still `displayed`.
- **Delivered data unchanged:** saved-page dry run on the real run → 356/356 identical, **0 differences** (the v1.1
  report already had these corrections).

### ✅ Item 2 (F6): Ctrl+C from the VS Code terminal works

- **Cause of the earlier "Ctrl+C did nothing" attempts:** the Chrome windows the audit opens take the keyboard
  focus, so Ctrl+C went to Chrome ("copy"), not the terminal. Evidence: `^C` registered fine at the prompt between
  runs, and once the terminal text was clicked first, Ctrl+C stopped the run. The demo script now says to click the
  terminal before pressing Ctrl+C, and explains why.
- **Your run (VS Code terminal, real keyboard):** Ctrl+C after the first dealer → both workers put their dealers back
  (`stopped: … put back in the queue`), end state **1 done / 5 pending / 0 in progress**, exceptions show both attempts as
  `interrupted` → requeued. **Resume:** "1 done (will be skipped), 5 pending"; the 2 interrupted dealers finished on
  attempt 2; **6/6 done, 0 failed**. The live 'Add …' fix also showed again (Coggin Parts `phone=expl`).
- **Cosmetic:** after Ctrl+C, 4 lines of `Future exception was never retrieved / Connection closed while reading from
  the driver` appeared (Playwright's driver also receives Ctrl+C). Data was unaffected. The worker now exits immediately
  (`os._exit(130)`) once its dealer is safely requeued. **Not yet confirmed with a real Ctrl+C** (skipped by choice);
  all 66 automated tests pass.
- Two attempts to send Ctrl+C automatically through `tools/ctrlc_demo.py` ended about 2 s after start because its
  separate console window closed. The cause was not confirmed. Run directly in the shell, the helper worked normally.

### ✅ Item 3: follow-up searches use the main listing

- Sweep searches were built from whichever attributed listing ranked first by GMC-name, address, then distance, so a
  department whose pin was a few metres closer could win (Garber: "Garber Chevrolet Buick GMC **Service Center** service").
- New `worker.sweep_base()` prefers a listing already classed as primary; 2 tests added (68/68 pass).
- **Live check (Garber):** sweeps now search "Garber Chevrolet Buick GMC service / parts / collision" and use the main
  listing's hours-pane sections; same result as before (1 primary + 2 departments). Final roles were already correct
  before this fix, so delivered results are unchanged.

## ✅ Session 2 complete (4:18 PM CST): all open items closed
