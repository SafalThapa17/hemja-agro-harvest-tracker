"""
daily_brief.py — "What to do today": one ranked list of actions pulled from
every part of the app (cold rooms, sell advice, money owed, bills, cash,
stock, market data).

Each item: {"level": "now" | "today" | "week" | "ok", "icon", "title",
            "detail", "link", "link_label"}
"""

from datetime import date, datetime, timedelta

import database as db

LEVEL_ORDER = {"now": 0, "today": 1, "week": 2, "ok": 3}
SACK_KG = 50
_BS_MONTHS = ["Baisakh", "Jestha", "Ashadh", "Shrawan", "Bhadra", "Ashwin",
              "Kartik", "Mangsir", "Poush", "Magh", "Falgun", "Chaitra"]

# Own products are matched to price series by name.
_SERIES_WORDS = {"potato_red": ["red"], "potato_white": ["white"], "apple_fuji": ["fuji"],
                 "apple_local": ["local", "mustang", "jholey", "jumla"]}


def rs(v):
    return f"Rs. {v:,.0f}" if abs(v) >= 100 or float(v).is_integer() else f"Rs. {v:,.2f}"


def mt(kg):
    return f"{kg / 1000:,.0f} MT" if kg >= 10000 else f"{kg / 1000:,.1f} MT" if kg >= 1000 else f"{kg:,.0f} kg"


def _own_stock_by_series():
    out = {}
    for p in db.get_all_products(active_only=True):
        name = p["name"].lower()
        kind = "apple" if "apple" in name or "स्याउ" in name else "potato" if "potato" in name or "आलु" in name else None
        for key, words in _SERIES_WORDS.items():
            if kind and key.startswith(kind) and any(w in name for w in words):
                out[key] = out.get(key, 0) + (p["current_stock_kg"] or 0)
    return out


def _item(level, icon, title, detail="", link=None, link_label="Open"):
    return {"level": level, "icon": icon, "title": title, "detail": detail, "link": link, "link_label": link_label}


def rooms_and_selling():
    import price_model
    import storage_monitor as sm
    items = []
    rooms = sm.rooms_by_series()
    results = price_model.forecast_all(db.get_all_settings(), rooms)
    stock = _own_stock_by_series()

    # One alert per room, even when a room holds two products.
    by_room = {}
    for r in results:
        for rm in r.get("rooms", []):
            if rm["status"] in ("act", "watch") and rm.get("quantity_kg", 0) > 0:
                e = by_room.setdefault(rm["id"], {"room": rm, "parts": [], "value": 0.0})
                e["parts"].append(f"{r['label']}, {mt(rm['quantity_kg'])}")
                e["value"] += rm["value"]
    for e in by_room.values():
        rm = e["room"]
        what = " + ".join(e["parts"])
        if rm["status"] == "act":
            items.append(_item("now", "ti-alert-triangle", f"Inspect {rm['name']} ({what})",
                               rm["messages"][0] + f" Stock worth about {rs(e['value'])} at today's Kalimati price.",
                               "/monitor/", "Cold rooms"))
        else:
            items.append(_item("today", "ti-eye", f"Check {rm['name']} ({what})",
                               rm["messages"][0], "/monitor/", "Cold rooms"))

    for r in results:

        if r.get("status") != "ok":
            continue
        own = stock.get(r["key"], 0)
        best = r.get("best") or {}
        qty = f" You have {mt(own)} of your own stock." if own >= 500 else ""
        if r["action"] == "sell" and own >= 500:
            loss = -best.get("gain", 0) * own if best else 0
            items.append(_item("today", "ti-cash", f"Sell {r['label']} this week",
                               f"Kalimati is {rs(r['price'])}/kg. Holding is expected to lose money after weight loss "
                               f"and costs" + (f" (about {rs(loss)} on your stock over {best['h'] // 7} week"
                                               f"{'s' if best['h'] > 7 else ''})" if loss > 0 else "") + "." + qty,
                               "/prices/", "When to Sell"))
        elif r["action"] == "hold" and own >= 500:
            items.append(_item("week", "ti-clock", f"Hold {r['label']} for now",
                               f"Holding {best['h'] // 7} week(s) is expected to earn about {rs(best['gain'])}/kg more "
                               f"({best['p_beat']:.0%} chance).{qty} Sell only what you need to.",
                               "/prices/", "When to Sell"))
        elif r["action"] == "lean_sell" and own >= 500:
            items.append(_item("week", "ti-scale", f"{r['label']}: sell as orders come",
                               f"Holding gains are small or uncertain at Kalimati {rs(r['price'])}/kg.{qty}",
                               "/prices/", "When to Sell"))
    return items


def money_owed():
    items = []
    conn = db.get_db()
    today = date.today()
    rent = conn.execute("""
        SELECT c.name, SUM(sw.outstanding_npr) owed, MIN(sw.withdrawal_date) since
        FROM storage_withdrawals sw JOIN storage_records sr ON sw.storage_record_id = sr.id
        JOIN customers c ON sr.customer_id = c.id
        WHERE sw.outstanding_npr > 0 GROUP BY c.id ORDER BY owed DESC""").fetchall()
    if rent:
        total = sum(r["owed"] for r in rent)
        old = [r for r in rent if (today - date.fromisoformat(r["since"])).days > 30]
        top = ", ".join(f"{r['name']} ({rs(r['owed'])})" for r in rent[:3])
        items.append(_item("today" if old else "week", "ti-receipt",
                           f"Collect storage rent: {rs(total)} from {len(rent)} farmer{'s' if len(rent) > 1 else ''}",
                           f"Largest: {top}." + (f" {len(old)} have owed for over 30 days." if old else ""),
                           "/storage/outstanding", "Outstanding rent"))
    credit = conn.execute("""
        SELECT COALESCE(cu.name,'—') name, SUM(s.total_revenue_npr - COALESCE(col.t,0)) owed, MIN(s.date) oldest
        FROM sales s LEFT JOIN customers cu ON s.customer_id = cu.id
        LEFT JOIN (SELECT sale_id, SUM(amount_paid) t FROM sale_payments GROUP BY sale_id) col ON s.id = col.sale_id
        WHERE s.payment_method = 'credit' AND s.total_revenue_npr - COALESCE(col.t,0) > 0.009
        GROUP BY s.customer_id ORDER BY owed DESC""").fetchall()
    conn.close()
    if credit:
        total = sum(r["owed"] for r in credit)
        overdue = [r for r in credit if (today - date.fromisoformat(r["oldest"])).days > 30]
        items.append(_item("today" if overdue else "week", "ti-file-invoice",
                           f"Follow up credit sales: {rs(total)} unpaid",
                           ", ".join(f"{r['name']} ({rs(r['owed'])})" for r in credit[:3]) + "."
                           + (f" {len(overdue)} buyer{'s' if len(overdue) > 1 else ''} past 30 days." if overdue else ""),
                           "/sales/", "Sales"))
    return items


def bills_and_cash():
    items = []
    today = date.today()
    for b in db.get_all_electricity_bills():
        if b["paid"]:
            continue
        due = None
        try:
            due = date.fromisoformat(b["due_date"]) if b["due_date"] else None
        except ValueError:
            pass
        days = (due - today).days if due else None
        level = "now" if days is not None and days <= 3 else "today" if days is not None and days <= 10 else "week"
        when = ("overdue" if days < 0 else "due today" if days == 0 else f"due in {days} day{'s' if days != 1 else ''}") if days is not None else "unpaid"
        items.append(_item(level, "ti-bolt", f"Pay electricity bill: {rs(b['amount_npr'])} ({when})",
                           f"{_BS_MONTHS[b['bs_month'] - 1]} {b['bs_year']} bill, {b['units_kwh']:,.0f} units. "
                           "NEA adds a surcharge on late payment.", "/electricity/", "Electricity"))

    t = db.get_monthly_target_status()
    if t["target_set"]:
        if t["covered"]:
            items.append(_item("ok", "ti-circle-check", f"Fixed costs for {t['month_name']} are covered",
                               f"Income so far {rs(t['income'])} vs loan EMI and salaries of {rs(t['target'])}.", "/", "Dashboard"))
        else:
            items.append(_item("today" if t["days_remaining"] <= 10 else "week", "ti-target",
                               f"Need {rs(t['remaining'])} more this month to cover fixed costs",
                               f"About {rs(t['daily_needed'])} a day for the remaining {t['days_remaining']} days "
                               f"(loan EMI and monthly salaries total {rs(t['target'])}).", "/", "Dashboard"))

    for p in db.get_low_stock_products():
        items.append(_item("week", "ti-package", f"Low stock: {p['name']} ({mt(p['current_stock_kg'])})",
                           f"Below your alert level of {mt(p['low_stock_threshold_kg'])}.", "/inventory/", "Inventory"))
    return items


def data_freshness():
    from db_path import is_public
    if is_public():
        return []          # the public demo uses a fixed price snapshot, shown on the page
    import market_data
    conn = market_data.get_conn()
    last = conn.execute("SELECT MAX(price_date) FROM kalimati_raw").fetchone()[0]
    conn.close()
    if not last:
        return []
    age = (date.today() - date.fromisoformat(last)).days
    if age >= 3:
        return [_item("today", "ti-refresh", f"Update Kalimati prices (last data {age} days old)",
                      "Sell advice is based on old prices until you update.", "/prices/", "When to Sell")]
    return []


def build():
    items, problems = [], []
    for part in (rooms_and_selling, money_owed, bills_and_cash, data_freshness):
        try:
            items += part()
        except Exception as e:          # one broken source must not hide the rest
            problems.append(f"{part.__name__}: {e}")
    items.sort(key=lambda i: LEVEL_ORDER[i["level"]])
    counts = {k: sum(i["level"] == k for i in items) for k in LEVEL_ORDER}
    return {"items": items, "counts": counts, "problems": problems,
            "generated": datetime.now().strftime("%H:%M")}


if __name__ == "__main__":
    b = build()
    for i in b["items"]:
        print(f"[{i['level']:5s}] {i['title']}\n         {i['detail']}")
    print(b["problems"])
