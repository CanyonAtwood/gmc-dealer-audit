# Handoff demo rehearsal (2026-11-28/29)

All six reliability items from the challenge were rehearsed end to end on **copies** of the real run.
The delivered 20-dealer database, evidence and report were never changed (checked after each step:
real database still 20 done, real evidence 1,284/1,284 PASS).

| # | Requirement | Result |
|---|---|---|
| E1 | Add two new dealerships and process them without editing collection logic | ✅ PASS |
| E2 | Stop the collector after several dealers and resume without repeating completed work | ✅ PASS (after fixing 2 issues, below) |
| E3 | Force a browser failure and show recovery without losing evidence | ✅ PASS |
| E4 | Manually verify five report rows against their supporting evidence | ✅ PASS |
| E5 | Modify an evidence file in a test copy and show integrity verification detects it | ✅ PASS |
| E6 | Show a complete exception history (what failed, what was retried, final disposition) | ✅ PASS (after a readability fix) |

---

## E1 — Two new dealerships, no code edits

- Added `#1 COCHRAN BUICK GMC` (Youngstown, **OH**) and `BROTHERTON BUICK GMC` (Renton, **WA**) as 2 rows
  copied from GMC's official list into a copy of the dealer CSV.
- `git status --short audit/ tools/ tests/` printed nothing **before and after**, so no code was edited.
- `load` → `newly added: 2 ['321652', '215497']`, `already loaded: 20`, 22 jobs.
- `run --workers 2` → `20 done (will be skipped), 2 pending`; only the 2 new dealers were collected:

```
[run] evidence -> state\demo_evidence
[supervisor] hardware: 11.8 GB RAM, 8 logical CPUs -> about 10 visible browsers
[supervisor] start: 20 done (will be skipped), 2 pending, 0 failed; 2 collector(s) + 0 QA/retry worker(s)
[supervisor] started w1 (collector)
[w1] BROTHERTON BUICK GMC (RENTON, WA) attempt 1
[supervisor] started w2 (collector)
[w2] #1 COCHRAN BUICK GMC (YOUNGSTOWN, OH) attempt 1
      BELONGS  department Brotherton Buick GMC Service & Parts  (cid:11992314456399559640)  pin 0.06 mi from GMC's location; same street address (215 SW)
      BELONGS  primary    #1 Cochran Buick GMC Youngstown  (cid:10089176052104201073)  pin 0.07 mi from GMC's location; same street address (7997 MARKET)
      BELONGS  primary    Brotherton Buick GMC  (cid:16735202487753753482)  pin 0.06 mi from GMC's location; same street address (215 SW)
      BELONGS  department #1 Cochran Buick GMC Youngstown Service  (cid:13632462642911126992)  pin 0.03 mi from GMC's location; same street address (7997 MARKET)
      BELONGS  brand      #1 Cochran Chevrolet Youngstown  (cid:14949765083535008581)  pin 0.08 mi from GMC's location; address differs (GMC 7997 MARKET vs Google 8010 MARKET)
      BELONGS  department #1 Cochran Buick GMC Youngstown Parts  (cid:12230958115288521441)  pin 0.03 mi from GMC's location; same street address (7997 MARKET)
      BELONGS  department Brotherton Cadillac Service & Parts  (cid:14361674503132347013)  pin 0.08 mi from GMC's location; address differs (GMC 215 SW vs Google 205 SW)
      BELONGS  brand      Brotherton Cadillac  (cid:9836212963098990472)  pin 0.08 mi from GMC's location; same street address (215 SW)
      BELONGS  department #1 Cochran Chevrolet Youngstown Parts  (cid:8312724998972435883)  pin 0.08 mi from GMC's location; address differs (GMC 7997 MARKET vs Google 8010 MARKET)
      BELONGS  primary    BROTHERTON BUICK GMC  (cid:9104833044310293893)  pin 0.06 mi from GMC's location; same street address (215 SW)
      BELONGS  department #1 Cochran Cars Youngstown Service Department  (cid:13081418244554487539)  pin 0.03 mi from GMC's location; same street address (7997 MARKET)
      BELONGS  primary    Brotherton Automotive  (cid:8094064087789379706)  pin 0.05 mi from GMC's location; same street address (215 SW)
      BELONGS  department #1 Cochran Chevrolet Youngstown Service  (cid:793470986766234362)  pin 0.08 mi from GMC's location; address differs (GMC 7997 MARKET vs Google 8010 MARKET)
[w1]   -> discovery complete: 6 profile(s) {'department': 2, 'possible_duplicate': 2, 'brand': 1, 'primary': 1}
[w2]   -> discovery complete: 7 profile(s) {'primary': 1, 'department': 5, 'brand': 1}
[supervisor] end: {'pending': 0, 'in_progress': 0, 'done': 22, 'failed': 0, 'total': 22}
```

- `verify` → **1,465/1,465 PASS**; `report` → **22 dealers**, the 2 new ones `Completed / Gaps found` with 7 and 6
  profiles; `report --check` → JSON rebuilt exactly.

## E2 — Stop with Ctrl+C, resume, no repeated work

```
# D2 - stop with a real Ctrl+C, then resume

## 1. Run, real Ctrl+C after 3 dealers done (tools/ctrlc_demo.py sends CTRL_C_EVENT)
### 23:20:52 started audit run (pid 28432); will press Ctrl+C after 3 dealers are done
[run] evidence -> state\demo_d2_evidence
[supervisor] hardware: 11.8 GB RAM, 8 logical CPUs -> about 10 visible browsers
[supervisor] start: 0 done (will be skipped), 6 pending, 0 failed; 2 collector(s) + 0 QA/retry worker(s)
[supervisor] started w1 (collector)
[supervisor] started w2 (collector)
[w1]   -> discovery complete: 3 profile(s) {'department': 2, 'primary': 1}
[w2]   -> discovery complete: 6 profile(s) {'department': 2, 'brand': 2, 'possible_duplicate': 1, 'primary': 1}
[w2]   -> discovery complete: 3 profile(s) {'possible_duplicate': 1, 'primary': 1, 'department': 1}
### 23:25:26 3 done -> sending CTRL_C_EVENT to the console (same as pressing Ctrl+C)
[supervisor] Ctrl+C: stopping workers (each puts its current dealer back in the queue)...
[w1] stopped: COGGIN BUICK-GMC OF ORANGE PARK put back in the queue
[w2] stopped: BAKER BUICK GMC HUDSONVILLE put back in the queue
[supervisor] end: {'pending': 3, 'in_progress': 0, 'done': 3, 'failed': 0, 'total': 6}  (stopped by Ctrl+C; run the same command again to resume)
### 23:25:28 audit run exited with code 130

## 2. State after Ctrl+C
$ python -m audit --db state/demo_d2.db status --exceptions
  jobs        : 6 total | pending 3 | in progress 0 | done 3 | failed 0
  exceptions  : 2
    #3 COGGIN BUICK-GMC OF ORANGE PARK attempt 1 [w1/collector] abandoned: interrupted - stopped by user (Ctrl+C) (worker w1) -> requeued: attempt was cut off; finished work and evidence kept (job: pending)
    #5 BAKER BUICK GMC HUDSONVILLE attempt 1 [w2/collector] abandoned: interrupted - stopped by user (Ctrl+C) (worker w2) -> requeued: attempt was cut off; finished work and evidence kept (job: pending)

## 3. Resume (same command)
$ python -m audit --db state/demo_d2.db run --workers 2
[run] evidence -> state\demo_d2_evidence
[supervisor] hardware: 11.8 GB RAM, 8 logical CPUs -> about 10 visible browsers
[supervisor] start: 3 done (will be skipped), 3 pending, 0 failed; 2 collector(s) + 0 QA/retry worker(s)
[supervisor] started w1 (collector)
[w1] RICHARDSON-MIDLAND, INC. (Midland, MI) attempt 1
[supervisor] started w2 (collector)
[w2] COGGIN BUICK-GMC OF ORANGE PARK (Jacksonville, FL) attempt 2
[w1]   -> discovery complete: 2 profile(s) {'primary': 1, 'brand': 1}
[w1] BAKER BUICK GMC HUDSONVILLE (Hudsonville, MI) attempt 2
[w2]   -> discovery complete: 4 profile(s) {'department': 3, 'primary': 1}
[w1]   -> discovery complete: 1 profile(s) {'primary': 1}
[supervisor] w1 finished (no work left for it)
[supervisor] w2 finished (no work left for it)
[supervisor] end: {'pending': 0, 'in_progress': 0, 'done': 6, 'failed': 0, 'total': 6}

## 4. No repeated work: successful attempts per dealer
  GARBER CHEVROLET BUICK GMC, INC.       successes=1 attempts=1  [w1:success]
  TEAM ONE CHEVROLET-BUICK-GMC, INC.     successes=1 attempts=1  [w2:success]
  COGGIN BUICK-GMC OF ORANGE PARK        successes=1 attempts=2  [w1:abandoned | w2:success]
  BAKER CHEVROLET GMC SOUTH HAVEN        successes=1 attempts=1  [w2:success]
  BAKER BUICK GMC HUDSONVILLE            successes=1 attempts=2  [w2:abandoned | w1:success]
  RICHARDSON-MIDLAND, INC.               successes=1 attempts=1  [w1:success]

$ python -m audit --db state/demo_d2.db verify
  OK (hash matches)        : 443
  cross-checked with database: yes
  RESULT: PASS - all evidence intact
```

**Problems found while rehearsing this (both fixed before the clean run above):**
1. **Ctrl+C seemed to do nothing.** Two attempts from the VS Code terminal ran to completion, and so did
   the first scripted attempt. Root cause, proven with a minimal probe: Windows passes an
   "ignore Ctrl+C" flag to child processes, and the launching shell had Ctrl+C disabled, so the signal
   never reached the audit. `tools/ctrlc_demo.py` re-enables Ctrl+C (`SetConsoleCtrlHandler(NULL, FALSE)`)
   and then sends a real `CTRL_C_EVENT`. The VS Code case was most likely Ctrl+C acting as "copy" (text
   selected or terminal not focused); the demo script says how to avoid that and gives two backups.
2. **Ctrl+C landing in the middle of a database write left the transaction open.** The worker's cleanup
   then failed with `cannot start a transaction within a transaction` and printed a traceback (the
   supervisor's backup release still requeued the job correctly). Fix: the database helper rolls back on
   any interruption (`BaseException`), and the worker clears an open transaction before releasing its job.
   A test was added. A stopped run now exits with code **130** and says how to resume.

## E3 — Forced browser failures, recovered, evidence kept

Two failures in one run: an **automatic** crash (`--crash-after 1`, worker w1) and a Chrome window
**closed like clicking ✕** (a normal close request to w2's Chrome while it was mid-dealer).

```
# D3 - forced browser failures: automatic (--crash-after 1 on w1) + window closed like clicking X (w2)

[run] evidence -> state\demo_d3_evidence
[supervisor] hardware: 11.8 GB RAM, 8 logical CPUs -> about 10 visible browsers
[supervisor] start: 0 done (will be skipped), 4 pending, 0 failed; 2 collector(s) + 0 QA/retry worker(s)
[supervisor] started w1 (collector)
[w1] HUSTON GMC (LAKE WALES, FL) attempt 1
[supervisor] started w2 (collector)
[w2] VAN BUREN GMC (Garden City Park, NY) attempt 1
[w2]   !! browser_crash: Page.goto: Target page, context or browser has been closed
  - navigating to "https://www.google.com/maps/search/Van+Buren+GMC+parts+Garden+City+Park+ -> requeued for attempt 2 of 3
[w2]   relaunching Chrome (profile generation 1)
[w2] SIMMONS ROCKWELL CHEVROLET GMC (Bath, NY) attempt 1
[w1]   -> discovery complete: 4 profile(s) {'primary': 1, 'brand': 1, 'department': 2}
[w1] SPURR CHEVROLET, GMC LLC (Brockport, NY) attempt 1
[w2]   -> discovery complete: 1 profile(s) {'primary': 1}
[w2] VAN BUREN GMC (Garden City Park, NY) attempt 2
[w1]   >>> DEMO: crashing the browser on purpose (--crash-after 1)
[w1]   !! browser_crash: browser deliberately crashed (--crash-after demo) -> requeued for attempt 2 of 3
[w1]   relaunching Chrome (profile generation 1)
[w1] SPURR CHEVROLET, GMC LLC (Brockport, NY) attempt 2
[w2]   -> discovery complete: 1 profile(s) {'primary': 1}
[w1]   -> discovery complete: 3 profile(s) {'department': 1, 'primary': 1, 'possible_duplicate': 1}
[supervisor] w1 finished (no work left for it)
[supervisor] w2 finished (no work left for it)
[supervisor] end: {'pending': 0, 'in_progress': 0, 'done': 4, 'failed': 0, 'total': 4}

## evidence kept from the failed attempts
  VAN BUREN GMC                        attempt_id=2 error/browser_crash: 20 evidence files kept
  SPURR CHEVROLET, GMC LLC             attempt_id=4 error/browser_crash: 6 evidence files kept

  HUSTON GMC                           successes=1 attempts=1  [w1:success]
  VAN BUREN GMC                        successes=1 attempts=2  [w2:error(browser_crash) | w2:success]
  SIMMONS ROCKWELL CHEVROLET GMC       successes=1 attempts=1  [w2:success]
  SPURR CHEVROLET, GMC LLC             successes=1 attempts=2  [w1:error(browser_crash) | w1:success]

$ python -m audit --db state/demo_d3.db verify
  OK (hash matches)        : 197
  cross-checked with database: yes
  RESULT: PASS - all evidence intact
```

## E4 — Five report rows verified against their evidence

`tools/trace_row.py` reads a row from `reports/gmc_dealer_audit.xlsx`, recomputes the SHA-256 of every file in
its evidence folders (compared with the report's Evidence sheet **and** `manifest.jsonl`), and finds the
reported value in the saved Google page. `--open` shows the screenshots for the by-eye check.

| # | Report row | Hash check | Value in evidence | Detail confirmed |
|---|---|---|---|---|
| 1 | Profiles row 49: Covert Buick GMC phone (512) 518-6718 | ALL MATCH | FOUND (page.html, meta, extracted) | `phone:tel:+15125186718` element on Google's page |
| 2 | Fields row 343: Ancira Patriot Buick GMC weekly hours | ALL MATCH | FOUND | extracted.json: Sat 9 AM–3 PM, Sun Closed, Mon–Fri 9 AM–7 PM, as in the report |
| 3 | Findings row 59: Port Lavaca Parts Store website broken | ALL MATCH | FOUND | website check meta: `http_status 404`, title "Page Not Found - Port Lavaca Chevrolet" |
| 4 | Findings row 41: "Buick at RICK BOKMAN, INC." unclaimed | ALL MATCH | FOUND | "Claim this business" in the saved profile page |
| 5 | Rejected candidates row 13: Todd Wenzel Chevrolet of Hudsonville | ALL MATCH | FOUND | candidate page + reasons: 3156 vs 3320 Highland Dr, different dealer |

Full output:
```
#### 1
== Profiles row 49
   GM dealer ID                     118653
   Dealer                           COVERT BUICK GMC
   Google profile ID                cid:2598124604039423355
   Role                             primary
   Google name                      Covert Buick GMC
   Google address                   11750b Research Blvd Ste D, Austin, TX 78759
   Google category                  GMC dealer
   Phone (Google)                   (512) 518-6718
   Website (Google)                 https://www.covertbuickgmc.com/
   Weekly hours (Google)            Mon 9 AM–8 PM; Tue 9 AM–8 PM; Wed 9 AM–8 PM; Thu 9 AM–8 PM; Fri 9 AM–8 PM; Sat 9 AM–7 PM; Sun Closed
   Business status                  operational_or_not_stated
   Claim status                     not_stated
   Website check                    ok
   Website final URL                https://www.covertbuickgmc.com/
   Redirect chain                   https://www.covertbuickgmc.com/
   Discovery route                  google_search
   Attribution reasons              pin 0.03 mi from GMC's location; same street address (11750 RESEARCH); shared name words ['COVERT']; category 'GMC dealer'
   Source URL                       https://www.google.com/maps/place/Covert+Buick+GMC/@30.4214728,-97.7485485,17z/data=!3m1!4b1!4m6!3m5!1s0x8644ccf12647257b:0x240e648fd9f8e57b!8m2!3d30.
   Collected (UTC)                  2026-11-29T05:04:31.901075Z
   Evidence folders                 118653/attempt_01_id6/08_profile_Covert_Buick_GMC_overview
118653/attempt_01_id6/09_profile_Covert_Buick_GMC_fields
118653/attempt_01_id6/10_website_c

== evidence folders (3)
   118653/attempt_01_id6/08_profile_Covert_Buick_GMC_overview
      OK   meta.json        sha256 9af27f6fc1a25a09420c…  (report =, manifest =)
      OK   page.html        sha256 7c159ded9f842874c35d…  (report =, manifest =)
      OK   screenshot.png   sha256 c1e210fa0416632ed8eb…  (report =, manifest =)
   118653/attempt_01_id6/09_profile_Covert_Buick_GMC_fields
      OK   extracted.json   sha256 ce72d1303e0b4737a06b…  (report =, manifest =)
      OK   meta.json        sha256 f3ea4bafbd8a4bcd1f58…  (report =, manifest =)
      OK   page.html        sha256 2b30de1bc004d46794ee…  (report =, manifest =)
      OK   screenshot.png   sha256 0bbd14ff6a12b8e17e35…  (report =, manifest =)
   118653/attempt_01_id6/10_website_check
      OK   meta.json        sha256 8e3dc3796f8324fea75d…  (report =, manifest =)
      OK   page.html        sha256 edd27425755d6bbed127…  (report =, manifest =)
      OK   screenshot.png   sha256 41cde50936b59de42d29…  (report =, manifest =)
   hash check: ALL MATCH

== looking for: '(512) 518-6718'
   FOUND in 118653/attempt_01_id6/08_profile_Covert_Buick_GMC_overview/page.html:
      …urs   covertbuickgmc.com   Services covertbuickgmc.com    covertbuickgmc.com    (512) 518-6718    C7C2+HH Austin, Texas    Your Maps history  Add a label  Suggest an edit From …
   FOUND in 118653/attempt_01_id6/08_profile_Covert_Buick_GMC_overview/meta.json:
      …in, TX 78759",   "category": "GMC dealer",   "website": "covertbuickgmc.com",   "phone": "(512) 518-6718"  },  "attribution": {   "belongs": true,   "role": "primary",   "distance_mi": 0.033,   …
   FOUND in 118653/attempt_01_id6/09_profile_Covert_Buick_GMC_fields/extracted.json:
      …   "note": null   },   "phone": {    "status": "displayed",    "value": {     "display": "(512) 518-6718",     "tel": "+15125186718"    },    "supporting_text": "<button class=\"CsEnBe\" jsactio…
   FOUND in 118653/attempt_01_id6/09_profile_Covert_Buick_GMC_fields/extracted.json:
      …lickmod:pane.wfvdle33;focus:pane.focusTooltip;blur:pane.blurTooltip\" aria-label=\"Phone: (512) 518-6718 \" data-item-id=\"phone:tel:+15125186718\" data-tooltip=\"Copy phone number\" jslog=\"184…
   value FOUND in the saved evidence (4 match(es))
exit 0
#### 2
== Fields row 343
   GM dealer ID                     331448
   Dealer                           PATRIOT BUICK GMC
   Google profile ID                cid:12269728556775145112
   Google name                      Ancira Patriot Buick GMC
   Role                             primary
   Field                            hours
   Status                           displayed
   Value (as displayed on Google)   Mon 9 AM–7 PM; Tue 9 AM–7 PM; Wed 9 AM–7 PM; Thu 9 AM–7 PM; Fri 9 AM–7 PM; Sat 9 AM–3 PM; Sun Closed
   Note                             full week; pane opened in 2 tries
   (evidence folders taken from the Profiles row for cid:12269728556775145112)

== evidence folders (3)
   331448/attempt_01_id19/14_profile_Ancira_Patriot_Buick_GMC_overvie
      OK   meta.json        sha256 d78d810d4c39faa3f17b…  (report =, manifest =)
      OK   page.html        sha256 f5991ffa3c42a48b862e…  (report =, manifest =)
      OK   screenshot.png   sha256 347ce8077c6afcbf777b…  (report =, manifest =)
   331448/attempt_01_id19/15_profile_Ancira_Patriot_Buick_GMC_fields
      OK   extracted.json   sha256 7971cc0d883db1df169c…  (report =, manifest =)
      OK   meta.json        sha256 d7627db9e4951efffa79…  (report =, manifest =)
      OK   page.html        sha256 8b218d678d2e2609cad7…  (report =, manifest =)
      OK   screenshot.png   sha256 ee91139e33c9d6b3e164…  (report =, manifest =)
   331448/attempt_01_id19/16_website_check
      OK   meta.json        sha256 9e70a0da09b0e9491d64…  (report =, manifest =)
      OK   page.html        sha256 c69c7f9eea13fb6947b4…  (report =, manifest =)
      OK   screenshot.png   sha256 f9d9cf966c68916f3ac1…  (report =, manifest =)
   hash check: ALL MATCH

== looking for: 'Saturday'
   FOUND in 331448/attempt_01_id19/14_profile_Ancira_Patriot_Buick_GMC_overvie/page.html:
      …entifies as women-owned  Your Maps history  Add a label  Suggest an edit Popular times Saturdays   Based on visits to this place.  Closed Sundays — pick another day 6a 9a 12p 3p 6p 9…
   FOUND in 331448/attempt_01_id19/15_profile_Ancira_Patriot_Buick_GMC_fields/page.html:
      … Lavaca 5 Waxahachie 3 Hudsonville  View more  Get app Hours  Ancira Patriot Buick GMC Saturday 9 AM–3 PM  Sunday Closed  Monday 9 AM–7 PM  Tuesday 9 AM–7 PM  Wednesday 9 AM–7 PM  …
   FOUND in 331448/attempt_01_id19/15_profile_Ancira_Patriot_Buick_GMC_fields/page.html:
      …rsday 9 AM–7 PM  Friday 9 AM–7 PM  Suggest new hours  Parts Center - Patriot Buick GMC Saturday 7 AM–3 PM  Sunday Closed  Monday 7 AM–6 PM  Tuesday 7 AM–6 PM  Wednesday 7 AM–6 PM  …
   FOUND in 331448/attempt_01_id19/15_profile_Ancira_Patriot_Buick_GMC_fields/extracted.json:
      …te": null   },   "hours": {    "status": "displayed",    "value": {     "by_day": {      "Saturday": "9 AM–3 PM",      "Sunday": "Closed",      "Monday": "9 AM–7 PM",      "Tuesday": "9 AM…
   FOUND in 331448/attempt_01_id19/15_profile_Ancira_Patriot_Buick_GMC_fields/extracted.json:
      …      "Friday": "9 AM–7 PM"     },     "complete_week": true    },    "supporting_text": "Saturday, 9 AM–3 PM; Sunday, Closed; Monday, 9 AM–7 PM; Tuesday, 9 AM–7 PM; Wednesday, 9 AM–7 PM; …
   FOUND in 331448/attempt_01_id19/16_website_check/page.html:
      …opens":"09:00:00","closes":"19:00:00"},{"@type":"OpeningHoursSpecification","dayOfWeek":["Saturday"],"opens":"09:00:00","closes":"18:00:00"}],"geo":{"@type":"GeoCoordinates","latitude":31.…
   FOUND in 331448/attempt_01_id19/16_website_check/page.html:
      …opens":"09:00:00","closes":"19:00:00"},{"@type":"OpeningHoursSpecification","dayOfWeek":["Saturday"],"opens":"09:00:00","closes":"18:00:00"}],"image":"https://www.patriotcars.com/static/de…
   value FOUND in the saved evidence (7 match(es))
exit 0
#### 3
== Findings row 59
   GM dealer ID                     334298
   Dealer                           PORT LAVACA CHEVROLET GMC
   State                            TX
   Severity                         medium
   Finding                          website_broken
   Google profile                   Port Lavaca Chevrolet GMC Parts Store
   Role                             department
   Google profile ID                cid:1733077849101955966
   Detail                           https://www.portlavacachevrolet.com/parts-department/?utm_source=google&utm_medium=organic&utm_content=gbp_website_button returns HTTP 404.
   Recommended action               Fix the listed website: it returns HTTP 404.
   Evidence folders                 334298/attempt_01_id20/05_profile_Port_Lavaca_Chevrolet_GMC_overvi
334298/attempt_01_id20/06_profile_Port_Lavaca_Chevrolet_GMC_fields
334298/attempt_0

== evidence folders (3)
   334298/attempt_01_id20/05_profile_Port_Lavaca_Chevrolet_GMC_overvi
      OK   meta.json        sha256 ed8c4592a61f55467384…  (report =, manifest =)
      OK   page.html        sha256 dd15d1308235bc4cba14…  (report =, manifest =)
      OK   screenshot.png   sha256 e2d4361edec5dc81c9bd…  (report =, manifest =)
   334298/attempt_01_id20/06_profile_Port_Lavaca_Chevrolet_GMC_fields
      OK   extracted.json   sha256 70419be623db19228f2e…  (report =, manifest =)
      OK   meta.json        sha256 860c1ebc449df2821380…  (report =, manifest =)
      OK   page.html        sha256 e9baec4d34c392769864…  (report =, manifest =)
      OK   screenshot.png   sha256 a97715e84882b7dd4d87…  (report =, manifest =)
   334298/attempt_01_id20/07_website_check
      OK   meta.json        sha256 0aff49b56c7ecbf4d101…  (report =, manifest =)
      OK   page.html        sha256 19b25deffecacad0fb79…  (report =, manifest =)
      OK   screenshot.png   sha256 8e4dd1d45da781c7e77e…  (report =, manifest =)
   hash check: ALL MATCH

== looking for: '404'
   FOUND in 334298/attempt_01_id20/05_profile_Port_Lavaca_Chevrolet_GMC_overvi/page.html:
      …291,10214294,10214298,10214307,10214331,10214336,10214373,10214386,10214391,10214400,10214404,10214426,10214452,10214468,10214477,10214506,10214509,10214520,10214537,10214558,10214579…
   FOUND in 334298/attempt_01_id20/05_profile_Port_Lavaca_Chevrolet_GMC_overvi/page.html:
      …l,null,0,null,0,null,1,0,0,0,null,null,0,0,null,0,0,0,0,0],null,null,null,0],[1,null,null,40400,113,\"USA\",\"en\",\"1022420972.0\",8,null,1,0,null,null,null,null,\"119265854\",null,n…
   FOUND in 334298/attempt_01_id20/06_profile_Port_Lavaca_Chevrolet_GMC_fields/page.html:
      …291,10214294,10214298,10214307,10214331,10214336,10214373,10214386,10214391,10214400,10214404,10214426,10214452,10214468,10214477,10214506,10214509,10214520,10214537,10214558,10214579…
   FOUND in 334298/attempt_01_id20/06_profile_Port_Lavaca_Chevrolet_GMC_fields/page.html:
      …l,null,0,null,0,null,1,0,0,0,null,null,0,0,null,0,0,0,0,0],null,null,null,0],[1,null,null,40400,113,\"USA\",\"en\",\"1022420972.0\",8,null,1,0,null,null,null,null,\"119265854\",null,n…
   FOUND in 334298/attempt_01_id20/07_website_check/page.html:
      …Bundle.js.map {"dealerId":"30345","pageId":0,"pageType":"unknown","items":[],"statusCode":404} /* source: /resources/external/bootstrap/css-v341/bootstrap.min.css *//*! * Bootstrap v3…
   FOUND in 334298/attempt_01_id20/07_website_check/page.html:
      …65667ce57c2254bd6b366e468a118e1ca841e8d */#content-description .header{display:none}.error404{background:transparent url(/resources/components/missing/bg404.png) no-repeat scroll 50%/…
   FOUND in 334298/attempt_01_id20/07_website_check/meta.json:
      …tm_source=google&utm_medium=organic&utm_content=gbp_website_button"   ],   "http_status": 404,   "final_url": "https://www.portlavacachevrolet.com/parts-department/?utm_source=google&…
   value FOUND in the saved evidence (7 match(es))
exit 0
#### 4
== Findings row 41
   GM dealer ID                     115799
   Dealer                           RICK BOKMAN, INC.
   State                            NY
   Severity                         low
   Finding                          unclaimed
   Google profile                   Buick at RICK BOKMAN, INC.
   Role                             brand
   Google profile ID                cid:1339852445690296414
   Detail                           Google shows 'Claim this business'.
   Recommended action               Claim and verify this listing so the dealership controls its information.
   Evidence folders                 115799/attempt_01_id3/02_profile_Buick_at_RICK_BOKMAN_INC_overvie
115799/attempt_01_id3/03_profile_Buick_at_RICK_BOKMAN_INC_fields
115799/attempt_01_i

== evidence folders (3)
   115799/attempt_01_id3/02_profile_Buick_at_RICK_BOKMAN_INC_overvie
      OK   meta.json        sha256 fc9dabeac7059b20a782…  (report =, manifest =)
      OK   page.html        sha256 caf741982fa9d6d51be0…  (report =, manifest =)
      OK   screenshot.png   sha256 f42c667859cb5064467d…  (report =, manifest =)
   115799/attempt_01_id3/03_profile_Buick_at_RICK_BOKMAN_INC_fields
      OK   extracted.json   sha256 dd2bf6389c67bbbcd929…  (report =, manifest =)
      OK   meta.json        sha256 a9aa7fcc8992c25335f7…  (report =, manifest =)
      OK   page.html        sha256 d93c77258e169d0fd636…  (report =, manifest =)
      OK   screenshot.png   sha256 82b9b9d7f43fbb9a2dcf…  (report =, manifest =)
   115799/attempt_01_id3/04_website_check
      OK   meta.json        sha256 59b205535bb9108c1500…  (report =, manifest =)
      OK   page.html        sha256 afa2378230cd8eca71b2…  (report =, manifest =)
      OK   screenshot.png   sha256 aee1453b20157f94c0f7…  (report =, manifest =)
   hash check: ALL MATCH

== looking for: 'Claim this business'
   FOUND in 115799/attempt_01_id3/02_profile_Buick_at_RICK_BOKMAN_INC_overvie/page.html:
      …k Bokman Inc  rickbokmaninc.com    (716) 372-8633    3HFR+WG Olean, New York    Claim this business  Your Maps history  Add a label  Suggest an edit Add missing information   Add hours…
   FOUND in 115799/attempt_01_id3/03_profile_Buick_at_RICK_BOKMAN_INC_fields/page.html:
      …k Bokman Inc  rickbokmaninc.com    (716) 372-8633    3HFR+WG Olean, New York    Claim this business  Your Maps history  Add a label  Suggest an edit Add missing information   Add hours…
   FOUND in 115799/attempt_01_id3/03_profile_Buick_at_RICK_BOKMAN_INC_fields/extracted.json:
      …tatus": "unclaimed",   "located_in": "Rick Bokman Inc",   "claim_support": "Google shows 'Claim this business'"  },  "hours_sections": [],  "layout_suspect": false }…
   value FOUND in the saved evidence (3 match(es))
exit 0
#### 5
== Rejected candidates row 13
   GM dealer ID                     317404
   Dealer                           BAKER BUICK GMC HUDSONVILLE
   Google profile ID                cid:5461157748364889770
   Google name                      Todd Wenzel Chevrolet of Hudsonville
   Google address                   3156 Highland Dr, Hudsonville, MI 49426
   Google category                  Chevrolet dealer
   Why rejected                     pin 0.17 mi from GMC's location; address differs (GMC 3320 HIGHLAND vs Google 3156 HIGHLAND); category 'Chevrolet dealer'
   Distance (mi)                    0.166
   Discovery route                  sweep:parts
   Source URL                       https://www.google.com/maps/place/Todd+Wenzel+Chevrolet+of+Hudsonville/data=!4m7!3m6!1s0x8819beb9e5fd4921:0x4bc9ee09a5a94eaa!8m2!3d42.8513011!4d-85.85
   Evidence folders                 317404/attempt_02_id22/10_candidate_Todd_Wenzel_Chevrolet_of_H

== evidence folders (1)
   317404/attempt_02_id22/10_candidate_Todd_Wenzel_Chevrolet_of_H
      OK   meta.json        sha256 948cbb31c87261c930ce…  (report =, manifest =)
      OK   page.html        sha256 327c71ee96216fa09135…  (report =, manifest =)
      OK   screenshot.png   sha256 640b8977dc056464007f…  (report =, manifest =)
   hash check: ALL MATCH

== looking for: 'Todd Wenzel Chevrolet'
   FOUND in 317404/attempt_02_id22/10_candidate_Todd_Wenzel_Chevrolet_of_H/page.html:
      … Todd Wenzel Chevrolet of Hudsonville - Google Maps (function(){var kEI='U7cLa7a_G5WkqtsP6rOkwQY';window.APP_OPT…
   FOUND in 317404/attempt_02_id22/10_candidate_Todd_Wenzel_Chevrolet_of_H/page.html:
      …1]]]],null,[null,null,null,null,null,")]}'\n[[\"0x8819beb9e5fd4921:0x4bc9ee09a5a94eaa\",\"Todd Wenzel Chevrolet of Hudsonville\",[[25704.463636706696,-94.1490176,36.359372799999996],[0,0,0],[1024,768],…
   FOUND in 317404/attempt_02_id22/10_candidate_Todd_Wenzel_Chevrolet_of_H/meta.json:
      …,  "attempt_no": 2,  "google_profile_id": "cid:5461157748364889770",  "label": "candidate_Todd Wenzel Chevrolet of H",  "source_url": "https://www.google.com/maps/place/Todd+Wenzel+Chevrolet+of+Hudsonv…
   FOUND in 317404/attempt_02_id22/10_candidate_Todd_Wenzel_Chevrolet_of_H/meta.json:
      …"ChIJIUn95bm-GYgRqk6ppQnuyUs",    "lat": 42.8513011,    "lon": -85.859739   },   "name": "Todd Wenzel Chevrolet of Hudsonville",   "address": "3156 Highland Dr, Hudsonville, MI 49426",   "category": "C…
   value FOUND in the saved evidence (4 match(es))
exit 0
```

## E5 — Tampering detected in a test copy

```
# D5 - tamper detection on a COPY of the evidence

file changed: state/demo_tamper_copy/118653/attempt_01_id6/09_profile_Covert_Buick_GMC_fields/extracted.json
before: "display": "(512) 518-6718"
after : "display": "(512) 518-6719"   <- one digit changed

$ python -m audit verify --path state/demo_tamper_copy
[verify] state\demo_tamper_copy
  files listed in manifest : 1465
  OK (hash matches)        : 1464
  MODIFIED : 118653/attempt_01_id6/09_profile_Covert_Buick_GMC_fields/extracted.json
             expected ce72d1303e0b4737a06b8e77fc1a0cc9959b0e9b8c21230bd5bdb25099f7ba67
             actual   d74e482e5cd7c35a834761d317a8235129e541cf0fa4fae256dff0ac115e9f34
  cross-checked with database: no (folder is not this database's evidence root)
  RESULT: FAIL - integrity problems found
(exit code 1)

$ python -m audit --db state/demo.db --evidence state/demo_evidence verify    # the original
  cross-checked with database: yes
  RESULT: PASS - all evidence intact
```

For the live demo, `tools/make_demo_copy.py --tamper` copies **one dealer's** evidence (72 files + their
manifest lines) instead of all 414 MB. The first read of freshly copied files is slow on this machine
(likely antivirus): verifying a full 414 MB copy stalled for more than 10 minutes, while one dealer takes about 30 s.
The check is identical.

## E6 — Complete exception history

```
# D6 - complete exception history (terminal + Excel 'Attempt history' sheet)

======== state/demo_d2.db
$ python -m audit --db state/demo_d2.db status --exceptions
  jobs        : 6 total | pending 0 | in progress 0 | done 6 | failed 0
  exceptions  : 2
    #3 COGGIN BUICK-GMC OF ORANGE PARK | attempt 1 on w1 (collector)
        what failed : abandoned / interrupted - stopped by user (Ctrl+C) (worker w1)
        decision    : requeued: attempt was cut off; finished work and evidence kept
        final status: job done (discovery complete: 4 profile(s) {'department': 3, 'primary': 1})
    #5 BAKER BUICK GMC HUDSONVILLE | attempt 1 on w2 (collector)
        what failed : abandoned / interrupted - stopped by user (Ctrl+C) (worker w2)
        decision    : requeued: attempt was cut off; finished work and evidence kept
        final status: job done (discovery complete: 1 profile(s) {'primary': 1})

Excel 'Attempt history' (state/demo_runs/demo_d2_report.xlsx), dealers with a failed/cut-off attempt:
  COGGIN BUICK-GMC OF ORANGE PAR  attempt 1 w1  abandoned failed: interrupted    decided: requeued: attempt was cut off; finished  final: done
  COGGIN BUICK-GMC OF ORANGE PAR  attempt 2 w2  success   failed: None           decided: none needed                              final: done
  BAKER BUICK GMC HUDSONVILLE     attempt 1 w2  abandoned failed: interrupted    decided: requeued: attempt was cut off; finished  final: done
  BAKER BUICK GMC HUDSONVILLE     attempt 2 w1  success   failed: None           decided: none needed                              final: done

======== state/demo_d3.db
$ python -m audit --db state/demo_d3.db status --exceptions
  jobs        : 4 total | pending 0 | in progress 0 | done 4 | failed 0
  exceptions  : 2
    #2 VAN BUREN GMC | attempt 1 on w2 (collector)
        what failed : error / browser_crash - Page.goto: Target page, context or browser has been closed
        decision    : requeued for attempt 2 of 3
        final status: job done (discovery complete: 1 profile(s) {'primary': 1})
    #4 SPURR CHEVROLET, GMC LLC | attempt 1 on w1 (collector)
        what failed : error / browser_crash - browser deliberately crashed (--crash-after demo)
        decision    : requeued for attempt 2 of 3
        final status: job done (discovery complete: 3 profile(s) {'department': 1, 'primary': 1, 'possible_duplicate': 1})

Excel 'Attempt history' (state/demo_runs/demo_d3_report.xlsx), dealers with a failed/cut-off attempt:
  SPURR CHEVROLET, GMC LLC        attempt 1 w1  error     failed: browser_crash  decided: requeued for attempt 2 of 3              final: done
  SPURR CHEVROLET, GMC LLC        attempt 2 w1  success   failed: None           decided: none needed                              final: done
  VAN BUREN GMC                   attempt 1 w2  error     failed: browser_crash  decided: requeued for attempt 2 of 3              final: done
  VAN BUREN GMC                   attempt 2 w2  success   failed: None           decided: none needed                              final: done
```

**Readability fix:** `status --exceptions` used to print each error's full Python traceback, so crash
entries filled the screen. It now prints one block per problem (**what failed → decision → final
status**); `--full` still shows the complete traceback, which is also stored in the database.

## Smaller fixes from the rehearsal runs

- `status` showed the main evidence folder even for a demo database; it now shows that database's own folder.
- On profiles with inline hours, the hours status line ("Closed · Opens 9 AM Mon") was treated as a
  department name and searched for. It is now recognised and skipped (`extract.is_hours_status`, test added).
- `pytest` tried to collect `tools/ctrlc_test.py` (its name ends in `_test.py`). Renamed to `tools/ctrlc_demo.py`
  and added `pytest.ini` (`testpaths = tests`).
- The live rehearsal runs also showed Google Search serving its "not a robot" page for **every** dealer
  in one run; each was recorded as `challenge_page` and collection continued on Google Maps.
