"""
Does a Google profile belong to this dealer? (Step 4)

Every decision is recorded with its reason, so a reviewer can check it. Signals used:
  * distance between the Google pin and GMC's official coordinates
  * street number + street name match against GMC's official address
  * shared distinctive name words (e.g. "COVERT", "PATRIOT"); generic words like GMC, BUICK,
    INC and OF don't count
Roles:
  primary     the main dealership listing
  department  service / parts / collision / body / quick lube ... at the same site
  brand       a separate brand listing (e.g. the Chevrolet side of a Chevrolet Buick GMC store)
Profiles that don't belong are still kept as rejected candidates, with the reason.
"""
import math
import re

GENERIC = {"INC", "LLC", "CO", "CORP", "COMPANY", "OF", "THE", "AND", "DEALER", "DEALERSHIP",
           "MOTOR", "MOTORS", "AUTO", "AUTOMOTIVE", "SALES", "CENTER", "CENTRE", "GROUP",
           "GMC", "BUICK", "CHEVROLET", "CHEVY", "CADILLAC", "TRUCK", "TRUCKS", "CARS", "CAR"}
BRANDS = {"GMC", "BUICK", "CHEVROLET", "CHEVY", "CADILLAC"}
DEPARTMENT_WORDS = {"SERVICE", "PARTS", "COLLISION", "BODY", "LUBE", "EXPRESS", "TIRE", "TIRES",
                    "OIL", "REPAIR", "FLEET", "COMMERCIAL", "QUICK", "DETAIL", "FINANCE", "RENTAL"}
SAME_SITE_MI = 0.25


def words(s: str) -> list[str]:
    return re.findall(r"[A-Z0-9]+", (s or "").upper())


def distinctive(name: str) -> set[str]:
    return {w for w in words(name) if w not in GENERIC and not w.isdigit() and len(w) > 1}


def miles(a, b) -> float | None:
    if None in (a[0], a[1], b[0], b[1]):
        return None
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 3958.8 * math.asin(math.sqrt(h))


def street_key(address: str) -> tuple[str | None, str | None]:
    """('11750', 'RESEARCH') from '11750b Research Blvd Ste D, Austin, TX'."""
    m = re.match(r"\s*(\d+)[A-Z]?\s+(?:[NSEW]\.?\s+|NORTH\s+|SOUTH\s+|EAST\s+|WEST\s+)?([A-Z0-9]+)",
                 (address or "").upper())
    return (m.group(1), m.group(2)) if m else (None, None)


def role_of(google_name: str, dealer_name: str) -> str:
    w = set(words(google_name))
    if w & DEPARTMENT_WORDS:
        return "department"
    g_brands, d_brands = w & BRANDS, set(words(dealer_name)) & BRANDS
    if g_brands and d_brands and g_brands != d_brands and g_brands < (d_brands | {"CHEVY"}):
        return "brand"
    return "primary"


def assess(dealer: dict, place: dict) -> dict:
    """Decide whether `place` (from google.open_place) belongs to `dealer` (GMC's row)."""
    reasons = []
    d_lat = float(dealer["latitude"]) if dealer.get("latitude") else None
    d_lon = float(dealer["longitude"]) if dealer.get("longitude") else None
    ids = place.get("ids", {})
    dist = miles((d_lat, d_lon), (ids.get("lat"), ids.get("lon")))
    same_site = dist is not None and dist <= SAME_SITE_MI
    if dist is not None:
        reasons.append(f"pin {dist:.2f} mi from GMC's location")

    d_num, d_street = street_key(dealer.get("address"))
    g_num, g_street = street_key(place.get("address"))
    same_address = bool(d_num and d_num == g_num and d_street == g_street)
    if same_address:
        reasons.append(f"same street address ({d_num} {d_street})")
    elif g_num:
        reasons.append(f"address differs (GMC {d_num} {d_street} vs Google {g_num} {g_street})")

    shared = distinctive(dealer["dealer_name"]) & distinctive(place.get("name"))
    # the city name counts as a distinctive word for names like "CHEVROLET GMC OF SANGER"
    if not shared:
        shared = set(words(dealer.get("city"))) & distinctive(place.get("name"))
    if shared:
        reasons.append(f"shared name words {sorted(shared)}")
    cat = (place.get("category") or "").upper()
    auto_cat = any(k in cat for k in ("DEALER", "AUTO", "CAR", "TRUCK", "REPAIR", "BODY", "PARTS", "TIRE", "OIL"))
    if place.get("category"):
        reasons.append(f"category '{place['category']}'")

    belongs = (same_address and (bool(shared) or auto_cat)) or (same_site and bool(shared))
    role = role_of(place.get("name"), dealer["dealer_name"]) if belongs else None
    return {"belongs": belongs, "role": role, "distance_mi": None if dist is None else round(dist, 3),
            "same_address": same_address, "shared_words": sorted(shared), "reasons": reasons}
