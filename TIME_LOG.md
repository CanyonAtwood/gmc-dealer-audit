# Time Log

Time budget: 6–8 hours. All times US Central (CST).

| Date | Start | End | Duration | Work |
|---|---|---|---|---|
| 2026-11-28 → 11-29 | 8:00 PM | 1:47 AM (paused) | **5 h 47 min** | Read and scoped the challenge. Researched GMC dealer list sources. Found GMC's official dealer-locator JSON endpoint in browser DevTools, along with its required headers and 50-result cap. Wrote `pull_gmc_dealers.py` and pulled 1,649 dealers. Set up the repo and docs. Wrote the build plan with checkpoints. Step 0 (VS Code environment), Step 1 (locked 20-dealer list) and Step 2 (skeleton and command-line tool) all passed. Step 3 (SQLite job database: load, atomic claims, leases, retries, QA role; 11 tests) passed. Step 4: probed live Google behavior (HTTP-200 CAPTCHA, signed-out limited view), resolved the Google sign-in rejection (manual sign-in plus per-worker profile copies), built the discovery worker, and Checkpoint 4 passed (20 tests). Step 5: 6-field extraction with 4 statuses, claimed/unclaimed status, website redirect check, privacy redaction; fixed inline department hours, highway address matching and primary/brand roles; Checkpoint 5 passed (32 tests). Verified all Step 5 bug fixes on a fresh live run (7/7). Step 6: write-once evidence store, SHA-256 in DB + manifest, verify command, tamper demo; Checkpoint 6 passed (37 tests). Step 7: supervisor with parallel processes, shared Google pacing, crash recovery, resume after hard kill, 18-worker design doc; fixed other-make franchise attribution; Checkpoint 7 passed (42 tests). Step 8: findings engine (audit status vs profile health, severities, actions, review items, GMC comparison-only conflicts); fixed stale-attempt profiles and 3 false positives found on live data; Checkpoint 8 passed (52 tests). Step 9: Excel report (10 sheets) with chunked embedded JSON + SHA-256 check, verified through a real Excel round trip; Checkpoint 9 passed (57 tests). Step 10: full 20-dealer live run (20/20, 20 min), report + JSON check, final checks 34/34; fixed 3 attribution/parsing issues found in the real results and re-collected 2 dealers; B6 timeout test (62 tests). Handoff demo rehearsal E1–E6 (add 2 dealers, real Ctrl+C stop/resume, forced + manual browser failures, 5-row trace, tamper copy, exception history); fixed Ctrl+C mid-transaction bug and demo readability issues; demo script + helpers (64 tests). Fix plan F1–F7: 'Add …' prompt bugs (2 wordings) corrected from saved evidence with a revision log (10 fields), report Revisions sheet, release v1.1, demo/trace polish, fresh-clone test (65 tests). |
| 2026-11-29 | 3:34 PM | (in progress) | — | Session 2: open items from session 1 (live Add-prompt bug, VS Code Ctrl+C). |

**Total so far: 5 h 47 min** (session 1). **PAUSED at 1:47 AM CST on 2026-11-29**, to resume in the next session.

### To do when resuming (session 2)
1. **Live-run bug:** the 'Add …' prompt fix works on saved pages offline but not in a live browser. Coggin's Parts
   Department phone came out `not_observed` in a live run (should be `explicitly_missing`). Likely cause (not yet
   confirmed): with Google's styles loaded, the icon sits on its own line and only the first line is read. Fix, then
   confirm in a **live** run.
2. **F6:** Ctrl+C from the VS Code terminal still not shown working (the run finished all 6). Retry; if needed, check VS Code terminal settings.
3. Optional: sweep searches can be built from a department's name when its pin is slightly closer (Garber Service Center); final roles are unaffected.
4. Final time-log entry and push.

See [docs/PROGRESS.md](docs/PROGRESS.md) for the checkpoint log.
