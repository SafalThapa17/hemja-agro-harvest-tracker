"""
market_data.py — Kalimati wholesale prices for the "When to sell" page.

Sources
  * 2013-06-16 .. 2023-09-28: the earlier potato-market-optimizer database
    (English commodity names), imported once with `import-history`.
  * 2023-09 onwards: downloaded day by day from kalimatimarket.gov.np
    (Nepali commodity names). Every page shows the BS date it is for; a day is
    stored only if that date matches the day we asked for.

Command line
  python market_data.py import-history [path/to/kalimati_prices.db]
  python market_data.py backfill 2023-09-01 2026-12-13
  python market_data.py update          # fetch any missing recent days
  python market_data.py status
"""

import re
import sqlite3
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import nepali_datetime
import requests

from db_path import db_file
DB_PATH = db_file()
OLD_DB = Path.home() / "Desktop" / "potato-market-optimizer" / "data" / "kalimati_prices.db"
URL = "https://kalimatimarket.gov.np/price"
REQUEST_GAP_SECONDS = 1.0

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_BS_MONTHS = {
    "बैशाख": 1, "वैशाख": 1, "बैसाख": 1,
    "जेठ": 2, "जेष्ठ": 2, "ज्येष्ठ": 2,
    "असार": 3, "आषाढ": 3, "असाढ": 3,
    "साउन": 4, "श्रावण": 4, "सावन": 4,
    "भदौ": 5, "भाद्र": 5,
    "असोज": 6, "आश्विन": 6, "असोझ": 6,
    "कात्तिक": 7, "कार्तिक": 7, "कातिक": 7,
    "मंसिर": 8, "मङ्सिर": 8, "मार्ग": 8, "मङ्गसिर": 8,
    "पुस": 9, "पौष": 9, "पूस": 9,
    "माघ": 10,
    "फागुन": 11, "फाल्गुन": 11, "फाल्गुण": 11, "फागुण": 11,
    "चैत": 12, "चैत्र": 12,
    "आषाढ़": 3, "श्रावन": 4, "भाद्रपद": 5, "आसोज": 6, "मङसिर": 8, "मंसीर": 8,
}


# ── Database ──────────────────────────────────────────────────────────────────

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_tables(conn=None):
    own = conn is None
    conn = conn or get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS kalimati_raw (
            price_date TEXT NOT NULL,
            name       TEXT NOT NULL,
            unit       TEXT,
            min_price  REAL,
            max_price  REAL,
            avg_price  REAL NOT NULL,
            source     TEXT NOT NULL,
            PRIMARY KEY (price_date, name)
        );
        CREATE TABLE IF NOT EXISTS kalimati_fetch_log (
            price_date TEXT PRIMARY KEY,
            status     TEXT NOT NULL,      -- ok | no_data | date_mismatch | error
            n_rows     INTEGER NOT NULL DEFAULT 0,
            detail     TEXT,
            fetched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS idx_kalimati_raw_name ON kalimati_raw(name, price_date);
    """)
    conn.commit()
    if own:
        conn.close()


def import_history(old_db=OLD_DB):
    """Copy the 2013-2023 history from the earlier project's database."""
    old_db = Path(old_db)
    if not old_db.exists():
        raise FileNotFoundError(f"History database not found: {old_db}")
    conn = get_conn()
    init_tables(conn)
    src = sqlite3.connect(old_db)
    rows = src.execute(
        "SELECT price_date, commodity, unit, min_price, max_price, avg_price FROM daily_prices"
    ).fetchall()
    src.close()
    conn.executemany(
        "INSERT OR IGNORE INTO kalimati_raw VALUES (?,?,?,?,?,?, 'history_2013_2023')", rows
    )
    conn.commit()
    n = conn.execute("SELECT COUNT(*) FROM kalimati_raw WHERE source='history_2013_2023'").fetchone()[0]
    conn.close()
    return n


# ── Scraping ──────────────────────────────────────────────────────────────────

def _num(text):
    s = text.translate(_DEV_DIGITS).replace("रू", "").replace("Rs", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_page(html):
    """Return (bs_date, rows). bs_date is (y, m, d), or the raw label text if
    the month name is not recognised, or None if the page shows no date."""
    bs = None
    m = re.search(r"वि\.सं\.\s*([^\s,<]+)\s*([०-९0-9]{1,2})\s*,\s*([०-९0-9]{4})", html)
    if m:
        if m.group(1) in _BS_MONTHS:
            bs = (int(m.group(3).translate(_DEV_DIGITS)), _BS_MONTHS[m.group(1)],
                  int(m.group(2).translate(_DEV_DIGITS)))
        else:
            bs = m.group(0)
    rows = []
    for name, unit, lo, hi, avg in re.findall(
        r"<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>\s*<td>([^<]*)</td>",
        html,
    ):
        a = _num(avg)
        if name.strip() and a is not None:
            rows.append((name.strip(), unit.strip(), _num(lo), _num(hi), a))
    return bs, rows


class KalimatiClient:
    def __init__(self):
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "Mozilla/5.0 (Macintosh) harvest-tracker-price-sync"
        self.token = None

    def _refresh_token(self):
        r = self.s.get(URL, timeout=30)
        r.raise_for_status()
        m = re.search(r'name="_token"\s+value="([^"]+)"', r.text)
        if not m:
            raise RuntimeError("Kalimati page layout changed: no form token found")
        self.token = m.group(1)

    def fetch(self, day: date):
        if self.token is None:
            self._refresh_token()
        for attempt in range(3):
            r = self.s.post(URL, data={"_token": self.token, "datePricing": day.isoformat()}, timeout=30)
            if r.status_code == 419:          # form token expired
                self._refresh_token()
                continue
            if r.status_code >= 500 and attempt < 2:
                time.sleep(3 * (attempt + 1))
                continue
            r.raise_for_status()
            return parse_page(r.text)
        raise RuntimeError(f"Kalimati kept refusing {day}")


def fetch_range(start: date, end: date, skip_done=True, progress=True):
    conn = get_conn()
    init_tables(conn)
    done = {r[0] for r in conn.execute(
        "SELECT price_date FROM kalimati_fetch_log WHERE status IN ('ok','no_data','date_mismatch')")}
    client = KalimatiClient()
    counts = {"ok": 0, "no_data": 0, "date_mismatch": 0, "error": 0, "skipped": 0}
    day = start
    while day <= end:
        iso = day.isoformat()
        if skip_done and iso in done:
            counts["skipped"] += 1
            day += timedelta(days=1)
            continue
        try:
            bs, rows = client.fetch(day)
            expected = nepali_datetime.date.from_datetime_date(day)
            if bs is None and not rows:
                status, detail = "no_data", "empty page"
            elif bs != (expected.year, expected.month, expected.day):
                status, detail, rows = "date_mismatch", f"page shows BS {bs}", []
            elif not rows:
                status, detail = "no_data", "no price rows"
            else:
                status, detail = "ok", None
            conn.executemany(
                "INSERT OR REPLACE INTO kalimati_raw VALUES (?,?,?,?,?,?, 'kalimatimarket.gov.np')",
                [(iso, *r) for r in rows],
            )
        except Exception as e:                # network trouble: log and move on
            status, detail, rows = "error", str(e)[:200], []
        conn.execute(
            "INSERT OR REPLACE INTO kalimati_fetch_log (price_date, status, n_rows, detail) VALUES (?,?,?,?)",
            (iso, status, len(rows), detail),
        )
        conn.commit()
        counts[status] += 1
        if progress:
            print(f"{iso}  {status:13s} {len(rows):3d} rows" + (f"  ({detail})" if detail else ""), flush=True)
        day += timedelta(days=1)
        time.sleep(REQUEST_GAP_SECONDS)
    conn.close()
    return counts


def update_recent(max_days=60, progress=False):
    """Fetch every day since the last successful download (up to max_days back)."""
    conn = get_conn()
    init_tables(conn)
    last = conn.execute("SELECT MAX(price_date) FROM kalimati_fetch_log WHERE status='ok'").fetchone()[0]
    conn.close()
    today = date.today()
    start = max(date.fromisoformat(last) + timedelta(days=1) if last else today - timedelta(days=max_days),
                today - timedelta(days=max_days))
    if start > today:
        return {"ok": 0}
    return fetch_range(start, today, skip_done=False, progress=progress)


def status():
    conn = get_conn()
    init_tables(conn)
    out = {
        "raw_rows": conn.execute("SELECT COUNT(*) FROM kalimati_raw").fetchone()[0],
        "by_source": [dict(r) for r in conn.execute(
            "SELECT source, COUNT(*) n, MIN(price_date) first, MAX(price_date) last FROM kalimati_raw GROUP BY source")],
        "fetch_log": [dict(r) for r in conn.execute(
            "SELECT status, COUNT(*) n FROM kalimati_fetch_log GROUP BY status")],
    }
    conn.close()
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "import-history":
        print("imported rows:", import_history(sys.argv[2] if len(sys.argv) > 2 else OLD_DB))
    elif cmd == "backfill":
        print(fetch_range(date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3])))
    elif cmd == "update":
        print(update_recent(progress=True))
    else:
        import json
        print(json.dumps(status(), indent=2, ensure_ascii=False))
