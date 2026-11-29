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
