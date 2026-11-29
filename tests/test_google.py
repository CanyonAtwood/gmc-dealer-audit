"""Step 4 checks for page-reading logic (no network needed)."""
from pathlib import Path

from audit import google

FIX = Path(__file__).parent / "fixtures"
SORRY_URL = "https://www.google.com/sorry/index?continue=https://www.google.com/search%3Fq%3DCOVERT"
PLACE_URL = ("https://www.google.com/maps/place/Covert+Buick+GMC/data=!4m7!3m6!1s0x8644ccf12647257b:"
             "0x240e648fd9f8e57b!8m2!3d30.421473!4d-97.748548!16s%2Fg%2F1tvw59vm!19sChIJeyVHJvHMRIYRe-X42Y9kDiQ")


def test_real_captured_captcha_page_is_a_challenge_even_with_http_200():
    html = (FIX / "google_sorry_http200.html").read_text(encoding="utf-8")
    ch = google.detect_challenge(SORRY_URL, html)
    assert ch and ch["kind"] == "challenge_page"
    assert "url:/sorry/" in ch["reasons"]


def test_challenge_detected_from_content_alone():
    html = (FIX / "google_sorry_http200.html").read_text(encoding="utf-8")
    assert google.detect_challenge("https://www.google.com/search?q=x", html)["kind"] == "challenge_page"


def test_normal_page_is_not_a_challenge():
    assert google.detect_challenge(PLACE_URL, "<html><h1>Covert Buick GMC</h1></html>") is None


def test_place_ids_parsed_from_maps_url():
    ids = google.parse_place_ids(PLACE_URL)
    assert ids["feature_id"] == "0x8644ccf12647257b:0x240e648fd9f8e57b"
    assert ids["cid"] == str(0x240e648fd9f8e57b)
    assert ids["kg_mid"] == "/g/1tvw59vm"
    assert ids["place_id"] == "ChIJeyVHJvHMRIYRe-X42Y9kDiQ"
    assert (ids["lat"], ids["lon"]) == (30.421473, -97.748548)
    assert google.profile_key(ids) == f"cid:{0x240e648fd9f8e57b}"
