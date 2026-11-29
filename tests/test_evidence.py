"""Step 6 checks: write-once evidence, SHA-256 in DB + manifest, and integrity verification."""
import json
import shutil

import pytest

from audit import db, evidence


class FakePage:
    """Stands in for a Playwright page: what a capture needs is content(), screenshot() and url."""
    url = "https://www.google.com/maps/place/Test"

    def __init__(self, html="<html><h1>Test Motors</h1></html>"):
        self._html = html

    def content(self):
        return self._html

    def screenshot(self, timeout=None):
        return b"\x89PNG fake screenshot bytes"


@pytest.fixture
def env(tmp_path):
    con = db.connect(tmp_path / "t.db")
    con.execute("INSERT INTO dealers VALUES ('D1','Test Motors','1 Main','Town','TX','75001','{}','x','t')")
    con.execute("INSERT INTO jobs (dealer_id, status, max_attempts, updated_utc) VALUES ('D1','pending',3,'t')")
    job = db.claim_job(con, "w1")
    root = tmp_path / "evidence"
    w = evidence.EvidenceWriter(con, root, "D1", job["attempt_id"], job["attempt_no"])
    return con, root, w


def test_capture_writes_all_files_with_hashes_in_db_and_manifest(env):
    con, root, w = env
    ev = w.capture(FakePage(), "maps_name", meta={"observation": {"outcome": "ok"}},
                   extracted={"fields": {}}, profile_id="cid:1")
    names = sorted(f["path"].rsplit("/", 1)[-1] for f in ev["files"])
    assert names == ["extracted.json", "meta.json", "page.html", "screenshot.png"]
    meta = json.loads((root / ev["dir"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["dealer_id"] == "D1" and meta["google_profile_id"] == "cid:1"
    assert meta["source_url"].startswith("https://www.google.com/maps") and meta["collected_utc"].endswith("Z")
    assert meta["files"]["page.html"] == evidence.sha256_file(root / ev["dir"] / "page.html")
    db_rows = con.execute("SELECT COUNT(*) FROM evidence_files").fetchone()[0]
    manifest_rows = len((root / evidence.MANIFEST).read_text(encoding="utf-8").splitlines())
    assert db_rows == manifest_rows == 4


def test_evidence_files_are_write_once(env):
    con, root, w = env
    ev = w.capture(FakePage(), "x")
    with pytest.raises(FileExistsError):
        w._write(root / ev["dir"], "page.html", b"overwrite attempt", "html")


def test_saved_html_is_redacted(env):
    con, root, w = env
    page = FakePage('<meta name="og-profile-acct" content="someone@gmail.com"><h1>Patriot Buick GMC</h1>')
    ev = w.capture(page, "profile")
    saved = (root / ev["dir"] / "page.html").read_text(encoding="utf-8")
    assert "someone@gmail.com" not in saved and "Patriot Buick GMC" in saved
    meta = json.loads((root / ev["dir"] / "meta.json").read_text(encoding="utf-8"))
    assert meta["redaction"]["replacements"] >= 1


def test_verify_passes_then_detects_tamper_delete_and_extra_on_a_copy(env, tmp_path):
    con, root, w = env
    w.capture(FakePage(), "a")
    w.capture(FakePage(), "b", extracted={"k": 1})
    assert evidence.verify(root, con)["passed"]

    copy = tmp_path / "evidence_copy"
    shutil.copytree(root, copy)
    files = sorted(p for p in copy.rglob("*.html"))
    files[0].write_text(files[0].read_text(encoding="utf-8") + " ", encoding="utf-8")   # change 1 char
    files[1].unlink()                                                                     # delete one
    (copy / "D1" / "planted.txt").write_text("not evidence", encoding="utf-8")            # add one
    r = evidence.verify(copy)
    assert not r["passed"]
    assert [m["path"] for m in r["modified"]] == [files[0].relative_to(copy).as_posix()]
    assert r["missing"] == [files[1].relative_to(copy).as_posix()]
    assert r["unlisted"] == ["D1/planted.txt"]
    assert evidence.verify(root, con)["passed"]                                          # original untouched


def test_verify_cross_checks_database(env):
    con, root, w = env
    w.capture(FakePage(), "a")
    con.execute("UPDATE evidence_files SET sha256='0'*64 WHERE kind='html'")
    r = evidence.verify(root, con)
    assert not r["passed"] and r["db_mismatch"][0]["problem"] == "database and manifest hashes differ"
