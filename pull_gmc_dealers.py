"""
Pull every GMC dealer from GMC's own dealer locator (gmc.com/locate-gmc-dealer).

The locator endpoint caps each response at 50 dealers, so we cover the US with a
grid of search squares. If a square comes back with 50 dealers and the farthest
one is still closer than the square's corner, there could be dealers we missed,
so that square gets split into 4 smaller squares and searched again.

Output (in ./data):
  gmc_dealers_all.csv       one row per dealer
  gmc_dealers_raw.json      full raw dealer records from GMC, keyed by dealer id
  pull_log.json             each request made, with UTC timestamp and result count
"""
import csv
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

URL = "https://www.gmc.com/bypass/pcf/quantum-dealer-locator/v1/getDealers"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept": "application/json",
    "clientapplicationid": "quantum",
    "locale": "en-US",
    "Referer": "https://www.gmc.com/locate-gmc-dealer",
}
MAX_PER_CALL = 50
DELAY_SEC = 0.4          # be polite to gmc.com
MIN_HALF_DEG = 0.05      # stop splitting below ~3.5 mi squares

OUT = Path(__file__).parent / "data"
OUT.mkdir(exist_ok=True)

# Starting squares: (center_lat, center_lon, half_size_deg)
START_HALF = 1.0
SEEDS = []
lat = 24.0 + START_HALF                         # lower 48
while lat < 50.0:
    lon = -125.0 + START_HALF
    while lon < -66.0:
        SEEDS.append((lat, lon, START_HALF))
        lon += 2 * START_HALF
    lat += 2 * START_HALF
SEEDS += [(61.2, -149.9, 4.0), (64.8, -147.7, 4.0),     # Alaska
          (20.8, -157.0, 2.0),                          # Hawaii
          (18.2, -66.5, 1.0), (13.4, 144.8, 1.0)]       # Puerto Rico, Guam


def miles(lat1, lon1, lat2, lon2):
    r = 3958.8
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def query(lat, lon, session, log):
    params = {
        "desiredCount": MAX_PER_CALL, "distance": 500, "makeCodes": "012",
        "serviceCodes": "", "latitude": round(lat, 5), "longitude": round(lon, 5),
        "searchType": "latLongSearch",
    }
    for attempt in range(1, 4):
        ts = datetime.now(timezone.utc).isoformat()
        try:
            r = session.get(URL, params=params, headers=HEADERS, timeout=30)
            if r.status_code == 200:
                dealers = r.json().get("payload", {}).get("dealers", []) or []
                log.append({"utc": ts, "lat": lat, "lon": lon, "attempt": attempt,
                            "status": 200, "count": len(dealers)})
                return dealers
            log.append({"utc": ts, "lat": lat, "lon": lon, "attempt": attempt,
                        "status": r.status_code, "error": r.text[:200]})
        except Exception as e:
            log.append({"utc": ts, "lat": lat, "lon": lon, "attempt": attempt,
                        "status": None, "error": repr(e)})
        time.sleep(2 * attempt)
    return None


def main():
    session = requests.Session()
    dealers, log, failed = {}, [], []
    queue = list(SEEDS)
    calls = 0
    while queue:
        lat, lon, half = queue.pop(0)
        res = query(lat, lon, session, log)
        calls += 1
        time.sleep(DELAY_SEC)
        if res is None:
            failed.append((lat, lon, half))
            continue
        for d in res:
            dealers[str(d.get("id") or d.get("bac"))] = d
        corner = miles(lat, lon, lat + half, lon + half)
        farthest = max((d.get("distance") or 0) for d in res) if res else 0
        if len(res) >= MAX_PER_CALL and farthest < corner and half > MIN_HALF_DEG:
            h = half / 2
            queue += [(lat + h, lon + h, h), (lat + h, lon - h, h),
                      (lat - h, lon + h, h), (lat - h, lon - h, h)]
        if calls % 25 == 0:
            print(f"calls={calls} queue={len(queue)} dealers={len(dealers)}")

    # save
    (OUT / "gmc_dealers_raw.json").write_text(json.dumps(dealers, indent=1), encoding="utf-8")
    (OUT / "pull_log.json").write_text(json.dumps({"failed_squares": failed, "requests": log},
                                                  indent=1), encoding="utf-8")
    cols = ["gm_dealer_id", "dealer_code", "dealer_name", "address", "city", "state",
            "zip", "sales_phone", "service_phone", "website", "latitude", "longitude",
            "is_parent", "is_child", "make_codes"]
    with open(OUT / "gmc_dealers_all.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for k, d in sorted(dealers.items(), key=lambda kv: (
                kv[1].get("address", {}).get("countrySubdivisionCode", ""),
                kv[1].get("dealerName", ""))):
            a = d.get("address", {}) or {}
            deps = {x.get("name"): x.get("phoneNumber", "") for x in d.get("departments", []) or []}
            g = d.get("geolocation", {}) or {}
            w.writerow([k, d.get("dealerCode"), d.get("dealerName"),
                        " ".join(filter(None, [a.get("addressLine1"), a.get("addressLine2")])),
                        a.get("cityName"), a.get("countrySubdivisionCode"),
                        a.get("postalCodeFormatted"), deps.get("Sales", ""),
                        deps.get("Service", ""), d.get("dealerUrl"), g.get("latitude"),
                        g.get("longitude"), d.get("isDealerParent"), d.get("isDealerChild"),
                        "|".join(d.get("makeCodes", []) or [])])
    print(f"DONE: {len(dealers)} dealers, {calls} calls, {len(failed)} failed squares")


if __name__ == "__main__":
    main()
