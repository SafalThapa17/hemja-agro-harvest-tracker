"""
local_bot.py — Built-in "Ask your business" chatbot. Runs entirely on this
computer: no sign-in, no internet, no cost.

It recognises what a question is about from keywords (English and Nepali),
picks out the product, room and time period, runs the matching database
queries, and writes the answer. Every query it runs is returned as a "step"
so the user can see where each number came from.
"""

import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

from db_path import db_file
DB_PATH = db_file()

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_MONTHS = ["january", "february", "march", "april", "may", "june", "july",
           "august", "september", "october", "november", "december"]
_MON_ABBR = {m[:3]: i + 1 for i, m in enumerate(_MONTHS)}
_BS_MONTHS = ["Baisakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
              "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra"]
_NUM_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
              "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12}

# Intent → keywords. Order matters: the first intents win ties.
INTENTS = [
    ("rooms",       ["room", "chamber", "cold store", "sensor", "temperature", "humidity", "co2", "ethylene",
                     "rot", "gas", "condition", "quality", "चेम्बर", "कोठा", "तापक्रम", "कुहि", "सडेको", "गुणस्तर"]),
    ("sell",        ["sell", "hold", "when to", "should i", "बेच", "राख्ने"]),
    ("dues",        ["owe", "outstanding", "due", "receivable", "unpaid", "pending", "बाँकी", "उधारो", "तिर्न"]),
    ("electricity", ["electric", "bill", "power", "kwh", "unit", "nea", "बिजुली", "बत्ती"]),
    ("price",       ["price", "rate", "kalimati", "market", "भाउ", "मूल्य", "दर", "कालीमाटी"]),
    ("profit",      ["profit", "loss and", "p&l", "income", "earn", "नाफा", "आम्दानी"]),
    ("sales",       ["sale", "sold", "revenue", "बिक्री", "बेचेको"]),
    ("purchases",   ["purchase", "bought", "buy", "खरिद", "किनेको"]),
    ("expenses",    ["expense", "spend", "spent", "cost", "खर्च"]),
    ("loss",        ["loss", "lost", "waste", "damage", "spoil", "नोक्सान", "क्षति"]),
    ("wages",       ["wage", "salary", "employee", "staff", "worker", "labour", "labor", "तलब", "ज्याला", "कामदार"]),
    ("stock",       ["stock", "inventory", "how much do we have", "capacity", "मौज्दात", "स्टक"]),
]


class Ctx:
    """Collects the queries run for one answer."""

    def __init__(self):
        self.conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        self.conn.row_factory = sqlite3.Row
        self.steps = []

    def q(self, label, sql, params=()):
        rows = [dict(r) for r in self.conn.execute(sql, params)]
        shown = sql.strip()
        for p in params:
            shown = shown.replace("?", repr(p), 1)
        self.steps.append({"label": label, "sql": re.sub(r"\s+", " ", shown), "rows": len(rows)})
        return rows

    def note(self, label):
        self.steps.append({"label": label, "sql": None, "rows": None})

    def close(self):
        self.conn.close()


# ── Formatting ───────────────────────────────────────────────────────────────

def rs(v):
    return f"Rs. {v:,.0f}" if abs(v) >= 100 else f"Rs. {v:,.2f}"


def kg(v):
    if abs(v) >= 1000:
        mt = v / 1000
        return f"{mt:,.0f} MT" if abs(mt - round(mt)) < 0.05 else f"{mt:,.1f} MT"
    return f"{v:,.0f} kg"


def _weeks(days):
    w = days // 7
    return f"{w} week{'s' if w != 1 else ''}"


def d(iso):
    try:
        return datetime.fromisoformat(str(iso)[:10]).strftime("%-d %b %Y")
    except ValueError:
        return str(iso)


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


# ── Understanding the question ───────────────────────────────────────────────

def normalise(text):
    t = text.translate(_DEV_DIGITS).lower()
    for w, n in _NUM_WORDS.items():
        t = re.sub(rf"\b{w}\b", str(n), t)
    return t


def _has(t, w):
    if re.search(r"[\u0900-\u097F]", w):          # Nepali: plain substring
        return w in t
    return re.search(rf"(?<![a-z]){re.escape(w)}", t) is not None


def detect_intent(t):
    best, score = None, 0
    for name, words in INTENTS:
        s = sum(1 for w in words if _has(t, w))
        if s > score:
            best, score = name, s
    return best


def detect_period(t, default=None):
    """Returns (start_iso, end_iso, label) or default."""
    today = date.today()
    m = re.search(r"(last|past|पछिल्लो)\s*(\d+)\s*(day|week|month|year|दिन|हप्ता|महिना|वर्ष)", t)
    if m:
        n, unit = int(m.group(2)), m.group(3)
        days = {"day": 1, "दिन": 1, "week": 7, "हप्ता": 7, "month": 30.44, "महिना": 30.44,
                "year": 365.25, "वर्ष": 365.25}[unit]
        start = today - timedelta(days=round(n * days))
        return start.isoformat(), today.isoformat(), f"the last {n} {unit.rstrip('s')}{'s' if n > 1 else ''}"
    if "today" in t or "आज" in t:
        return today.isoformat(), today.isoformat(), "today"
    if "yesterday" in t or "हिजो" in t:
        y = today - timedelta(days=1)
        return y.isoformat(), y.isoformat(), "yesterday"
    if "this week" in t or "यो हप्ता" in t:
        s = today - timedelta(days=today.weekday())
        return s.isoformat(), today.isoformat(), "this week"
    if "last month" in t or "गएको महिना" in t:
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1).isoformat(), last.isoformat(), last.strftime("%B %Y")
    if "this month" in t or "यो महिना" in t:
        return today.replace(day=1).isoformat(), today.isoformat(), today.strftime("%B %Y")
    if "last year" in t or "गत वर्ष" in t:
        y = today.year - 1
        return f"{y}-01-01", f"{y}-12-31", str(y)
    if "this year" in t or "यो वर्ष" in t:
        return f"{today.year}-01-01", today.isoformat(), f"{today.year} so far"
    if "fiscal" in t or "आर्थिक" in t or re.search(r"\bfy\b", t):
        y = today.year if (today.month, today.day) >= (7, 16) else today.year - 1
        return f"{y}-07-16", today.isoformat(), f"this fiscal year (from 16 Jul {y})"
    mon = detect_month(t)
    if mon:
        y = today.year if mon <= today.month else today.year - 1
        yr = re.search(r"\b(20\d\d)\b", t)
        if yr:
            y = int(yr.group(1))
        end = (date(y + (mon == 12), mon % 12 + 1, 1) - timedelta(days=1))
        return date(y, mon, 1).isoformat(), min(end, today).isoformat(), f"{_MONTHS[mon - 1].title()} {y}"
    yr = re.search(r"\b(20\d\d)\b", t)
    if yr:
        y = int(yr.group(1))
        return f"{y}-01-01", f"{y}-12-31", str(y)
    return default


def detect_month(t):
    for i, m in enumerate(_MONTHS):
        if re.search(rf"\b{m}\b", t):
            return i + 1
    m = re.search(r"\b(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\b", t)
    return _MON_ABBR[m.group(1)[:3]] if m else None


def detect_series(t):
    """Price-model products mentioned in the question."""
    keys = []
    potato, apple = any(w in t for w in ("potato", "आलु")), any(w in t for w in ("apple", "स्याउ"))
    red, white = any(w in t for w in ("red", "रातो")), any(w in t for w in ("white", "सेतो"))
    fuji, local = "fuji" in t or "फुजी" in t or "फूजी" in t, any(w in t for w in ("local", "jholey", "mustang", "jumla"))
    if potato or red or white:
        keys += [k for k, on in (("potato_red", red), ("potato_white", white)) if on] or ["potato_red", "potato_white"]
    if apple or fuji or local:
        keys += [k for k, on in (("apple_fuji", fuji), ("apple_local", local)) if on] or ["apple_fuji", "apple_local"]
    return keys


def detect_room(t):
    m = re.search(r"(?:chamber|room|चेम्बर|कोठा)\s*(?:no\.?|number|नं\.?)?\s*(\d+)", t)
    return int(m.group(1)) if m else None


# ── Answers ──────────────────────────────────────────────────────────────────

def ans_rooms(t, c):
    import storage_monitor as sm
    rooms = sm.room_overview(hours=0)
    c.note("Read the latest cold room sensor readings (median of the last 2 hours)")
    num = detect_room(t)
    if num is not None:
        room = next((r for r in rooms if r["name"].lower() == f"chamber {num}"), None)
        if not room:
            return f"I couldn't find Chamber {num}. Rooms: " + ", ".join(r["name"] for r in rooms) + "."
        a = room["assessment"]
        rows = [(sm.METRICS[m]["label"], f"{v['value']:,.{0 if m == 'co2_ppm' else 1}f} {sm.METRICS[m]['unit']}", v["level"].title(),
                 f"{v['change_3d']:.1f}×" if v.get("change_3d") else "–") for m, v in a["metrics"].items()]
        status = {"act": "**needs action now**", "watch": "is worth **watching**",
                  "good": "is **in good condition**"}.get(a["status"], "has no readings yet")
        return (f"**{room['name']}** ({kg(room['quantity_kg'])} of {_room_label(room)}) {status}.\n\n"
                + "\n".join(f"- {m}" for m in a["messages"]) + "\n\n"
                + table(["Reading", "Now", "Level", "Change in 3 days"], rows)
                + "\n\n_Sensor readings are simulated demo data._")
    bad = [r for r in rooms if r["assessment"]["status"] in ("act", "watch")]
    good = [r["name"] for r in rooms if r["assessment"]["status"] == "good"]
    if not bad:
        return f"All {len(rooms)} rooms are in good condition. _Sensor readings are simulated demo data._"
    lines = [f"**{len(bad)} room{'s' if len(bad) > 1 else ''} need{'' if len(bad) > 1 else 's'} attention:**", ""]
    for r in sorted(bad, key=lambda r: r["assessment"]["status"] != "act"):
        a = r["assessment"]
        lines.append(f"- **{r['name']}** ({_room_label(r)}, {kg(r['quantity_kg'])}): "
                     f"{'Act now' if a['status'] == 'act' else 'Watch'}. {a['messages'][0]}")
    if good:
        lines += ["", f"{', '.join(good)} {'are' if len(good) > 1 else 'is'} fine."]
    lines += ["", "_Sensor readings are simulated demo data._"]
    return "\n".join(lines)


def _room_label(room):
    return " + ".join(_series_label(k) for k in room.get("contents") or {}) or _series_label(room["series_key"])


def _series_label(key):
    import price_model
    return price_model.SERIES.get(key, {}).get("label", key)


def ans_sell(t, c):
    import database
    import price_model
    import storage_monitor as sm
    keys = detect_series(t)
    results = price_model.forecast_all(database.get_all_settings(), sm.rooms_by_series())
    c.note("Ran the When to Sell price model and per-room advice")
    if keys:
        results = [r for r in results if r["key"] in keys]
    words = {"hold": "Hold", "lean_sell": "Sell as needed (holding gains are small)", "sell": "Sell now",
             "no_signal": "No reliable price signal"}
    lines = []
    for r in results:
        if r.get("status") != "ok":
            lines.append(f"**{r['label']}:** not enough recent price data.")
            continue
        best = r.get("best") or {}
        line = f"**{r['label']}** (Kalimati {rs(r['price'])}/kg on {d(r['last_date'])}): **{words.get(r['action'], r['action'])}**."
        if r["action"] == "hold" and best:
            line += f" Holding {_weeks(best['h'])} is expected to earn about {rs(best['gain'])}/kg more, with a {best['p_beat']:.0%} chance of beating selling today."
        elif r["action"] == "lean_sell" and best:
            line += f" Holding {_weeks(best['h'])} might add about {rs(best['gain'])}/kg, which is too small or uncertain to plan on."
        elif r["action"] == "sell" and best:
            line += f" Even the best option, holding {_weeks(best['h'])}, is expected to return {rs(-best['gain'])}/kg less after weight loss and costs."
        lines.append(line)
        for rm in r.get("rooms", []):
            if rm["advice"] == "inspect_sell":
                lines.append(f"  - ⚠ **{rm['name']}** ({kg(rm['quantity_kg'])}): sensors show a quality problem. Inspect and sell the affected stock first, whatever the price says.")
            elif rm["status"] == "watch":
                lines.append(f"  - {rm['name']}: condition needs watching, so plan a shorter hold.")
    lines += ["", "See **When to Sell** for the full forecast and how accurate it has been."]
    return "\n".join(lines)


def ans_price(t, c):
    import price_model
    keys = detect_series(t)
    names = []
    if keys:
        names = [(price_model.SERIES[k]["label"], price_model.SERIES[k]["names"]) for k in keys]
    else:
        names = _match_kalimati_names(t, c)
        if not names:
            return ("Which product? For example: *potato red price*, *apple fuji price in December*, "
                    "or any Kalimati item such as *tomato price*.")
    mon = detect_month(t)
    years_m = re.search(r"(\d+)\s*(year|वर्ष)", t)
    out = []
    for label, nm in names:
        ph = ",".join("?" * len(nm))
        if mon and (years_m or "compare" in t or "each year" in t or "every year" in t):
            n = int(years_m.group(1)) if years_m else 5
            rows = c.q(f"Average {label} price in {_MONTHS[mon - 1].title()}, by year",
                       f"SELECT substr(price_date,1,4) AS year, ROUND(AVG(avg_price),1) AS avg_price, "
                       f"MIN(min_price) AS low, MAX(max_price) AS high FROM kalimati_raw "
                       f"WHERE name IN ({ph}) AND CAST(substr(price_date,6,2) AS INTEGER) = ? "
                       f"GROUP BY year ORDER BY year DESC LIMIT ?", (*nm, mon, n))
            if not rows:
                out.append(f"No Kalimati prices found for {label} in {_MONTHS[mon - 1].title()}.")
                continue
            rows = rows[::-1]
            out.append(f"**{label}: Kalimati average in {_MONTHS[mon - 1].title()}**\n\n"
                       + table(["Year", "Average", "Lowest", "Highest"],
                               [(r["year"], rs(r["avg_price"]), rs(r["low"] or 0), rs(r["high"] or 0)) for r in rows]))
            if len(rows) >= 2:
                first, last = rows[0], rows[-1]
                ch = (last["avg_price"] / first["avg_price"] - 1) * 100
                out.append(f"From {first['year']} to {last['year']} the {_MONTHS[mon - 1].title()} average moved {ch:+.0f}%.")
            continue
        period = detect_period(t)
        if period and period[0] != period[1]:
            s, e, plabel = period
            rows = c.q(f"{label} price summary for {plabel}",
                       f"SELECT COUNT(DISTINCT price_date) AS days, ROUND(AVG(avg_price),1) AS avg_price, "
                       f"MIN(avg_price) AS low, MAX(avg_price) AS high FROM kalimati_raw "
                       f"WHERE name IN ({ph}) AND price_date BETWEEN ? AND ?", (*nm, s, e))
            r = rows[0]
            if not r["days"]:
                out.append(f"No Kalimati prices found for {label} in {plabel}.")
            else:
                out.append(f"**{label}** in {plabel}: average **{rs(r['avg_price'])}/kg**, ranging "
                           f"{rs(r['low'])} to {rs(r['high'])} over {r['days']} market days.")
            continue
        latest = c.q(f"Latest {label} price", f"SELECT price_date, avg_price, min_price, max_price FROM kalimati_raw "
                     f"WHERE name IN ({ph}) ORDER BY price_date DESC LIMIT 1", nm)
        if not latest:
            out.append(f"No Kalimati prices found for {label}.")
            continue
        L = latest[0]
        ref = {}
        for days, tag in ((7, "a week ago"), (30, "a month ago"), (365, "a year ago")):
            day = (datetime.fromisoformat(L["price_date"]) - timedelta(days=days)).date().isoformat()
            r = c.q(f"{label} price {tag}", f"SELECT avg_price FROM kalimati_raw WHERE name IN ({ph}) "
                    f"AND price_date <= ? ORDER BY price_date DESC LIMIT 1", (*nm, day))
            if r:
                ref[tag] = r[0]["avg_price"]
        line = (f"**{label}** at Kalimati on {d(L['price_date'])}: **{rs(L['avg_price'])}/kg** "
                f"(range {rs(L['min_price'] or L['avg_price'])}–{rs(L['max_price'] or L['avg_price'])}).")
        if ref:
            line += " " + ", ".join(f"{(L['avg_price'] / v - 1) * 100:+.0f}% vs {tag} ({rs(v)})" for tag, v in ref.items()) + "."
        out.append(line)
    return "\n\n".join(out)


ITEMS_NE = {
    "tomato": "गोलभेडा", "onion": "प्याज", "garlic": "लसुन", "ginger": "अदुवा", "cauliflower": "काउली",
    "cabbage": "बन्दा", "carrot": "गाजर", "cucumber": "काक्रो", "chilli": "खुर्सानी", "chili": "खुर्सानी",
    "banana": "केरा", "orange": "सुन्तला", "lemon": "कागती", "radish": "मूला", "brinjal": "भन्टा",
    "eggplant": "भन्टा", "grape": "अंगुर", "pomegranate": "अनार", "mushroom": "च्याउ", "bean": "सिमी",
    "pumpkin": "फर्सी", "papaya": "मेवा", "broccoli": "ब्रोकाउली", "spinach": "पालूगो",
}
_PLURALS = {"tomatoes": "tomato", "potatoes": "potato", "chillies": "chilli", "chilies": "chili"}
_VARIETY_EN = {"लोकल": "local", "स्थानिय": "local", "स्थानीय": "local", "तराई": "Terai", "नेपाली": "Nepali",
               "भारतीय": "Indian", "हाइब्रीड": "hybrid", "ठूलो": "big", "सानो": "small", "हरियो": "green",
               "सुकेको": "dried", "रातो": "red", "सेतो": "white", "चाइनिज": "Chinese", "टनेल": "tunnel",
               "लाम्चो": "long", "डल्लो": "round", "पाकेको": "ripe", "कालो": "black"}


def _english_label(item, name):
    words = [w for w in re.split(r"[\s()]+", name) if w]
    extra = [_VARIETY_EN[w] for w in words if w in _VARIETY_EN]
    return item.title() + (f" ({', '.join(dict.fromkeys(extra))})" if extra else "")


def _match_kalimati_names(t, c):
    found = []
    for word in re.findall(r"[a-z]+", t):
        item = _PLURALS.get(word) or (word[:-1] if word.endswith("s") and word[:-1] in ITEMS_NE else word)
        if item not in ITEMS_NE:
            continue
        rows = c.q(f"Find Kalimati listings for {item}",
                   "SELECT name, COUNT(*) n FROM kalimati_raw WHERE price_date >= date('now','-90 days') "
                   "AND (name LIKE ? OR lower(name) LIKE ?) GROUP BY name ORDER BY n DESC, name LIMIT 3",
                   (f"%{ITEMS_NE[item]}%", f"%{item}%"))
        found += [(_english_label(item, r["name"]), [r["name"]]) for r in rows]
    return found[:3]


def ans_dues(t, c):
    storage = c.q("Farmers with unpaid storage rent",
                  "SELECT c.name AS customer, p.name AS product, COALESCE(SUM(sw.outstanding_npr),0) AS owed "
                  "FROM storage_records sr JOIN customers c ON sr.customer_id=c.id "
                  "JOIN products p ON sr.product_id=p.id "
                  "LEFT JOIN storage_withdrawals sw ON sr.id=sw.storage_record_id "
                  "GROUP BY sr.id HAVING owed > 0 ORDER BY owed DESC")
    credit = c.q("Customers with unpaid credit sales",
                 "SELECT COALESCE(cu.name,'—') AS customer, COUNT(s.id) AS invoices, "
                 "SUM(s.total_revenue_npr - COALESCE(col.total,0)) AS owed, MIN(s.date) AS oldest "
                 "FROM sales s LEFT JOIN customers cu ON s.customer_id=cu.id "
                 "LEFT JOIN (SELECT sale_id, SUM(amount_paid) total FROM sale_payments GROUP BY sale_id) col "
                 "ON s.id=col.sale_id WHERE s.payment_method='credit' "
                 "AND s.total_revenue_npr - COALESCE(col.total,0) > 0.009 GROUP BY s.customer_id ORDER BY owed DESC")
    if not storage and not credit:
        return ("Nobody owes you anything in the records: there is no unpaid storage rent and no unpaid credit sale. "
                "(Storage rent is entered on **Storage**, credit sales on **Sales**.)")
    out = []
    if storage:
        total = sum(r["owed"] for r in storage)
        out.append(f"**Storage rent owed by farmers: {rs(total)}** ({len(storage)} record{'s' if len(storage) > 1 else ''})\n\n"
                   + table(["Farmer", "Product", "Owed"], [(r["customer"], r["product"], rs(r["owed"])) for r in storage[:10]]))
    else:
        out.append("No unpaid storage rent.")
    if credit:
        total = sum(r["owed"] for r in credit)
        out.append(f"**Unpaid credit sales: {rs(total)}**\n\n"
                   + table(["Customer", "Invoices", "Owed", "Oldest"],
                           [(r["customer"], r["invoices"], rs(r["owed"]), d(r["oldest"])) for r in credit[:10]]))
    else:
        out.append("No unpaid credit sales.")
    return "\n\n".join(out)


def ans_electricity(t, c):
    n = re.search(r"(\d+)\s*(month|महिना)", t)
    limit = int(n.group(1)) if n else 6
    rows = c.q(f"Latest {limit} electricity bills",
               "SELECT bs_year, bs_month, units_kwh, amount_npr, paid FROM electricity_bills "
               "ORDER BY bs_year DESC, bs_month DESC LIMIT ?", (limit,))
    if not rows:
        return "No electricity bills are recorded yet. Add them on the **Electricity** page."
    rows = rows[::-1]
    total, units = sum(r["amount_npr"] for r in rows), sum(r["units_kwh"] for r in rows)
    unpaid = [r for r in rows if not r["paid"]]
    head = (f"**Electricity, last {len(rows)} bill{'s' if len(rows) > 1 else ''}: {rs(total)}** for {units:,.0f} units "
            f"(about {rs(total / units if units else 0)} per unit).")
    if n and len(rows) < limit:
        head += f" Only {len(rows)} bill{'s are' if len(rows) > 1 else ' is'} recorded."
    body = table(["Month (BS)", "Units", "Amount", "Paid"],
                 [(f"{_BS_MONTHS[r['bs_month'] - 1]} {r['bs_year']}", f"{r['units_kwh']:,.0f}", rs(r["amount_npr"]),
                   "Yes" if r["paid"] else "**No**") for r in rows])
    tail = f"\n\n{len(unpaid)} bill{'s' if len(unpaid) > 1 else ''} still unpaid." if unpaid else ""
    return f"{head}\n\n{body}{tail}"


def _default_period():
    today = date.today()
    y = today.year if (today.month, today.day) >= (7, 16) else today.year - 1
    return f"{y}-07-16", today.isoformat(), f"this fiscal year (from 16 Jul {y})"


def ans_sales(t, c):
    s, e, label = detect_period(t, _default_period())
    rows = c.q(f"Sales by product, {label}",
               "SELECT p.name AS product, SUM(s.quantity_kg) AS qty, SUM(s.total_revenue_npr) AS revenue, "
               "SUM(COALESCE(s.profit_npr,0)) AS profit, COUNT(*) AS n FROM sales s "
               "LEFT JOIN products p ON s.product_id=p.id WHERE s.date BETWEEN ? AND ? "
               "GROUP BY s.product_id ORDER BY revenue DESC", (s, e))
    if not rows:
        return f"No sales are recorded for {label}. Sales are entered on the **Sales** page."
    rev, qty = sum(r["revenue"] for r in rows), sum(r["qty"] for r in rows)
    return (f"**Sales in {label}: {rs(rev)}** from {kg(qty)} over {sum(r['n'] for r in rows)} sales.\n\n"
            + table(["Product", "Quantity", "Revenue", "Profit"],
                    [(r["product"] or "—", kg(r["qty"]), rs(r["revenue"]), rs(r["profit"])) for r in rows]))


def ans_purchases(t, c):
    s, e, label = detect_period(t, _default_period())
    rows = c.q(f"Purchases by product, {label}",
               "SELECT p.name AS product, SUM(pu.quantity_kg) AS qty, SUM(pu.total_cost_npr) AS cost, COUNT(*) n "
               "FROM purchases pu LEFT JOIN products p ON pu.product_id=p.id WHERE pu.date BETWEEN ? AND ? "
               "GROUP BY pu.product_id ORDER BY cost DESC", (s, e))
    if not rows:
        return f"No purchases are recorded for {label}. Purchases are entered on the **Purchases** page."
    cost, qty = sum(r["cost"] for r in rows), sum(r["qty"] for r in rows)
    return (f"**Purchases in {label}: {rs(cost)}** for {kg(qty)} (average {rs(cost / qty if qty else 0)}/kg).\n\n"
            + table(["Product", "Quantity", "Cost", "Avg/kg"],
                    [(r["product"] or "—", kg(r["qty"]), rs(r["cost"]), rs(r["cost"] / r["qty"] if r["qty"] else 0)) for r in rows]))


def ans_expenses(t, c):
    s, e, label = detect_period(t, _default_period())
    cat = None
    for k in ("electric", "fuel", "diesel", "transport", "repair", "maintenance", "rent", "loan", "interest"):
        if k in t:
            cat = k
    if cat == "electric":
        return ans_electricity(t, c)
    rows = c.q(f"Expenses by category, {label}",
               "SELECT category, SUM(amount_npr) AS total, COUNT(*) n FROM expenses WHERE date BETWEEN ? AND ? "
               + ("AND lower(category || ' ' || COALESCE(description,'')) LIKE ? " if cat else "")
               + "GROUP BY category ORDER BY total DESC", (s, e, f"%{cat}%") if cat else (s, e))
    wages = c.q(f"Wages paid, {label}", "SELECT COALESCE(SUM(total_amount_npr),0) AS w FROM wage_payments "
                "WHERE payment_date BETWEEN ? AND ?", (s, e))[0]["w"] if not cat else 0
    if not rows and not wages:
        return f"No {cat + ' ' if cat else ''}expenses are recorded for {label}. Expenses are entered on the **Expenses** page."
    total = sum(r["total"] for r in rows)
    lines = [f"**{(cat or 'All').title()} expenses in {label}: {rs(total)}**"
             + (f" (plus {rs(wages)} in wages)" if wages else "") + "."]
    if rows:
        lines += ["", table(["Category", "Entries", "Amount", "Share"],
                            [(r["category"], r["n"], rs(r["total"]), f"{r['total'] / total:.0%}" if total else "–") for r in rows])]
    return "\n".join(lines)


def ans_loss(t, c):
    s, e, label = detect_period(t, _default_period())
    rows = c.q(f"Product losses, {label}",
               "SELECT p.name AS product, l.loss_reason AS reason, SUM(l.quantity_lost_kg) AS qty, "
               "SUM(COALESCE(l.estimated_value_npr,0)) AS value FROM product_loss l "
               "LEFT JOIN products p ON l.product_id=p.id WHERE l.date BETWEEN ? AND ? "
               "GROUP BY l.product_id, l.loss_reason ORDER BY value DESC", (s, e))
    if not rows:
        return f"No product losses are recorded for {label}. Losses are entered on the **Loss** page."
    return (f"**Losses in {label}: {kg(sum(r['qty'] for r in rows))}, worth about {rs(sum(r['value'] for r in rows))}.**\n\n"
            + table(["Product", "Reason", "Lost", "Value"],
                    [(r["product"] or "—", r["reason"], kg(r["qty"]), rs(r["value"])) for r in rows[:10]]))


def ans_wages(t, c):
    s, e, label = detect_period(t, _default_period())
    rows = c.q(f"Wages by employee, {label}",
               "SELECT e.name, e.role, SUM(w.days_worked) AS days, SUM(w.total_amount_npr) AS paid FROM wage_payments w "
               "JOIN employees e ON w.employee_id=e.id WHERE w.payment_date BETWEEN ? AND ? "
               "GROUP BY e.id ORDER BY paid DESC", (s, e))
    staff = c.q("Active employees", "SELECT COUNT(*) n FROM employees WHERE is_active=1")[0]["n"]
    if not rows:
        return (f"No wages are recorded as paid in {label}. {staff} active employee{'s' if staff != 1 else ''} on file. "
                "Wages are entered on the **Employees** page.")
    return (f"**Wages paid in {label}: {rs(sum(r['paid'] for r in rows))}** to {len(rows)} people ({staff} active staff).\n\n"
            + table(["Name", "Role", "Days", "Paid"], [(r["name"], r["role"] or "", f"{r['days']:g}", rs(r["paid"])) for r in rows]))


def ans_profit(t, c):
    import database
    s, e, label = detect_period(t, _default_period())
    conn = database.get_db()
    p = database._pl_data(conn, s, e)
    conn.close()
    c.note(f"Calculated profit and loss for {label} (cash basis, same as the Reports page)")
    if not p["total_income"] and not p["total_expenses"]:
        return f"No income or expenses are recorded for {label}, so there's no profit figure yet."
    return (f"**Net {'profit' if p['net_profit'] >= 0 else 'loss'} for {label}: {rs(abs(p['net_profit']))}** "
            f"(margin {p['profit_margin']}%).\n\n"
            + table(["", "Amount"], [
                ("Sales income received", rs(p["income"])), ("Storage rent received", rs(p["rent_collected"])),
                ("**Total income**", f"**{rs(p['total_income'])}**"), ("Purchases", rs(p["purchase_cost"])),
                ("Expenses", rs(p["expenses"])), ("Wages", rs(p["wages"])),
                ("**Total costs**", f"**{rs(p['total_expenses'])}**")])
            + "\n\nIncome is counted when cash is received.")


def ans_stock(t, c):
    import storage_monitor as sm
    rooms = sm.room_overview(hours=0)
    c.note("Worked out stock in each cold room from Inventory and Storage records")
    prods = c.q("Product stock levels", "SELECT name, current_stock_kg, low_stock_threshold_kg FROM products "
                "WHERE is_active=1 AND current_stock_kg > 0 ORDER BY current_stock_kg DESC")
    out = []
    if rooms:
        used, cap = sum(r["quantity_kg"] for r in rooms), sum(r["capacity_kg"] for r in rooms)
        out.append(f"**Cold rooms hold {kg(used)} of {kg(cap)} capacity ({used / cap:.0%} full).**\n\n"
                   + table(["Room", "Product", "Stock", "Full"],
                           [(r["name"], " + ".join(_series_label(k) for k in r["contents"]) or "empty", kg(r["quantity_kg"]),
                             f"{r['quantity_kg'] / r['capacity_kg']:.0%}") for r in rooms]))
    if prods:
        out.append("**Own stock by product:**\n\n" + table(
            ["Product", "Stock", "Low-stock alert"],
            [(r["name"], kg(r["current_stock_kg"]),
              "**Low**" if r["low_stock_threshold_kg"] and r["current_stock_kg"] <= r["low_stock_threshold_kg"] else "") for r in prods]))
    elif rooms:
        out.append("No product stock is recorded on the **Inventory** page yet.")
    return "\n\n".join(out) or "No stock is recorded yet."


HELP = """I can answer questions about your records. Try:

- **Cold rooms:** *Which rooms need attention?* · *What's wrong in chamber 2?*
- **Selling:** *Should I sell potato red now?*
- **Kalimati prices:** *Apple fuji price today* · *Potato red price in December over the last 5 years* · *Tomato price last month*
- **Money owed:** *How much do farmers owe us?*
- **Electricity:** *Electricity bills for the last 3 months*
- **Sales, purchases, expenses, wages, losses, profit:** *Sales this month* · *Expenses last month* · *Profit this fiscal year*
- **Stock:** *How full are the cold rooms?*

You can ask in English or Nepali (e.g. *चेम्बर २ मा के समस्या छ?*)."""

HANDLERS = {"rooms": ans_rooms, "sell": ans_sell, "price": ans_price, "dues": ans_dues,
            "electricity": ans_electricity, "sales": ans_sales, "purchases": ans_purchases,
            "expenses": ans_expenses, "loss": ans_loss, "wages": ans_wages, "profit": ans_profit,
            "stock": ans_stock}

# Follow-ups like "and chamber 5?" or "what about apples?" reuse the last topic.
_last_intent = {}


def ask(question, conversation_id=None):
    q = (question or "").strip()
    if not q:
        return {"answer": "Type a question first.", "steps": [], "topic": None}
    t = normalise(q)
    intent = detect_intent(t)
    # A price question that also says sell/hold is a sell question; "rot loss" is a loss question.
    if any(w in t for w in ("how full", "capacity", "space", "empty", "how much stock", "खाली", "क्षमता")):
        intent = "stock"
    elif intent == "rooms" and any(w in t for w in ("loss", "lost", "नोक्सान")) and not detect_room(t):
        intent = "loss"
    if intent is None and conversation_id in _last_intent and (detect_series(t) or detect_room(t) or detect_period(t)):
        intent = _last_intent[conversation_id]
    if intent is None:
        return {"answer": "I'm not sure what you're asking.\n\n" + HELP, "steps": [], "topic": None}
    c = Ctx()
    try:
        answer = HANDLERS[intent](t, c)
    except sqlite3.Error as e:
        answer = f"I hit a database problem answering that: {e}"
    finally:
        c.close()
    if conversation_id:
        _last_intent[conversation_id] = intent
    return {"answer": answer, "steps": c.steps, "topic": intent}
