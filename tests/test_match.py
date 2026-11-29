"""Step 4 checks: profile attribution rules."""
from audit import match

COVERT = {"dealer_name": "COVERT BUICK GMC", "address": "11750 RESEARCH BLVD", "city": "Austin",
          "latitude": "30.4214", "longitude": "-97.7485"}


def place(name, address, lat, lon, category="GMC dealer"):
    return {"name": name, "address": address, "category": category, "ids": {"lat": lat, "lon": lon}}


def test_main_listing_belongs_as_primary():
    v = match.assess(COVERT, place("Covert Buick GMC", "11750b Research Blvd Ste D, Austin, TX 78759", 30.42147, -97.74855))
    assert v["belongs"] and v["role"] == "primary" and v["same_address"]


def test_service_listing_is_a_department():
    v = match.assess(COVERT, place("Covert Buick GMC of Austin Service Center", "11750 Research Blvd, Austin, TX",
                                   30.4215, -97.7484, "Auto repair shop"))
    assert v["belongs"] and v["role"] == "department"


def test_same_group_store_in_another_town_is_rejected():
    v = match.assess(COVERT, place("Covert Buick GMC Bee Cave", "13010 W State Hwy 71, Bee Cave, TX", 30.3159, -98.0004))
    assert not v["belongs"] and v["distance_mi"] > 10


def test_unrelated_neighbor_is_rejected():
    v = match.assess(COVERT, place("Walgreens", "11700 Research Blvd, Austin, TX", 30.4210, -97.7480, "Pharmacy"))
    assert not v["belongs"]


def test_brand_listing_for_multi_brand_store():
    d = {"dealer_name": "LEGACY CHEVROLET GMC OF WAXAHACHIE", "address": "1200 N HIGHWAY 77",
         "city": "Waxahachie", "latitude": "32.40", "longitude": "-96.85"}
    v = match.assess(d, place("Legacy Chevrolet of Waxahachie", "1200 N Hwy 77, Waxahachie, TX", 32.4001, -96.8501, "Chevrolet dealer"))
    assert v["belongs"] and v["role"] == "brand"


def test_highway_spellings_match():
    assert match.street_key("21500 HWY 27") == match.street_key("21500 US-27, Lake Wales, FL 33859") == ("21500", "HWY27")
    assert match.street_key("1200 N HIGHWAY 77")[1] == match.street_key("1200 N US Highway 77")[1] == "HWY77"
    assert match.street_key("11750 RESEARCH BLVD") == ("11750", "RESEARCH")   # ordinary streets unchanged
    assert match.street_key("1019 E STATE ST") == ("1019", "STATE")            # 'State St' is not a highway


def test_name_and_number_match_when_gmc_pin_is_off():
    d = {"dealer_name": "HUSTON GMC", "address": "21500 HWY 27", "city": "LAKE WALES",
         "latitude": "27.9002", "longitude": "-81.6007"}
    v = match.assess(d, place("Huston GMC", "21500 US-27, Lake Wales, FL 33859", 27.928, -81.60))
    assert v["belongs"] and v["role"] == "primary"


def test_brand_listing_when_dealer_name_has_no_brand():
    d = {"dealer_name": "RICK BOKMAN, INC.", "address": "1019 E STATE ST", "city": "OLEAN",
         "latitude": "42.0870", "longitude": "-78.4180"}
    v = match.assess(d, place("Buick at RICK BOKMAN, INC.", "1019 E State St, Olean, NY 14760", 42.0871, -78.4181, "Buick dealer"))
    assert v["belongs"] and v["role"] == "brand"


def test_other_franchise_at_same_site_is_a_brand_listing_not_the_primary():
    d = {"dealer_name": "HUSTON GMC", "address": "21500 HWY 27", "city": "LAKE WALES",
         "latitude": "27.9002", "longitude": "-81.6007"}
    gmc = match.assess(d, place("Huston GMC", "21500 US-27, Lake Wales, FL", 27.928, -81.60))
    cad = match.assess(d, place("Huston Cadillac", "21500 US-27, Lake Wales, FL", 27.928, -81.60, "Cadillac dealer"))
    assert gmc["role"] == "primary" and cad["role"] == "brand"
    ranked = sorted([{"name": "Huston Cadillac", "attribution": cad}, {"name": "Huston GMC", "attribution": gmc}],
                    key=match.primary_rank)
    assert ranked[0]["name"] == "Huston GMC"



def test_same_group_other_make_next_door_is_rejected():
    d = {"dealer_name": "ALEXANDER GMC OF OXNARD", "address": "1501 VENTURA BLVD", "city": "OXNARD",
         "latitude": "34.2140", "longitude": "-119.1600"}
    hy = match.assess(d, place("Alexander Hyundai of Oxnard", "1600 Auto Center Dr, Oxnard, CA", 34.2150, -119.1610, "Hyundai dealer"))
    assert not hy["belongs"] and any("different franchise (Hyundai)" in r for r in hy["reasons"])
    gm = match.assess(d, place("Alexander Buick GMC", "1501 Ventura Blvd, Oxnard, CA", 34.2141, -119.1601))
    assert gm["belongs"] and gm["role"] == "primary"



def test_state_route_and_inside_prefix_addresses():
    assert match.street_key("1501 TX-35, Port Lavaca, TX 77979") == match.street_key("1501 STATE HWY 35 SOUTH") == ("1501", "HWY35")
    assert match.street_key("Inside Covert Buick GMC, 11750 Research Blvd Ste D, Austin, TX") == ("11750", "RESEARCH")
    assert match.street_key("4602 E Central Texas Expy") == ("4602", "CENTRAL")



def test_chev_abbreviation_is_a_brand_listing():
    d = {"dealer_name": "TEAM ONE CHEVROLET-BUICK-GMC, INC.", "address": "1616 LANSING RD", "city": "Charlotte",
         "latitude": "42.5600", "longitude": "-84.8300"}
    v = match.assess(d, place("Team One Chev", "1616 Lansing Rd, Charlotte, MI 48813", 42.5600, -84.8300, "Auto repair shop"))
    assert v["belongs"] and v["role"] == "brand"



def test_town_name_alone_does_not_attribute_another_dealer():
    d = {"dealer_name": "BAKER BUICK GMC HUDSONVILLE", "address": "3320 HIGHLAND DR", "city": "Hudsonville",
         "latitude": "42.8700", "longitude": "-85.8650"}
    other = match.assess(d, place("Todd Wenzel Chevrolet of Hudsonville", "3156 Highland Dr, Hudsonville, MI", 42.8710, -85.8640, "Chevrolet dealer"))
    assert not other["belongs"]
    own = match.assess(d, place("Baker Buick GMC Hudsonville", "3320 Highland Dr, Hudsonville, MI", 42.8700, -85.8650))
    assert own["belongs"] and own["role"] == "primary"


def test_city_only_dealer_names_still_match():
    d = {"dealer_name": "CHEVROLET GMC OF SANGER", "address": "1028 ACADEMY AVE", "city": "Sanger",
         "latitude": "36.7000", "longitude": "-119.5560"}
    assert match.assess(d, place("Sanger Chevrolet GMC", "1028 Academy Ave, Sanger, CA", 36.7001, -119.5561))["belongs"]


def test_michigan_and_state_rt_highways():
    assert match.street_key("10159 M-140, South Haven, MI 49090") == match.street_key("10159 M140 Hwy") == ("10159", "HWY140")
    assert match.street_key("7327 NY-54, Bath, NY 14810") == match.street_key("7327 State Rt 54") == ("7327", "HWY54")
    assert match.street_key("1200 Main St") == ("1200", "MAIN")          # 'M' alone must not eat 'MAIN'
