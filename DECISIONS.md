# Design Decisions

## D1 — Dealer master list comes from GMC's official locator (2026-11-28)

**Options considered:** paid datasets (ScrapeHero, poidata.io), third-party APIs (Edmunds,
MarketCheck), directories (CarWhere), GMC's own dealer locator.

**Chosen:** GMC's own locator at `gmc.com/locate-gmc-dealer`. It's the authoritative source
(GM's list of franchised dealers), free, and returns structured JSON. It also gives a GM-issued
dealer ID to use as a stable dealer identifier, plus an official baseline (address, phones,
website, hours) to compare against Google later. That baseline is kept strictly separate from
Google-displayed data and is never reported as "displayed on Google".

**How it was found:** browser DevTools → Network → Fetch/XHR, searched ZIP 75201, filtered on
"dealer", found:

```
GET https://www.gmc.com/bypass/pcf/quantum-dealer-locator/v1/getDealers
    ?desiredCount=25&distance=500&makeCodes=012&serviceCodes=
    &latitude=<lat>&longitude=<lon>&searchType=latLongSearch
```

## D2 — Required headers

Calling the endpoint without browser context returns **HTTP 400**. Adding
`clientapplicationid: quantum` and `locale: en-US` returns HTTP 200 with JSON.

## D3 — 50-result cap → adaptive grid

Each response returns **at most 50 dealers**, whatever `desiredCount` or `distance` is set to
(tested with 100, 500 and 2000). Approach:

- Cover the lower 48 states with 2°×2° squares, plus seeds for AK, HI, PR and Guam.
- Query each square's center. If the response holds 50 dealers **and** the farthest one is
  closer than the square's corner, there may be uncovered dealers, so split the square into 4
  and repeat (minimum ≈3.5 mi squares).
- De-duplicate by GM dealer ID.
- Retry each request up to 3× with backoff, log every attempt with a UTC timestamp, and record
  any squares that failed for good rather than silently dropping them.
- 0.4 s delay between requests to stay polite.

Expected size: around 1,650 dealers, matching third-party counts (ScrapeHero 1,648;
LocationsCloud 1,665).

## D4 — Pull result (2026-11-28, ~8:18 PM CST)

**1,649 dealers across 54 states/territories, 386 requests, 0 failed squares.** This matches
ScrapeHero's published count (1,649) and its Texas count (142) exactly, which independently
confirms the grid gave full coverage. Top states: TX 142, IL 81, MI 76, OH 76, CA 73, PA 68,
FL 64, NY 59, NC 58, WI 53.

## D5 — Audit dealer selection (2026-11-28)

`select_dealers.py --seed 20261128` picks the 20 dealers and locks them in `data/audit_dealers.csv`
(with its SHA-256 in `data/audit_dealers.sha256`). That file is committed **before** any Google
collection runs.

- 5 states from 5 regions: TX, CA, MI, FL, NY. 4 dealers each.
- Per state: 2 `metro_area` dealers (within 25 mi of a major metro center) and 2 `outside_metro`
  dealers (more than 40 mi away), because metro and rural listings tend to have different
  problems.
- In each pair, one multi-brand "Chevrolet … GMC" store where one exists, to exercise the
  separate brand/department profile check.
- The same seed always gives the same file (verified by matching hashes).
- Notable test cases: "RELIABLE CADILLAC" (a GMC dealer trading under a different brand name),
  and "RICHARDSON-MIDLAND, INC." and "RICK BOKMAN, INC." (legal names that probably won't match
  the name on Google).
- The audit tool only reads this CSV. Adding dealers means adding rows, with no code changes.

## D6 — Step 4 probe findings: how Google really behaves (2026-11-28, ~9:10 PM CST)

Before writing the worker, the probe scripts in `tools/` opened a visible browser on one dealer
(Covert Buick GMC, Austin TX) and saved the pages, so the design rests on observed behavior rather
than guesses.

| # | Observation | Design consequence |
|---|---|---|
| 1 | **Google Search returned a reCAPTCHA "unusual traffic" page on the very first request, with HTTP 200** (URL `/sorry/index`). | Challenge detection must look at the URL and page content, never only the status code. A challenge is recorded as `challenge_page` and the tool moves on to the next discovery route. It is never treated as "no profile". |
| 2 | **Google Maps loaded normally** and went straight to the place page. | Maps search is a reliable discovery route. |
| 3 | The place URL carries stable IDs: feature ID `0x8644ccf12647257b:0x240e648fd9f8e57b` (the second hex number is the CID) and `/g/1tvw59vm`. List-result links also include the place ID `ChIJeyVHJvHMRIYRe-X42Y9kDiQ`. | The Google profile identifier is the CID / place ID, taken from the URL. |
| 4 | Fields have stable hooks: `data-item-id="address"`, `"authority"` (website), `"phone:tel:+1…"`, `"oh"` (hours), category `button[jsaction*="category"]`, name in `h1`. Each has an `aria-label` such as "Address: …" or "Phone: …". | Extraction uses `data-item-id` and `aria-label`, not the obfuscated CSS class names. |
| 5 | The page shows a separate **"Covert Express Service and Oil Change"** listing, and the multi-result search "Buick GMC dealer Austin TX" returns **"Covert Buick GMC Bee Cave"** as a different profile. | Department and brand sweeps are needed. Each candidate is checked against the dealer's address before it is attributed to the dealer. |
| 6 | Google Maps never reaches network-idle (`networkidle` timed out after 20 s). | Waits target specific elements or URLs, never network idle. |
| 7 | **Signed-out "limited view":** Maps shows "You're seeing a limited view of Google Maps", and clicking "See more hours" does nothing. Only today's status ("Closed · Opens 9 AM Mon") is shown, not the full week. | The full weekly hours can't be observed while signed out. See D7 for how this is resolved. |

## D7 — Google sign-in rejected in the automated browser (RESOLVED, see D8)

**What happened:** `python -m audit login` opened installed Chrome through Playwright (`channel="chrome"`).
After the account was entered, Google redirected to `accounts.google.com/v3/signin/rejected`:

> **Couldn't sign you in.** This browser or app may not be secure. Try using a different browser.

Chrome also showed a banner: *"You are using an unsupported command-line flag: --no-sandbox."*

![Google sign-in rejected](docs/checkpoints/step4_google_signin_rejected.png)

**Cause:** Google refuses to sign in browsers that are being driven by automation. Playwright
starts Chrome with automation and debugging switches (including `--no-sandbox`, the switch named in
the banner), and Google's sign-in page detects this. The account details were fine; the browser was
what Google rejected.

**No login was saved.** `state/google_auth.json` was not created, so the workers are unaffected.

**Resolution plan:** see `docs/PROGRESS.md` → "Open issue: Google sign-in". Constraint: we won't use
"stealth" tricks that hide automation from Google. A person signs in by hand in an ordinary browser,
and the tool reuses that session.

## D8 — Resolution: sign in by hand once, workers reuse a copy of that profile (2026-11-28)

- `python -m audit login` opens **ordinary Chrome** (no automation attached) on
  `state/browser_profiles/google_master`. A person signs in and closes Chrome. Google accepts this.
- Each worker gets a **fresh copy** of that master profile (`worker_<id>`) and drives it with
  Playwright. One Chrome profile can't be opened by two browsers at once, so the copies are what
  make parallel workers possible.
- `python -m audit check-session` reads the tool browser's real launch flags from `chrome://version`
  and checks Maps. Result: **signed in, full view, `--disable-extensions` confirmed.** Personal
  extensions stay installed in the profile but never run during collection.
- No "stealth" or fingerprint tricks are used. Automation flags (`--remote-debugging-pipe`,
  `--no-sandbox`) remain visible and are recorded.
- The hours row doesn't always open on the first click, so the tool alternates click and Enter, up
  to 4 tries, and records how many tries it took.
- Weekly hours hook: `button[data-value][jsaction*="openhours"]` holds e.g. `"Monday, 9 AM–8 PM"`.
  Department sections in the hours pane carry `aria-label="Show open hours for the week"`.
- Profiles and logins live in `state/`, which is gitignored and never pushed.

## D9 — Field status rules, attribution refinements, redaction (Step 5, 2026-11-28)

- **Field statuses:** `displayed` (value shown, element HTML kept as support), `explicitly_missing`
  (Google shows an "Add website"/"Add hours"-type prompt), `not_observed` (page loaded, no value and
  no prompt), `collection_failure` (reading the field threw). Hours count as displayed only when day
  rows are read; an incomplete week is flagged in the note.
- **Read order:** the hours pane replaces the overview panel, so the other 5 fields are read first.
- **This profile's hours only:** the hours pane also lists department sections. Only the section
  whose title equals the profile name (or the first section) is used for this profile.
- **Website check is separate:** redirects are followed in a new tab and the result is stored in
  `website_check_json`. Dealer-site content never fills a Google field.
- **Primary choice:** GMC in the name first, then same street address, then distance. Other-brand
  listings at the site are `brand`; service/parts/body/lube listings are `department`.
- **Address matching:** highway spellings normalised; GMC's pin can be ~2 mi off, so a full-name +
  street-number + auto-category match within 5 mi also counts.
- **Privacy redaction:** signed-in pages carry the account's email, name and avatar URL. These are
  blanked out before saving and hashing, with counts recorded. Business content is untouched.

## D10 — Evidence store design (Step 6, 2026-11-28)

- **Folder per capture**, grouped by dealer and attempt, so the attempt history is visible on disk.
- **Write-once** through exclusive file creation. A retry gets a new attempt folder; nothing is
  ever overwritten.
- **Two independent hash records:** the database `evidence_files` table and `manifest.jsonl` in the
  evidence root. The manifest travels with the folder, so a copy handed to someone else can be
  verified without the database. On the main folder `verify` also checks that the two records agree.
- **Rejected candidates and failures are saved too.** A finding that something is not the dealer's
  profile, or that a page was blocked, needs proof as much as a positive finding does.
- **Redaction happens before hashing.** The hash covers exactly what is stored. meta.json records
  how many account-identity replacements were made.
- Evidence for each database lives next to it (`./evidence` for the main run, `<db>_evidence`
  otherwise), so test runs never mix with the real audit.

## D11 — Parallel execution model (Step 7, 2026-11-28)

- **Processes, not threads:** one OS process per worker, each with its own Chrome and profile copy.
  A crash or hang is contained to that worker.
- **Supervisor + database, no message broker:** the job table is the queue. Claims are atomic,
  leases cover hangs, and the supervisor releases a dead worker's job straight away.
- **Recover at start:** a new run treats every in-progress job as orphaned (nothing else can be
  running), which makes stop/resume work even after a hard kill.
- **Fresh profile copy after a crash** (generation N): a crashed Chrome can leave lock files that
  would block relaunching on the same folder.
- **One shared Google pace** in the database, so the worker count never multiplies the request rate.
- **Other-make franchises are excluded:** a GM dealer group often runs Hyundai/Ford/... stores next
  door with the same family name. Those are not this GMC dealer's listings.

## D12 — Findings model (Step 8, 2026-11-28)

- **Audit status and profile health are separate columns.** A completed review can still find gaps; a
  failed review produces no health verdict at all (Unknown), never a guessed "no profile".
- **Severity is based on customer impact:** high = can't reach the store; medium = wrong or missing
  core information on the main listing; low = secondary listings and cosmetic issues.
- **GMC data is comparison-only**, labelled as such in every conflict finding.
- **Latest successful attempt only:** findings never mix results from different attempts.
- **Review items are kept apart from findings:** they're for a person to confirm, so uncertainty isn't
  reported as a fact.

## D13 — Report design (Step 9, 2026-11-28)

- **Single source of truth:** sheets and JSON are generated from the same in-memory document.
- **JSON chunking:** 30,000 characters per cell (Excel's limit is 32,767; the margin covers characters
  that Excel counts as two UTF-16 units). JSON cells are never cleaned or truncated; other sheets may
  truncate very long supporting HTML for display, and the full text stays in the JSON.
- **Exactness proven, not assumed:** the check rebuilds from the cells and compares SHA-256, including
  after a round trip through real Excel.
- **No formulas:** every text cell is forced to string type (formula-injection safety).
- **Rejected candidates and route observations are in the report**, so a reviewer can see what was
  considered and why, not only the conclusions.

## D14 — Final run decisions (Step 10, 2026-11-28)

- **Re-collect, don't patch data:** when a matching rule changed after the run, the stored profiles were
  re-checked against the new rule and only the affected dealers were re-collected (as new attempts, so
  the history shows it). Findings-level rules (address parsing) are applied at report time, so no
  re-collection was needed for those.
- **Evidence size:** the real run produced 414 MB of evidence (1,286 files; screenshots are about half).
  It is not committed to Git; its integrity travels with it in `manifest.jsonl`. See the README for how
  it is delivered.
- **Phone conflicts are reported, not judged:** many dealers show a different number on Google than in
  GMC's record (often call tracking). The tool reports the mismatch and asks for confirmation rather
  than deciding which is right.

## D15 — How results are corrected after collection (2026-11-29)

When a bug in reading pages is found after collection, the fix is applied **only from the saved
evidence**, with a full record. Nothing is quietly edited:
1. Fix the extractor and add a test using the real page that exposed the bug.
2. **Dry run** (`tools/reparse_evidence.py`): re-read every attributed profile's saved Google pages
   offline. Every previously displayed value must come out identical, or nothing is applied.
3. **Apply** (`--apply`): update only the differing fields; log each in `field_revisions` (old → new,
   proof text, reason, code commit, source evidence folders, UTC); save the re-read result as new
   write-once evidence (`<dealer>/reparse_<date>_commit_<sha>/…`) hashed into the manifest and the
   database. The original evidence is never modified.
4. Rebuild the findings and report. The report's **Revisions** sheet lists every correction.

The alternative, re-collecting from live Google, was rejected for this case: the pages may have
changed since the run, which would mix two points in time, and the saved pages already prove the
correct reading.
