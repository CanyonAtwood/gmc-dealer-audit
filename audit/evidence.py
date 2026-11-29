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
