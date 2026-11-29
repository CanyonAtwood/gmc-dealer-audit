# Handoff demo script (about 25 minutes)

Run everything from the VS Code terminal in `C:\Users\canyo\gmc_dealer_audit` (prompt starts with `(.venv)`).
All demos run on **copies**. The delivered 20-dealer database, evidence and report are never touched.

---

## 0. Before Cameron joins (5 min)

```powershell
python -m audit check-session          # must end with: SESSION OK
python -m pytest -q                    # all tests pass
```

- Close any Chrome windows left over from earlier runs.
- Make fresh demo copies (database + evidence + dealer list):

```powershell
python tools/make_demo_copy.py
```

It prints `demo copy ready: 20 done, 1298/1298 evidence files verified (PASS)`. It takes a few minutes,
because the first read of 1,298 freshly copied files is slow (antivirus), so do it before the call.
Open `reports/gmc_dealer_audit.xlsx` in Excel. You'll use it in item 4.

> **If Google shows a "not a robot" page during the demo:** that's fine. Point it out: the tool
> records it as `challenge_page` (even though the page returns HTTP 200) and moves on to Google Maps.
> It never reports the dealer as missing.

---

## 1. Add two new dealerships, with no code changes (6 min)

**Say:** "The tool reads dealers from a CSV. Adding dealers is a data change, not a code change."

1. Open `state/demo/dealers.csv` in VS Code and paste these 2 rows at the bottom (they're from GMC's official list):
   ```
   321652,21650,#1 COCHRAN BUICK GMC,7997 MARKET ST,YOUNGSTOWN,OH,44512,330-726-2277,330-726-2277,https://www.cochranbuickgmcyoungstown.com/,41.00573,-80.66243,True,False,012,added_for_demo,False
   215497,40034,BROTHERTON BUICK GMC,215 SW 12TH ST,RENTON,WA,98057,425-981-1000,425-336-4654,https://www.buybrotherton.com,47.4693,-122.222,True,False,012,added_for_demo,False
   ```
   (`python tools/make_demo_copy.py --print-rows` prints them again if needed.)
2. Show that no code changed, then load and run:
   ```powershell
   git status --short audit/                                   # prints nothing = no code edited
   python -m audit --db state/demo/demo.db load --csv state/demo/dealers.csv
   python -m audit --db state/demo/demo.db run --workers 2
   ```
**Expect:** `load` reports `newly added: 2`, `already loaded: 20`. `run` reports
`20 done (will be skipped), 2 pending`, and only the 2 new dealers open in Chrome.
3. Show they're in the report:
   ```powershell
   python -m audit --db state/demo/demo.db report --out state/demo/report.xlsx
   ```
**Expect:** `dealers 22`.

---

## 2. Stop and resume without repeating work (6 min)

**Say:** "Finished dealers are never redone. A dealer that's cut off goes back in the queue."

```powershell
python tools/make_demo_copy.py --stop-resume       # fresh 6-dealer queue at state/demo/stop_resume.db
python -m audit --db state/demo/stop_resume.db run --workers 2
```

When **1–3** lines ending in `-> discovery complete` have appeared, **click on the text inside the VS Code
terminal, make sure no text is selected, and press Ctrl+C once.**

> ⚠️ **Why the click matters:** when the audit starts, the Chrome windows it opens take the keyboard focus.
> A Ctrl+C pressed then goes to Chrome (where it means "copy") and the run keeps going. Clicking the terminal
> text first gives the keyboard back to the terminal. This was the cause of every "Ctrl+C did nothing"
> attempt during rehearsal.

**Expect:** `stopped: <dealer> put back in the queue` and `(stopped by Ctrl+C; run the same command again to resume)`.

```powershell
python -m audit --db state/demo/stop_resume.db status --exceptions   # 3 done, 0 in progress, cut-off attempts = interrupted
python -m audit --db state/demo/stop_resume.db run --workers 2       # "3 done (will be skipped)"
```

> **Backup if Ctrl+C doesn't register in the VS Code terminal:**
> `python tools/ctrlc_demo.py state/demo/stop_resume.db 3 state/demo/ctrlc.log` sends a real
> Ctrl+C after 3 dealers. Or right-click the terminal tab → **Kill Terminal** (a hard stop). The next
> run recovers either way and logs the cut-off attempt as `interrupted`.

---

## 3. Force a browser failure and recover without losing evidence (4 min)

**Say:** "If Chrome dies mid-dealer, the attempt is logged, its evidence is kept, a fresh Chrome starts, and the dealer is retried."

```powershell
python tools/make_demo_copy.py --crash        # fresh 4-dealer queue at state/demo/crash.db
python -m audit --db state/demo/crash.db run --workers 2 --crash-after 1
```

While it runs, **close one of the Chrome windows with its ✕**. That's a second, unplanned failure.

**Expect:** `!! browser_crash ... -> requeued for attempt 2 of 3`, then `relaunching Chrome`, and the
run ends with all 4 done.

```powershell
python -m audit --db state/demo/crash.db status --exceptions
python -m audit --db state/demo/crash.db verify          # PASS: evidence from the crashed attempts is intact
```

---

## 4. Manually verify five report rows against their evidence (6 min)

In Excel (`reports/gmc_dealer_audit.xlsx`), show each row, then trace it:

| # | Sheet / row | Command | You check on screen |
|---|---|---|---|
| 1 | Profiles row 49: Covert Buick GMC phone | `python tools/trace_row.py --sheet Profiles --row 49 --look "(512) 518-6718" --open` | Screenshot shows (512) 518-6718 |
| 2 | Fields row 343: Ancira Patriot hours | `python tools/trace_row.py --sheet Fields --row 343 --look "Saturday" --open` | Hours pane shows Sat 9 AM–3 PM, Sun Closed, Mon–Fri 9 AM–7 PM |
| 3 | Findings row 59: Port Lavaca Parts site returns 404 | `python tools/trace_row.py --sheet Findings --row 59 --look "Cannot Be Found" --open-all` | Website screenshot shows "This Page Cannot Be Found" (the HTTP 404 is in meta.json) |
| 4 | Findings row 41: Buick at Rick Bokman unclaimed | `python tools/trace_row.py --sheet Findings --row 41 --look "Claim this business" --open` | Screenshot shows "Claim this business" |
| 5 | Rejected candidates row 13: Todd Wenzel Chevrolet | `python tools/trace_row.py --sheet "Rejected candidates" --row 13 --look "Todd Wenzel Chevrolet" --open` | A different dealer at a different address (3156 vs 3320 Highland Dr) |

`--open` shows only the **Google Maps** screenshots (labelled). `--open-all` also shows the dealer-website
screenshot, which row 3 needs. Bonus row: `--sheet Fields --row 223 --look "Add hours" --open` shows a field
**explicitly missing** on Google (Buick at RICK BOKMAN) and its entry on the **Revisions** sheet.

**Expect for each:** `hash check: ALL MATCH` (the file's SHA-256 equals both the report's Evidence
sheet and `manifest.jsonl`) and `value FOUND in the saved evidence`.

---

## 5. Integrity verification catches a modified evidence file (2 min)

```powershell
python tools/make_demo_copy.py --tamper       # test copy of Covert Buick GMC's evidence, ONE digit changed in one file
python -m audit verify --path state/demo/tampered_evidence
python -m audit verify                        # the real evidence, untouched
```

**Expect:** the copy → `MODIFIED: …extracted.json` with expected and actual hashes, `RESULT: FAIL`
(about 30 s on first read). The real evidence → 1298/1298 OK, `RESULT: PASS`.

---

## 6. Complete exception history (2 min)

```powershell
python -m audit --db state/demo/stop_resume.db status --exceptions
python -m audit --db state/demo/crash.db status --exceptions
```

Each entry shows **what failed → the decision → the final status**. In Excel, open the
**Attempt history** sheet of any report for the same information per attempt. For a forced timeout
example, see `docs/checkpoints/final_B6_timeout_test.txt` (3 timeouts → retried → job failed →
Audit "Failed", Health "Unknown", never "no profile").

---

## Rehearsal record

The full rehearsal of every item is in [docs/checkpoints/demo_rehearsal.md](checkpoints/demo_rehearsal.md).
