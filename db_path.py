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


# Made-up business records whose dates move forward with the calendar. Kalimati prices are
# real market data and keep their true dates (shown as a snapshot).
SHIFT_COLUMNS = {
    "purchases": ["date"], "sales": ["date"], "expenses": ["date"], "wage_payments": ["payment_date"],
    "product_loss": ["date"], "storage_records": ["date_in", "season_start", "season_end"],
    "storage_withdrawals": ["withdrawal_date"], "storage_payments": ["payment_date"],
    "sale_payments": ["payment_date"], "electricity_bills": ["due_date", "paid_date"],
}


def snapshot_date(conn=None):
    """Last day of the made-up records as published (public mode), else None."""
    import sqlite3
    from datetime import date
    c = conn or sqlite3.connect(db_file())
    try:
        row = c.execute("SELECT value FROM settings WHERE key = 'demo_snapshot_date'").fetchone()
        return date.fromisoformat(row[0]) if row and row[0] else None
    except Exception:
        return None
    finally:
        if conn is None:
            c.close()


def price_snapshot_date():
    """In public mode: the date the Kalimati prices were captured (the original snapshot)."""
    import sqlite3
    from datetime import date
    if not is_public():
        return None
    c = sqlite3.connect(db_file())
    try:
        row = c.execute("SELECT value FROM settings WHERE key = 'price_snapshot_date'").fetchone()
        return date.fromisoformat(row[0]) if row and row[0] else None
    except Exception:
        return None
    finally:
        c.close()


def shift_demo_dates(path):
    """Move the made-up records forward so their last day is today."""
    import sqlite3
    from datetime import date
    c = sqlite3.connect(path)
    snap = snapshot_date(c)
    if snap is None:
        c.close()
        return 0
    days = (date.today() - snap).days
    c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('price_snapshot_date', ?)", (snap.isoformat(),))
    if days > 0:
        mod = f"+{days} days"
        for table, cols in SHIFT_COLUMNS.items():
            try:
                for col in cols:
                    c.execute(f"UPDATE {table} SET {col} = date({col}, ?) "
                              f"WHERE {col} GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]*'", (mod,))
            except sqlite3.OperationalError:
                pass      # table or column absent in this version
        for key in ("potato_season_start", "potato_season_end"):
            c.execute("UPDATE settings SET value = date(value, ?) WHERE key = ?", (mod, key))
        c.execute("UPDATE settings SET value = ? WHERE key = 'demo_snapshot_date'", (date.today().isoformat(),))
    c.commit()
    c.close()
    return days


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
    shift_demo_dates(path)
    # Restart the staged cold-room story (rot in Chamber 2, ethylene in Chamber 5) from now.
    import storage_monitor
    storage_monitor.simulate()
    marker.write_text(str(time.time()))
    return True
