# Final checks — results

Run: `python tools/final_checks.py` at 2026-11-29 07:24 UTC against `audit.db` and `gmc_dealer_audit.xlsx`.

**34 of 34 checks PASS.**

| # | Requirement | Result | Evidence |
|---|---|---|---|
| A1 | 20 dealers, >=5 states, list committed before the first collection | PASS | 20 dealers in ['CA', 'FL', 'MI', 'NY', 'TX']; list first committed 2026-11-29 02:44:41 UTC, first collection 2026-11-29 04:58:05 UTC; loaded CSV SHA-256 = locked 9908d88dbd6849a3… |
| A2 | Every dealer has a profile-existence result (found / not found / blocked) | PASS | 20 with profiles, 0 none found, 0 collection failed |
| A3 | Brand and department listings appear as separate profiles | PASS | 61 attributed profiles by role: {'department': 31, 'brand': 7, 'primary': 20, 'possible_duplicate': 3} |
| A4 | All 6 fields have a status for every profile | PASS | 366 field rows = 61 profiles x 6; statuses {'displayed': 356, 'explicitly_missing': 10}; incomplete: none |
| A5 | Missing, conflicting and unavailable information is listed per dealer | PASS | 20 dealers with gaps, all with findings; finding types: ['conflict_phone', 'conflict_website', 'department_address_differs', 'field_missing', 'name_differs', 'possible_duplicate', 'unclaimed', 'website_broken', 'website_redirect'] |
| A6 | Duplicate and closed listings are checked and flagged | PASS | possible duplicates flagged: 3; closed listings: 0; business status recorded on every profile ['operational_or_not_stated'] |
| A7 | No profile's data is merged with another's | PASS | every field row belongs to exactly one profile (profile_pk); no duplicate profile IDs per dealer |
| B1 | Visible browsers are used | PASS | audit/browser.py launches with headless=False only (seen live on screen; check-session reads the real flags) |
| B2 | Searches go to Google directly | PASS | 171 search observations, all on https://www.google.com/ |
| B3 | JavaScript-rendered content captured (weekly hours need clicks/JS) | PASS | 57 profiles with weekly hours read from the rendered hours pane |
| B4 | Website redirects followed and final destination recorded | PASS | 58 websites checked; 15 redirected; verdicts ['broken', 'ok', 'redirects_to_other_domain'] |
| B5 | Configurable parallel workers | PASS | this run used workers ['w1', 'w2', 'w3']; --workers 1 shown in Checkpoints 4-6 (docs/PROGRESS.md) |
| B6 | Timeouts recorded and retried | PASS | AUDIT_NAV_TIMEOUT_MS=1 run: 3 timeouts recorded with URL, retried 2x, job failed -> Audit Failed / Health Unknown (never 'no profile'); docs/checkpoints/final_B6_timeout_test.txt |
| B7 | Browser crash recovery | PASS (Checkpoint 7) | docs/checkpoints/step7_parallel_crash_resume.txt: forced crash -> browser_crash -> relaunch -> retried by qa1 -> done; evidence kept |
| B8 | Layout change gives not_observed + layout_changed (no false 'missing') | PASS (Checkpoint 5) | AUDIT_BREAK_SELECTORS run on Patriot: 4 fields not_observed, 5 layout_changed observations; tests/test_extract.py |
| B9 | Interrupted run resumes | PASS (Checkpoint 7) | hard kill at 4/8 done -> resume released 1 orphan, skipped 4 done, finished 8/8 with 1 success each |
| B10 | Challenge pages (incl. HTTP 200) recorded as challenge_page | PASS | this run: 0 challenge observations (HTTP -); HTTP-200 case is a real captured fixture in tests/test_google.py |
| B11 | A failed route leads to the next route, never to 'does not exist' | PASS | this run: 0 dealers hit a challenge (Google served none this time); rule enforced in code (google_search challenge -> Maps routes) and Failed audits never produce 'no_profile' (B6 test, tests/test_findings.py) |
| B12 | 18-worker design written up | PASS | docs/SCALING.md |
| C1 | Every finding has a dealer ID and (where it concerns a profile) a profile ID | PASS | 61 findings checked |
| C2 | Source URL and UTC timestamp on every record | PASS | 61 profiles, 171 observations, 1298 evidence files all carry URL/UTC |
| C3 | Raw page evidence saved (HTML + screenshot) | PASS | evidence files by kind: {'html': 405, 'screenshot': 405, 'meta': 412, 'extracted': 76} |
| C4 | Every displayed field has its supporting text/control | PASS | 356 displayed fields; without support: none |
| C5 | Attempt history complete | PASS | 22 attempts, all closed with an outcome: {'success': 22} |
| C6 | Every evidence file has a SHA-256 and verifies | PASS | 1298/1298 hashes match; modified 0, missing 0, unlisted 0, DB mismatches 0 |
| C7 | All 4 field statuses are distinguished in the data model | PASS | statuses seen in this run: {'displayed': 356, 'explicitly_missing': 10}; explicitly_missing/collection_failure proven in tests/test_extract.py & test_findings.py |
| C8 | No Google field comes from the dealer website or GMC data (each value is found in Google's own element) | PASS | checked 356 displayed values against their Google HTML; mismatches: none |
| D1 | One workbook with all 20 dealers | PASS | gmc_dealer_audit.xlsx: Dealers sheet has 20 rows |
| D2 | Summary of results and remaining review items | PASS | Summary sheet: audit status x health grid, findings by type, remaining review items |
| D3 | Dealer-level findings and recommended actions | PASS | Dealers sheet 'Recommended actions' filled for every dealer |
| D4 | Separate details for each associated Google profile | PASS | Profiles sheet rows = 61 attributed profiles (one row each) |
| D5 | Source URLs, timestamps and evidence hashes | PASS | Evidence sheet: 1298 rows with SHA-256, source URL, UTC |
| D6 | Actual JSON embedded; rebuilds exactly | PASS | 54 chunks, 1594455 chars, SHA-256 48f8c6710ea697e7… matches stored |
| D7 | Completed reviews distinguished from profile gaps (separate columns) | PASS | audit status values ['Completed']; health values ['Gaps found'] |

## Handoff demo items (section E), rehearsed live

See [docs/checkpoints/demo_rehearsal.md](docs/checkpoints/demo_rehearsal.md) and the script [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

| # | Requirement | Result | Evidence |
|---|---|---|---|
| E1 | Add two dealers, process them without editing collection logic | PASS | OH + WA rows added to a CSV copy; git status shows no code change; 22/22 done, report has 22 rows |
| E2 | Stop after several dealers, resume without repeating work | PASS | real Ctrl+C after 3 → 3 done / 3 pending / 0 in progress, exit 130; resume skipped 3; every dealer 1 success |
| E3 | Forced browser failure, recovery without losing evidence | PASS | automatic crash + window closed by hand → browser_crash, relaunch, retried; 20 + 6 evidence files of the failed attempts kept; verify PASS |
| E4 | Manually verify 5 report rows against evidence | PASS | 5/5 rows: SHA-256 matches report + manifest; value found in saved Google page (tools/trace_row.py) |
| E5 | Tampered evidence copy detected | PASS | one digit changed → exactly that file MODIFIED, FAIL, exit 1; original PASS |
| E6 | Complete exception history | PASS | status --exceptions + Attempt history sheet: what failed → decision → final status |
