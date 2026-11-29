# GMC Dealer Audit — Google Business Profile Audit Tool

Browser automation tool (Python + Playwright, visible browsers) that audits Google Business
Profiles for GMC dealerships and produces an evidence-backed Excel report.

> **Status: complete.** 20 dealers audited; report `reports/gmc_dealer_audit.xlsx`; evidence in release
> `v1.1-audit-run`; final checks 34/34 and handoff demo items E1–E6 PASS ([TEST_RESULTS.md](TEST_RESULTS.md)).
> Build log: [docs/PROGRESS.md](docs/PROGRESS.md) · decisions: [DECISIONS.md](DECISIONS.md) · time: [TIME_LOG.md](TIME_LOG.md)
> · live demo: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) · 18-worker design: [docs/SCALING.md](docs/SCALING.md)

## Quick start (fresh clone, Windows; tested from a clean clone)

Requires **Python 3.12** and **Google Chrome** installed (the tool drives the installed Chrome, visibly).

```powershell
git clone https://github.com/CanyonAtwood/gmc-dealer-audit.git
cd gmc-dealer-audit
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium          # used by the offline tests
python -m pytest -q                  # all tests pass without network or login

python -m audit login                # ONE time: ordinary Chrome opens, sign in to Google, close it
python -m audit check-session        # must print SESSION OK (signed in, full Maps view, extensions off)

python -m audit load                 # reads data/audit_dealers.csv
python -m audit run --workers 3 --qa-workers 1
python -m audit verify
python -m audit report               # -> reports/gmc_dealer_audit.xlsx
```

The Google sign-in profile, databases and evidence live in `state/` and `evidence/`, which are never
committed. Signed-out Google Maps hides weekly hours, which is why the one-time sign-in is needed
(see DECISIONS.md D7–D8).

## Challenge requirements (summary)

1. **Audit scope** — 20 GMC dealers across ≥5 states; list saved before collection. Per dealer:
   GBP existence, all associated profiles (brand/department listings), six fields (name, address,
   phone, website, category, full weekly hours), missing/conflicting/unavailable info,
   duplicate/closed listings. Each profile kept separate.
2. **Browser collection** — Playwright, visible browsers, direct Google search, JS rendering,
   redirect following + destination verification, configurable parallel workers, resilience to
   timeouts/crashes/layout changes/interrupted runs, accurate access-failure recording (incl.
   HTTP-200 challenge pages). Design for 18 workers (4 reserved for QA/retries).
3. **Evidence** — dealer + profile IDs, source URL, UTC timestamp, raw page evidence, parsed
   fields with supporting text, attempt history, SHA-256 hashes. Distinguish
   *displayed* / *explicitly missing* / *not observed* / *collection failure*. Never substitute
   dealer-website data for Google data.
4. **Excel report** — summary, dealer findings + actions, per-profile details, URLs/timestamps/
   hashes, embedded JSON (chunked across numbered cells if long, exactly reconstructable).
   Completed reviews distinguished from actual profile gaps.
5. **Reliability demo** — stop/resume, forced browser failure + recovery, add 2 dealers with no
   code changes, manually verify 5 rows, tamper detection, full exception history.

## Repository layout

```
pull_gmc_dealers.py     Step 1: pulls the full GMC dealer list from gmc.com's official locator
data/                   Dealer master list + raw source records + request log
README.md               This file
TIME_LOG.md             Actual time spent
DECISIONS.md            Design decisions and rationale
PLAN.md                 Step-by-step build plan (phases 0–8)
```

## Step 1 — Dealer master list

```bash
pip install requests
python pull_gmc_dealers.py
```

Pulls every GMC dealer from the endpoint behind `gmc.com/locate-gmc-dealer`, writing:

| File | Contents |
|---|---|
| `data/gmc_dealers_all.csv` | One row per dealer (GM dealer ID, name, address, phones, website, lat/long) |
| `data/gmc_dealers_raw.json` | Full raw GMC records (includes department hours) |
| `data/pull_log.json` | Every request with UTC timestamp, attempt number, status, count |

The 20 audit dealers will be selected from this list and frozen in a separate file before any
Google collection begins.

## Google sign-in (one time, by hand)

Signed-out Google Maps shows a "limited view" that hides the weekly hours, and Google refuses to
sign in an automated browser. So:

```bash
python -m audit login          # opens ORDINARY Chrome: sign in, then close all its windows
python -m audit check-session  # tool's Chrome on a profile copy: must print SESSION OK
```

The login stays in `state/` (gitignored). See DECISIONS.md D7–D8.

## Running the audit

```bash
python -m audit load                                  # read data/audit_dealers.csv (adds new rows only)
python -m audit run --workers 3 --qa-workers 1        # parallel visible browsers; resume = run it again
python -m audit status --exceptions                   # progress + full exception history
python -m audit verify                                # re-hash every evidence file
python -m audit findings --detail                     # findings + recommended actions in the terminal
python -m audit report                                # Excel workbook -> reports/gmc_dealer_audit.xlsx
python -m audit report --check reports/gmc_dealer_audit.xlsx   # rebuild embedded JSON, verify SHA-256
```

Scaling to 18 workers (14 collectors + 4 QA/retry): see [docs/SCALING.md](docs/SCALING.md).

## Results of the audit run (2026-11-29)

- **Report:** [`reports/gmc_dealer_audit.xlsx`](reports/gmc_dealer_audit.xlsx): 20 dealers, 61 Google profiles, 61 findings, 10 documented field revisions.
  Readable summary of the findings: [`reports/findings_detail.txt`](reports/findings_detail.txt)
- **Final checks:** [`TEST_RESULTS.md`](TEST_RESULTS.md): 34/34 PASS
- **Evidence (414 MB, 1,298 files):** not in Git because of its size. It is attached to the GitHub Release
  **`v1.1-audit-run`** as `gmc_dealer_audit_evidence_2026-11-29_v1.1.zip`, with `SHA256SUMS.txt`.
  (v1.1 supersedes v1.0: 10 field statuses corrected from the saved evidence, listed on the report's Revisions sheet.)

```bash
# after downloading the release assets
sha256sum -c SHA256SUMS.txt                             # zip + report must say OK
unzip gmc_dealer_audit_evidence_2026-11-29_v1.1.zip
python -m audit verify --path evidence                  # re-hashes all 1,298 files against manifest.jsonl
python -m audit report --check reports/gmc_dealer_audit.xlsx
```
