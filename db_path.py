"""
db_path.py — Which database file the app uses.

Normal use:   data/harvest.db  (your real records)
Demo:         HARVEST_DB=demo python app.py   ->  data/demo.db
Public demo:  HARVEST_PUBLIC=1 (hosted copies) -> a fresh copy of demo_data/demo.db.gz,
              reset every few hours, with Claude and uploads switched off.
"""

import gzip
import os
import shutil
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).parent
DATA_DIR = ROOT / "data"
PUBLIC_BUNDLE = ROOT / "demo_data" / "demo.db.gz"
PUBLIC_RESET_HOURS = float(os.environ.get("HARVEST_RESET_HOURS", "6"))


def is_public() -> bool:
    return os.environ.get("HARVEST_PUBLIC", "").strip().lower() in ("1", "true", "yes")


def _public_db() -> Path:
    return Path(os.environ.get("HARVEST_PUBLIC_DB") or Path(tempfile.gettempdir()) / "harvest-public-demo.db")


def db_file() -> Path:
    if is_public():
        return _public_db()
    v = os.environ.get("HARVEST_DB", "").strip()
    if not v:
        return DATA_DIR / "harvest.db"
    if v == "demo":
        return DATA_DIR / "demo.db"
    p = Path(v)
    return p if p.is_absolute() else ROOT / p


def is_demo() -> bool:
    return is_public() or db_file().name == "demo.db"


def reset_public_db(force=False) -> bool:
    """Unpack a fresh demo database if there is none or it is older than PUBLIC_RESET_HOURS.
    Returns True if it was reset. Visitors' changes are thrown away on reset."""
    if not is_public():
        return False
    path = _public_db()
    marker = path.with_suffix(".reset")      # the db file's own mtime changes on every write
    try:
        last = float(marker.read_text())
    except (OSError, ValueError):
        last = 0.0
    if not force and path.exists() and time.time() - last < PUBLIC_RESET_HOURS * 3600:
        return False
    tmp = path.with_suffix(".tmp")
    with gzip.open(PUBLIC_BUNDLE, "rb") as src, open(tmp, "wb") as dst:
        shutil.copyfileobj(src, dst)
    os.replace(tmp, path)
    # Restart the staged cold-room story (rot in Chamber 2, ethylene in Chamber 5) from now.
    import storage_monitor
    storage_monitor.simulate()
    marker.write_text(str(time.time()))
    return True
