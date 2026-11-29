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
