"""
db_path.py — Which database file the app uses.

Normal use:   data/harvest.db  (your real records)
Demo:         HARVEST_DB=demo python app.py   ->  data/demo.db
"""

import os
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"


def db_file() -> Path:
    v = os.environ.get("HARVEST_DB", "").strip()
    if not v:
        return DATA_DIR / "harvest.db"
    if v == "demo":
        return DATA_DIR / "demo.db"
    p = Path(v)
    return p if p.is_absolute() else Path(__file__).parent / p


def is_demo() -> bool:
    return db_file().name == "demo.db"
