"""
The browser worker (Step 4): finds a dealer's Google profiles and records what it saw.

Discovery routes, in order. A failed route never means "doesn't exist", so we move on to the next:
  1. google_search   Google Search "<name> <city> <state>"     (often a CAPTCHA, recorded as such)
  2. maps_name       Google Maps search, same text
  3. maps_address    Maps search by GMC's official street address   (only if nothing found yet)
  4. maps_phone      Maps search by GMC's official sales phone       (only if nothing found yet)
  5. sweep:*         department / brand sweep around the dealer:
                       - section names listed in the primary profile's hours pane
                       - "<primary name> service|parts|collision <city> <state>"
                       - other brands in the dealer's name (e.g. the Chevrolet side)
Every route's result goes into the `observations` table, and every candidate profile into
`profiles`, with belongs=1/0 and the reasons.
"""
import json
import traceback

from playwright.sync_api import Error as PWError
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

from . import db, evidence, extract, google, match
from .browser import open_worker_context

FAIL_OUTCOMES = {"challenge_page", "consent_interstitial", "timeout", "error"}
MAX_PLACES_PER_DEALER = 14


class CollectionFailed(Exception):
    """Every Maps route failed (blocked or timed out), so we can't say anything about this dealer yet."""


def _dealer_info(dealer_row: dict) -> dict:
    src = json.loads(dealer_row["source_row_json"])
    return {**src, "dealer_name": dealer_row["dealer_name"], "address": dealer_row["address"],
            "city": dealer_row["city"], "state": dealer_row["state"], "zip": dealer_row["zip"]}


def discover(page, con, dealer_row, attempt_id, writer, heartbeat=lambda: None, log=print):
    d = _dealer_info(dealer_row)
    did = dealer_row["dealer_id"]
    name_q = f"{d['dealer_name']} {d['city']} {d['state']}"
    seen, opened = set(), 0
    results = {"profiles": [], "observations": []}

    def record(obs):
        # proof first: the page as it is right now (results list, profile, or challenge page)
        ev = writer.capture(page, obs["route"], meta={"observation": obs})
        obs["evidence_dir"] = ev["dir"]
        db.add_observation(con, did, attempt_id, obs)
        results["observations"].append(obs)
        log(f"    [{obs['route']}] {obs['outcome']}  {len(obs.get('candidates', []))} candidate(s)  {obs.get('query') or ''}")
        heartbeat()
        return obs

    def consider(candidates, route, name_filter=None):
        nonlocal opened
        for c in candidates:
            key = google.profile_key(c.get("ids", {}))
            if not key or key in seen or opened >= MAX_PLACES_PER_DEALER:
                continue
            if name_filter and c.get("name") and not (match.distinctive(c["name"]) & name_filter):
                continue
            seen.add(key)
            opened += 1
            place = google.open_place(page, c["url"])
            heartbeat()
            if not place["ok"]:
                record({"route": "open_place", "query": c.get("name"), "url": place["url"],
                        "outcome": place["outcome"], "detail": place.get("detail")})
                continue
            key = google.profile_key(place["ids"]) or key
            seen.add(key)
            verdict = match.assess(d, place)
            label = ("profile_" if verdict["belongs"] else "candidate_") + (place["name"] or key)[:26]
            ev = writer.capture(page, label + ("_overview" if verdict["belongs"] else ""),
                                meta={"place": place, "attribution": verdict, "route": route}, profile_id=key)
            prof = {**place, "google_profile_id": key, "route": route, "belongs": verdict["belongs"],
                    "role": verdict["role"], "attribution": verdict, "evidence": [ev["dir"]]}
            db.upsert_profile(con, did, attempt_id, prof)
            results["profiles"].append(prof)
            mark = "BELONGS" if verdict["belongs"] else "rejected"
            log(f"      {mark:<8} {verdict['role'] or '':<10} {place['name']}  ({key})  {'; '.join(verdict['reasons'][:2])}")
            if verdict["belongs"]:
                collect_fields(page, con, did, attempt_id, prof, d, record, writer)
                db.upsert_profile(con, did, attempt_id, prof)          # now with all evidence folders

    # 1-2: name routes
    obs = record(google.google_search(page, name_q))
    consider(obs["candidates"], "google_search")
    obs = record(google.maps_search(page, name_q, "maps_name"))
    consider(obs["candidates"], "maps_name")

    # 3-4: fallbacks only if nothing attributed yet
    if not any(p["belongs"] for p in results["profiles"]):
        addr_q = f"{d['address']}, {d['city']}, {d['state']} {d['zip']}"
        obs = record(google.maps_search(page, addr_q, "maps_address"))
        consider(obs["candidates"], "maps_address")
    if not any(p["belongs"] for p in results["profiles"]) and d.get("sales_phone"):
        obs = record(google.maps_search(page, d["sales_phone"], "maps_phone"))
        consider(obs["candidates"], "maps_phone")

    # 5: department / brand sweep around the primary
    owned = [p for p in results["profiles"] if p["belongs"]]
    if owned:
        primary = min(owned, key=match.primary_rank)
        name_words = match.distinctive(primary["name"]) | match.distinctive(d["dealer_name"])
        sweep = []
        for section in [x["title"] for x in primary.get("hours_sections", []) if x.get("title")]:
            if section and section != primary["name"]:
                sweep.append(("sweep:hours_pane_section", f"{section} {d['city']} {d['state']}"))
        for dept in ("service", "parts", "collision"):
            sweep.append((f"sweep:{dept}", f"{primary['name']} {dept} {d['city']} {d['state']}"))
        for brand in {"CHEVROLET", "BUICK", "GMC"} & set(match.words(d["dealer_name"])):
            core = " ".join(sorted(match.distinctive(d["dealer_name"])) or [d["city"]])
            sweep.append(("sweep:brand", f"{core} {brand.title()} {d['city']} {d['state']}"))
        for route, q in dict.fromkeys(sweep):
            obs = record(google.maps_search(page, q, route))
            consider(obs["candidates"], route, name_filter=name_words)

    # Primary vs possible duplicates: one primary, any other "primary-looking" ones get flagged.
    # If every listing is a brand/department listing, the best brand listing is the primary.
    owned = [p for p in results["profiles"] if p["belongs"]]
    if owned and not any(p["role"] == "primary" for p in owned):
        cand = [p for p in owned if p["role"] == "brand"] or owned
        best = min(cand, key=match.primary_rank)
        best["role"] = "primary"
        db.upsert_profile(con, did, attempt_id, best)
    prim = [p for p in owned if p["role"] == "primary"]
    if len(prim) > 1:
        keep = min(prim, key=match.primary_rank)
        for p in prim:
            if p is not keep:
                p["role"] = "possible_duplicate"
                db.upsert_profile(con, did, attempt_id, p)

    maps_obs = [o for o in results["observations"] if o["route"] != "google_search"]
    if not owned and maps_obs and all(o["outcome"] in FAIL_OUTCOMES for o in maps_obs):
        raise CollectionFailed("all Maps routes failed: " +
                               ", ".join(f"{o['route']}={o['outcome']}" for o in maps_obs))
    return results


def collect_fields(page, con, did, attempt_id, prof, dealer, record, writer):
    """Step 5: read the 6 fields on the open profile, then check the listed website.
    Step 6: the page after extraction (hours pane open) + extracted.json are saved as evidence."""
    key = prof["google_profile_id"]
    ext = extract.extract_profile(page)
    prof["hours_sections"] = ext["hours_sections"]
    ev = writer.capture(page, f"profile_{(prof['name'] or key)[:26]}_fields", extracted=ext, profile_id=key,
                        meta={"note": "page state after reading fields (hours pane open if hours exist)"})
    prof["evidence"].append(ev["dir"])
    site = ext["fields"]["website"]
    href = site["value"]["href"] if site["status"] == "displayed" else None
    wc = extract.check_website(page.context, href, dealer.get("website"), writer=writer, profile_id=key)
    if wc.get("evidence_dir"):
        prof["evidence"].append(wc["evidence_dir"])
    db.save_extraction(con, did, prof["google_profile_id"], ext, wc)
    summary = " ".join(f"{k}={v['status'].split('_')[0][:4]}" for k, v in ext["fields"].items())
    print(f"               fields: {summary} | {ext['status']['business_status']} | website: {wc.get('verdict', wc.get('reason'))}")
    if ext["layout_suspect"]:
        record({"route": "extract", "query": prof["name"], "url": prof["url"], "outcome": "layout_changed",
                "detail": {k: v["status"] for k, v in ext["fields"].items()}})


def classify_error(e: Exception) -> str:
    msg = str(e).lower()
    if isinstance(e, CollectionFailed):
        return "all_routes_failed"
    if isinstance(e, PWTimeout) or "timeout" in msg:
        return "timeout"
    if "target" in msg and "closed" in msg or "browser has been closed" in msg or "has crashed" in msg:
        return "browser_crash"
    if isinstance(e, PWError):
        return "browser_error"
    return "unexpected_error"


def run_worker(db_path, evidence_root, worker_id="w1", role="collector", only_dealer=None, limit=None, log=print):
    """Claim jobs one at a time until none are left (or `limit` is reached)."""
    con = db.connect(db_path)
    done = 0
    with sync_playwright() as p:
        ctx = open_worker_context(p, worker_id)
        page = ctx.new_page()
        while limit is None or done < limit:
            job = db.claim_job(con, worker_id, role=role, only_dealer=only_dealer)
            if job is None:
                break
            dealer, aid = job["dealer"], job["attempt_id"]
            log(f"[{worker_id}] {dealer['dealer_name']} ({dealer['city']}, {dealer['state']}) "
                f"attempt {job['attempt_no']}")
            writer = evidence.EvidenceWriter(con, evidence_root, dealer["dealer_id"], aid, job["attempt_no"])
            try:
                res = discover(page, con, dealer, aid, writer,
                               heartbeat=lambda: db.renew_lease(con, dealer["dealer_id"], worker_id), log=log)
                owned = [x for x in res["profiles"] if x["belongs"]]
                roles = {}
                for x in owned:
                    roles[x["role"]] = roles.get(x["role"], 0) + 1
                disp = (f"discovery complete: {len(owned)} profile(s) {roles}" if owned
                        else "discovery complete: no Google profile found after all routes")
                db.complete_job(con, dealer["dealer_id"], aid, worker_id, disp)
                log(f"[{worker_id}]   -> {disp}")
            except Exception as e:
                etype = classify_error(e)
                try:                                   # keep whatever the page showed when it failed
                    writer.capture(page, f"error_{etype}", meta={"error_type": etype, "error": str(e)[:2000]})
                except Exception:
                    pass
                decision = db.fail_attempt(con, dealer["dealer_id"], aid, worker_id, etype,
                                           f"{e}\n{traceback.format_exc(limit=3)}")
                log(f"[{worker_id}]   !! {etype}: {str(e)[:160]} -> {decision}")
                if etype == "browser_crash":          # relaunch and carry on
                    try:
                        ctx.close()
                    except Exception:
                        pass
                    ctx = open_worker_context(p, worker_id)
                    page = ctx.new_page()
            done += 1
        ctx.close()
    return done
