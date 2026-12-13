"""
seed_demo.py — Builds data/demo.db: a realistic copy of the business for demos.

It copies data/harvest.db (so Kalimati prices, settings, cold rooms and sensor
readings come along), clears the business records, and fills in two seasons
(2025 and 2026) of made-up purchases, sales, farmer storage, expenses, wages,
losses and electricity bills. All names are fictional. Records are added with
the app's own database functions, so stock, cost of goods and dues are worked
out exactly as when they are entered by hand. Sale prices follow Kalimati.

Your real database (data/harvest.db) is only read, never changed.

    python seed_demo.py            # (re)build data/demo.db
    HARVEST_DB=demo python app.py  # run the app on it
"""

import os
import random
import shutil
import sqlite3
from datetime import date, timedelta

from db_path import DATA_DIR

REAL = DATA_DIR / "harvest.db"
DEMO = DATA_DIR / "demo.db"
TODAY = date.today()
rng = random.Random(2083)

BUSINESS_TABLES = ["sale_payments", "sales", "purchases", "storage_payments", "storage_withdrawals",
                   "storage_records", "product_loss", "wage_payments", "employees", "expenses",
                   "electricity_bills", "products", "customers", "suppliers"]

FIRST = ["Ram", "Hari", "Krishna", "Bishnu", "Gopal", "Shyam", "Dil", "Man", "Tek", "Bhim", "Gita", "Sita",
         "Kamala", "Laxmi", "Sarita", "Bimala", "Durga", "Purna", "Nara", "Yam", "Dhan", "Khem", "Indra", "Mina"]
LAST = ["Gurung", "Thapa", "Poudel", "Adhikari", "Baral", "Subedi", "Kunwar", "Pun", "Sapkota", "Bhandari",
        "Pokharel", "Tiwari", "Rana", "Khatri", "Paudel", "Lamichhane"]
VILLAGES = ["Hemja", "Lwang", "Ghandruk", "Dhampus", "Sikles", "Bhadaure", "Lumle", "Sarangkot"]


def d(x):
    return x.isoformat()


def build():
    if DEMO.exists():
        DEMO.unlink()
    src = sqlite3.connect(REAL)
    dst = sqlite3.connect(DEMO)
    src.backup(dst)                 # consistent copy, even while the app is running
    src.close()
    for t in BUSINESS_TABLES:
        dst.execute(f"DELETE FROM {t}")
        dst.execute("DELETE FROM sqlite_sequence WHERE name = ?", (t,))
    for k, v in {"potato_season_start": "2026-06-01", "potato_season_end": "2026-12-31",
                 "potato_rate_per_sack": "500", "business_name": "Hemja Agro Private Limited"}.items():
        dst.execute("INSERT OR REPLACE INTO settings (id, key, value) VALUES "
                    "((SELECT id FROM settings WHERE key = ?), ?, ?)", (k, k, v))
    dst.commit()
    dst.close()

    os.environ["HARVEST_DB"] = str(DEMO)
    import database as db
    db.DATABASE_PATH = str(DEMO)
    seed(db)


def kalimati(conn, names, day):
    ph = ",".join("?" * len(names))
    r = conn.execute(f"SELECT avg_price FROM kalimati_raw WHERE name IN ({ph}) AND price_date <= ? "
                     f"ORDER BY price_date DESC LIMIT 1", (*names, d(day))).fetchone()
    return r[0] if r else None


def seed(db):
    import price_model
    conn = sqlite3.connect(DEMO)
    q = lambda sql, p=(): conn.execute(sql, p).fetchall()

    # ── Products, suppliers, customers ────────────────────────────────────────
    products = {  # key: (name, category, low-stock kg, rent rate, is_potato, price series)
        "red":   ("Potato Red (seed)", "Potato", 20000, None, True, "potato_red"),
        "white": ("Potato White (seed)", "Potato", 10000, None, True, "potato_white"),
        "fuji":  ("Apple Fuji", "Apple", 5000, 80, False, "apple_fuji"),
        "local": ("Apple Local (Mustang)", "Apple", 3000, 80, False, "apple_local"),
    }
    pid = {}
    for k, (name, cat, low, rent, pot, _) in products.items():
        db.add_product(name, cat, "kg", low, rent, pot)
        pid[k] = q("SELECT id FROM products WHERE name = ?", (name,))[0][0]

    supplier_ids = []
    for name, typ in [("Annapurna Seed Growers Co-op", "cooperative"), ("Lwang Farmers Group", "farmer group"),
                      ("Mustang Apple Traders", "trader"), ("Jomsom Fruit Collection Centre", "trader"),
                      ("Sikles Potato Producers", "farmer group")]:
        db.add_supplier(name, "", typ)
        supplier_ids.append(q("SELECT id FROM suppliers WHERE name = ?", (name,))[0][0])
    sup_potato, sup_apple = [supplier_ids[0], supplier_ids[1], supplier_ids[4]], supplier_ids[2:4]

    buyers = []
    for name, typ in [("Kalimati Wholesale Traders", "wholesaler"), ("Pokhara Krishi Bazaar", "wholesaler"),
                      ("Butwal Seed Suppliers", "wholesaler"), ("Chitwan Agro Centre", "wholesaler"),
                      ("Lakeside Fresh Mart", "retailer"), ("Narayangadh Fruit Depot", "wholesaler")]:
        db.add_customer(name, "", typ)
        buyers.append(q("SELECT id FROM customers WHERE name = ?", (name,))[0][0])

    farmers, seen = [], set()
    while len(farmers) < 48:
        n = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
        if n in seen:
            continue
        seen.add(n)
        db.add_customer(n, "", "farmer")
        farmers.append((q("SELECT id FROM customers WHERE name = ?", (n,))[0][0], n))

    events = []   # (date, order, fn, args)

    # ── Own trading: buy after harvest, sell through the season at Kalimati-linked prices ──
    for year in (2025, 2026):
        for key, total_mt, start, days, farmgate in (
                ("red", 420, date(year, 6, 5), 45, (24, 30)), ("white", 180, date(year, 6, 10), 40, (20, 25)),
                ("fuji", 90, date(year, 9, 20), 40, (150, 190)), ("local", 45, date(year, 9, 15), 30, (110, 140))):
            left, day = total_mt * 1000, start
            sup = sup_potato if key in ("red", "white") else sup_apple
            while left > 0:
                lot = min(left, rng.choice([8000, 10000, 12000, 15000, 20000]))
                events.append((day, 0, db.add_purchase, (rng.choice(sup), pid[key], lot, round(rng.uniform(*farmgate), 1),
                                                          rng.choice(["cash", "bank"]), "", d(day))))
                left -= lot
                day += timedelta(days=max(1, days * lot // (total_mt * 1000)))

        # Sales: seed potatoes go out Aug–Jan for planting; apples Oct–Mar.
        for key, first, last, share in (("red", date(year, 8, 1), date(year + 1, 1, 31), 0.82),
                                        ("white", date(year, 8, 10), date(year + 1, 1, 20), 0.85),
                                        ("fuji", date(year, 10, 15), date(year + 1, 3, 15), 0.8),
                                        ("local", date(year, 10, 1), date(year + 1, 2, 15), 0.85)):
            names = price_model.SERIES[products[key][5]]["names"]
            bought = sum(e[3][2] for e in events if e[2] == db.add_purchase and e[3][1] == pid[key]
                         and e[0].year == year)
            to_sell, day = bought * share, first
            while to_sell > 500 and day <= min(last, TODAY):
                sizes = [10000, 12000, 15000, 18000, 20000] if key in ("red", "white") else [2000, 3000, 4000, 5000]
                lot = min(to_sell, rng.choice(sizes))
                k = kalimati(conn, names, day) or 40
                price = round(k * rng.uniform(0.82, 0.95), 1)
                credit = rng.random() < 0.3
                events.append((day, 1, "sale", (rng.choice(buyers), pid[key], lot, price,
                                                "credit" if credit else rng.choice(["cash", "bank"]), "", d(day))))
                to_sell -= lot
                day += timedelta(days=rng.randint(4, 8) if key == "red" else rng.randint(5, 11))

    # ── Farmer storage (seed potato kept from harvest to planting) ──────────────
    storage_plan = []
    for year in (2025, 2026):
        for fid, fname in rng.sample(farmers, 36 if year == 2026 else 30):
            key = "red" if rng.random() < 0.7 else "white"
            sacks = rng.choice([20, 30, 40, 50, 60, 80, 100, 120])
            day_in = date(year, 6, 1) + timedelta(days=rng.randint(0, 50))
            upfront = rng.choice([0, 0, 0, 2000, 5000])
            storage_plan.append((year, fid, key, sacks, day_in, upfront))
            events.append((day_in, 2, "storage_in", (fid, key, sacks, day_in, upfront, year)))

    # ── Expenses, wages, electricity ─────────────────────────────────────────
    month = date(2025, 4, 1)
    while month <= TODAY:
        busy = month.month in (6, 7, 9, 10, 11, 12)
        ev = [("Transport", rng.randint(40, 90) * 1000 if busy else rng.randint(8, 20) * 1000, "Truck hire to Kalimati / Pokhara"),
              ("Packaging", rng.randint(25, 60) * 1000 if busy else rng.randint(3, 8) * 1000, "Jute sacks and apple crates"),
              ("Maintenance", rng.randint(8, 25) * 1000, "Compressor and door seal servicing"),
              ("Utilities", rng.randint(6, 12) * 1000, "Diesel for backup generator during load-shedding"),
              ("Processing", rng.randint(15, 35) * 1000 if busy else 0, "Grading and sorting labour (contract)"),
              ("Other", rng.randint(3, 8) * 1000, "Office, phone and internet")]
        for cat, amt, desc in ev:
            if amt:
                day = month + timedelta(days=rng.randint(2, 26))
                if day <= TODAY:
                    events.append((day, 3, db.add_expense, (cat, amt, desc, d(day))))
        nxt = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        month = nxt

    staff = [("Prakash Gurung", "Storage manager", 45000, "monthly"), ("Suman Thapa", "Refrigeration operator", 32000, "monthly"),
             ("Dil Bahadur Pun", "Night guard", 22000, "monthly"), ("Kamal Rana", "Night guard", 22000, "monthly"),
             ("Gita Baral", "Accounts", 28000, "monthly"), ("Hari Kunwar", "Loader", 900, "daily"),
             ("Bishnu Subedi", "Loader", 900, "daily"), ("Mina Poudel", "Grader", 850, "daily")]
    emp_ids = []
    for name, role, wage, pay in staff:
        db.add_employee(name, role, wage, "", pay)
        emp_ids.append((q("SELECT id FROM employees WHERE name = ?", (name,))[0][0], wage, pay))
    month = date(2025, 4, 1)
    while month <= TODAY:
        payday = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
        if payday <= TODAY:
            for eid, wage, pay in emp_ids:
                days = 1 if pay == "monthly" else rng.randint(14, 26) if month.month in (6, 7, 9, 10, 11, 12) else rng.randint(4, 10)
                events.append((payday, 4, db.add_wage_payment, (eid, days, days * wage, d(payday), "")))
        month = payday

    # ── Losses ───────────────────────────────────────────────────────────────
    loss_plan = [(date(2025, 7, 20), "red", 1800, "processing", "Grading Waste", "Undersized tubers at intake"),
                 (date(2025, 9, 14), "red", 2400, "storage", "Spoilage / Rotting", "Soft rot in Chamber 3"),
                 (date(2025, 11, 2), "fuji", 900, "storage", "Spoilage / Rotting", "Bruised fruit from one Jomsom lot"),
                 (date(2026, 1, 25), "white", 1500, "end_of_sale", "Unsold Remainder", "Sprouted end-of-season stock"),
                 (date(2026, 7, 18), "red", 2100, "processing", "Grading Waste", "Undersized tubers at intake"),
                 (date(2026, 7, 30), "white", 800, "processing", "Rejected Produce", "Greened tubers rejected"),
                 (date(2026, 11, 6), "fuji", 600, "storage", "Spoilage / Rotting", "Rot found during crate check"),
                 (TODAY - timedelta(days=1), "red", 3200, "storage", "Spoilage / Rotting",
                  "Chamber 2: soft rot found after CO2 / rot-gas alert")]
    for day, key, kgs, stage, reason, note in loss_plan:
        if day <= TODAY:
            events.append((day, 5, "loss", (key, kgs, stage, reason, note, day)))

    # ── Run everything in date order ─────────────────────────────────────────
    events.sort(key=lambda e: (e[0], e[1]))
    sales_made = []
    for day, _, fn, args in events:
        if fn == "sale":
            cust, prod, lot, price, method, notes, sd = args
            stock = q("SELECT current_stock_kg FROM products WHERE id = ?", (prod,))[0][0]
            lot = min(lot, stock - 500)
            if lot < 500:
                continue
            db.add_sale(cust, prod, lot, price, method, notes, sd)
            sales_made.append((q("SELECT MAX(id) FROM sales")[0][0], method, lot * price, day))
        elif fn == "storage_in":
            fid, key, sacks, day_in, upfront, year = args
            db.add_storage_record(fid, pid[key], sacks, sacks * 50, d(day_in), "season", f"{year}-06-01",
                                  f"{year}-12-31", 500, None, upfront, sacks * 500,
                                  f"From {rng.choice(VILLAGES)}")
        elif fn == "loss":
            key, kgs, stage, reason, note, ld = args
            avg = db.get_avg_purchase_price(pid[key])
            db.add_loss(pid[key], kgs, stage, reason, round(kgs * avg), note, d(ld))
        else:
            fn(*args)

    # Credit sales: most are paid in full within weeks; recent ones are partly open.
    for sid, method, total, day in sales_made:
        if method != "credit":
            continue
        age = (TODAY - day).days
        paid_share = 1.0 if age > 45 else rng.choice([0.5, 1.0, 1.0]) if age > 15 else rng.choice([0, 0.5, 1.0])
        if paid_share:
            pay_day = min(TODAY, day + timedelta(days=rng.randint(7, 30)))
            db.add_sale_payment(sid, round(total * paid_share, 2), d(pay_day), rng.choice(["bank", "cash"]))

    # Farmer withdrawals for planting (Sept–Jan); rent is due on the sacks taken out.
    for rec in q("SELECT id, sacks_in, date_in, upfront_paid_npr FROM storage_records ORDER BY id"):
        rid, sacks, date_in, upfront = rec
        year = int(date_in[:4])
        left, credit = sacks, upfront
        for share in ([0.5, 0.5] if rng.random() < 0.6 else [1.0]):
            day = date(year, 9, 15) + timedelta(days=rng.randint(0, 110))
            if day > TODAY:
                break
            out = left if share == 1.0 or left <= sacks * share else round(sacks * share)
            rent = out * 500
            settle = rng.random()
            # Older seasons are fully settled; this season some farmers still owe.
            paid = rent if year < TODAY.year or settle < 0.6 else rent * rng.choice([0, 0.5])
            paid = min(rent, paid + credit)
            credit = 0
            db.add_withdrawal(rid, out, rent, paid, max(0, rent - paid), d(day), "Taken for planting")
            left -= out
            if left <= 0:
                break

    # Electricity: monthly NEA bills (BS), more units when rooms are full and in summer.
    import nepali_datetime as nd
    bs = nd.date.from_datetime_date(date(2025, 4, 20))
    y, m = bs.year, bs.month
    today_bs = nd.date.from_datetime_date(TODAY)
    while (y, m) < (today_bs.year, today_bs.month):
        ad_mid = nd.date(y, m, 15).to_datetime_date()
        summer = ad_mid.month in (5, 6, 7, 8, 9)
        full = ad_mid.month in (6, 7, 8, 9, 10, 11, 12)
        units = round(rng.uniform(26000, 32000) * (1.25 if summer else 1) * (1.15 if full else 0.7))
        amount = round(units * 11.5 + 18000)
        last = (y, m) == ((today_bs.year, today_bs.month - 1) if today_bs.month > 1 else (today_bs.year - 1, 12))
        due = nd.date(y + (m == 12), m % 12 + 1, 20).to_datetime_date()
        db.add_electricity_bill(y, m, units, amount, None, None, d(due), "")
        if not last:
            bid = q("SELECT id FROM electricity_bills WHERE bs_year = ? AND bs_month = ?", (y, m))[0][0]
            db.mark_electricity_paid(bid, d(due - timedelta(days=rng.randint(1, 8))))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    conn.close()


if __name__ == "__main__":
    build()
    c = sqlite3.connect(DEMO)
    for t in ["products", "customers", "suppliers", "purchases", "sales", "sale_payments", "storage_records",
              "storage_withdrawals", "expenses", "employees", "wage_payments", "product_loss", "electricity_bills"]:
        print(f"{t:20s} {c.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>6,}")
    print("Real database untouched:", REAL)
