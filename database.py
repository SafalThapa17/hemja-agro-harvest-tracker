"""
database.py — All SQLite setup and query functions for Harvest Tracker.
Uses plain sqlite3 (no ORM). Every module has its own section.
"""

import sqlite3
import os
from datetime import date, timedelta

from db_path import db_file
DATABASE_PATH = str(db_file())


def get_db():
    """Return a database connection with dict-style row access."""
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create all tables and seed default settings. Safe to run multiple times."""
    os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)
    conn = get_db()
    c = conn.cursor()

    c.executescript('''
        CREATE TABLE IF NOT EXISTS products (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            name                    TEXT NOT NULL,
            category                TEXT,
            unit                    TEXT DEFAULT 'kg',
            current_stock_kg        REAL DEFAULT 0,
            low_stock_threshold_kg  REAL DEFAULT 0,
            storage_rent_rate_npr   REAL,
            is_potato               INTEGER DEFAULT 0,
            is_active               INTEGER DEFAULT 1,
            created_at              TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS suppliers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            phone       TEXT,
            type        TEXT,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS customers (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT NOT NULL,
            phone       TEXT,
            type        TEXT,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS purchases (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            supplier_id     INTEGER REFERENCES suppliers(id),
            product_id      INTEGER REFERENCES products(id),
            quantity_kg     REAL NOT NULL,
            price_per_kg    REAL NOT NULL,
            total_cost_npr  REAL NOT NULL,
            payment_method  TEXT,
            notes           TEXT,
            date            DATE NOT NULL,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS sales (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id         INTEGER REFERENCES customers(id),
            product_id          INTEGER REFERENCES products(id),
            quantity_kg         REAL NOT NULL,
            price_per_kg        REAL NOT NULL,
            total_revenue_npr   REAL NOT NULL,
            cost_of_goods_npr   REAL,
            profit_npr          REAL,
            payment_method      TEXT,
            notes               TEXT,
            date                DATE NOT NULL,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS expenses (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            category    TEXT NOT NULL,
            amount_npr  REAL NOT NULL,
            description TEXT,
            date        DATE NOT NULL,
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS employees (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            role            TEXT,
            daily_wage_npr  REAL NOT NULL,
            phone           TEXT,
            is_active       INTEGER DEFAULT 1,
            created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS wage_payments (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id         INTEGER REFERENCES employees(id),
            days_worked         REAL NOT NULL,
            total_amount_npr    REAL NOT NULL,
            payment_date        DATE NOT NULL,
            notes               TEXT,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS product_loss (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            product_id          INTEGER REFERENCES products(id),
            quantity_lost_kg    REAL NOT NULL,
            loss_stage          TEXT NOT NULL,
            loss_reason         TEXT NOT NULL,
            estimated_value_npr REAL,
            notes               TEXT,
            date                DATE NOT NULL,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS storage_records (
            id                          INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id                 INTEGER REFERENCES customers(id),
            product_id                  INTEGER REFERENCES products(id),
            sacks_in                    INTEGER NOT NULL,
            weight_kg                   REAL,
            date_in                     DATE NOT NULL,
            pricing_model               TEXT NOT NULL,
            season_start                DATE,
            season_end                  DATE,
            rate_per_sack_npr           REAL,
            monthly_rate_per_sack_npr   REAL,
            upfront_paid_npr            REAL DEFAULT 0,
            total_due_npr               REAL,
            sacks_remaining             INTEGER,
            status                      TEXT DEFAULT 'active',
            notes                       TEXT,
            created_at                  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS storage_withdrawals (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            storage_record_id   INTEGER REFERENCES storage_records(id),
            sacks_withdrawn     INTEGER NOT NULL,
            rent_due_npr        REAL NOT NULL,
            amount_paid_npr     REAL NOT NULL,
            outstanding_npr     REAL,
            withdrawal_date     DATE NOT NULL,
            notes               TEXT,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS storage_payments (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            storage_record_id   INTEGER REFERENCES storage_records(id),
            amount_npr          REAL NOT NULL,
            payment_date        DATE NOT NULL,
            payment_type        TEXT,
            notes               TEXT,
            created_at          TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS sale_payments (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            sale_id       INTEGER NOT NULL REFERENCES sales(id),
            amount_paid   REAL NOT NULL,
            payment_date  DATE NOT NULL,
            payment_mode  TEXT DEFAULT 'cash',
            notes         TEXT,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS settings (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            key     TEXT UNIQUE NOT NULL,
            value   TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS electricity_bills (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            bs_year       INTEGER NOT NULL,
            bs_month      INTEGER NOT NULL CHECK(bs_month BETWEEN 1 AND 12),
            prev_reading  REAL,
            curr_reading  REAL,
            units_kwh     REAL NOT NULL,
            amount_npr    REAL NOT NULL,
            rate_per_unit REAL,
            due_date      TEXT,
            paid          INTEGER NOT NULL DEFAULT 0,
            paid_date     TEXT,
            notes         TEXT,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(bs_year, bs_month)
        );
    ''')

    # Migration: add pay_type column to employees (safe to run on existing DB)
    try:
        c.execute("ALTER TABLE employees ADD COLUMN pay_type TEXT DEFAULT 'daily'")
    except Exception:
        pass  # column already exists

    # Seed default settings (INSERT OR IGNORE = safe on re-runs)
    defaults = [
        ('business_name',       'My Harvest Business'),
        ('potato_season_start', '2025-06-01'),
        ('potato_season_end',   '2025-10-31'),
        ('potato_rate_per_sack','500'),
        ('currency_symbol',     'Rs.'),
        ('use_bs_calendar',     'no'),
        ('loan_emi_monthly',    '0'),
    ]
    for key, value in defaults:
        c.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (key, value))

    conn.commit()
    conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# PRODUCTS
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_products(active_only=False):
    conn = get_db()
    if active_only:
        rows = conn.execute(
            'SELECT * FROM products WHERE is_active = 1 ORDER BY name'
        ).fetchall()
    else:
        rows = conn.execute('SELECT * FROM products ORDER BY name').fetchall()
    conn.close()
    return rows


def get_product(product_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM products WHERE id = ?', (product_id,)).fetchone()
    conn.close()
    return row


def add_product(name, category, unit, low_stock_threshold, storage_rent_rate, is_potato):
    conn = get_db()
    conn.execute(
        '''INSERT INTO products (name, category, unit, low_stock_threshold_kg,
           storage_rent_rate_npr, is_potato)
           VALUES (?, ?, ?, ?, ?, ?)''',
        (name, category, unit, low_stock_threshold, storage_rent_rate, 1 if is_potato else 0)
    )
    conn.commit()
    conn.close()


def delete_product(product_id):
    """
    Permanently delete a product ONLY if it has no linked records.
    Raises ValueError with a human-readable reason if any transactions exist.
    """
    conn = get_db()

    checks = [
        ('purchases',        'purchase',          'product_id'),
        ('sales',            'sale',              'product_id'),
        ('product_loss',     'loss record',       'product_id'),
        ('storage_records',  'storage record',    'product_id'),
    ]
    for table, label, col in checks:
        count = conn.execute(
            f'SELECT COUNT(*) FROM {table} WHERE {col} = ?', (product_id,)
        ).fetchone()[0]
        if count:
            conn.close()
            raise ValueError(
                f"Cannot delete — this product has {count} {label}{'s' if count > 1 else ''} linked to it. "
                f"Use Edit → uncheck 'Product is active' to hide it instead."
            )

    conn.execute('DELETE FROM products WHERE id = ?', (product_id,))
    conn.commit()
    conn.close()


def update_product(product_id, name, category, unit, low_stock_threshold,
                   storage_rent_rate, is_potato, is_active):
    conn = get_db()
    conn.execute(
        '''UPDATE products
           SET name=?, category=?, unit=?, low_stock_threshold_kg=?,
               storage_rent_rate_npr=?, is_potato=?, is_active=?
           WHERE id=?''',
        (name, category, unit, low_stock_threshold,
         storage_rent_rate, 1 if is_potato else 0, is_active, product_id)
    )
    conn.commit()
    conn.close()


def update_stock(product_id, delta_kg, conn=None):
    """Adjust stock ± delta_kg. Pass an open conn to participate in a transaction."""
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    conn.execute(
        'UPDATE products SET current_stock_kg = current_stock_kg + ? WHERE id = ?',
        (delta_kg, product_id)
    )
    if own_conn:
        conn.commit()
        conn.close()


def get_avg_purchase_price(product_id, conn=None):
    """Weighted average purchase price for a product (for COGS)."""
    own_conn = conn is None
    if own_conn:
        conn = get_db()
    row = conn.execute(
        '''SELECT CASE WHEN SUM(quantity_kg) > 0
                  THEN SUM(total_cost_npr) / SUM(quantity_kg)
                  ELSE 0 END AS avg_price
           FROM purchases WHERE product_id = ?''',
        (product_id,)
    ).fetchone()
    if own_conn:
        conn.close()
    return row['avg_price'] if row else 0


def get_low_stock_products():
    conn = get_db()
    rows = conn.execute(
        '''SELECT * FROM products
           WHERE is_active = 1
             AND low_stock_threshold_kg > 0
             AND current_stock_kg <= low_stock_threshold_kg
           ORDER BY name'''
    ).fetchall()
    conn.close()
    return rows


# ═══════════════════════════════════════════════════════════════════════════════
# SUPPLIERS
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_suppliers():
    conn = get_db()
    rows = conn.execute('SELECT * FROM suppliers ORDER BY name').fetchall()
    conn.close()
    return rows


def add_supplier(name, phone, supplier_type):
    conn = get_db()
    cursor = conn.execute(
        'INSERT INTO suppliers (name, phone, type) VALUES (?, ?, ?)',
        (name, phone, supplier_type)
    )
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return new_id


# ═══════════════════════════════════════════════════════════════════════════════
# CUSTOMERS
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_customers():
    conn = get_db()
    rows = conn.execute('SELECT * FROM customers ORDER BY name').fetchall()
    conn.close()
    return rows


def add_customer(name, phone, customer_type):
    conn = get_db()
    cursor = conn.execute(
        'INSERT INTO customers (name, phone, type) VALUES (?, ?, ?)',
        (name, phone, customer_type)
    )
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return new_id


# ═══════════════════════════════════════════════════════════════════════════════
# PURCHASES
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_purchases(product_id=None, supplier_id=None,
                      start_date=None, end_date=None, limit=None):
    conn = get_db()
    query = '''
        SELECT p.*, pr.name AS product_name, s.name AS supplier_name
        FROM purchases p
        JOIN products pr ON p.product_id = pr.id
        LEFT JOIN suppliers s ON p.supplier_id = s.id
        WHERE 1=1
    '''
    params = []
    if product_id:
        query += ' AND p.product_id = ?';  params.append(product_id)
    if supplier_id:
        query += ' AND p.supplier_id = ?'; params.append(supplier_id)
    if start_date:
        query += ' AND p.date >= ?';       params.append(start_date)
    if end_date:
        query += ' AND p.date <= ?';       params.append(end_date)
    query += ' ORDER BY p.date DESC, p.created_at DESC'
    if limit:
        query += f' LIMIT {int(limit)}'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def add_purchase(supplier_id, product_id, quantity_kg, price_per_kg,
                 payment_method, notes, purchase_date):
    conn = get_db()
    total = quantity_kg * price_per_kg
    conn.execute(
        '''INSERT INTO purchases
           (supplier_id, product_id, quantity_kg, price_per_kg,
            total_cost_npr, payment_method, notes, date)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)''',
        (supplier_id, product_id, quantity_kg, price_per_kg,
         total, payment_method, notes, purchase_date)
    )
    update_stock(product_id, quantity_kg, conn)
    conn.commit()
    conn.close()


def delete_purchase(purchase_id):
    conn = get_db()
    row = conn.execute('SELECT product_id, quantity_kg FROM purchases WHERE id = ?',
                       (purchase_id,)).fetchone()
    if row:
        update_stock(row['product_id'], -row['quantity_kg'], conn)
        conn.execute('DELETE FROM purchases WHERE id = ?', (purchase_id,))
    conn.commit()
    conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# SALES
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_sales(product_id=None, customer_id=None,
                  start_date=None, end_date=None, limit=None):
    conn = get_db()
    query = '''
        SELECT s.*,
               pr.name AS product_name,
               c.name  AS customer_name,
               COALESCE(SUM(sp.amount_paid), 0) AS collected_npr,
               CASE WHEN s.payment_method = 'credit'
                    THEN s.total_revenue_npr - COALESCE(SUM(sp.amount_paid), 0)
                    ELSE 0 END AS outstanding_npr
        FROM sales s
        JOIN  products pr ON s.product_id = pr.id
        LEFT JOIN customers c  ON s.customer_id = c.id
        LEFT JOIN sale_payments sp ON s.id = sp.sale_id
        WHERE 1=1
    '''
    params = []
    if product_id:
        query += ' AND s.product_id = ?';  params.append(product_id)
    if customer_id:
        query += ' AND s.customer_id = ?'; params.append(customer_id)
    if start_date:
        query += ' AND s.date >= ?';       params.append(start_date)
    if end_date:
        query += ' AND s.date <= ?';       params.append(end_date)
    query += ' GROUP BY s.id ORDER BY s.date DESC, s.created_at DESC'
    if limit:
        query += f' LIMIT {int(limit)}'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def add_sale(customer_id, product_id, quantity_kg, price_per_kg,
             payment_method, notes, sale_date):
    conn = get_db()
    # Stock guard
    product = conn.execute(
        'SELECT current_stock_kg FROM products WHERE id = ?', (product_id,)
    ).fetchone()
    if product and product['current_stock_kg'] < quantity_kg:
        conn.close()
        raise ValueError(
            f"Insufficient stock. Available: {product['current_stock_kg']} kg"
        )
    total_revenue = quantity_kg * price_per_kg
    avg_price = get_avg_purchase_price(product_id, conn)
    cost_of_goods = quantity_kg * avg_price
    profit = total_revenue - cost_of_goods
    conn.execute(
        '''INSERT INTO sales
           (customer_id, product_id, quantity_kg, price_per_kg,
            total_revenue_npr, cost_of_goods_npr, profit_npr,
            payment_method, notes, date)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (customer_id, product_id, quantity_kg, price_per_kg,
         total_revenue, cost_of_goods, profit,
         payment_method, notes, sale_date)
    )
    update_stock(product_id, -quantity_kg, conn)
    conn.commit()
    conn.close()


def delete_sale(sale_id):
    conn = get_db()
    row = conn.execute('SELECT product_id, quantity_kg FROM sales WHERE id = ?',
                       (sale_id,)).fetchone()
    if row:
        update_stock(row['product_id'], row['quantity_kg'], conn)
        conn.execute('DELETE FROM sale_payments WHERE sale_id = ?', (sale_id,))
        conn.execute('DELETE FROM sales WHERE id = ?', (sale_id,))
    conn.commit()
    conn.close()


# ── Credit receivables ───────────────────────────────────────────────────────

def get_total_receivables():
    """Total outstanding across all credit sales (money owed to you)."""
    conn = get_db()
    val = conn.execute('''
        SELECT COALESCE(SUM(s.total_revenue_npr - COALESCE(col.total,0)), 0)
        FROM sales s
        LEFT JOIN (SELECT sale_id, SUM(amount_paid) AS total
                   FROM sale_payments GROUP BY sale_id) col ON s.id = col.sale_id
        WHERE s.payment_method = 'credit'
          AND (s.total_revenue_npr - COALESCE(col.total,0)) > 0.009
    ''').fetchone()[0] or 0
    conn.close()
    return val


def get_receivables_by_customer():
    """Outstanding credit sales grouped by customer, sorted by amount."""
    conn = get_db()
    rows = conn.execute('''
        SELECT COALESCE(c.name,'—') AS customer_name, c.id AS customer_id,
               COUNT(s.id)  AS num_invoices,
               SUM(s.total_revenue_npr) AS total_invoiced,
               COALESCE(SUM(col.total), 0) AS total_collected,
               SUM(s.total_revenue_npr) - COALESCE(SUM(col.total), 0) AS total_outstanding,
               MIN(s.date) AS oldest_invoice_date
        FROM sales s
        LEFT JOIN customers c ON s.customer_id = c.id
        LEFT JOIN (SELECT sale_id, SUM(amount_paid) AS total
                   FROM sale_payments GROUP BY sale_id) col ON s.id = col.sale_id
        WHERE s.payment_method = 'credit'
          AND (s.total_revenue_npr - COALESCE(col.total,0)) > 0.009
        GROUP BY s.customer_id
        ORDER BY total_outstanding DESC
    ''').fetchall()
    conn.close()
    return rows


def get_sale_payments(sale_id):
    conn = get_db()
    rows = conn.execute(
        'SELECT * FROM sale_payments WHERE sale_id = ? ORDER BY payment_date DESC',
        (sale_id,)
    ).fetchall()
    conn.close()
    return rows


def add_sale_payment(sale_id, amount_paid, payment_date, payment_mode, notes=''):
    conn = get_db()
    row = conn.execute('''
        SELECT s.total_revenue_npr, COALESCE(SUM(sp.amount_paid),0) AS collected
        FROM sales s
        LEFT JOIN sale_payments sp ON s.id = sp.sale_id
        WHERE s.id = ?
    ''', (sale_id,)).fetchone()
    if row is None:
        conn.close()
        raise ValueError('Sale not found')
    outstanding = row['total_revenue_npr'] - row['collected']
    if amount_paid > outstanding + 0.01:
        conn.close()
        raise ValueError(f'Amount exceeds outstanding balance of Rs. {outstanding:,.0f}')
    conn.execute('''
        INSERT INTO sale_payments (sale_id, amount_paid, payment_date, payment_mode, notes)
        VALUES (?, ?, ?, ?, ?)
    ''', (sale_id, amount_paid, payment_date, payment_mode, notes))
    conn.commit()
    conn.close()


def delete_sale_payment(payment_id):
    conn = get_db()
    conn.execute('DELETE FROM sale_payments WHERE id = ?', (payment_id,))
    conn.commit()
    conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# EXPENSES
# ═══════════════════════════════════════════════════════════════════════════════

EXPENSE_CATEGORIES = [
    'Transport', 'Storage Rental', 'Processing',
    'Packaging', 'Utilities', 'Maintenance', 'Other'
]


def get_all_expenses(category=None, start_date=None, end_date=None):
    conn = get_db()
    query = 'SELECT * FROM expenses WHERE 1=1'
    params = []
    if category:
        query += ' AND category = ?'; params.append(category)
    if start_date:
        query += ' AND date >= ?';    params.append(start_date)
    if end_date:
        query += ' AND date <= ?';    params.append(end_date)
    query += ' ORDER BY date DESC, created_at DESC'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def add_expense(category, amount_npr, description, expense_date):
    conn = get_db()
    conn.execute(
        'INSERT INTO expenses (category, amount_npr, description, date) VALUES (?, ?, ?, ?)',
        (category, amount_npr, description, expense_date)
    )
    conn.commit()
    conn.close()


def delete_expense(expense_id):
    conn = get_db()
    conn.execute('DELETE FROM expenses WHERE id = ?', (expense_id,))
    conn.commit()
    conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# DELETE HELPERS (used across modules)
# ═══════════════════════════════════════════════════════════════════════════════

def delete_loss(loss_id):
    """Delete a loss record and add the quantity back to product stock."""
    conn = get_db()
    row = conn.execute(
        'SELECT product_id, quantity_lost_kg FROM product_loss WHERE id = ?',
        (loss_id,)
    ).fetchone()
    if row:
        update_stock(row['product_id'], row['quantity_lost_kg'], conn)
        conn.execute('DELETE FROM product_loss WHERE id = ?', (loss_id,))
    conn.commit()
    conn.close()


def delete_employee(employee_id):
    """Delete an employee — blocked if they have wage payment records."""
    conn = get_db()
    count = conn.execute(
        'SELECT COUNT(*) FROM wage_payments WHERE employee_id = ?', (employee_id,)
    ).fetchone()[0]
    if count:
        conn.close()
        raise ValueError(
            f"Cannot delete — this employee has {count} wage payment"
            f"{'s' if count > 1 else ''} on record. "
            f"Delete their wage payments first."
        )
    conn.execute('DELETE FROM employees WHERE id = ?', (employee_id,))
    conn.commit()
    conn.close()


def delete_wage_payment(payment_id):
    """Delete a single wage payment row."""
    conn = get_db()
    conn.execute('DELETE FROM wage_payments WHERE id = ?', (payment_id,))
    conn.commit()
    conn.close()


def delete_storage_record(record_id):
    """Delete a storage intake record — blocked if withdrawals or payments exist."""
    conn = get_db()
    w = conn.execute(
        'SELECT COUNT(*) FROM storage_withdrawals WHERE storage_record_id = ?',
        (record_id,)
    ).fetchone()[0]
    p = conn.execute(
        'SELECT COUNT(*) FROM storage_payments WHERE storage_record_id = ?',
        (record_id,)
    ).fetchone()[0]
    if w or p:
        conn.close()
        parts = []
        if w: parts.append(f"{w} withdrawal{'s' if w > 1 else ''}")
        if p: parts.append(f"{p} payment{'s' if p > 1 else ''}")
        raise ValueError(
            f"Cannot delete — this record has {' and '.join(parts)} linked to it. "
            f"Delete those entries first."
        )
    conn.execute('DELETE FROM storage_records WHERE id = ?', (record_id,))
    conn.commit()
    conn.close()


def delete_withdrawal(withdrawal_id):
    """Delete a withdrawal and restore its sacks to the parent storage record."""
    conn = get_db()
    row = conn.execute(
        'SELECT storage_record_id, sacks_withdrawn FROM storage_withdrawals WHERE id = ?',
        (withdrawal_id,)
    ).fetchone()
    if row:
        # Restore sacks and re-open the record if it was auto-closed
        conn.execute(
            '''UPDATE storage_records
               SET sacks_remaining = sacks_remaining + ?,
                   status = CASE WHEN status = 'closed' THEN 'active' ELSE status END
               WHERE id = ?''',
            (row['sacks_withdrawn'], row['storage_record_id'])
        )
        conn.execute('DELETE FROM storage_withdrawals WHERE id = ?', (withdrawal_id,))
    conn.commit()
    conn.close()


def get_expense_summary_by_category(start_date=None, end_date=None):
    conn = get_db()
    query = '''
        SELECT category, SUM(amount_npr) AS total
        FROM expenses WHERE 1=1
    '''
    params = []
    if start_date:
        query += ' AND date >= ?'; params.append(start_date)
    if end_date:
        query += ' AND date <= ?'; params.append(end_date)
    query += ' GROUP BY category ORDER BY total DESC'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


# ═══════════════════════════════════════════════════════════════════════════════
# EMPLOYEES & WAGES
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_employees(active_only=False):
    conn = get_db()
    if active_only:
        rows = conn.execute(
            'SELECT * FROM employees WHERE is_active = 1 ORDER BY name'
        ).fetchall()
    else:
        rows = conn.execute(
            'SELECT * FROM employees ORDER BY is_active DESC, name'
        ).fetchall()
    conn.close()
    return rows


def get_employee(employee_id):
    conn = get_db()
    row = conn.execute('SELECT * FROM employees WHERE id = ?', (employee_id,)).fetchone()
    conn.close()
    return row


def add_employee(name, role, daily_wage_npr, phone, pay_type='daily'):
    conn = get_db()
    conn.execute(
        'INSERT INTO employees (name, role, daily_wage_npr, phone, pay_type) VALUES (?, ?, ?, ?, ?)',
        (name, role, daily_wage_npr, phone, pay_type)
    )
    conn.commit()
    conn.close()


def update_employee(employee_id, name, role, daily_wage_npr, phone, is_active, pay_type='daily'):
    conn = get_db()
    conn.execute(
        '''UPDATE employees
           SET name=?, role=?, daily_wage_npr=?, phone=?, is_active=?, pay_type=?
           WHERE id=?''',
        (name, role, daily_wage_npr, phone, is_active, pay_type, employee_id)
    )
    conn.commit()
    conn.close()


def get_wage_payments(employee_id=None, start_date=None, end_date=None):
    conn = get_db()
    query = '''
        SELECT wp.*, e.name AS employee_name, e.role, e.pay_type
        FROM wage_payments wp
        JOIN employees e ON wp.employee_id = e.id
        WHERE 1=1
    '''
    params = []
    if employee_id:
        query += ' AND wp.employee_id = ?';    params.append(employee_id)
    if start_date:
        query += ' AND wp.payment_date >= ?';  params.append(start_date)
    if end_date:
        query += ' AND wp.payment_date <= ?';  params.append(end_date)
    query += ' ORDER BY wp.payment_date DESC'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def add_wage_payment(employee_id, days_worked, total_amount_npr, payment_date, notes):
    conn = get_db()
    conn.execute(
        '''INSERT INTO wage_payments
           (employee_id, days_worked, total_amount_npr, payment_date, notes)
           VALUES (?, ?, ?, ?, ?)''',
        (employee_id, days_worked, total_amount_npr, payment_date, notes)
    )
    conn.commit()
    conn.close()


# ═══════════════════════════════════════════════════════════════════════════════
# LOSS TRACKING
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_losses(product_id=None, start_date=None, end_date=None):
    conn = get_db()
    query = '''
        SELECT pl.*, p.name AS product_name
        FROM product_loss pl
        JOIN products p ON pl.product_id = p.id
        WHERE 1=1
    '''
    params = []
    if product_id:
        query += ' AND pl.product_id = ?'; params.append(product_id)
    if start_date:
        query += ' AND pl.date >= ?';      params.append(start_date)
    if end_date:
        query += ' AND pl.date <= ?';      params.append(end_date)
    query += ' ORDER BY pl.date DESC'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def add_loss(product_id, quantity_lost_kg, loss_stage, loss_reason,
             estimated_value_npr, notes, loss_date):
    conn = get_db()
    # Stock guard
    product = conn.execute(
        'SELECT current_stock_kg FROM products WHERE id = ?', (product_id,)
    ).fetchone()
    if product and product['current_stock_kg'] < quantity_lost_kg:
        conn.close()
        raise ValueError(
            f"Insufficient stock. Available: {product['current_stock_kg']} kg"
        )
    conn.execute(
        '''INSERT INTO product_loss
           (product_id, quantity_lost_kg, loss_stage, loss_reason,
            estimated_value_npr, notes, date)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (product_id, quantity_lost_kg, loss_stage, loss_reason,
         estimated_value_npr, notes, loss_date)
    )
    update_stock(product_id, -quantity_lost_kg, conn)
    conn.commit()
    conn.close()


def get_loss_summary(start_date=None, end_date=None):
    conn = get_db()
    query = '''
        SELECT pl.loss_stage, SUM(pl.quantity_lost_kg) AS kg_lost,
               SUM(pl.estimated_value_npr) AS value_lost
        FROM product_loss pl WHERE 1=1
    '''
    params = []
    if start_date:
        query += ' AND pl.date >= ?'; params.append(start_date)
    if end_date:
        query += ' AND pl.date <= ?'; params.append(end_date)
    query += ' GROUP BY pl.loss_stage'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


# ═══════════════════════════════════════════════════════════════════════════════
# STORAGE RENT
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_storage_records(status=None):
    conn = get_db()
    query = '''
        SELECT sr.*, c.name AS customer_name, p.name AS product_name, p.is_potato
        FROM storage_records sr
        JOIN customers c ON sr.customer_id = c.id
        JOIN products p ON sr.product_id = p.id
        WHERE 1=1
    '''
    params = []
    if status:
        query += ' AND sr.status = ?'; params.append(status)
    query += ' ORDER BY sr.date_in DESC'
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return rows


def get_storage_record(record_id):
    conn = get_db()
    row = conn.execute(
        '''SELECT sr.*, c.name AS customer_name, p.name AS product_name, p.is_potato
           FROM storage_records sr
           JOIN customers c ON sr.customer_id = c.id
           JOIN products p ON sr.product_id = p.id
           WHERE sr.id = ?''',
        (record_id,)
    ).fetchone()
    conn.close()
    return row


def add_storage_record(customer_id, product_id, sacks_in, weight_kg, date_in,
                        pricing_model, season_start, season_end,
                        rate_per_sack_npr, monthly_rate_per_sack_npr,
                        upfront_paid_npr, total_due_npr, notes):
    conn = get_db()
    conn.execute(
        '''INSERT INTO storage_records
           (customer_id, product_id, sacks_in, weight_kg, date_in, pricing_model,
            season_start, season_end, rate_per_sack_npr, monthly_rate_per_sack_npr,
            upfront_paid_npr, total_due_npr, sacks_remaining, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
        (customer_id, product_id, sacks_in, weight_kg, date_in, pricing_model,
         season_start, season_end, rate_per_sack_npr, monthly_rate_per_sack_npr,
         upfront_paid_npr, total_due_npr, sacks_in, notes)
    )
    conn.commit()
    conn.close()


def add_withdrawal(storage_record_id, sacks_withdrawn, rent_due_npr,
                   amount_paid_npr, outstanding_npr, withdrawal_date, notes):
    conn = get_db()
    conn.execute(
        '''INSERT INTO storage_withdrawals
           (storage_record_id, sacks_withdrawn, rent_due_npr,
            amount_paid_npr, outstanding_npr, withdrawal_date, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (storage_record_id, sacks_withdrawn, rent_due_npr,
         amount_paid_npr, outstanding_npr, withdrawal_date, notes)
    )
    # Decrement sacks and auto-close when empty
    conn.execute(
        'UPDATE storage_records SET sacks_remaining = sacks_remaining - ? WHERE id = ?',
        (sacks_withdrawn, storage_record_id)
    )
    conn.execute(
        '''UPDATE storage_records SET status = 'closed'
           WHERE id = ? AND sacks_remaining <= 0''',
        (storage_record_id,)
    )
    conn.commit()
    conn.close()


def add_storage_payment(storage_record_id, amount_npr, payment_date, payment_type, notes):
    conn = get_db()
    conn.execute(
        '''INSERT INTO storage_payments
           (storage_record_id, amount_npr, payment_date, payment_type, notes)
           VALUES (?, ?, ?, ?, ?)''',
        (storage_record_id, amount_npr, payment_date, payment_type, notes)
    )
    conn.commit()
    conn.close()


def get_storage_withdrawals(storage_record_id):
    conn = get_db()
    rows = conn.execute(
        '''SELECT * FROM storage_withdrawals
           WHERE storage_record_id = ? ORDER BY withdrawal_date DESC''',
        (storage_record_id,)
    ).fetchall()
    conn.close()
    return rows


def get_storage_payments(storage_record_id):
    conn = get_db()
    rows = conn.execute(
        '''SELECT * FROM storage_payments
           WHERE storage_record_id = ? ORDER BY payment_date DESC''',
        (storage_record_id,)
    ).fetchall()
    conn.close()
    return rows


def get_outstanding_storage():
    """Active storage records with any unpaid balance."""
    conn = get_db()
    rows = conn.execute('''
        SELECT sr.*, c.name AS customer_name, p.name AS product_name,
               COALESCE(SUM(sw.outstanding_npr), 0) AS total_outstanding
        FROM storage_records sr
        JOIN customers c ON sr.customer_id = c.id
        JOIN products p ON sr.product_id = p.id
        LEFT JOIN storage_withdrawals sw ON sr.id = sw.storage_record_id
        GROUP BY sr.id
        HAVING total_outstanding > 0
        ORDER BY total_outstanding DESC
    ''').fetchall()
    conn.close()
    return rows


# ═══════════════════════════════════════════════════════════════════════════════
# SETTINGS
# ═══════════════════════════════════════════════════════════════════════════════

def get_all_settings():
    conn = get_db()
    rows = conn.execute('SELECT * FROM settings ORDER BY key').fetchall()
    conn.close()
    return {row['key']: row['value'] for row in rows}


def get_setting(key):
    conn = get_db()
    row = conn.execute('SELECT value FROM settings WHERE key = ?', (key,)).fetchone()
    conn.close()
    return row['value'] if row else None


def update_setting(key, value):
    conn = get_db()
    conn.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (key, value))
    conn.commit()
    conn.close()


def get_monthly_target_status():
    """
    Returns how far the current month's income (sales + storage rent) has
    progressed toward the fixed monthly obligations (bank loan EMI +
    active monthly-salary employees).
    """
    import calendar as _cal

    conn          = get_db()
    settings_dict = get_all_settings()

    loan_emi         = float(settings_dict.get('loan_emi_monthly', 0) or 0)
    monthly_sal      = conn.execute(
        "SELECT COALESCE(SUM(daily_wage_npr), 0) AS t "
        "FROM employees WHERE pay_type='monthly' AND is_active=1"
    ).fetchone()['t']
    num_monthly_emps = conn.execute(
        "SELECT COUNT(*) AS c "
        "FROM employees WHERE pay_type='monthly' AND is_active=1"
    ).fetchone()['c']

    target      = loan_emi + monthly_sal
    today_d     = date.today()
    month_start = today_d.replace(day=1).isoformat()

    sales = conn.execute(
        "SELECT COALESCE(SUM(total_revenue_npr), 0) AS t FROM sales WHERE date >= ?",
        (month_start,)
    ).fetchone()['t']

    rent = conn.execute(
        "SELECT COALESCE(SUM(amount_paid_npr), 0) AS t "
        "FROM storage_withdrawals WHERE withdrawal_date >= ?",
        (month_start,)
    ).fetchone()['t']

    conn.close()

    income         = sales + rent
    days_in_month  = _cal.monthrange(today_d.year, today_d.month)[1]
    day_of_month   = today_d.day
    days_remaining = days_in_month - day_of_month

    if target > 0:
        pct       = round(min(100.0, income / target * 100), 1)
        sales_pct = round(min(100.0, sales  / target * 100), 1)
        rent_pct  = round(min(100.0 - sales_pct, rent / target * 100), 1)
    else:
        pct = sales_pct = rent_pct = 0.0

    daily_needed = (
        round((target - income) / days_remaining, 0)
        if days_remaining > 0 and income < target
        else 0.0
    )

    return {
        'target':          target,
        'loan_emi':        loan_emi,
        'monthly_salaries': monthly_sal,
        'num_monthly_emps': num_monthly_emps,
        'income':          income,
        'sales':           sales,
        'rent':            rent,
        'pct':             pct,
        'sales_pct':       sales_pct,
        'rent_pct':        rent_pct,
        'remaining':       max(0.0, target - income),
        'surplus':         max(0.0, income - target),
        'covered':         income >= target and target > 0,
        'days_remaining':  days_remaining,
        'days_in_month':   days_in_month,
        'day_of_month':    day_of_month,
        'daily_needed':    daily_needed,
        'target_set':      target > 0,
        'month_name':      today_d.strftime('%B %Y'),
        'month_iso':       today_d.replace(day=1).isoformat(),
    }


# ═══════════════════════════════════════════════════════════════════════════════
# DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════

def get_dashboard_stats():
    conn = get_db()
    today = date.today()
    month_start = today.replace(day=1).isoformat()
    month_end = today.isoformat()

    def scalar(query, params=()):
        return conn.execute(query, params).fetchone()[0] or 0

    # Cash basis: cash/bank sales + credit payments actually received this month
    income = (
        scalar("SELECT COALESCE(SUM(total_revenue_npr),0) FROM sales "
               "WHERE payment_method != 'credit' AND date BETWEEN ? AND ?",
               (month_start, month_end))
        + scalar("SELECT COALESCE(SUM(amount_paid),0) FROM sale_payments "
                 "WHERE payment_date BETWEEN ? AND ?",
                 (month_start, month_end))
    )

    purchases_cost = scalar(
        'SELECT COALESCE(SUM(total_cost_npr),0) FROM purchases WHERE date BETWEEN ? AND ?',
        (month_start, month_end))

    expenses = scalar(
        'SELECT COALESCE(SUM(amount_npr),0) FROM expenses WHERE date BETWEEN ? AND ?',
        (month_start, month_end))

    wages = scalar(
        'SELECT COALESCE(SUM(total_amount_npr),0) FROM wage_payments WHERE payment_date BETWEEN ? AND ?',
        (month_start, month_end))

    rent_collected = scalar(
        'SELECT COALESCE(SUM(amount_paid_npr),0) FROM storage_withdrawals WHERE withdrawal_date BETWEEN ? AND ?',
        (month_start, month_end))

    upfront_collected = scalar(
        'SELECT COALESCE(SUM(amount_npr),0) FROM storage_payments WHERE payment_date BETWEEN ? AND ?',
        (month_start, month_end))

    outstanding_rent = scalar(
        'SELECT COALESCE(SUM(outstanding_npr),0) FROM storage_withdrawals WHERE outstanding_npr > 0')

    total_sacks = scalar(
        'SELECT COALESCE(SUM(sacks_remaining),0) FROM storage_records WHERE status = "active"')

    total_expenses = purchases_cost + expenses + wages
    net_profit = income - total_expenses

    total_receivables = conn.execute('''
        SELECT COALESCE(SUM(s.total_revenue_npr - COALESCE(col.total,0)), 0)
        FROM sales s
        LEFT JOIN (SELECT sale_id, SUM(amount_paid) AS total
                   FROM sale_payments GROUP BY sale_id) col ON s.id = col.sale_id
        WHERE s.payment_method = 'credit'
          AND (s.total_revenue_npr - COALESCE(col.total,0)) > 0.009
    ''').fetchone()[0] or 0

    conn.close()
    return {
        'income':              income,
        'expenses':            total_expenses,
        'net_profit':          net_profit,
        'rent_collected':      rent_collected + upfront_collected,
        'outstanding_rent':    outstanding_rent,
        'total_sacks':         int(total_sacks),
        'total_receivables':   total_receivables,
    }


def get_recent_activity(limit=8):
    conn = get_db()

    purchases = conn.execute('''
        SELECT 'purchase' AS type, p.date, p.total_cost_npr AS amount,
               pr.name AS product_name, COALESCE(s.name,'Unknown') AS party_name,
               p.quantity_kg
        FROM purchases p
        JOIN products pr ON p.product_id = pr.id
        LEFT JOIN suppliers s ON p.supplier_id = s.id
        ORDER BY p.date DESC, p.created_at DESC LIMIT ?''', (limit,)).fetchall()

    sales = conn.execute('''
        SELECT 'sale' AS type, s.date, s.total_revenue_npr AS amount,
               pr.name AS product_name, COALESCE(c.name,'Unknown') AS party_name,
               s.quantity_kg
        FROM sales s
        JOIN products pr ON s.product_id = pr.id
        LEFT JOIN customers c ON s.customer_id = c.id
        ORDER BY s.date DESC, s.created_at DESC LIMIT ?''', (limit,)).fetchall()

    expenses = conn.execute('''
        SELECT 'expense' AS type, date, amount_npr AS amount,
               category AS product_name, COALESCE(description,'') AS party_name,
               NULL AS quantity_kg
        FROM expenses
        ORDER BY date DESC, created_at DESC LIMIT ?''', (limit,)).fetchall()

    conn.close()
    all_a = [dict(r) for r in list(purchases) + list(sales) + list(expenses)]
    all_a.sort(key=lambda x: x['date'], reverse=True)
    return all_a[:limit]


def get_cash_flow_chart_data():
    """Last 6 months income vs total expenses for bar chart."""
    conn = get_db()

    income_rows = conn.execute('''
        SELECT strftime('%Y-%m', date) AS month, SUM(total_revenue_npr) AS total
        FROM sales GROUP BY month ORDER BY month DESC LIMIT 6
    ''').fetchall()

    expense_rows = conn.execute('''
        SELECT strftime('%Y-%m', date) AS month,
               SUM(amount_npr) AS total
        FROM expenses GROUP BY month ORDER BY month DESC LIMIT 6
    ''').fetchall()

    purchase_rows = conn.execute('''
        SELECT strftime('%Y-%m', date) AS month,
               SUM(total_cost_npr) AS total
        FROM purchases GROUP BY month ORDER BY month DESC LIMIT 6
    ''').fetchall()

    conn.close()

    # Build unified month list
    months = sorted(set(
        [r['month'] for r in income_rows] +
        [r['month'] for r in expense_rows] +
        [r['month'] for r in purchase_rows]
    ), reverse=True)[:6]
    months = sorted(months)

    income_map   = {r['month']: r['total'] for r in income_rows}
    expense_map  = {r['month']: r['total'] for r in expense_rows}
    purchase_map = {r['month']: r['total'] for r in purchase_rows}

    return {
        'labels':   months,
        'income':   [income_map.get(m, 0) for m in months],
        'expenses': [(expense_map.get(m, 0) + purchase_map.get(m, 0)) for m in months],
    }


def get_top_products_revenue():
    conn = get_db()
    today = date.today()
    month_start = today.replace(day=1).isoformat()
    rows = conn.execute('''
        SELECT pr.name, SUM(s.total_revenue_npr) AS revenue
        FROM sales s JOIN products pr ON s.product_id = pr.id
        WHERE s.date >= ?
        GROUP BY s.product_id ORDER BY revenue DESC LIMIT 3
    ''', (month_start,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_loss_by_product_chart():
    conn = get_db()
    today = date.today()
    month_start = today.replace(day=1).isoformat()
    rows = conn.execute('''
        SELECT pr.name, SUM(pl.estimated_value_npr) AS value
        FROM product_loss pl JOIN products pr ON pl.product_id = pr.id
        WHERE pl.date >= ?
        GROUP BY pl.product_id ORDER BY value DESC
    ''', (month_start,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ═══════════════════════════════════════════════════════════════════════════════
# REPORTS
# ═══════════════════════════════════════════════════════════════════════════════

def _pl_data(conn, start_date, end_date):
    """Compute P&L numbers for a given period (cash basis)."""
    def s(q, p=()):
        return conn.execute(q, p).fetchone()[0] or 0

    cash_sales    = s("SELECT COALESCE(SUM(total_revenue_npr),0) FROM sales "
                      "WHERE payment_method!='credit' AND date BETWEEN ? AND ?", (start_date, end_date))
    cr_collected  = s("SELECT COALESCE(SUM(amount_paid),0) FROM sale_payments "
                      "WHERE payment_date BETWEEN ? AND ?", (start_date, end_date))
    income        = cash_sales + cr_collected
    invoiced      = s("SELECT COALESCE(SUM(total_revenue_npr),0) FROM sales WHERE date BETWEEN ? AND ?", (start_date, end_date))
    rent_col      = s("SELECT COALESCE(SUM(amount_paid_npr),0) FROM storage_withdrawals "
                      "WHERE withdrawal_date BETWEEN ? AND ?", (start_date, end_date))
    purchase_cost = s("SELECT COALESCE(SUM(total_cost_npr),0) FROM purchases WHERE date BETWEEN ? AND ?", (start_date, end_date))
    exp_total     = s("SELECT COALESCE(SUM(amount_npr),0) FROM expenses WHERE date BETWEEN ? AND ?", (start_date, end_date))
    wages         = s("SELECT COALESCE(SUM(total_amount_npr),0) FROM wage_payments "
                      "WHERE payment_date BETWEEN ? AND ?", (start_date, end_date))

    total_income   = income + rent_col
    total_invoiced = invoiced + rent_col
    total_expenses = purchase_cost + exp_total + wages
    net_profit     = total_income - total_expenses
    margin         = round(net_profit / total_income * 100, 1) if total_income > 0 else 0

    return {
        'income': income, 'invoiced': invoiced, 'rent_collected': rent_col,
        'total_income': total_income, 'total_invoiced': total_invoiced,
        'purchase_cost': purchase_cost, 'expenses': exp_total, 'wages': wages,
        'total_expenses': total_expenses,
        'net_profit': net_profit, 'profit_margin': margin,
    }


def get_profit_loss_report(start_date, end_date, compare_start=None, compare_end=None):
    conn = get_db()
    result = _pl_data(conn, start_date, end_date)
    result['has_comparison'] = False
    if compare_start and compare_end:
        result['prev']            = _pl_data(conn, compare_start, compare_end)
        result['has_comparison']  = True

        def pct_change(curr, prev):
            if prev == 0:
                return None
            return round((curr - prev) / prev * 100, 1)

        result['change'] = {k: pct_change(result[k], result['prev'][k])
                            for k in ('income','rent_collected','total_income',
                                      'purchase_cost','expenses','wages',
                                      'total_expenses','net_profit')}
    conn.close()
    return result


def get_period_dates(period):
    """
    Return (start_iso, end_iso) for named reporting periods.
    Nepal fiscal year: Shrawan 1 ≈ July 16  →  Ashad end ≈ July 15 next year.
    """
    from datetime import date as _date
    import calendar as _cal

    today = _date.today()
    FY_MONTH, FY_DAY = 7, 16   # July 16 = approximate Shrawan 1

    def iso(d):
        return d.isoformat()

    def fy_start(year):
        return _date(year, FY_MONTH, FY_DAY)

    def fy_end(year):
        return _date(year + 1, FY_MONTH, FY_DAY - 1)

    # Which fiscal year are we in?
    if (today.month, today.day) >= (FY_MONTH, FY_DAY):
        cur_fy_year = today.year
    else:
        cur_fy_year = today.year - 1

    if period == 'this_month':
        s = today.replace(day=1)
        return iso(s), iso(today)

    elif period == 'last_month':
        first_this = today.replace(day=1)
        last_prev  = first_this - timedelta(days=1)
        s = last_prev.replace(day=1)
        return iso(s), iso(last_prev)

    elif period == 'last_3_months':
        s = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
        # Go back 3 months properly
        m = today.month - 3
        y = today.year
        if m <= 0:
            m += 12; y -= 1
        s = _date(y, m, 1)
        return iso(s), iso(today)

    elif period == 'last_6_months':
        m = today.month - 6
        y = today.year
        if m <= 0:
            m += 12; y -= 1
        return iso(_date(y, m, 1)), iso(today)

    elif period == 'this_fy':
        return iso(fy_start(cur_fy_year)), iso(min(today, fy_end(cur_fy_year)))

    elif period == 'last_fy':
        return iso(fy_start(cur_fy_year - 1)), iso(fy_end(cur_fy_year - 1))

    elif period == 'this_year':
        return iso(_date(today.year, 1, 1)), iso(today)

    elif period == 'last_year':
        return iso(_date(today.year - 1, 1, 1)), iso(_date(today.year - 1, 12, 31))

    else:
        # Default: this month
        return iso(today.replace(day=1)), iso(today)


def get_cash_flow_report(start_date, end_date):
    conn = get_db()
    income_rows = conn.execute('''
        SELECT strftime('%Y-%m', date) AS month, SUM(total_revenue_npr) AS income
        FROM sales WHERE date BETWEEN ? AND ?
        GROUP BY month ORDER BY month
    ''', (start_date, end_date)).fetchall()

    expense_rows = conn.execute('''
        SELECT strftime('%Y-%m', date) AS month,
               SUM(amount_npr) + COALESCE((
                   SELECT SUM(total_cost_npr) FROM purchases p
                   WHERE strftime('%Y-%m', p.date) = strftime('%Y-%m', expenses.date)
               ), 0) AS expenses
        FROM expenses WHERE date BETWEEN ? AND ?
        GROUP BY month ORDER BY month
    ''', (start_date, end_date)).fetchall()

    conn.close()
    return {
        'income': [dict(r) for r in income_rows],
        'expenses': [dict(r) for r in expense_rows],
    }


def get_loss_analysis_report(start_date, end_date):
    conn = get_db()

    by_product = conn.execute('''
        SELECT pr.name, SUM(pl.quantity_lost_kg) AS kg_lost,
               SUM(pl.estimated_value_npr) AS value_lost
        FROM product_loss pl JOIN products pr ON pl.product_id = pr.id
        WHERE pl.date BETWEEN ? AND ?
        GROUP BY pl.product_id ORDER BY value_lost DESC
    ''', (start_date, end_date)).fetchall()

    by_stage = conn.execute('''
        SELECT loss_stage, SUM(quantity_lost_kg) AS kg_lost,
               SUM(estimated_value_npr) AS value_lost
        FROM product_loss WHERE date BETWEEN ? AND ?
        GROUP BY loss_stage
    ''', (start_date, end_date)).fetchall()

    total_purchased = conn.execute(
        'SELECT COALESCE(SUM(quantity_kg),0) FROM purchases WHERE date BETWEEN ? AND ?',
        (start_date, end_date)
    ).fetchone()[0] or 1  # avoid div/0

    total_lost = conn.execute(
        'SELECT COALESCE(SUM(quantity_lost_kg),0) FROM product_loss WHERE date BETWEEN ? AND ?',
        (start_date, end_date)
    ).fetchone()[0] or 0

    conn.close()
    return {
        'by_product': [dict(r) for r in by_product],
        'by_stage':   [dict(r) for r in by_stage],
        'loss_pct':   round(total_lost / total_purchased * 100, 1),
        'total_lost_kg': total_lost,
    }


def get_best_sellers_report(start_date, end_date):
    conn = get_db()
    rows = conn.execute('''
        SELECT pr.name,
               SUM(s.total_revenue_npr) AS revenue,
               SUM(s.profit_npr)        AS profit,
               SUM(s.quantity_kg)       AS volume_kg,
               CASE WHEN SUM(s.total_revenue_npr) > 0
                    THEN ROUND(SUM(s.profit_npr)/SUM(s.total_revenue_npr)*100, 1)
                    ELSE 0 END AS profit_margin
        FROM sales s JOIN products pr ON s.product_id = pr.id
        WHERE s.date BETWEEN ? AND ?
        GROUP BY s.product_id ORDER BY revenue DESC
    ''', (start_date, end_date)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_employee_costs_report(start_date, end_date):
    conn = get_db()
    rows = conn.execute('''
        SELECT e.name, e.role,
               SUM(wp.days_worked)      AS total_days,
               SUM(wp.total_amount_npr) AS total_paid
        FROM wage_payments wp JOIN employees e ON wp.employee_id = e.id
        WHERE wp.payment_date BETWEEN ? AND ?
        GROUP BY wp.employee_id ORDER BY total_paid DESC
    ''', (start_date, end_date)).fetchall()

    total_wages   = conn.execute(
        'SELECT COALESCE(SUM(total_amount_npr),0) FROM wage_payments WHERE payment_date BETWEEN ? AND ?',
        (start_date, end_date)).fetchone()[0] or 0
    total_revenue = conn.execute(
        'SELECT COALESCE(SUM(total_revenue_npr),0) FROM sales WHERE date BETWEEN ? AND ?',
        (start_date, end_date)).fetchone()[0] or 0

    conn.close()
    return {
        'employees':     [dict(r) for r in rows],
        'total_wages':   total_wages,
        'total_revenue': total_revenue,
        'labor_pct':     round(total_wages / total_revenue * 100, 1) if total_revenue else 0,
    }


def get_storage_rent_report(start_date, end_date):
    conn = get_db()

    collected = conn.execute(
        'SELECT COALESCE(SUM(amount_paid_npr),0) FROM storage_withdrawals WHERE withdrawal_date BETWEEN ? AND ?',
        (start_date, end_date)).fetchone()[0] or 0

    outstanding = conn.execute(
        'SELECT COALESCE(SUM(outstanding_npr),0) FROM storage_withdrawals WHERE outstanding_npr > 0'
    ).fetchone()[0] or 0

    active = conn.execute(
        'SELECT COUNT(*) AS cnt, COALESCE(SUM(sacks_remaining),0) AS sacks FROM storage_records WHERE status="active"'
    ).fetchone()

    by_customer = conn.execute('''
        SELECT c.name, SUM(sw.outstanding_npr) AS outstanding
        FROM storage_withdrawals sw
        JOIN storage_records sr ON sw.storage_record_id = sr.id
        JOIN customers c ON sr.customer_id = c.id
        WHERE sw.outstanding_npr > 0
        GROUP BY sr.customer_id ORDER BY outstanding DESC
    ''').fetchall()

    conn.close()
    return {
        'collected':      collected,
        'outstanding':    outstanding,
        'active_records': active['cnt'],
        'active_sacks':   active['sacks'],
        'by_customer':    [dict(r) for r in by_customer],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# ELECTRICITY BILLS
# ═══════════════════════════════════════════════════════════════════════════════

_ELEC_MONTHS = ['Baisakh','Jestha','Ashadh','Shrawan','Bhadra','Ashwin',
                'Kartik','Mangsir','Poush','Magh','Falgun','Chaitra']


def _current_fy_bs_year():
    """Return BS year in which the current Nepal FY started (Shrawan month).
    Nepal FY starts ~July 16; BS year of that start ≈ AD year + 57."""
    today = date.today()
    fy_ad = today.year if (today.month > 7 or (today.month == 7 and today.day >= 16)) else today.year - 1
    return fy_ad + 57


def add_electricity_bill(bs_year, bs_month, units_kwh, amount_npr,
                          prev_reading=None, curr_reading=None,
                          due_date=None, notes=''):
    rate = round(amount_npr / units_kwh, 2) if units_kwh else None
    conn = get_db()
    try:
        conn.execute('''
            INSERT INTO electricity_bills
              (bs_year, bs_month, prev_reading, curr_reading,
               units_kwh, amount_npr, rate_per_unit, due_date, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (bs_year, bs_month, prev_reading, curr_reading,
              units_kwh, amount_npr, rate, due_date, notes))
        conn.commit()
    finally:
        conn.close()


def update_electricity_bill(bill_id, units_kwh, amount_npr,
                             prev_reading=None, curr_reading=None,
                             due_date=None, notes=''):
    rate = round(amount_npr / units_kwh, 2) if units_kwh else None
    conn = get_db()
    conn.execute('''
        UPDATE electricity_bills
        SET units_kwh=?, amount_npr=?, rate_per_unit=?,
            prev_reading=?, curr_reading=?, due_date=?, notes=?
        WHERE id=?
    ''', (units_kwh, amount_npr, rate, prev_reading, curr_reading,
          due_date, notes, bill_id))
    conn.commit()
    conn.close()


def get_all_electricity_bills():
    conn = get_db()
    rows = conn.execute('''
        SELECT *,
               CASE WHEN bs_month >= 4 THEN bs_year ELSE bs_year - 1 END AS fy_year
        FROM electricity_bills
        ORDER BY bs_year DESC, bs_month DESC
    ''').fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_electricity_bill(bill_id):
    conn = get_db()
    conn.execute('DELETE FROM electricity_bills WHERE id = ?', (bill_id,))
    conn.commit()
    conn.close()


def mark_electricity_paid(bill_id, paid_date):
    conn = get_db()
    conn.execute('UPDATE electricity_bills SET paid=1, paid_date=? WHERE id=?',
                 (paid_date, bill_id))
    conn.commit()
    conn.close()


def get_electricity_stats():
    """Header-card figures: latest bill, unpaid, current-FY total."""
    conn = get_db()
    fy_year = _current_fy_bs_year()

    latest = conn.execute('''
        SELECT bs_year, bs_month, units_kwh, amount_npr, rate_per_unit, paid
        FROM electricity_bills ORDER BY bs_year DESC, bs_month DESC LIMIT 1
    ''').fetchone()

    unpaid = conn.execute('''
        SELECT COUNT(*) AS cnt, COALESCE(SUM(amount_npr),0) AS total
        FROM electricity_bills WHERE paid = 0
    ''').fetchone()

    fy = conn.execute('''
        SELECT COALESCE(SUM(amount_npr),0) AS total,
               COALESCE(SUM(units_kwh),0)  AS units,
               COUNT(*) AS months
        FROM electricity_bills
        WHERE (bs_year=? AND bs_month>=4) OR (bs_year=? AND bs_month<=3)
    ''', (fy_year, fy_year + 1)).fetchone()

    conn.close()
    return {
        'latest':        dict(latest) if latest else None,
        'unpaid_count':  unpaid['cnt'],
        'unpaid_total':  unpaid['total'],
        'fy_total':      fy['total'],
        'fy_units':      fy['units'],
        'fy_months':     fy['months'],
        'fy_label':      f"{fy_year}/{str(fy_year+1)[-2:]}",
    }


def get_electricity_monthly_chart(limit=24):
    """Last N months of data for the trend chart (chronological order)."""
    conn = get_db()
    rows = conn.execute('''
        SELECT bs_year, bs_month, units_kwh, amount_npr, rate_per_unit
        FROM electricity_bills
        ORDER BY bs_year DESC, bs_month DESC
        LIMIT ?
    ''', (limit,)).fetchall()
    conn.close()

    rows = list(reversed(rows))
    return {
        'labels':  [f"{_ELEC_MONTHS[r['bs_month']-1]} {r['bs_year']}" for r in rows],
        'units':   [round(r['units_kwh'], 1) for r in rows],
        'amounts': [round(r['amount_npr']) for r in rows],
        'rates':   [round(r['rate_per_unit'], 2) if r['rate_per_unit'] else None for r in rows],
    }


def get_electricity_yoy_chart():
    """Monthly data grouped by BS year for YOY grouped-bar chart (up to 5 years)."""
    conn = get_db()
    rows = conn.execute('''
        SELECT bs_year, bs_month, units_kwh, amount_npr
        FROM electricity_bills ORDER BY bs_year, bs_month
    ''').fetchall()
    conn.close()

    all_years = sorted({r['bs_year'] for r in rows})
    recent    = all_years[-5:]          # up to 5 most recent years
    colors    = ['#3b82f6','#22c55e','#f59e0b','#8b5cf6','#94a3b8']

    # Build lookup: (year, month) → {units, amount}
    lk = {(r['bs_year'], r['bs_month']): r for r in rows}

    datasets_units  = []
    datasets_amount = []
    for i, yr in enumerate(recent):
        col = colors[i % len(colors)]
        u_data = [round(lk[(yr,m)]['units_kwh'])   if (yr,m) in lk else None for m in range(1,13)]
        a_data = [round(lk[(yr,m)]['amount_npr'])   if (yr,m) in lk else None for m in range(1,13)]
        datasets_units.append({
            'label': f'{yr} BS',
            'data': u_data,
            'backgroundColor': col + 'cc',
            'borderColor': col,
            'borderWidth': 1,
        })
        datasets_amount.append({
            'label': f'{yr} BS',
            'data': a_data,
            'backgroundColor': col + 'cc',
            'borderColor': col,
            'borderWidth': 1,
        })

    return {
        'labels':          _ELEC_MONTHS,
        'datasets_units':  datasets_units,
        'datasets_amount': datasets_amount,
        'years':           recent,
    }


def get_electricity_fy_averages():
    """Per-Nepal-FY averages table."""
    conn = get_db()
    rows = conn.execute('''
        SELECT
            CASE WHEN bs_month>=4 THEN bs_year ELSE bs_year-1 END AS fy_year,
            COUNT(*)                        AS months_count,
            ROUND(AVG(units_kwh),1)         AS avg_units,
            ROUND(AVG(amount_npr),0)        AS avg_amount,
            ROUND(AVG(rate_per_unit),2)     AS avg_rate,
            ROUND(SUM(units_kwh),1)         AS total_units,
            ROUND(SUM(amount_npr),0)        AS total_amount
        FROM electricity_bills
        GROUP BY fy_year
        ORDER BY fy_year DESC
        LIMIT 6
    ''').fetchall()
    conn.close()

    result = [dict(r) for r in rows]
    # Add pct change vs previous FY for cost and units
    for i in range(len(result) - 1):
        curr = result[i]
        prev = result[i + 1]
        if prev['avg_amount'] and prev['avg_amount'] != 0:
            curr['pct_amount'] = round((curr['avg_amount'] - prev['avg_amount']) / prev['avg_amount'] * 100, 1)
        if prev['avg_units'] and prev['avg_units'] != 0:
            curr['pct_units']  = round((curr['avg_units']  - prev['avg_units'])  / prev['avg_units']  * 100, 1)
    return result


def get_electricity_projection():
    """Project current Nepal FY total using actual data + historical monthly averages."""
    fy_year = _current_fy_bs_year()
    # All 12 months of the Nepal FY
    fy_months = [(fy_year, m) for m in range(4, 13)] + [(fy_year + 1, m) for m in range(1, 4)]

    conn = get_db()
    actual_rows = conn.execute('''
        SELECT bs_year, bs_month, units_kwh, amount_npr
        FROM electricity_bills
        WHERE (bs_year=? AND bs_month>=4) OR (bs_year=? AND bs_month<=3)
        ORDER BY bs_year, bs_month
    ''', (fy_year, fy_year + 1)).fetchall()

    actual_months  = {(r['bs_year'], r['bs_month']) for r in actual_rows}
    actual_amount  = sum(r['amount_npr'] for r in actual_rows)
    actual_units   = sum(r['units_kwh']  for r in actual_rows)
    remaining      = [(y, m) for (y, m) in fy_months if (y, m) not in actual_months]

    proj_amount = proj_units = 0.0
    hist_months_used = 0
    for (yr, mo) in remaining:
        # Average from same BS month in all previous FYs
        row = conn.execute('''
            SELECT AVG(amount_npr) AS a, AVG(units_kwh) AS u, COUNT(*) AS n
            FROM electricity_bills
            WHERE bs_month = ?
              AND NOT ((bs_year=? AND bs_month>=4) OR (bs_year=? AND bs_month<=3))
        ''', (mo, fy_year, fy_year + 1)).fetchone()
        if row and row['a']:
            proj_amount += row['a']
            proj_units  += row['u'] or 0
            hist_months_used = max(hist_months_used, row['n'])

    conn.close()

    complete = len(remaining) == 0
    return {
        'fy_label':           f"{fy_year}/{str(fy_year+1)[-2:]}",
        'fy_year':            fy_year,
        'actual_amount':      round(actual_amount),
        'actual_units':       round(actual_units, 1),
        'months_with_data':   len(actual_months),
        'remaining_months':   len(remaining),
        'proj_remaining_amt': round(proj_amount),
        'proj_remaining_kwh': round(proj_units, 1),
        'total_proj_amount':  round(actual_amount + proj_amount),
        'total_proj_units':   round(actual_units  + proj_units, 1),
        'has_projection':     proj_amount > 0 and not complete,
        'complete':           complete,
        'hist_years':         hist_months_used,
    }
