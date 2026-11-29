# Scaling to 18 workers (14 collectors + 4 QA/retry)

The challenge asks how the design would support **18 total workers, 4 of them reserved for QA and
retries, when hardware permits**. Short answer: the code already runs that shape
(`python -m audit run --workers 18 --qa-workers 4`). The limits are hardware and Google's
tolerance, and both are handled explicitly.

## 1. The shape already in the code

```
                        ┌──────────────────────── supervisor (audit/supervisor.py) ───────────────────────┐
                        │ plans workers vs hardware · releases orphaned jobs on start (resume) ·          │
                        │ restarts dead workers · releases a dead worker's job at once · Ctrl+C handling   │
                        └──────────────┬───────────────────────────────────────────────┬──────────────────┘
                     14 × collector    │                                     4 × QA/retry
             ┌───────┬───────┬─────────┴───┐                         ┌───────┬───────┬───────┐
             │ w1    │ w2    │ …     w14    │                         │ qa1   │ qa2   │ qa3 qa4│
             │Chrome │Chrome │       Chrome │                         │Chrome │Chrome │ …      │
             │prof.  │prof.  │       prof.  │   own process, own      │prof.  │prof.  │        │
             │copy 1 │copy 2 │       copy14 │   visible Chrome, own   │copy   │copy   │        │
             └───┬───┴───┬───┴───────┬──────┘   profile copy          └───┬───┴───┬───┴────────┘
                 └───────┴──── one SQLite job DB (WAL) ───────────────────┴───────┘
                         jobs · leases · attempts · observations · profiles · fields ·
                         evidence_files · nav_pacing (one shared Google schedule)
                                      │
                         evidence/  (write-once files + manifest.jsonl, SHA-256)
```

| Concern | How it already works | Where |
|---|---|---|
| No two workers on one dealer | Claim happens in one `BEGIN IMMEDIATE` transaction | `db.claim_job` |
| Worker dies mid-dealer | Supervisor sees the exit, releases that worker's job at once, restarts it | `supervisor.supervise`, `db.release_jobs` |
| Worker hangs (alive but stuck) | Lease (300 s) renewed on every observation. An expired lease is reclaimed and the attempt logged `lease_expired` | `db.claim_job`, `db.renew_lease` |
| Browser crash | Logged `browser_crash`, error evidence saved, NEW Chrome on a fresh profile copy, job retried | `worker.run_worker` |
| Run killed / stopped | Next start releases every orphaned in-progress job (`interrupted`); finished dealers are skipped | `supervisor.supervise` |
| QA reserved capacity | `qa` role only claims jobs that already failed at least once, so retries never queue behind new work | `db.claim_job(role="qa")` |
| More workers ≠ more Google traffic | Every Google navigation books a slot in one shared schedule (`nav_pacing`) | `db.reserve_nav_slot` |
| Evidence under concurrency | Folder per attempt and write-once files. DB row and manifest line written inside the same DB lock | `evidence.EvidenceWriter` |

## 2. Hardware: what 18 needs

Each worker is one **visible** Chrome on Google Maps.

| Resource | Per worker | 18 workers | Notes |
|---|---|---|---|
| RAM | ~0.5–1 GB (planned at 0.75) | **~14 GB + ~4 GB OS → 18 GB+** (32 GB comfortable) | Maps tiles and photos are the heavy part |
| CPU | ~0.5 logical core while rendering | **9+ logical cores** (12–16 comfortable) | Rendering is bursty |
| Disk | ~117 MB profile copy + evidence | ~2 GB of profile copies | Copies are refreshed per run |
| Screen | 1 window each | 18 windows | Visible windows can overlap or sit on a second monitor / virtual desktop |

`--workers auto` measures the machine and sizes the run. On this laptop (11.8 GB RAM, 8 logical
CPUs) it allows **about 10** browsers, so `--workers 18` prints a warning and runs anyway. Slower
pages show up as recorded timeouts and retries, not silent errors.

**When one machine isn't enough:** run the same command on 2 machines (e.g. 9 + 9) and move the
job database from SQLite to **Postgres**. The claim stays one transaction (`SELECT … FOR UPDATE
SKIP LOCKED`), leases and attempts are unchanged, and evidence goes to shared storage (an SMB
share or object storage). The manifest carries the hashes, so evidence can be verified wherever
it ends up.

## 3. Google's tolerance is the real limit

The probe showed Google Search serving a CAPTCHA on the **first** request (DECISIONS D6). Eighteen
browsers on one IP would raise the challenge rate, so:

* **One shared pace across all workers** (`nav_pacing`, default 2.5 s between Google navigations).
  With 18 workers each one waits its turn. Throughput is capped by the pace, not the worker count.
  Extra workers still help because most of a worker's time is spent rendering, reading fields and
  checking websites, not navigating.
* **Challenges are recorded, never treated as "no profile"** (`challenge_page`), and the job falls
  through to the next route (Search → Maps name → address → phone).
* **Back-pressure (next step if challenge rates rise):** count `challenge_page` observations over
  the last N minutes and, above a threshold, widen the shared interval automatically. The QA
  workers then retry the affected dealers later.
* We do **not** rotate identities, spoof fingerprints or hide automation. The tool is honest about
  what it is and records what it was shown.

## 4. What the 4 QA workers do

1. **Retries (built):** they only claim jobs with `attempt_count > 0`, i.e. dealers whose attempt
   hit a timeout, crash, challenge or dead worker. New work never starves retries.
2. **Second-opinion sampling (designed):** after collection, QA workers re-collect a random ~10% of
   completed dealers plus every dealer with a field marked `not_observed` or a `layout_changed`
   observation, and compare field by field. A disagreement becomes a "needs review" item in the
   report, with both evidence folders linked.
3. **Evidence audit (built as a command):** `python -m audit verify` re-hashes every file. A QA
   worker can run it continuously during long runs.

## 5. Running it

```bash
python -m audit run --workers 18 --qa-workers 4      # 14 collectors + 4 QA/retry
python -m audit run --workers auto --qa-workers 2    # size from this machine's RAM/CPU
python -m audit status --exceptions                  # full failure / retry / disposition history
```
