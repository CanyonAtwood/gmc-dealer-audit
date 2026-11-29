"""Step 9 checks: workbook sheets, every dealer present, embedded JSON rebuilds exactly, text never becomes a formula."""
import hashlib
import json

from openpyxl import load_workbook

from audit import db, report
from tests.test_findings import add_dealer, add_profile, finish

SHEETS = ["Summary", "Dealers", "Findings", "Profiles", "Fields", "Rejected candidates", "Route observations",
          "Attempt history", "Evidence", "Revisions", "JSON"]


def build(tmp_path, monkeypatch=None, chunk=None):
    con = db.connect(tmp_path / "r.db")
    add_dealer(con, "D1", "=SUM(A1) GMC")                                   # hostile-looking name
    j = finish(con, "D1")
    add_profile(con, "D1", j["attempt_id"], name="=HYPERLINK(\"x\") Buick GMC", fields={"hours": ("explicitly_missing", None)})
    db.complete_job(con, "D1", j["attempt_id"], "w1")
    add_dealer(con, "D2", "BLOCKED GMC")
    finish(con, "D2", fail="challenge_page")
    if chunk:
        monkeypatch.setattr(report, "CHUNK", chunk)
    data = report.build_report_data(con, tmp_path / "evidence")
    out = tmp_path / "report.xlsx"
    return report.write_workbook(data, out), out, data


def test_all_sheets_and_both_dealers_present(tmp_path):
    r, out, _ = build(tmp_path)
    wb = load_workbook(out)
    assert wb.sheetnames == SHEETS
    ids = [wb["Dealers"].cell(i, 1).value for i in range(2, wb["Dealers"].max_row + 1)]
    assert sorted(ids) == ["D1", "D2"]
    status = {wb["Dealers"].cell(i, 1).value: (wb["Dealers"].cell(i, 5).value, wb["Dealers"].cell(i, 6).value)
              for i in range(2, 4)}
    assert status["D1"] == ("Completed", "Gaps found") and status["D2"] == ("Failed", "Unknown")


def test_json_rebuilds_exactly_across_many_chunks(tmp_path, monkeypatch):
    r, out, data = build(tmp_path, monkeypatch, chunk=97)                    # force lots of odd-sized chunks
    assert r["chunks"] > 20
    chk = report.check_workbook(out)
    assert chk["passed"] and chk["rebuilt_sha256"] == r["json_sha256"]
    assert chk["json"] == report.canonical_json(data)
    assert hashlib.sha256(chk["json"].encode("utf-8")).hexdigest() == chk["stored_sha256"]
    assert json.loads(chk["json"])["dealers"][0]["dealer_id"] in ("D1", "D2")


def test_check_detects_an_edited_chunk(tmp_path, monkeypatch):
    r, out, _ = build(tmp_path, monkeypatch, chunk=200)
    wb = load_workbook(out)
    c = wb["JSON"].cell(8, 2)
    c.value = c.value.replace('"', "'", 1)
    wb.save(out)
    assert not report.check_workbook(out)["passed"]


def test_text_starting_with_equals_is_stored_as_text_not_formula(tmp_path, monkeypatch):
    r, out, _ = build(tmp_path, monkeypatch, chunk=50)
    wb = load_workbook(out)
    names = [wb["Dealers"].cell(i, 2) for i in range(2, 4)]
    hostile = [c for c in names if str(c.value).startswith("=")][0]
    assert hostile.data_type == "s"
    for row in wb["JSON"].iter_rows(min_row=6, min_col=2, max_col=2):
        assert row[0].data_type == "s"
    for ws in wb.worksheets:                                                 # no formulas anywhere
        for row in ws.iter_rows():
            for c in row:
                assert c.data_type != "f", f"formula in {ws.title}!{c.coordinate}"


def test_cells_within_excel_limit(tmp_path):
    r, out, _ = build(tmp_path)
    wb = load_workbook(out)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                assert c.value is None or len(str(c.value)) <= 32767
