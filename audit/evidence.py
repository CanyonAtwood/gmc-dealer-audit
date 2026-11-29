"""
Evidence store: saved proof files, SHA-256 hashes and integrity checks (Step 6).

Started in Step 5 with redaction: pages captured while signed in carry the signed-in Google
account's email, display name, first name and avatar URL. We blank those out BEFORE saving or
hashing, and record how many replacements were made, so the evidence is shareable and stays
honest about what was changed. Business data is never altered.
"""
import re

REDACTED = "[REDACTED_SIGNED_IN_ACCOUNT]"
REDACTED_AVATAR = "[REDACTED_ACCOUNT_AVATAR]"

# Google ACCOUNT avatars live under googleusercontent.com/a/ (business photos use other paths).
# Matches with or without 'https:' (pages also use protocol-relative //lh3...). This also blanks
# public reviewers' avatars, which are personal data of third parties, not business data.
AVATAR = re.compile(r"(?:https?:)?//lh\d\.googleusercontent\.com/a[-/][A-Za-z0-9_\-./=]+")


def account_identities(html: str) -> set[str]:
    """Find the signed-in account's email and display name (and first name) in a Google page."""
    ids = set()
    for m in re.finditer(r'<meta name="og-profile-acct" content="([^"]+)"', html or ""):
        ids.add(m.group(1))
    for m in re.finditer(r'aria-label="Google Account: ([^"(]+?)\s*\(([^)"]+@[^)"]+)\)', html or ""):
        ids.add(m.group(1).strip())
        ids.add(m.group(2).strip())
    # the display name's first word also appears on its own (e.g. a JSON string "First")
    for i in list(ids):
        if "@" not in i and " " in i:
            ids.add(i.split()[0])
    return {i for i in ids if len(i) >= 3}


def _replace_quoted(html: str, word: str) -> tuple[str, int]:
    """Replace a single word only where it is a whole quoted/tagged value, e.g. "First" or >First<."""
    pattern = re.compile("([\"'>])" + re.escape(word) + "([\"'<])")
    return pattern.subn(lambda m: m.group(1) + REDACTED + m.group(2), html)


def redact_account(html: str, extra: set[str] | None = None) -> tuple[str, dict]:
    """Return (redacted_html, report). The report lists how many replacements were made."""
    ids = account_identities(html) | (extra or set())
    report = {"identities_found": len(ids), "replacements": 0}
    for ident in sorted(ids, key=len, reverse=True):
        if "@" in ident or " " in ident:
            n = html.count(ident)
            html = html.replace(ident, REDACTED)
        else:
            html, n = _replace_quoted(html, ident)
        report["replacements"] += n
    html, n = AVATAR.subn(REDACTED_AVATAR, html)
    report["avatar_urls"] = n
    report["replacements"] += n
    return html, report


# =====================================================================================
# Evidence store (Step 6)
# =====================================================================================
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

MANIFEST = "manifest.jsonl"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _slug(s: str, n: int = 40) -> str:
    return (re.sub(r"[^A-Za-z0-9]+", "_", s or "").strip("_") or "item")[:n]


class EvidenceWriter:
    """
    Saves proof for ONE attempt of ONE dealer:  <root>/<dealer_id>/attempt_<NN>_id<attempt_id>/<seq>_<label>/
    Files are created with exclusive mode ('xb'), so an existing evidence file can never be overwritten.
    Every file's SHA-256 goes into the database (evidence_files) AND the root manifest.jsonl.
    """

    def __init__(self, con, root, dealer_id, attempt_id, attempt_no):
        self.con, self.root = con, Path(root)
        self.dealer_id, self.attempt_id, self.attempt_no = dealer_id, attempt_id, attempt_no
        self.dir = self.root / str(dealer_id) / f"attempt_{attempt_no:02d}_id{attempt_id}"
        self.seq = 0
        self.known_ids: set[str] = set()

    def _write(self, folder: Path, name: str, data: bytes, kind: str, profile_id=None) -> dict:
        from . import db as _db                         # local import: db imports nothing from here
        path = folder / name
        with open(path, "xb") as f:                     # write-once
            f.write(data)
        rel = path.relative_to(self.root).as_posix()
        rec = {"path": rel, "sha256": sha256_bytes(data), "bytes": len(data), "kind": kind,
               "dealer_id": self.dealer_id, "attempt_id": self.attempt_id,
               "google_profile_id": profile_id, "created_utc": utc_now()}
        with _db.locked(self.con):                      # one writer at a time across all workers
            self.con.execute(
                "INSERT INTO evidence_files (dealer_id, attempt_id, google_profile_id, kind, path, sha256, "
                "bytes, created_utc) VALUES (?,?,?,?,?,?,?,?)",
                (self.dealer_id, self.attempt_id, profile_id, kind, rel, rec["sha256"], rec["bytes"],
                 rec["created_utc"]))
            with open(self.root / MANIFEST, "a", encoding="utf-8") as m:
                m.write(json.dumps(rec, sort_keys=True) + "\n")
        return rec

    def capture(self, page, label, meta=None, extracted=None, profile_id=None,
                html=True, screenshot=True) -> dict:
        """Save page.html (redacted) + screenshot.png + extracted.json + meta.json. Returns the folder + files."""
        self.seq += 1
        folder = self.dir / f"{self.seq:02d}_{_slug(label)}"
        folder.mkdir(parents=True, exist_ok=False)
        files, info = [], {}
        url = None
        try:
            url = page.url
        except Exception:
            pass
        if html:
            try:
                raw = page.content()
                self.known_ids |= account_identities(raw)
                red, rep = redact_account(raw, self.known_ids)
                info["redaction"] = rep
                files.append(self._write(folder, "page.html", red.encode("utf-8"), "html", profile_id))
            except Exception as e:
                info["html_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        if screenshot:
            try:
                files.append(self._write(folder, "screenshot.png", page.screenshot(timeout=15000),
                                         "screenshot", profile_id))
            except Exception as e:
                info["screenshot_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        if extracted is not None:
            files.append(self._write(folder, "extracted.json",
                                     json.dumps(extracted, indent=1, ensure_ascii=False, default=str).encode("utf-8"),
                                     "extracted", profile_id))
        meta_doc = {"dealer_id": self.dealer_id, "attempt_id": self.attempt_id, "attempt_no": self.attempt_no,
                    "google_profile_id": profile_id, "label": label, "source_url": url,
                    "collected_utc": utc_now(), **info, **(meta or {}),
                    "files": {f["path"].rsplit("/", 1)[-1]: f["sha256"] for f in files}}
        files.append(self._write(folder, "meta.json",
                                 json.dumps(meta_doc, indent=1, ensure_ascii=False, default=str).encode("utf-8"),
                                 "meta", profile_id))
        return {"dir": folder.relative_to(self.root).as_posix(), "files": files}


def verify(root, con=None) -> dict:
    """
    Re-hash every file listed in <root>/manifest.jsonl.
      OK        hash matches
      MODIFIED  file exists but its SHA-256 changed
      MISSING   listed but gone
      UNLISTED  an evidence file in the folder that the manifest doesn't know about
    With `con`, the manifest is also cross-checked against the database's evidence_files table.
    """
    root = Path(root)
    man = root / MANIFEST
    out = {"root": str(root), "ok": 0, "modified": [], "missing": [], "unlisted": [], "db_mismatch": []}
    if not man.exists():
        out["error"] = f"no {MANIFEST} in {root}"
        return out
    listed = {}
    for line in man.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            listed[r["path"]] = r
    for rel, r in listed.items():
        p = root / rel
        if not p.exists():
            out["missing"].append(rel)
        elif sha256_file(p) != r["sha256"]:
            out["modified"].append({"path": rel, "expected": r["sha256"], "actual": sha256_file(p)})
        else:
            out["ok"] += 1
    for p in root.rglob("*"):
        if p.is_file() and p.name not in (MANIFEST, ".gitkeep"):
            rel = p.relative_to(root).as_posix()
            if rel not in listed:
                out["unlisted"].append(rel)
    if con is not None:
        db_rows = {r[0]: r[1] for r in con.execute("SELECT path, sha256 FROM evidence_files")}
        for rel, h in db_rows.items():
            if rel not in listed:
                out["db_mismatch"].append({"path": rel, "problem": "in database, not in manifest"})
            elif listed[rel]["sha256"] != h:
                out["db_mismatch"].append({"path": rel, "problem": "database and manifest hashes differ"})
        for rel in listed:
            if rel not in db_rows:
                out["db_mismatch"].append({"path": rel, "problem": "in manifest, not in database"})
    out["files_listed"] = len(listed)
    out["passed"] = not (out["modified"] or out["missing"] or out["unlisted"] or out["db_mismatch"])
    return out
