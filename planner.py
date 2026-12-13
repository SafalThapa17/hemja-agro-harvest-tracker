"""
planner.py — Next-season planner.

Projects the coming storage season (June to May) month by month:
  * how full the cold rooms will be (farmer storage + own stock),
  * which room holds what (potatoes and apples kept apart: apples give off ethylene),
  * electricity use and cost,
  * expected profit, with a low-price scenario.

Defaults come from the business's own history; every number can be changed on
the page. Where there is no history yet, typical values are used and labelled.
"""

import json
import math
from datetime import date

import database as db

SACK_KG = 50
MONTHS = ["Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec", "Jan", "Feb", "Mar", "Apr", "May"]
_AD_MONTH = [6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5]          # season index -> calendar month

# Typical patterns, used only when the records have too little history.
DEFAULT_PROFILES = {
    "farmer_in":   [0.6, 0.4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    "farmer_out":  [0, 0, 0, 0.15, 0.35, 0.30, 0.15, 0.05, 0, 0, 0, 0],
    "potato_buy":  [0.65, 0.35, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    "potato_sell": [0, 0, 0.22, 0.2, 0.2, 0.17, 0.12, 0.06, 0.03, 0, 0, 0],
    "apple_buy":   [0, 0, 0, 0.5, 0.5, 0, 0, 0, 0, 0, 0, 0],
    "apple_sell":  [0, 0, 0, 0, 0.12, 0.2, 0.22, 0.2, 0.14, 0.12, 0, 0],
}
DEFAULT_ELEC = {"base_units": 15000, "units_per_mt": 25, "rate": 12.0}


def _season_index(iso):
    m = int(iso[5:7])
    return _AD_MONTH.index(m)


def _season_year(iso):
    """Season starting June of year Y covers Jun Y .. May Y+1."""
    y, m = int(iso[:4]), int(iso[5:7])
    return y if m >= 6 else y - 1


def _profile(rows, default):
    """rows: [(iso_date, amount)] -> 12-month share list, or default if too thin."""
    tot = [0.0] * 12
    for iso, amt in rows:
        if iso and amt:
            tot[_season_index(iso)] += amt
    s = sum(tot)
    return ([round(x / s, 4) for x in tot], True) if s > 0 and len(rows) >= 5 else (default, False)


def series_of_product(name):
    n = name.lower()
    if "apple" in n or "स्याउ" in n:
        return "apple_fuji" if "fuji" in n else "apple_local"
    if "potato" in n or "आलु" in n:
        return "potato_white" if "white" in n or "सेतो" in n else "potato_red"
    return None


# ── History ──────────────────────────────────────────────────────────────────

def history():
    import price_model
    conn = db.get_db()
    q = lambda sql, p=(): [dict(r) for r in conn.execute(sql, p)]
    today = date.today()
    last_season = _season_year(today.isoformat()) if today.month >= 9 else _season_year(today.isoformat()) - 1

    prod_series = {p["id"]: series_of_product(p["name"]) for p in q("SELECT id, name FROM products")}
    kind = lambda pid: (prod_series.get(pid) or "").split("_")[0]

    h = {"last_season": last_season, "notes": [], "products": {}}
    sr = q("SELECT date_in, sacks_in FROM storage_records")
    sw = q("SELECT withdrawal_date, sacks_withdrawn, rent_due_npr, amount_paid_npr, outstanding_npr FROM storage_withdrawals")
    h["farmer_in"], ok1 = _profile([(r["date_in"], r["sacks_in"]) for r in sr], DEFAULT_PROFILES["farmer_in"])
    h["farmer_out"], ok2 = _profile([(r["withdrawal_date"], r["sacks_withdrawn"]) for r in sw], DEFAULT_PROFILES["farmer_out"])
    h["farmer_sacks_last"] = sum(r["sacks_in"] for r in sr if _season_year(r["date_in"]) == last_season)
    due = sum(r["rent_due_npr"] for r in sw if _season_year(r["withdrawal_date"]) < last_season + 1 or True)
    paid = sum(r["amount_paid_npr"] for r in sw)
    old = [r for r in sw if _season_year(r["withdrawal_date"]) < last_season]
    old_due = sum(r["rent_due_npr"] for r in old)
    h["rent_collect_pct"] = round(100 * sum(r["amount_paid_npr"] for r in old) / old_due, 1) if old_due else (
        round(100 * paid / due, 1) if due else 95.0)
    if not (ok1 and ok2):
        h["notes"].append("Not enough farmer storage history yet: typical intake (Jun–Jul) and withdrawal (Sep–Jan) months are assumed.")

    pu = q("SELECT product_id, date, quantity_kg, price_per_kg FROM purchases")
    sa = q("SELECT product_id, date, quantity_kg, price_per_kg FROM sales")
    for k in ("potato", "apple"):
        h[f"{k}_buy"], okb = _profile([(r["date"], r["quantity_kg"]) for r in pu if kind(r["product_id"]) == k],
                                      DEFAULT_PROFILES[f"{k}_buy"])
        h[f"{k}_sell"], oks = _profile([(r["date"], r["quantity_kg"]) for r in sa if kind(r["product_id"]) == k],
                                       DEFAULT_PROFILES[f"{k}_sell"])
        if not (okb and oks):
            h["notes"].append(f"Not enough {k} trading history: typical buying and selling months are assumed.")

    kal = price_model.load_series if hasattr(price_model, "load_series") else None
    for key, meta in price_model.SERIES.items():
        k = key.split("_")[0]
        pids = [pid for pid, s in prod_series.items() if s == key]
        last_buys = [r for r in pu if r["product_id"] in pids and _season_year(r["date"]) == last_season]
        mt_last = sum(r["quantity_kg"] for r in last_buys) / 1000
        buy = (sum(r["quantity_kg"] * r["price_per_kg"] for r in last_buys) / (mt_last * 1000)) if mt_last else None
        # Kalimati average over the selling months, last 3 seasons
        sell_prof = h[f"{k}_sell"]
        ph = ",".join("?" * len(meta["names"]))
        monthly = {r["m"]: r["p"] for r in q(
            f"SELECT CAST(substr(price_date,6,2) AS INTEGER) m, AVG(avg_price) p FROM kalimati_raw "
            f"WHERE name IN ({ph}) AND price_date >= date('now','-3 years') GROUP BY m", tuple(meta["names"]))}
        w = [(sell_prof[i], monthly.get(_AD_MONTH[i])) for i in range(12) if sell_prof[i] > 0 and monthly.get(_AD_MONTH[i])]
        kal_avg = sum(a * b for a, b in w) / sum(a for a, _ in w) if w else None
        # What we actually got vs Kalimati on the same days
        ratios = []
        for r in sa:
            if r["product_id"] in pids:
                kp = conn.execute(f"SELECT avg_price FROM kalimati_raw WHERE name IN ({ph}) AND price_date <= ? "
                                  f"ORDER BY price_date DESC LIMIT 1", (*meta["names"], r["date"])).fetchone()
                if kp and kp[0]:
                    ratios.append(r["price_per_kg"] / kp[0])
        ratio = sum(ratios) / len(ratios) if len(ratios) >= 5 else 0.88
        # Average holding time -> weight loss
        buy_c = sum((i + 0.5) * s for i, s in enumerate(h[f"{k}_buy"]))
        sell_c = sum((i + 0.5) * s for i, s in enumerate(sell_prof))
        weeks = max(2.0, (sell_c - buy_c) * 4.35)
        loss_pct = round(price_model.DEFAULT_COSTS[key]["loss_pct_week"] * weeks, 1)
        h["products"][key] = {
            "label": meta["label"], "kind": k, "mt_last": round(mt_last, 1),
            "buy_price": round(buy, 1) if buy else None, "kalimati_avg": round(kal_avg, 1) if kal_avg else None,
            "realised_ratio": round(ratio, 3), "ratio_from_history": len(ratios) >= 5,
            "sale_price": round(kal_avg * ratio, 1) if kal_avg else None,
            "loss_pct": loss_pct, "weeks_held": round(weeks, 1),
        }

    # Electricity: units = base + per-MT × stock in the rooms that month
    h["elec"] = _fit_electricity(conn, q)
    # Running costs: last 12 months of expenses (excluding electricity) and wages
    exp = q("SELECT COALESCE(SUM(amount_npr),0) t FROM expenses WHERE date >= date('now','-12 months')")[0]["t"]
    wages = q("SELECT COALESCE(SUM(total_amount_npr),0) t FROM wage_payments WHERE payment_date >= date('now','-12 months')")[0]["t"]
    monthly_staff = q("SELECT COALESCE(SUM(daily_wage_npr),0) t FROM employees WHERE pay_type='monthly' AND is_active=1")[0]["t"]
    h["other_costs_year"] = round(exp)
    h["wages_year"] = round(max(wages, monthly_staff * 12))
    s = db.get_all_settings()
    h["loan_emi_year"] = round(float(s.get("loan_emi_monthly", 0) or 0) * 12)
    h["rent_per_sack"] = float(s.get("potato_rate_per_sack", 500) or 500)
    conn.close()
    return h


def _fit_electricity(conn, q):
    import nepali_datetime as nd
    bills = q("SELECT bs_year, bs_month, units_kwh, amount_npr FROM electricity_bills")
    if not bills:
        return dict(DEFAULT_ELEC, fitted=False, n=0)
    rate = sum(b["amount_npr"] for b in bills) / max(1, sum(b["units_kwh"] for b in bills))
    pts = []
    for b in bills:
        try:
            ad = nd.date(b["bs_year"], b["bs_month"], 28).to_datetime_date()
        except Exception:
            continue
        end = ad.isoformat()
        own = conn.execute("""SELECT
              (SELECT COALESCE(SUM(quantity_kg),0) FROM purchases WHERE date <= ?)
            - (SELECT COALESCE(SUM(quantity_kg),0) FROM sales WHERE date <= ?)
            - (SELECT COALESCE(SUM(quantity_lost_kg),0) FROM product_loss WHERE date <= ?)""", (end, end, end)).fetchone()[0]
        farm = conn.execute("""SELECT
              (SELECT COALESCE(SUM(sacks_in),0) FROM storage_records WHERE date_in <= ?)
            - (SELECT COALESCE(SUM(sacks_withdrawn),0) FROM storage_withdrawals WHERE withdrawal_date <= ?)""", (end, end)).fetchone()[0]
        pts.append(((own + farm * SACK_KG) / 1000, b["units_kwh"]))
    if len(pts) >= 6:
        n = len(pts)
        mx, my = sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n
        sxx = sum((p[0] - mx) ** 2 for p in pts)
        if sxx > 0:
            b1 = sum((p[0] - mx) * (p[1] - my) for p in pts) / sxx
            b0 = my - b1 * mx
            if b1 > 0 and b0 > 0:
                ss_res = sum((p[1] - (b0 + b1 * p[0])) ** 2 for p in pts)
                ss_tot = sum((p[1] - my) ** 2 for p in pts)
                return {"base_units": round(b0), "units_per_mt": round(b1, 1), "rate": round(rate, 2),
                        "fitted": True, "n": n, "r2": round(1 - ss_res / ss_tot, 2) if ss_tot else None}
    return dict(DEFAULT_ELEC, rate=round(rate, 2), fitted=False, n=len(pts))


# ── Plan ─────────────────────────────────────────────────────────────────────

def default_inputs(h):
    inp = {
        "season": h["last_season"] + 1,
        "capacity_mt": 1000, "rooms": 5,
        "farmer_sacks": h["farmer_sacks_last"] or 2000,
        "rent_per_sack": h["rent_per_sack"], "rent_collect_pct": h["rent_collect_pct"],
        "base_units": h["elec"]["base_units"], "units_per_mt": h["elec"]["units_per_mt"],
        "elec_rate": h["elec"]["rate"],
        "wages_year": h["wages_year"], "other_costs_year": h["other_costs_year"],
        "loan_emi_year": h["loan_emi_year"],
        "products": {},
    }
    for key, p in h["products"].items():
        inp["products"][key] = {"mt": p["mt_last"], "buy_price": p["buy_price"] or 0,
                                "sale_price": p["sale_price"] or 0, "loss_pct": p["loss_pct"]}
    return inp


def load_inputs(h):
    inp = default_inputs(h)
    saved = db.get_all_settings().get("planner_inputs")
    if saved:
        try:
            s = json.loads(saved)
            prods = s.pop("products", {})
            inp.update({k: v for k, v in s.items() if k in inp})
            for k, v in prods.items():
                if k in inp["products"]:
                    inp["products"][k].update(v)
        except (ValueError, TypeError):
            pass
    return inp


def compute(inp, h):
    farmer_in, farmer_out = h["farmer_in"], h["farmer_out"]
    farmer = [0.0] * 12
    own = {"potato": [0.0] * 12, "apple": [0.0] * 12}
    stock_farm, stock = 0.0, {}
    fs = inp["farmer_sacks"] * SACK_KG / 1000
    for i in range(12):
        stock_farm += fs * farmer_in[i] - fs * farmer_out[i]
        farmer[i] = max(0.0, stock_farm)
    trading = []
    for key, p in inp["products"].items():
        k = h["products"][key]["kind"]
        mt = p["mt"]
        loss = p["loss_pct"] / 100
        sold = mt * (1 - loss)
        s = 0.0
        for i in range(12):
            s += mt * h[f"{k}_buy"][i] - sold * h[f"{k}_sell"][i] - mt * loss / 12
            own[k][i] += max(0.0, s)
        revenue = sold * 1000 * p["sale_price"]
        cost = mt * 1000 * p["buy_price"]
        trading.append({"key": key, "label": h["products"][key]["label"], "mt": mt, "sold_mt": round(sold, 1),
                        "revenue": revenue, "cost": cost, "margin": revenue - cost,
                        "margin_per_kg": (revenue - cost) / (mt * 1000) if mt else 0})

    months = []
    for i in range(12):
        total = farmer[i] + own["potato"][i] + own["apple"][i]
        units = inp["base_units"] + inp["units_per_mt"] * total
        months.append({"month": MONTHS[i], "farmer": round(farmer[i], 1), "potato": round(own["potato"][i], 1),
                       "apple": round(own["apple"][i], 1), "total": round(total, 1),
                       "pct": round(100 * total / inp["capacity_mt"], 1), "units": round(units),
                       "elec_cost": round(units * inp["elec_rate"])})
    peak = max(months, key=lambda m: m["total"])
    room_mt = inp["capacity_mt"] / inp["rooms"]

    def chambers(m):
        pot, app = m["farmer"] + m["potato"], m["apple"]
        return (math.ceil(pot / room_mt - 1e-9) if pot > 0.5 else 0), (math.ceil(app / room_mt - 1e-9) if app > 0.5 else 0)

    for m in months:
        m["chambers"] = sum(chambers(m))
    # Room plan for the month that needs the most chambers (ties: the fuller month)
    worst = max(months, key=lambda m: (m["chambers"], m["total"]))
    potato_rooms, apple_rooms = chambers(worst)
    potato_amt, apple_amt = worst["farmer"] + worst["potato"], worst["apple"]
    rooms = []
    for r in range(max(inp["rooms"], potato_rooms + apple_rooms)):
        name = f"Chamber {r + 1}" if r < inp["rooms"] else f"Extra chamber {r + 1 - inp['rooms']}"
        if r < potato_rooms:
            fill = min(room_mt, potato_amt - r * room_mt)
            use = "Potato (farmers + own)"
        elif r < potato_rooms + apple_rooms:
            fill = min(room_mt, apple_amt - (r - potato_rooms) * room_mt)
            use = "Apple (own)"
        else:
            fill, use = 0, "Free"
        rooms.append({"name": name, "use": use, "mt": round(fill), "pct": round(100 * fill / room_mt), "extra": r >= inp["rooms"]})
    rooms_needed = potato_rooms + apple_rooms
    free_mt = inp["capacity_mt"] - peak["total"]
    # Extra farmer sacks that fit in the potato months without breaking capacity or chamber limits
    extra_mt = min(max(0.0, (inp["rooms"] - apple_rooms_m) * room_mt - (m["farmer"] + m["potato"]))
                   for m in months if (m["farmer"] + m["potato"]) > 0.5
                   for apple_rooms_m in [chambers(m)[1]]) if any(m["farmer"] > 0.5 for m in months) else 0.0
    extra_sacks = int(extra_mt * 1000 / SACK_KG) // 10 * 10

    rent = inp["farmer_sacks"] * inp["rent_per_sack"] * inp["rent_collect_pct"] / 100
    trade_margin = sum(t["margin"] for t in trading)
    elec = sum(m["elec_cost"] for m in months)
    costs = elec + inp["wages_year"] + inp["other_costs_year"]
    net = rent + trade_margin - costs
    low_trade = sum(t["revenue"] * 0.85 - t["cost"] for t in trading)
    net_low = rent + low_trade - costs

    warnings = []
    if peak["total"] > inp["capacity_mt"]:
        warnings.append(f"At the {peak['month']} peak you would hold {peak['total']:,.0f} MT, more than the "
                        f"{inp['capacity_mt']:,.0f} MT capacity. Take fewer sacks or buy less.")
    if rooms_needed > inp["rooms"] and apple_rooms and potato_rooms:
        warnings.append(f"In {worst['month']}, keeping potatoes and apples in separate rooms needs {rooms_needed} chambers, "
                        f"but you have {inp['rooms']}. Apples give off ethylene, which affects stored potatoes.")
    for t in trading:
        if t["mt"] and t["margin"] < 0:
            warnings.append(f"{t['label']}: at these prices, buying {t['mt']:,.0f} MT is expected to lose "
                            f"Rs. {-t['margin']:,.0f}. Check the buy and sale prices.")
    if net_low < 0 <= net:
        warnings.append("If market prices are 15% lower than expected, the season would make a loss.")
    return {"months": months, "peak": peak, "rooms": rooms, "rooms_needed": rooms_needed, "room_month": worst["month"], "free_mt": round(free_mt),
            "extra_sacks": extra_sacks, "trading": trading,
            "pl": {"rent": rent, "trade_margin": trade_margin, "elec": elec, "wages": inp["wages_year"],
                   "other": inp["other_costs_year"], "costs": costs, "net": net, "net_low": net_low,
                   "loan": inp["loan_emi_year"], "after_loan": net - inp["loan_emi_year"],
                   "units": sum(m["units"] for m in months)},
            "warnings": warnings}


def parse_form(form, h):
    inp = default_inputs(h)

    def num(name, cur, lo=0.0, hi=1e12):
        try:
            v = float(form.get(name, cur))
        except (TypeError, ValueError):
            return cur
        return min(max(v, lo), hi)
    for k in ("capacity_mt", "farmer_sacks", "rent_per_sack", "base_units", "units_per_mt", "elec_rate",
              "wages_year", "other_costs_year", "loan_emi_year"):
        inp[k] = num(k, inp[k])
    inp["rooms"] = int(num("rooms", inp["rooms"], 1, 50))
    inp["season"] = int(num("season", inp["season"], 2000, 2100))
    inp["rent_collect_pct"] = num("rent_collect_pct", inp["rent_collect_pct"], 0, 100)
    for key, p in inp["products"].items():
        for f in ("mt", "buy_price", "sale_price"):
            p[f] = num(f"{key}_{f}", p[f])
        p["loss_pct"] = num(f"{key}_loss_pct", p["loss_pct"], 0, 60)
    return inp


if __name__ == "__main__":
    h = history()
    inp = load_inputs(h)
    r = compute(inp, h)
    print(json.dumps({k: v for k, v in h.items() if k != "products"}, indent=1, default=str)[:1500])
    for k, p in h["products"].items():
        print(k, p)
    for m in r["months"]:
        print(m)
    print(r["rooms"], r["pl"], r["warnings"], "extra sacks", r["extra_sacks"])
