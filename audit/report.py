"""
Excel report (Step 9).

One data document is built first (build_report_data). EVERY sheet and the embedded JSON are written
from that same document, so the workbook can't disagree with its own JSON.

Sheets: Summary · Dealers · Findings · Profiles · Fields · Rejected candidates · Route observations ·
        Attempt history · Evidence · JSON

The JSON sheet holds the full document as numbered cells of <= 30,000 characters (Excel's cell limit
is 32,767). Joining the cells in order gives back the exact JSON; its SHA-256 is written next to it.
`python -m audit report --check <workbook>` rebuilds the JSON and checks the hash.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import __version__, findings as F

CHUNK = 30000
HEALTH_FILL = {"OK": "C6EFCE", "Gaps found": "FFEB9C", "Needs attention": "FFC7CE", "Unknown": "D9D9D9"}
AUDIT_FILL = {"Completed": "C6EFCE", "Partial": "FFEB9C", "Failed": "FFC7CE", "Not started": "D9D9D9",
              "In progress": "D9D9D9"}
SEV_FILL = {"high": "FFC7CE", "medium": "FFEB9C", "low": "DDEBF7"}


def _j(s, default=None):
    try:
        return json.loads(s) if s else default
    except Exception:
        return default


def utc_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# =============================================================================== data document
def build_report_data(con, evidence_root) -> dict:
    evidence_root = Path(evidence_root)
    meta_cache = {}

    def folder_meta(rel_folder):
        if rel_folder not in meta_cache:
            m = evidence_root / rel_folder / "meta.json"
            meta_cache[rel_folder] = _j(m.read_text(encoding="utf-8"), {}) if m.exists() else {}
        return meta_cache[rel_folder]

    dealers = []
    for res in F.all_findings(con):
        did = res["dealer_id"]
        d = dict(con.execute("SELECT * FROM dealers WHERE dealer_id=?", (did,)).fetchone())
        attempts = [dict(r) for r in con.execute("SELECT * FROM attempts WHERE dealer_id=? ORDER BY attempt_id", (did,))]
        last_ok = next((a["attempt_id"] for a in reversed(attempts) if a["outcome"] == "success"), None)
        obs = [dict(r) for r in con.execute("SELECT * FROM observations WHERE dealer_id=? ORDER BY obs_id", (did,))]
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM profiles WHERE dealer_id=? AND attempt_id IS ? ORDER BY belongs DESC, profile_pk", (did, last_ok))]
        profiles, rejected = [], []
        for p in rows:
            base = {"google_profile_id": p["google_profile_id"], "google_name": p["google_name"],
                    "google_address": p["google_address"], "google_category": p["google_category"],
                    "ids": _j(p["ids_json"], {}), "discovery_route": p["discovery_route"],
                    "source_url": p["source_url"], "collected_utc": p["collected_utc"],
                    "attribution": _j(p["attribution_json"], {}), "evidence_dirs": _j(p["evidence_json"], [])}
            if not p["belongs"]:
                rejected.append(base)
                continue
            fields = {}
            for r in con.execute("SELECT * FROM fields WHERE profile_pk=?", (p["profile_pk"],)):
                sup = _j(r["supporting_text"], {})
                fields[r["field_name"]] = {"status": r["status"], "value": _j(r["value"]),
                                           "supporting_text": sup.get("support"), "note": sup.get("note")}
            ext = _j(p["extraction_json"], {})
            profiles.append({**base, "role": p["role"], "business_status": p["business_status"],
                             "claim_status": ext.get("status", {}).get("claim_status"),
                             "located_in": ext.get("status", {}).get("located_in"),
                             "fields": {f: fields.get(f) for f in F.FIELDS},
                             "hours_sections": ext.get("hours_sections", []),
                             "website_check": _j(p["website_check_json"], {})})
        dealers.append({
            "dealer_id": did, "gmc_record": _j(d["source_row_json"], {}),
            "audit_status": res["audit_status"], "profile_health": res["profile_health"],
            "job_status": res["job_status"], "final_disposition": res["final_disposition"],
            "counts": res["counts"], "findings": res["findings"], "review_items": res["review_items"],
            "profiles": profiles, "rejected_candidates": rejected,
            "attempts": attempts, "latest_successful_attempt_id": last_ok,
            "observations": [{**{k: v for k, v in o.items() if k != "candidates_json"},
                              "detail": _j(o["detail"], o["detail"]),
                              "candidates": _j(o["candidates_json"], [])} for o in obs],
        })

    evidence = []
    for r in con.execute("SELECT * FROM evidence_files ORDER BY evidence_id"):
        r = dict(r)
        folder = r["path"].rsplit("/", 1)[0]
        m = folder_meta(folder)
        evidence.append({**r, "source_url": m.get("source_url"), "label": m.get("label")})

    csv_hashes = sorted({r[0] for r in con.execute("SELECT DISTINCT source_csv_sha256 FROM dealers")})
    revisions = []
    for r in con.execute("SELECT r.*, d.dealer_name, p.google_name FROM field_revisions r "
                         "JOIN dealers d USING (dealer_id) JOIN profiles p USING (profile_pk) ORDER BY revision_id"):
        r = dict(r)
        revisions.append({**{k: v for k, v in r.items() if not k.endswith("_json") and k != "source_evidence"},
                          "old_support": _j(r["old_support_json"], {}), "new_support": _j(r["new_support_json"], {}),
                          "source_evidence": _j(r["source_evidence"], [])})
    return {
        "report": {"title": "GMC Dealer Google Business Profile Audit", "generated_utc": utc_now(),
                   "tool_version": __version__, "evidence_root": str(evidence_root),
                   "dealer_list_csv_sha256": csv_hashes, "dealer_count": len(dealers),
                   "field_statuses": {
                       "displayed": "Google shows a value; supporting element text/HTML is saved",
                       "explicitly_missing": "Google shows an 'Add ...' prompt for the field",
                       "not_observed": "page loaded, but neither a value nor an 'Add' prompt was found",
                       "collection_failure": "reading the field itself failed"},
                   "note": "GMC dealer-record data is used only for comparison; it is never reported as displayed on Google."},
        "dealers": dealers,
        "evidence_files": evidence,
        "field_revisions": revisions,
    }


def canonical_json(data) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1, default=str)


# =============================================================================== workbook helpers
def _clean(v):
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        v = json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, str):
        v = ILLEGAL_CHARACTERS_RE.sub("", v)
        if len(v) > 32000:
            v = v[:31980] + " …[truncated]"
    return v


def _put(ws, row, col, value):
    c = ws.cell(row=row, column=col, value=_clean(value))
    if isinstance(c.value, str):
        c.data_type = "s"            # never let text starting with '=' become a formula
    return c


def _table(ws, headers, rows, widths=None, wrap_cols=()):
    for i, h in enumerate(headers, 1):
        c = _put(ws, 1, i, h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="305496")
        c.alignment = Alignment(vertical="top", wrap_text=True)
    for r, row in enumerate(rows, 2):
        for i, v in enumerate(row, 1):
            c = _put(ws, r, i, v)
            c.alignment = Alignment(vertical="top", wrap_text=(headers[i - 1] in wrap_cols))
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{max(len(rows) + 1, 1)}"
    for i, h in enumerate(headers, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(h, min(max(len(h) + 2, 12), 40))


def _fill(cell, color):
    if color:
        cell.fill = PatternFill("solid", fgColor=color)


def _hours_text(f):
    if not f or f.get("status") != "displayed":
        return None
    by = (f.get("value") or {}).get("by_day") or {}
    order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    return "; ".join(f"{d[:3]} {by[d]}" for d in order if d in by)


def _fv(f, key=None):
    """Display value of a field (or its status when not displayed)."""
    if not f:
        return None
    if f.get("status") != "displayed":
        return f"[{f.get('status')}]"
    v = f.get("value")
    if isinstance(v, dict):
        return v.get(key) if key else json.dumps(v, ensure_ascii=False)
    return v


# =============================================================================== workbook
def write_workbook(data, out_path) -> dict:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    js = canonical_json(data)
    js_sha = hashlib.sha256(js.encode("utf-8")).hexdigest()
    chunks = [js[i:i + CHUNK] for i in range(0, len(js), CHUNK)]
    dealers = data["dealers"]
    wb = Workbook()

    # ---------------------------------------------------------------- Summary
    ws = wb.active
    ws.title = "Summary"
    rep = data["report"]
    r = 1
    _put(ws, r, 1, rep["title"]).font = Font(bold=True, size=14); r += 2
    for k, v in [("Generated (UTC)", rep["generated_utc"]), ("Tool version", rep["tool_version"]),
                 ("Dealers audited", rep["dealer_count"]), ("Dealer list CSV SHA-256", ", ".join(rep["dealer_list_csv_sha256"])),
                 ("Evidence folder", rep["evidence_root"]), ("Evidence files", len(data["evidence_files"])),
                 ("Embedded JSON SHA-256", js_sha), ("Embedded JSON length (chars)", len(js)),
                 ("Embedded JSON chunks", len(chunks)),
                 ("Field revisions after collection", f"{len(data.get('field_revisions', []))} (see the Revisions sheet)"),
                 ("Note", rep["note"])]:
        _put(ws, r, 1, k).font = Font(bold=True); _put(ws, r, 2, v); r += 1

    r += 1
    _put(ws, r, 1, "Audit status (did we finish checking?) × Profile health (what did we find?)").font = Font(bold=True, size=12); r += 1
    healths = ["OK", "Gaps found", "Needs attention", "Unknown"]
    audits = ["Completed", "Partial", "Failed", "Not started", "In progress"]
    _put(ws, r, 1, "Audit status \\ Profile health").font = Font(bold=True)
    for i, h in enumerate(healths + ["Total"], 2):
        c = _put(ws, r, i, h); c.font = Font(bold=True); _fill(c, HEALTH_FILL.get(h))
    r += 1
    for a in audits:
        n = [sum(1 for d in dealers if d["audit_status"] == a and d["profile_health"] == h) for h in healths]
        if not sum(n):
            continue
        _fill(_put(ws, r, 1, a), AUDIT_FILL.get(a))
        for i, v in enumerate(n + [sum(n)], 2):
            _put(ws, r, i, v)
        r += 1
    _put(ws, r, 1, "Total").font = Font(bold=True)
    for i, h in enumerate(healths, 2):
        _put(ws, r, i, sum(1 for d in dealers if d["profile_health"] == h))
    _put(ws, r, len(healths) + 2, len(dealers)); r += 2

    _put(ws, r, 1, "Findings by type and severity").font = Font(bold=True, size=12); r += 1
    kinds = sorted({f["kind"] for d in dealers for f in d["findings"]})
    for i, h in enumerate(["Finding type", "High", "Medium", "Low", "Dealers affected"], 1):
        _put(ws, r, i, h).font = Font(bold=True)
    r += 1
    for k in kinds:
        cnt = [sum(1 for d in dealers for f in d["findings"] if f["kind"] == k and f["severity"] == s) for s in ("high", "medium", "low")]
        aff = sum(1 for d in dealers if any(f["kind"] == k for f in d["findings"]))
        for i, v in enumerate([k] + cnt + [aff], 1):
            _put(ws, r, i, v)
        r += 1
    r += 1
    review = [(d["gmc_record"].get("dealer_name"), d["gmc_record"].get("state"), item) for d in dealers for item in d["review_items"]]
    _put(ws, r, 1, f"Remaining review items ({len(review)})").font = Font(bold=True, size=12); r += 1
    for i, h in enumerate(["Dealer", "State", "Review item"], 1):
        _put(ws, r, i, h).font = Font(bold=True)
    r += 1
    for row in review:
        for i, v in enumerate(row, 1):
            c = _put(ws, r, i, v); c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    r += 1
    _put(ws, r, 1, "How to read this report").font = Font(bold=True, size=12); r += 1
    for k, v in [("Audit status", "Completed = all routes ran and every field was read; Partial = finished but a field read failed or a layout change was flagged; Failed = collection never succeeded (no health verdict is given)."),
                 ("Profile health", "OK = no issues; Gaps found = missing/conflicting information or secondary issues; Needs attention = customers may not reach the store (no profile, closed listing, broken website on the main listing); Unknown = audit did not complete."),
                 *[(f"Field: {k}", v) for k, v in rep["field_statuses"].items()],
                 ("Rebuild the JSON", "Join the 'chunk_text' cells on the JSON sheet in chunk_no order; the SHA-256 of the UTF-8 result must equal the value above. Or run: python -m audit report --check <this file>")]:
        _put(ws, r, 1, k).font = Font(bold=True)
        c = _put(ws, r, 2, v); c.alignment = Alignment(wrap_text=True, vertical="top"); r += 1
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 70
    for col in "CDEF":
        ws.column_dimensions[col].width = 16

    # ---------------------------------------------------------------- Dealers
    ws = wb.create_sheet("Dealers")
    hdr = ["GM dealer ID", "Dealer (GMC record)", "City", "State", "Audit status", "Profile health", "Profiles found",
           "Roles", "High", "Medium", "Low", "Key findings", "Recommended actions", "Review items", "Attempts",
           "Final disposition", "Primary Google profile ID", "Primary source URL"]
    rows = []
    for d in dealers:
        prim = next((p for p in d["profiles"] if p["role"] == "primary"), None)
        g = d["gmc_record"]
        rows.append([d["dealer_id"], g.get("dealer_name"), g.get("city"), g.get("state"), d["audit_status"],
                     d["profile_health"], len(d["profiles"]),
                     ", ".join(f"{p['role']}" for p in d["profiles"]) or None,
                     d["counts"]["high"], d["counts"]["medium"], d["counts"]["low"],
                     "\n".join(f"[{f['severity']}] {f['kind']}: {f['profile_name'] or ''}" for f in d["findings"]) or "None",
                     "\n".join(dict.fromkeys(f["recommended_action"] for f in d["findings"])) or "No action needed",
                     "\n".join(d["review_items"]) or None, len(d["attempts"]), d["final_disposition"],
                     prim["google_profile_id"] if prim else None, prim["source_url"] if prim else None])
    _table(ws, hdr, rows, {"Dealer (GMC record)": 34, "Key findings": 55, "Recommended actions": 70, "Review items": 55,
                           "Final disposition": 40, "Primary source URL": 50, "Roles": 30, "Primary Google profile ID": 26},
           wrap_cols={"Key findings", "Recommended actions", "Review items", "Roles", "Final disposition"})
    for i in range(2, len(rows) + 2):
        _fill(ws.cell(i, 5), AUDIT_FILL.get(ws.cell(i, 5).value))
        _fill(ws.cell(i, 6), HEALTH_FILL.get(ws.cell(i, 6).value))

    # ---------------------------------------------------------------- Findings
    ws = wb.create_sheet("Findings")
    hdr = ["GM dealer ID", "Dealer", "State", "Severity", "Finding", "Google profile", "Role", "Google profile ID",
           "Detail", "Recommended action", "Evidence folders"]
    rows = [[d["dealer_id"], d["gmc_record"].get("dealer_name"), d["gmc_record"].get("state"), f["severity"], f["kind"],
             f["profile_name"], f["role"], f["google_profile_id"], f["detail"], f["recommended_action"],
             "\n".join(f["evidence_dirs"])] for d in dealers for f in d["findings"]]
    _table(ws, hdr, rows, {"Dealer": 30, "Google profile": 34, "Detail": 70, "Recommended action": 60,
                           "Evidence folders": 60, "Finding": 24, "Google profile ID": 26},
           wrap_cols={"Detail", "Recommended action", "Evidence folders"})
    for i in range(2, len(rows) + 2):
        _fill(ws.cell(i, 4), SEV_FILL.get(ws.cell(i, 4).value))

    # ---------------------------------------------------------------- Profiles
    ws = wb.create_sheet("Profiles")
    hdr = ["GM dealer ID", "Dealer", "Google profile ID", "Role", "Google name", "Google address", "Google category",
           "Phone (Google)", "Website (Google)", "Weekly hours (Google)", "Business status", "Claim status", "Located in",
           "Website check", "Website final URL", "Redirect chain", "Discovery route", "Attribution reasons",
           "Source URL", "Collected (UTC)", "Evidence folders"]
    rows = []
    for d in dealers:
        for p in d["profiles"]:
            f, wc = p["fields"], p["website_check"]
            rows.append([d["dealer_id"], d["gmc_record"].get("dealer_name"), p["google_profile_id"], p["role"],
                         _fv(f.get("name")), _fv(f.get("address")), _fv(f.get("category")),
                         _fv(f.get("phone"), "display"), _fv(f.get("website"), "href"),
                         _hours_text(f.get("hours")) or _fv(f.get("hours")), p["business_status"], p["claim_status"],
                         p["located_in"], wc.get("verdict") or wc.get("reason"), wc.get("final_url"),
                         " -> ".join(wc.get("redirect_chain") or []) or None, p["discovery_route"],
                         "; ".join(p["attribution"].get("reasons", [])), p["source_url"], p["collected_utc"],
                         "\n".join(p["evidence_dirs"])])
    _table(ws, hdr, rows, {"Dealer": 30, "Google name": 34, "Google address": 40, "Website (Google)": 40,
                           "Weekly hours (Google)": 50, "Website final URL": 40, "Redirect chain": 50,
                           "Attribution reasons": 60, "Source URL": 50, "Evidence folders": 55, "Google profile ID": 26},
           wrap_cols={"Weekly hours (Google)", "Attribution reasons", "Evidence folders", "Redirect chain"})

    # ---------------------------------------------------------------- Fields
    ws = wb.create_sheet("Fields")
    hdr = ["GM dealer ID", "Dealer", "Google profile ID", "Google name", "Role", "Field", "Status", "Value (as displayed on Google)",
           "Note", "Supporting text / control (HTML)"]
    rows = []
    for d in dealers:
        for p in d["profiles"]:
            for fname in F.FIELDS:
                f = p["fields"].get(fname) or {"status": "not_collected"}
                v = f.get("value")
                if fname == "hours" and f.get("status") == "displayed":
                    v = _hours_text(f)
                rows.append([d["dealer_id"], d["gmc_record"].get("dealer_name"), p["google_profile_id"], p["google_name"],
                             p["role"], fname, f.get("status"), v, f.get("note"), f.get("supporting_text")])
    _table(ws, hdr, rows, {"Dealer": 28, "Google name": 32, "Value (as displayed on Google)": 50, "Note": 40,
                           "Supporting text / control (HTML)": 80, "Google profile ID": 26},
           wrap_cols={"Value (as displayed on Google)", "Note"})
    fill = {"displayed": "C6EFCE", "explicitly_missing": "FFC7CE", "not_observed": "FFEB9C", "collection_failure": "D9D9D9"}
    for i in range(2, len(rows) + 2):
        _fill(ws.cell(i, 7), fill.get(ws.cell(i, 7).value))

    # ---------------------------------------------------------------- Rejected candidates
    ws = wb.create_sheet("Rejected candidates")
    hdr = ["GM dealer ID", "Dealer", "Google profile ID", "Google name", "Google address", "Google category",
           "Why rejected", "Distance (mi)", "Discovery route", "Source URL", "Evidence folders"]
    rows = [[d["dealer_id"], d["gmc_record"].get("dealer_name"), c["google_profile_id"], c["google_name"],
             c["google_address"], c["google_category"], "; ".join(c["attribution"].get("reasons", [])),
             c["attribution"].get("distance_mi"), c["discovery_route"], c["source_url"], "\n".join(c["evidence_dirs"])]
            for d in dealers for c in d["rejected_candidates"]]
    _table(ws, hdr, rows, {"Dealer": 28, "Google name": 34, "Google address": 40, "Why rejected": 70,
                           "Source URL": 50, "Evidence folders": 55, "Google profile ID": 26}, wrap_cols={"Why rejected"})

    # ---------------------------------------------------------------- Route observations
    ws = wb.create_sheet("Route observations")
    hdr = ["GM dealer ID", "Dealer", "Attempt ID", "Route", "Query", "Outcome", "HTTP status", "Detail", "Candidates",
           "URL", "Observed (UTC)", "Evidence folder"]
    rows = [[d["dealer_id"], d["gmc_record"].get("dealer_name"), o["attempt_id"], o["route"], o["query"], o["outcome"],
             o["http_status"], o["detail"], len(o["candidates"]), o["url"], o["observed_utc"], o["evidence_dir"]]
            for d in dealers for o in d["observations"]]
    _table(ws, hdr, rows, {"Dealer": 28, "Query": 40, "URL": 50, "Evidence folder": 50, "Detail": 30})
    ofill = {"ok": None, "challenge_page": "FFC7CE", "timeout": "FFC7CE", "layout_changed": "FFEB9C", "no_results": "FFEB9C"}
    for i in range(2, len(rows) + 2):
        _fill(ws.cell(i, 6), ofill.get(ws.cell(i, 6).value))

    # ---------------------------------------------------------------- Attempt history (exception history)
    ws = wb.create_sheet("Attempt history")
    hdr = ["GM dealer ID", "Dealer", "Attempt ID", "Attempt #", "Worker", "Role", "Started (UTC)", "Ended (UTC)",
           "Outcome", "What failed", "Error message", "What was decided (retry)", "Final job status", "Final disposition"]
    rows = [[d["dealer_id"], d["gmc_record"].get("dealer_name"), a["attempt_id"], a["attempt_no"], a["worker_id"],
             a["worker_role"], a["started_utc"], a["ended_utc"], a["outcome"], a["error_type"],
             (a["error_message"] or "").split("\nTraceback")[0] or None, a["retry_decision"], d["job_status"],
             d["final_disposition"]] for d in dealers for a in d["attempts"]]
    _table(ws, hdr, rows, {"Dealer": 28, "Error message": 60, "What was decided (retry)": 45, "Final disposition": 40},
           wrap_cols={"Error message", "What was decided (retry)"})
    afill = {"success": "C6EFCE", "error": "FFC7CE", "abandoned": "FFEB9C"}
    for i in range(2, len(rows) + 2):
        _fill(ws.cell(i, 9), afill.get(ws.cell(i, 9).value))

    # ---------------------------------------------------------------- Evidence
    ws = wb.create_sheet("Evidence")
    hdr = ["Evidence ID", "GM dealer ID", "Attempt ID", "Google profile ID", "Capture", "Kind", "Path (under evidence folder)",
           "SHA-256", "Bytes", "Source URL", "Created (UTC)"]
    rows = [[e["evidence_id"], e["dealer_id"], e["attempt_id"], e["google_profile_id"], e["label"], e["kind"], e["path"],
             e["sha256"], e["bytes"], e["source_url"], e["created_utc"]] for e in data["evidence_files"]]
    _table(ws, hdr, rows, {"Path (under evidence folder)": 70, "SHA-256": 68, "Source URL": 50, "Capture": 34,
                           "Google profile ID": 26})

    # ---------------------------------------------------------------- Revisions
    ws = wb.create_sheet("Revisions")
    hdr = ["Revision ID", "GM dealer ID", "Dealer", "Google profile ID", "Google name", "Field", "Old status",
           "New status", "Proof (new)", "Reason", "Code commit", "Re-read from (saved evidence)",
           "New evidence folder", "Revised (UTC)"]
    rows = [[r["revision_id"], r["dealer_id"], r["dealer_name"], r["google_profile_id"], r["google_name"],
             r["field_name"], r["old_status"], r["new_status"], (r["new_support"] or {}).get("support"),
             r["reason"], r["code_commit"], "\n".join(r["source_evidence"]), r["new_evidence_dir"], r["revised_utc"]]
            for r in data.get("field_revisions", [])]
    _table(ws, hdr, rows, {"Dealer": 28, "Google name": 34, "Reason": 70, "Re-read from (saved evidence)": 60,
                           "New evidence folder": 50, "Google profile ID": 26, "Proof (new)": 26},
           wrap_cols={"Reason", "Re-read from (saved evidence)"})

    # ---------------------------------------------------------------- JSON
    ws = wb.create_sheet("JSON")
    _put(ws, 1, 1, "Full report JSON (UTF-8). Join chunk_text cells in chunk_no order; SHA-256 must match:").font = Font(bold=True)
    _put(ws, 1, 2, js_sha)
    _put(ws, 2, 1, "Total characters"); _put(ws, 2, 2, len(js))
    _put(ws, 3, 1, "Chunks"); _put(ws, 3, 2, len(chunks))
    _put(ws, 5, 1, "chunk_no").font = Font(bold=True)
    _put(ws, 5, 2, "chunk_text").font = Font(bold=True)
    for i, ch in enumerate(chunks, 1):
        _put(ws, 5 + i, 1, i)
        c = ws.cell(row=5 + i, column=2, value=ch)        # raw JSON text, never cleaned or truncated
        c.data_type = "s"
    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 120

    wb.save(out_path)
    return {"path": str(out_path), "json_sha256": js_sha, "json_chars": len(js), "chunks": len(chunks),
            "dealers": len(dealers), "findings": sum(len(d["findings"]) for d in dealers),
            "profiles": sum(len(d["profiles"]) for d in dealers), "evidence_files": len(data["evidence_files"])}


def check_workbook(path) -> dict:
    """Rebuild the embedded JSON from the workbook and compare its SHA-256 with the stored one."""
    wb = load_workbook(path, read_only=True)
    ws = wb["JSON"]
    stored = ws.cell(1, 2).value
    n = int(ws.cell(3, 2).value)
    parts = []
    for row in ws.iter_rows(min_row=6, max_row=5 + n, max_col=2, values_only=True):
        parts.append((int(row[0]), row[1] or ""))
    parts.sort()
    js = "".join(p[1] for p in parts)
    actual = hashlib.sha256(js.encode("utf-8")).hexdigest()
    ok = actual == stored and [p[0] for p in parts] == list(range(1, n + 1))
    parsed = None
    try:
        parsed = json.loads(js)
    except Exception as e:
        ok = False
        parsed = {"error": str(e)}
    return {"stored_sha256": stored, "rebuilt_sha256": actual, "chunks": n, "chars": len(js), "valid_json": isinstance(parsed, dict) and "dealers" in parsed,
            "dealers_in_json": len(parsed.get("dealers", [])) if isinstance(parsed, dict) else 0, "passed": ok, "json": js}
