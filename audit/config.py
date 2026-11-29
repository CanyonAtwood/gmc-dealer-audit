"""All folder and file locations in one place, so nothing is hard-coded elsewhere."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
EVIDENCE_DIR = ROOT / "evidence"
REPORTS_DIR = ROOT / "reports"
STATE_DIR = ROOT / "state"

DEALERS_CSV = DATA_DIR / "audit_dealers.csv"   # the locked input list
DB_PATH = STATE_DIR / "audit.db"                # job tracking database

DEFAULT_WORKERS = 2
AUTH_STATE = STATE_DIR / "google_auth.json"     # saved Google login (never committed: state/ is gitignored)
