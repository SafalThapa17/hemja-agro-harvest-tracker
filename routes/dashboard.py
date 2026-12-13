from flask import Blueprint, render_template, jsonify
from datetime import date
import database as db
import daily_brief

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
def index():
    stats         = db.get_dashboard_stats()
    target_status = db.get_monthly_target_status()
    recent        = db.get_recent_activity()
    low_stock     = db.get_low_stock_products()
    settings      = db.get_all_settings()
    products      = [dict(p) for p in db.get_all_products(active_only=True)]
    suppliers     = [dict(s) for s in db.get_all_suppliers()]
    customers     = [dict(c) for c in db.get_all_customers()]
    employees     = [dict(e) for e in db.get_all_employees()]
    active_storage= [dict(r) for r in db.get_all_storage_records(status='active')]
    brief         = daily_brief.build()
    return render_template('dashboard.html', brief=brief,
                           stats=stats, target_status=target_status, recent=recent,
                           low_stock=low_stock, settings=settings,
                           products=products, suppliers=suppliers,
                           customers=customers, employees=employees,
                           active_storage=active_storage,
                           now=date.today().strftime('%d %B %Y'),
                           now_iso=date.today().isoformat())


# ── Chart data API endpoints ─────────────────────────────────────────────────

@dashboard_bp.route('/api/cash-flow')
def api_cash_flow():
    return jsonify(db.get_cash_flow_chart_data())


@dashboard_bp.route('/api/top-products')
def api_top_products():
    return jsonify(db.get_top_products_revenue())


@dashboard_bp.route('/api/loss-chart')
def api_loss_chart():
    return jsonify(db.get_loss_by_product_chart())
