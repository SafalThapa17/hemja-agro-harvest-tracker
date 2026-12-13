"""
storage_monitor.py — Cold room conditions: sensor readings, target ranges and a
Good / Watch / Act rating per room that feeds into the sell decision.

There are no physical sensors yet. `simulate` creates realistic demo readings
(15-minute intervals) including two problems for the demo:
  * early soft rot in a potato room (CO2, VOCs, temperature creep up), and
  * ethylene build-up in the apple room.
Real sensors can post readings to /monitor/api/readings instead.

Command line
  python storage_monitor.py simulate     # reset demo rooms and readings
  python storage_monitor.py status
"""

import math
import random
import sqlite3
import sys
import zlib
from datetime import datetime, timedelta
from pathlib import Path

from db_path import db_file
DB_PATH = db_file()
INTERVAL_MIN = 15
HISTORY_DAYS = 14

METRICS = {
    "temp_c":       {"label": "Temperature", "unit": "°C"},
    "rh_pct":       {"label": "Humidity", "unit": "%"},
    "co2_ppm":      {"label": "CO₂", "unit": "ppm"},
    "ethylene_ppm": {"label": "Ethylene", "unit": "ppm"},
    "voc_ppm":      {"label": "Rot gases (VOC)", "unit": "ppm"},
    "o2_pct":       {"label": "O₂", "unit": "%"},
}

# Target ranges. Each metric: ideal (lo, hi), watch (lo, hi); outside watch = act.
# None = no limit on that side. "ours" marks levels we set where sources give no number.
PROFILES = {
    "potato": {
        "temp_c":       {"ideal": (2.8, 4.4),  "watch": (1.5, 7.0),   "src": "UC IPM: seed 37–40 °F; Univ. of Idaho: 40 °F"},
        "rh_pct":       {"ideal": (90, 96),    "watch": (85, 98.5),   "src": "FAO: 90–96%; AAFC: ~95%"},
        "co2_ppm":      {"ideal": (None, 5000), "watch": (None, 10000), "src": "AHDB: stores typically 3,000–5,000 ppm"},
        "ethylene_ppm": {"ideal": (None, 1),   "watch": (None, 10),   "src": "ours: keep low; AHDB trials used 10 ppm"},
        "voc_ppm":      {"ideal": (None, 5),   "watch": (None, 20),   "src": "ours: rot gases (ethanol/ammonia) flag early soft rot"},
        "o2_pct":       {"ideal": (19, None),  "watch": (17, None),   "src": "ours: regular air storage"},
    },
    "apple": {
        "temp_c":       {"ideal": (-1.0, 1.5), "watch": (-1.5, 4.5),  "src": "UC Davis: 0 °C ± 1"},
        "rh_pct":       {"ideal": (90, 96),    "watch": (85, 98.5),   "src": "UC Davis: 90–95%"},
        "co2_ppm":      {"ideal": (None, 5000), "watch": (None, 10000), "src": "UC Davis: Fuji < 0.5%; UMD: < 1%"},
        "ethylene_ppm": {"ideal": (None, 1),   "watch": (None, 10),   "src": "ours: keep as low as possible (FAO)"},
        "voc_ppm":      {"ideal": (None, 5),   "watch": (None, 20),   "src": "ours"},
        "o2_pct":       {"ideal": (19, None),  "watch": (17, None),   "src": "ours: regular air storage"},
    },
}
# Extra weight loss assumed while a room is in "watch" condition (ours, adjustable later).
WATCH_EXTRA_LOSS_PCT_WEEK = 0.5

LEVELS = ["good", "watch", "act"]


def product_type(series_key):
    return "apple" if series_key.startswith("apple") else "potato"


# ── Database ──────────────────────────────────────────────────────────────────

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_tables(conn=None):
    own = conn is None
    conn = conn or get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS cold_rooms (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            name           TEXT NOT NULL UNIQUE,
            series_key     TEXT NOT NULL,          -- price series: potato_red, apple_fuji, ...
            quantity_kg    REAL NOT NULL DEFAULT 0,
            capacity_kg    REAL NOT NULL DEFAULT 200000,
            scenario       TEXT NOT NULL DEFAULT 'normal',   -- demo only: normal | rot | ethylene
            scenario_start TEXT,
            active         INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS sensor_readings (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            room_id      INTEGER NOT NULL REFERENCES cold_rooms(id),
            ts           TEXT NOT NULL,            -- local time, YYYY-MM-DDTHH:MM
            temp_c       REAL, rh_pct REAL, co2_ppm REAL,
            ethylene_ppm REAL, voc_ppm REAL, o2_pct REAL,
            source       TEXT NOT NULL DEFAULT 'sensor',
            UNIQUE(room_id, ts)
        );
        CREATE INDEX IF NOT EXISTS idx_readings_room_ts ON sensor_readings(room_id, ts);
    """)
    conn.commit()
    if own:
        conn.close()


def get_rooms(conn=None):
    own = conn is None
    conn = conn or get_conn()
    init_tables(conn)
    rows = [dict(r) for r in conn.execute("SELECT * FROM cold_rooms WHERE active = 1 ORDER BY id")]
    if own:
        conn.close()
    return rows


def add_reading(room_id, values, ts=None, source="sensor"):
    ts = ts or datetime.now().strftime("%Y-%m-%dT%H:%M")
    datetime.strptime(ts, "%Y-%m-%dT%H:%M")
    clean = {}
    for m in METRICS:
        v = values.get(m)
        clean[m] = None if v in (None, "") else float(v)
    conn = get_conn()
    init_tables(conn)
    if not conn.execute("SELECT 1 FROM cold_rooms WHERE id = ?", (room_id,)).fetchone():
        conn.close()
        raise ValueError(f"No cold room with id {room_id}")
    conn.execute(
        f"INSERT OR REPLACE INTO sensor_readings (room_id, ts, {', '.join(METRICS)}, source) "
        f"VALUES (?, ?, {', '.join('?' * len(METRICS))}, ?)",
        (room_id, ts, *clean.values(), source),
    )
    conn.commit()
    conn.close()


# ── Demo simulator ────────────────────────────────────────────────────────────

DEMO_ROOMS = [
    ("Chamber 1", "potato_red",   180000, "normal",   None),
    ("Chamber 2", "potato_red",   190000, "rot",      3.0),   # rot began 3 days ago
    ("Chamber 3", "potato_red",   150000, "normal",   None),
    ("Chamber 4", "potato_white", 170000, "normal",   None),
    ("Chamber 5", "apple_fuji",   120000, "ethylene", 4.0),   # build-up began 4 days ago
]

_BASE = {
    "potato": {"temp_c": 3.6, "rh_pct": 93.0, "co2_ppm": 3400, "ethylene_ppm": 0.15, "voc_ppm": 1.8, "o2_pct": 20.6},
    "apple":  {"temp_c": 0.4, "rh_pct": 92.5, "co2_ppm": 2600, "ethylene_ppm": 0.5,  "voc_ppm": 1.4, "o2_pct": 20.7},
}
_NOISE = {"temp_c": 0.12, "rh_pct": 0.6, "co2_ppm": 120, "ethylene_ppm": 0.05, "voc_ppm": 0.25, "o2_pct": 0.05}


def _sim_values(room, ts: datetime):
    ptype = product_type(room["series_key"])
    rng = random.Random(zlib.crc32(f"{room['id']}|{ts:%Y%m%d%H%M}".encode()))
    v = dict(_BASE[ptype])
    hour = ts.hour + ts.minute / 60
    v["temp_c"] += 0.25 * math.sin(2 * math.pi * (hour - 15) / 24)
    if ts.hour % 6 == 0 and ts.minute < 30:          # defrost cycle every 6 hours
        v["temp_c"] += 1.1
    if 2 <= ts.hour < 5:                               # night ventilation flushes CO2
        v["co2_ppm"] -= 900
        v["rh_pct"] -= 1.5
    for m, sd in _NOISE.items():
        v[m] += rng.gauss(0, sd)

    if room["scenario"] != "normal" and room["scenario_start"]:
        days = (ts - datetime.fromisoformat(room["scenario_start"])).total_seconds() / 86400
        if days > 0:
            if room["scenario"] == "rot":
                r = min(days / 3.0, 1.15)
                v["co2_ppm"] += 9500 * r ** 2
                v["voc_ppm"] += 30 * r ** 2.2
                v["temp_c"] += 0.9 * r
                v["rh_pct"] += 2.5 * r
                v["ethylene_ppm"] += 0.5 * r
                v["o2_pct"] -= 0.6 * r
            elif room["scenario"] == "ethylene":
                r = min(days / 4.0, 1.15)
                v["ethylene_ppm"] += 13 * r ** 1.6
                v["co2_ppm"] += 5200 * r
                v["voc_ppm"] += 1.5 * r
                v["o2_pct"] -= 0.3 * r
    v["rh_pct"] = min(v["rh_pct"], 99.5)
    for m in ("co2_ppm", "ethylene_ppm", "voc_ppm"):
        v[m] = max(v[m], 0.0)
    return {m: round(x, 2 if m in ("ethylene_ppm", "voc_ppm", "temp_c", "o2_pct") else 1) for m, x in v.items()}


def _slot(dt):
    return dt.replace(minute=dt.minute - dt.minute % INTERVAL_MIN, second=0, microsecond=0)


def simulate(reset=True):
    """Create the 5 demo rooms and 14 days of simulated readings up to now."""
    conn = get_conn()
    init_tables(conn)
    now = _slot(datetime.now())
    if reset:
        conn.execute("DELETE FROM sensor_readings WHERE source = 'simulated'")
        for name, key, qty, scenario, days_ago in DEMO_ROOMS:
            start = (now - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M") if days_ago else None
            conn.execute("""
                INSERT INTO cold_rooms (name, series_key, quantity_kg, scenario, scenario_start)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET series_key=excluded.series_key, quantity_kg=excluded.quantity_kg,
                    scenario=excluded.scenario, scenario_start=excluded.scenario_start, active=1
            """, (name, key, qty, scenario, start))
        conn.commit()
    n = _fill(conn, now - timedelta(days=HISTORY_DAYS), now)
    conn.close()
    return n


def top_up():
    """Add simulated readings from the last one up to now (keeps the demo live)."""
    conn = get_conn()
    init_tables(conn)
    last = conn.execute("SELECT MAX(ts) FROM sensor_readings WHERE source = 'simulated'").fetchone()[0]
    if not last:
        conn.close()
        return 0
    n = _fill(conn, datetime.fromisoformat(last) + timedelta(minutes=INTERVAL_MIN), _slot(datetime.now()))
    conn.close()
    return n


def _fill(conn, start, end):
    rooms = [dict(r) for r in conn.execute("SELECT * FROM cold_rooms WHERE active = 1")]
    rows, t = [], start
    while t <= end:
        for room in rooms:
            v = _sim_values(room, t)
            rows.append((room["id"], t.strftime("%Y-%m-%dT%H:%M"), *[v[m] for m in METRICS]))
        t += timedelta(minutes=INTERVAL_MIN)
    conn.executemany(
        f"INSERT OR IGNORE INTO sensor_readings (room_id, ts, {', '.join(METRICS)}, source) "
        f"VALUES (?, ?, {', '.join('?' * len(METRICS))}, 'simulated')", rows)
    conn.commit()
    return len(rows)


# ── Condition assessment ──────────────────────────────────────────────────────

def _level(value, band):
    lo_i, hi_i = band["ideal"]
    lo_w, hi_w = band["watch"]
    if value is None:
        return None
    if (lo_i is None or value >= lo_i) and (hi_i is None or value <= hi_i):
        return 0
    if (lo_w is None or value >= lo_w) and (hi_w is None or value <= hi_w):
        return 1
    return 2


def _median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = len(xs) // 2
    return xs[k] if len(xs) % 2 else (xs[k - 1] + xs[k]) / 2


def assess_room(room, readings):
    """readings: list of dicts ordered by ts (last ~4 days). Uses the median of
    the last 2 hours so a single spike (e.g. a defrost cycle) doesn't trigger."""
    profile = PROFILES[product_type(room["series_key"])]
    if not readings:
        return {"status": "no_data", "metrics": {}, "messages": ["No sensor readings yet."]}
    last_ts = datetime.fromisoformat(readings[-1]["ts"])
    recent = [r for r in readings if datetime.fromisoformat(r["ts"]) > last_ts - timedelta(hours=2)]
    past = [r for r in readings if last_ts - timedelta(days=3, hours=1) < datetime.fromisoformat(r["ts"]) <= last_ts - timedelta(days=3)]
    metrics, worst, messages = {}, 0, []
    for m, meta in METRICS.items():
        now_v = _median([r[m] for r in recent])
        if now_v is None:
            continue
        lvl = _level(now_v, profile[m])
        then_v = _median([r[m] for r in past]) if past else None
        change = (now_v / then_v) if then_v and then_v > 0 else None
        metrics[m] = {"value": round(now_v, 2), "level": LEVELS[lvl], "ideal": profile[m]["ideal"],
                      "watch": profile[m]["watch"], "src": profile[m]["src"],
                      "change_3d": round(change, 2) if change else None}
        worst = max(worst, lvl)
    # Rising rot gases or CO2 is an early warning even while still inside the range.
    for m in ("co2_ppm", "voc_ppm", "ethylene_ppm"):
        c = metrics.get(m, {}).get("change_3d")
        if c and c >= 2.0 and metrics[m]["level"] == "good":
            worst = max(worst, 1)
            metrics[m]["level"] = "watch"
    messages = _explain(room, metrics)
    return {"status": LEVELS[worst], "metrics": metrics, "messages": messages, "as_of": readings[-1]["ts"]}


def _explain(room, m):
    msgs = []
    ptype = product_type(room["series_key"])
    co2, voc, eth = m.get("co2_ppm", {}), m.get("voc_ppm", {}), m.get("ethylene_ppm", {})
    temp, rh = m.get("temp_c", {}), m.get("rh_pct", {})
    if voc.get("level") in ("watch", "act") and co2.get("level") in ("watch", "act"):
        msgs.append(f"Rot gases ({voc['value']:.0f} ppm) and CO₂ ({co2['value']:,.0f} ppm) are rising together. "
                    "This is an early sign of rot, usually before it can be seen. Inspect the stacks, "
                    + ("remove soft or wet tubers" if ptype == "potato" else "remove soft or bruised fruit")
                    + ", increase ventilation, and sell the affected lots first.")
    elif co2.get("level") in ("watch", "act"):
        msgs.append(f"CO₂ is {co2['value']:,.0f} ppm. Ventilate the room"
                    + (" (Fuji apples get internal browning above 0.5% / 5,000 ppm)." if ptype == "apple" else "."))
    if eth.get("level") in ("watch", "act"):
        if ptype == "apple":
            msgs.append(f"Ethylene is {eth['value']:.1f} ppm and climbing. The fruit is ripening faster than it should, "
                        "so it won't keep as long. Check the ethylene scrubber, ventilate, and plan to sell sooner.")
        else:
            msgs.append(f"Ethylene is {eth['value']:.1f} ppm. In potatoes this can affect sprouting and sugars; "
                        "check that no apples or ripening produce share the air.")
    elif voc.get("level") in ("watch", "act"):
        msgs.append(f"Rot gases are {voc['value']:.0f} ppm. Walk the room and check for wet or smelly spots.")
    if temp.get("level") in ("watch", "act"):
        msgs.append(f"Temperature is {temp['value']:.1f} °C, outside the target "
                    f"{_fmt_band(temp['ideal'])} °C. Check the cooling unit and door seals.")
    if rh.get("level") in ("watch", "act"):
        msgs.append(f"Humidity is {rh['value']:.0f}%. "
                    + ("Too dry: produce loses weight. Check the humidifier." if rh["value"] < 90
                       else "Very humid: risk of condensation and rot. Increase air circulation."))
    if not msgs:
        msgs.append("All readings are inside the target ranges.")
    return msgs


def _fmt_band(b):
    lo, hi = b
    if lo is None:
        return f"below {hi:g}"
    if hi is None:
        return f"above {lo:g}"
    return f"{lo:g}–{hi:g}"


def stock_by_series(conn):
    """Stock in the facility per price series, from the records:
    own stock (Inventory) and farmers' sacks still in storage (Storage)."""
    from planner import series_of_product
    own, farm = {}, {}
    for name, kg in conn.execute("SELECT name, current_stock_kg FROM products WHERE is_active = 1"):
        key = series_of_product(name)
        if key and kg and kg > 0:
            own[key] = own.get(key, 0) + kg
    for name, left, sacks_in, weight in conn.execute(
            "SELECT p.name, sr.sacks_remaining, sr.sacks_in, sr.weight_kg FROM storage_records sr "
            "JOIN products p ON p.id = sr.product_id WHERE sr.status = 'active' AND sr.sacks_remaining > 0"):
        key = series_of_product(name)
        per_sack = (weight / sacks_in) if weight and sacks_in else 50
        if key:
            farm[key] = farm.get(key, 0) + left * per_sack
    return own, farm


def allocate_stock(rooms, conn):
    """Split each product's stock across the rooms assigned to it (by capacity).
    A product with no room of its own goes to rooms of the same kind (apple with
    apple, potato with potato), never mixed: apples give off ethylene.
    Returns (source, {room_id: {series: {"own": kg, "farmers": kg}}}, unassigned)."""
    own, farm = stock_by_series(conn)
    if not own and not farm:
        return "manual", {}, {}
    alloc = {r["id"]: {} for r in rooms}
    unassigned = {}
    for key in sorted(set(own) | set(farm)):
        targets = [r for r in rooms if r["series_key"] == key] or \
                  [r for r in rooms if product_type(r["series_key"]) == product_type(key)]
        if not targets:
            unassigned[key] = own.get(key, 0) + farm.get(key, 0)
            continue
        cap = sum(r["capacity_kg"] for r in targets)
        for r in targets:
            share = r["capacity_kg"] / cap
            alloc[r["id"]][key] = {"own": own.get(key, 0) * share, "farmers": farm.get(key, 0) * share}
    return "records", alloc, unassigned


def room_overview(hours=72, with_summary=False):
    """All active rooms with their assessment and recent readings for charts."""
    top_up()
    conn = get_conn()
    rooms = get_rooms(conn)
    source, alloc, unassigned = allocate_stock(rooms, conn)
    cutoff = (datetime.now() - timedelta(days=4)).strftime("%Y-%m-%dT%H:%M")
    chart_cut = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
    out = []
    for room in rooms:
        if source == "records":
            contents = alloc.get(room["id"], {})
            room["quantity_kg"] = sum(v["own"] + v["farmers"] for v in contents.values())
        else:
            contents = {room["series_key"]: {"own": room["quantity_kg"], "farmers": 0}} if room["quantity_kg"] else {}
        room["contents"] = contents
        room["stock_source"] = source
        rs = [dict(r) for r in conn.execute(
            "SELECT * FROM sensor_readings WHERE room_id = ? AND ts > ? ORDER BY ts", (room["id"], cutoff))]
        a = assess_room(room, rs)
        chart = [r for r in rs if r["ts"] > chart_cut][::2]     # every 30 min for the charts
        room.update(assessment=a, product_type=product_type(room["series_key"]),
                    chart={"ts": [r["ts"] for r in chart], **{m: [r[m] for r in chart] for m in METRICS}})
        out.append(room)
    conn.close()
    if with_summary:
        return out, {"source": source, "unassigned": unassigned}
    return out


def rooms_by_series():
    """{series_key: [room, ...]} with assessment only (no chart data). A room
    holding two products is listed under each, with that product's quantity."""
    out = {}
    for room in room_overview(hours=0):
        room.pop("chart", None)
        contents = room["contents"] or {room["series_key"]: {"own": 0, "farmers": 0}}
        for key, v in contents.items():
            out.setdefault(key, []).append(dict(room, quantity_kg=v["own"] + v["farmers"], series_key=key))
    return out


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "simulate":
        print("readings written:", simulate())
    for r in room_overview(hours=0):
        a = r["assessment"]
        print(f"{r['name']:10s} {r['series_key']:13s} {a['status']:6s}",
              {m: (v["value"], v["level"]) for m, v in a["metrics"].items()})
        for msg in a["messages"]:
            print("   -", msg)
