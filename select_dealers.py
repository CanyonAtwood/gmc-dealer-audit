"""
Pick the audit dealers from the full GMC list and lock them in a file.

How it picks (same seed gives the same result every time):
  - 5 states, 4 dealers each = 20
  - in each state: 2 "metro_area" dealers (within 25 mi of a major metro center)
                   2 "outside_metro" dealers (more than 40 mi from any major metro center)
  - in each pair, one multi-brand "Chevrolet ... GMC" store when one exists,
    since those are the most likely to have separate brand listings on Google

Usage:
  python select_dealers.py                         # defaults below
  python select_dealers.py --states TX CA MI FL NY --per-state 4 --seed 20261128

Writes:
  data/audit_dealers.csv      the locked list the audit tool reads
  data/audit_dealers.sha256   fingerprint of that file
"""
import argparse
import csv
import hashlib
import math
import random
from pathlib import Path

DATA = Path(__file__).parent / "data"

METROS = {
    "TX": [(32.78, -96.80), (29.76, -95.37), (29.42, -98.49), (30.27, -97.74)],
    "CA": [(34.05, -118.24), (37.77, -122.42), (32.72, -117.16), (38.58, -121.49)],
    "MI": [(42.33, -83.05), (42.96, -85.67), (42.73, -84.56)],
    "FL": [(25.76, -80.19), (27.95, -82.46), (28.54, -81.38), (30.33, -81.66)],
    "NY": [(40.71, -74.01), (42.89, -78.88), (43.16, -77.61), (42.65, -73.75)],
}
BIG_CITY_MI, SMALL_TOWN_MI = 25, 40
REQUIRED = ["gm_dealer_id", "dealer_name", "address", "city", "state", "zip"]


def miles(a, b):
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 3958.8 * math.asin(math.sqrt(h))


def pick_pair(rng, pool):
    """One multi-brand Chevrolet store (if any) + one other store."""
    chevy = [d for d in pool if "CHEVROLET" in d["dealer_name"].upper()]
    other = [d for d in pool if "CHEVROLET" not in d["dealer_name"].upper()]
    picks = []
    if chevy:
        picks.append(rng.choice(chevy))
    picks += rng.sample(other, 2 - len(picks))
    return picks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--states", nargs="+", default=["TX", "CA", "MI", "FL", "NY"])
    ap.add_argument("--per-state", type=int, default=4)
    ap.add_argument("--seed", type=int, default=20261128)
    args = ap.parse_args()
    rng = random.Random(args.seed)

    with open(DATA / "gmc_dealers_all.csv", encoding="utf-8") as f:
        dealers = [d for d in csv.DictReader(f) if all(d.get(k) for k in REQUIRED)]

    chosen = []
    for st in args.states:
        pool = sorted([d for d in dealers if d["state"] == st], key=lambda d: d["gm_dealer_id"])
        for d in pool:
            loc = (float(d["latitude"]), float(d["longitude"]))
            d["_metro_mi"] = min(miles(loc, m) for m in METROS.get(st, [loc]))
        big = [d for d in pool if d["_metro_mi"] <= BIG_CITY_MI]
        small = [d for d in pool if d["_metro_mi"] > SMALL_TOWN_MI]
        half = args.per_state // 2
        picks = [("metro_area", d) for d in pick_pair(rng, big)[:half]]
        picks += [("outside_metro", d) for d in pick_pair(rng, small)[:args.per_state - half]]
        for stratum, d in picks:
            chosen.append({**{k: v for k, v in d.items() if not k.startswith("_")},
                           "selection_stratum": stratum,
                           "multi_brand": "CHEVROLET" in d["dealer_name"].upper()})

    cols = list(chosen[0].keys())
    out = DATA / "audit_dealers.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(chosen)
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (DATA / "audit_dealers.sha256").write_text(f"{digest}  audit_dealers.csv\n", encoding="utf-8")

    print(f"seed={args.seed} states={args.states} -> {len(chosen)} dealers")
    for d in chosen:
        print(f"  {d['state']}  {d['selection_stratum']:<13}  {d['dealer_name']:<45} {d['city']}")
    print(f"sha256 {digest}")


if __name__ == "__main__":
    main()
