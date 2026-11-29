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

GENERIC = {"INC", "LLC", "CO", "CORP", "COMPANY", "OF", "THE", "AND", "DEALER", "DEALERSHIP", "CHEV",
           "MOTOR", "MOTORS", "AUTO", "AUTOMOTIVE", "SALES", "CENTER", "CENTRE", "GROUP",
           "GMC", "BUICK", "CHEVROLET", "CHEVY", "CADILLAC", "TRUCK", "TRUCKS", "CARS", "CAR"}
BRANDS = {"GMC", "BUICK", "CHEVROLET", "CHEVY", "CHEV", "CADILLAC"}
# Non-GM makes: a listing named or categorised for one of these is a different franchise
# (often the same dealer group next door), not part of this GMC dealer.
OTHER_MAKES = {"HYUNDAI", "TOYOTA", "FORD", "HONDA", "NISSAN", "KIA", "JEEP", "CHRYSLER", "DODGE", "RAM",
               "CDJR", "SUBARU", "MAZDA", "VOLKSWAGEN", "VW", "BMW", "MERCEDES", "BENZ", "LEXUS", "ACURA",
               "INFINITI", "MITSUBISHI", "VOLVO", "AUDI", "LINCOLN", "GENESIS", "PORSCHE", "JAGUAR",
               "ROVER", "MINI", "FIAT", "ALFA", "MASERATI", "TESLA", "RIVIAN", "POLESTAR", "SCION"}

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


HIGHWAY = re.compile(r"(?:U\.?S\.?|STATE ROUTE|STATE ROAD|STATE HWY|STATE RTE|STATE RT|COUNTY ROAD|ROUTE|RTE|RT|SR|CR|M|"
                     r"HWY|HIGHWAY|INTERSTATE|I)\b[\s-]*(?:HWY|HIGHWAY|ROAD|RD|ROUTE|RTE)?\b[\s-]*(\d+[A-Z]?)\b")


def street_key(address: str) -> tuple[str | None, str | None]:
    """('11750', 'RESEARCH') from '11750b Research Blvd Ste D, Austin, TX'.
    Highways are normalised so 'HWY 27', 'US-27' and 'US Highway 27' all become 'HWY27'."""
    a = (address or "").upper()
    # 'Inside Covert Buick GMC, 11750 Research Blvd ...' -> start at the first part that begins with a number
    parts = [x.strip() for x in a.split(",")]
    a = next((x for x in parts if re.match(r"\d", x)), a)
    # 'TX-35', 'FL 60', 'NY-417' (state code + route number) are state highways
    a = re.sub(r"^(\d+[A-Z]?\s+)(?:[NSEW]\.?\s+)?(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|"
               r"MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)[\s-](\d+)\b",
               r"\1HWY \2", a)
    a = re.sub(r"^(\d+[A-Z]?\s+)M-?(\d+)\b", lambda m: m.group(1) + "HWY " + m.group(2), a)  # Michigan M-140 / M140
    m = re.match(r"\s*(\d+)[A-Z]?\s+(.*)", a)
    if not m:
        return (None, None)
    num, rest = m.group(1), m.group(2)
    rest = re.sub(r"^(?:[NSEW]\.?|NORTH|SOUTH|EAST|WEST)\s+", "", rest)
    h = HIGHWAY.match(rest)
    if h:
        return (num, f"HWY{h.group(1)}")
    w = re.match(r"([A-Z0-9]+)", rest)
    return (num, w.group(1) if w else None)


def role_of(google_name: str, dealer_name: str) -> str:
    """department if the name says service/parts/body...; brand if it names a narrower brand set than
    the dealer (e.g. 'Legacy Chevrolet' for 'Legacy Chevrolet GMC', or 'Buick at Rick Bokman' when
    the dealer name has no brand); otherwise primary."""
    w = set(words(google_name))
    if w & DEPARTMENT_WORDS:
        return "department"
    g_brands = w & BRANDS
    if not g_brands or "GMC" in g_brands:
        return "primary"            # the GMC store itself, or a listing under the company name
    return "brand"                  # Buick-only, Chevrolet-only, Cadillac ... listing at the same site


def primary_rank(p: dict):
    """Sort key for choosing THE primary: GMC in the name first, then same address, then distance."""
    a = p["attribution"]
    return ("GMC" not in set(words(p.get("name"))), not a["same_address"], a["distance_mi"] or 99)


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

    # The town name is NOT a dealer-identifying word ('Todd Wenzel Chevrolet of Hudsonville' is not
    # 'Baker Buick GMC Hudsonville'), unless the dealer's name has nothing else, e.g. 'CHEVROLET GMC OF SANGER'.
    city = set(words(dealer.get("city")))
    d_words_all = distinctive(dealer["dealer_name"])
    d_words = (d_words_all - city) or d_words_all
    shared = d_words & distinctive(place.get("name"))
    if shared:
        reasons.append(f"shared name words {sorted(shared)}")
    cat = (place.get("category") or "").upper()
    auto_cat = any(k in cat for k in ("DEALER", "AUTO", "CAR", "TRUCK", "REPAIR", "BODY", "PARTS", "TIRE", "OIL"))
    if place.get("category"):
        reasons.append(f"category '{place['category']}'")

    same_number = bool(d_num and d_num == g_num)
    all_words = bool(d_words) and d_words <= distinctive(place.get("name"))
    # GMC's own pin can be a mile or two off, so a full name match + same street number + auto
    # category within 5 mi also counts ('HUSTON GMC' at '21500 HWY 27' vs Google '21500 US-27').
    near = dist is not None and dist <= 5
    name_and_number = same_number and all_words and auto_cat and near
    if name_and_number and not same_address:
        reasons.append("same street number + full name match + auto category within 5 mi")
    belongs = (same_address and (bool(shared) or auto_cat)) or (same_site and bool(shared)) or name_and_number
    other_make = (set(words(place.get("name"))) | set(words(place.get("category")))) & OTHER_MAKES
    if other_make and not (set(words(place.get("name"))) & BRANDS):
        reasons.append(f"different franchise ({', '.join(sorted(other_make)).title()}), not a GM listing")
        belongs = False
    role = role_of(place.get("name"), dealer["dealer_name"]) if belongs else None
    return {"belongs": belongs, "role": role, "distance_mi": None if dist is None else round(dist, 3),
            "same_address": same_address, "shared_words": sorted(shared), "reasons": reasons}
