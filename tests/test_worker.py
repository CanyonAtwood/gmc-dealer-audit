"""Worker helpers."""
from audit.worker import sweep_base


def prof(name, role, same_address=True, dist=0.05):
    return {"name": name, "role": role, "attribution": {"same_address": same_address, "distance_mi": dist}}


def test_sweep_uses_the_primary_listing_even_if_a_department_pin_is_closer():
    # Real case (Garber): the Service Center's pin was 0.05 mi from GMC's location, the main listing's 0.06 mi.
    owned = [prof("Garber Chevrolet Buick GMC Parts & Accessories", "department", dist=0.06),
             prof("Garber Chevrolet Buick GMC Service Center", "department", dist=0.05),
             prof("Garber Chevrolet Buick GMC", "primary", dist=0.06)]
    assert sweep_base(owned)["name"] == "Garber Chevrolet Buick GMC"


def test_sweep_falls_back_when_no_listing_is_primary_yet():
    owned = [prof("Buick at Example", "brand", dist=0.02), prof("Example Service", "department", dist=0.01)]
    assert sweep_base(owned)["name"] in ("Buick at Example", "Example Service")
