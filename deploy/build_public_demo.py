"""
Build demo_data/demo.db.gz: the made-up demo database, slimmed for publishing.

Run after seed_demo.py:   python deploy/build_public_demo.py

- Starts from data/demo.db (never touches data/harvest.db).
- Refuses to run if any of the real database's people appear in it.
- Keeps full Kalimati history for the four series the price model uses; other
  produce from 2020 on (enough for Ask and the planner).
- Drops sensor readings (regenerated on start) and the scraper log.
"""
import gzip
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from price_model import SERIES  # noqa: E402

DEMO = ROOT / "data" / "demo.db"
REAL = ROOT / "data" / "harvest.db"
OUT = ROOT / "demo_data" / "demo.db.gz"
OTHER_PRODUCE_FROM = "2020-01-01"

# Public copies use round illustrative figures, not the business's own settings.
PUBLIC_SETTINGS = {"loan_emi_monthly": "350000"}


def real_names():
    if not REAL.exists():
        return set()
    c = sqlite3.connect(f"file:{REAL}?mode=ro", uri=True)
    names = set()
    for t in ("customers", "suppliers", "employees"):
        try:
            names |= {r[0].strip().lower() for r in c.execute(f"SELECT name FROM {t}") if r[0]}
        except sqlite3.OperationalError:
            pass
    c.close()
    return names


def main():
    if not DEMO.exists():
        sys.exit("data/demo.db not found: run python seed_demo.py first.")
    tmp = Path(tempfile.mkdtemp()) / "demo.db"
    shutil.copy(DEMO, tmp)
    c = sqlite3.connect(tmp)

    leaked = set()
    for t in ("customers", "suppliers", "employees"):
        leaked |= {r[0] for r in c.execute(f"SELECT name FROM {t}") if r[0] and r[0].strip().lower() in real_names()}
    if leaked:
        sys.exit(f"Refusing to publish: real names found in demo data: {sorted(leaked)}")

    keep = [n for s in SERIES.values() for n in s["names"]]
    c.execute(f"DELETE FROM kalimati_raw WHERE price_date < ? AND name NOT IN ({','.join('?' * len(keep))})",
              [OTHER_PRODUCE_FROM, *keep])
    c.execute("DELETE FROM kalimati_fetch_log")
    c.execute("DELETE FROM sensor_readings")
    for k, v in PUBLIC_SETTINGS.items():
        c.execute("UPDATE settings SET value = ? WHERE key = ?", (v, k))
    # The day the made-up records end; the public app shifts them forward to "today".
    # (the day seed_demo.py ran: it writes records up to that day)
    snap = c.execute("SELECT date(MAX(created_at)) FROM sales").fetchone()[0]
    c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('demo_snapshot_date', ?)", (snap,))
    c.commit()
    c.execute("VACUUM")
    c.close()

    OUT.parent.mkdir(exist_ok=True)
    with open(tmp, "rb") as src, gzip.open(OUT, "wb", compresslevel=9) as dst:
        shutil.copyfileobj(src, dst)
    print(f"Records end {snap}.")
    print(f"Wrote {OUT.relative_to(ROOT)}: {OUT.stat().st_size / 1e6:.1f} MB "
          f"(from {tmp.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
