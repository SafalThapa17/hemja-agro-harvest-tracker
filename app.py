"""
app.py — Harvest Tracker Flask application entry point.
Registers all route blueprints and initialises the database on first run.
"""

import json
import os
import secrets
import sqlite3
from flask import Flask
from database import init_db
from markupsafe import Markup


def _tojson_safe(obj):
    """
    Custom tojson filter that:
    1. Handles sqlite3.Row objects (converts to dict)
    2. Escapes HTML-unsafe chars so output is safe in <script> blocks AND onclick attributes
    3. Returns Markup so Jinja2 does NOT double-escape the output
    """
    def convert(o):
        if isinstance(o, sqlite3.Row):
            return dict(o)
        raise TypeError(f'Object of type {type(o).__name__} is not JSON serializable')

    rv = json.dumps(obj, default=convert)
    # Use JS Unicode escapes so the HTML parser can't end <script> prematurely
    # while the JS engine decodes them correctly (same technique Flask uses).
    rv = rv.replace('&', '\\u0026') \
           .replace('<', '\\u003c') \
           .replace('>', '\\u003e') \
           .replace("'", '\\u0027')
    # Wrap in Markup so Jinja2 skips auto-escaping — critical for <script> blocks
    return Markup(rv)


def create_app():
    app = Flask(__name__)
    # Set HARVEST_SECRET_KEY when hosting; locally a fresh random key is fine.
    app.secret_key = os.environ.get('HARVEST_SECRET_KEY') or secrets.token_hex(32)

    from db_path import is_public, reset_public_db
    if is_public():
        reset_public_db()

    # Initialise DB (creates tables + seeds settings if not present)
    init_db()

    if is_public():
        @app.before_request
        def _maybe_reset_demo():
            reset_public_db()           # cheap check; unpacks a fresh copy every few hours

    # ── Register blueprints ──────────────────────────────────────────────────
    from routes.dashboard    import dashboard_bp
    from routes.inventory    import inventory_bp
    from routes.purchases    import purchases_bp
    from routes.sales        import sales_bp
    from routes.expenses     import expenses_bp
    from routes.employees    import employees_bp
    from routes.loss         import loss_bp
    from routes.storage      import storage_bp
    from routes.reports      import reports_bp
    from routes.settings     import settings_bp
    from routes.electricity  import electricity_bp
    from routes.prices       import prices_bp
    from routes.monitor      import monitor_bp
    from routes.assistant    import assistant_bp
    from routes.planner      import planner_bp
    from routes.quick        import quick_bp

    app.register_blueprint(dashboard_bp)                              # /
    app.register_blueprint(inventory_bp,    url_prefix='/inventory')
    app.register_blueprint(purchases_bp,    url_prefix='/purchases')
    app.register_blueprint(sales_bp,        url_prefix='/sales')
    app.register_blueprint(expenses_bp,     url_prefix='/expenses')
    app.register_blueprint(employees_bp,    url_prefix='/employees')
    app.register_blueprint(loss_bp,         url_prefix='/loss')
    app.register_blueprint(storage_bp,      url_prefix='/storage')
    app.register_blueprint(reports_bp,      url_prefix='/reports')
    app.register_blueprint(settings_bp,     url_prefix='/settings')
    app.register_blueprint(electricity_bp,  url_prefix='/electricity')
    app.register_blueprint(prices_bp,       url_prefix='/prices')
    app.register_blueprint(monitor_bp,      url_prefix='/monitor')
    app.register_blueprint(assistant_bp,    url_prefix='/ask')
    app.register_blueprint(planner_bp,      url_prefix='/planner')
    app.register_blueprint(quick_bp,        url_prefix='/quick')

    # ── Context processor: inject dropdown data into every template ──────────
    @app.context_processor
    def inject_globals():
        from db_path import is_demo, is_public
        from database import (get_all_products, get_all_suppliers,
                               get_all_customers, get_all_employees,
                               get_all_storage_records, get_all_settings)
        return dict(
            products       = [dict(p) for p in get_all_products(active_only=True)],
            suppliers      = [dict(s) for s in get_all_suppliers()],
            customers      = [dict(c) for c in get_all_customers()],
            employees      = [dict(e) for e in get_all_employees()],
            active_storage = [dict(r) for r in get_all_storage_records(status='active')],
            app_settings   = get_all_settings(),
            demo_mode      = is_demo(),
            public_mode    = is_public(),
        )

    # ── Custom tojson filter: handles sqlite3.Row objects ────────────────────
    app.jinja_env.filters['tojson'] = _tojson_safe

    return app


if __name__ == '__main__':
    app = create_app()
    from db_path import is_public
    app.run(debug=not is_public(), host='127.0.0.1', port=5001)
