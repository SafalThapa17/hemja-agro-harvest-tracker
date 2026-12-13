from flask import Blueprint, render_template, request, jsonify, Response
from datetime import date, timedelta
import csv, io
import database as db

reports_bp = Blueprint('reports', __name__)


def default_range():
    today = date.today()
    return today.replace(day=1).isoformat(), today.isoformat()


def same_period_last_year(start_date, end_date):
    """Shift a date range back exactly one year."""
    from datetime import datetime
    s = datetime.strptime(start_date, '%Y-%m-%d').date()
    e = datetime.strptime(end_date,   '%Y-%m-%d').date()
    try:
        cs = s.replace(year=s.year - 1)
    except ValueError:
        cs = s.replace(year=s.year - 1, day=28)
    try:
        ce = e.replace(year=e.year - 1)
    except ValueError:
        ce = e.replace(year=e.year - 1, day=28)
    return cs.isoformat(), ce.isoformat()


@reports_bp.route('/')
def index():
    # Period preset (fills start/end automatically)
    period = request.args.get('period', '')
    if period:
        start_date, end_date = db.get_period_dates(period)
    else:
        start_date = request.args.get('start_date') or default_range()[0]
        end_date   = request.args.get('end_date')   or default_range()[1]

    report  = request.args.get('report', 'pl')
    compare = request.args.get('compare', '')   # 'yoy' or ''

    compare_start = compare_end = None
    if compare == 'yoy':
        compare_start, compare_end = same_period_last_year(start_date, end_date)

    context = {
        'start_date':    start_date,
        'end_date':      end_date,
        'report':        report,
        'compare':       compare,
        'compare_start': compare_start,
        'compare_end':   compare_end,
        'period':        period,
    }

    if report == 'pl':
        context['data'] = db.get_profit_loss_report(
            start_date, end_date, compare_start, compare_end)
    elif report == 'best_sellers':
        context['data'] = db.get_best_sellers_report(start_date, end_date)
    elif report == 'loss':
        context['data'] = db.get_loss_analysis_report(start_date, end_date)
    elif report == 'employees':
        context['data'] = db.get_employee_costs_report(start_date, end_date)
    elif report == 'storage':
        context['data'] = db.get_storage_rent_report(start_date, end_date)
    elif report == 'cashflow':
        context['data'] = db.get_cash_flow_report(start_date, end_date)

    return render_template('reports.html', **context)


@reports_bp.route('/export/csv')
def export_csv():
    report     = request.args.get('report', 'pl')
    start_date = request.args.get('start_date') or default_range()[0]
    end_date   = request.args.get('end_date')   or default_range()[1]

    output = io.StringIO()
    writer = csv.writer(output)

    if report == 'pl':
        data = db.get_profit_loss_report(start_date, end_date)
        writer.writerow(['Metric', 'Amount (NPR)'])
        for k, v in data.items():
            if isinstance(v, (int, float)):
                writer.writerow([k.replace('_', ' ').title(), v])

    elif report == 'best_sellers':
        rows = db.get_best_sellers_report(start_date, end_date)
        writer.writerow(['Product', 'Revenue', 'Profit', 'Volume (kg)', 'Margin %'])
        for r in rows:
            writer.writerow([r['name'], r['revenue'], r['profit'], r['volume_kg'], r['profit_margin']])

    elif report == 'loss':
        data = db.get_loss_analysis_report(start_date, end_date)
        writer.writerow(['Product', 'KG Lost', 'Value Lost (NPR)'])
        for r in data['by_product']:
            writer.writerow([r['name'], r['kg_lost'], r['value_lost']])

    elif report == 'employees':
        data = db.get_employee_costs_report(start_date, end_date)
        writer.writerow(['Employee', 'Role', 'Days Worked', 'Total Paid (NPR)'])
        for r in data['employees']:
            writer.writerow([r['name'], r['role'], r['total_days'], r['total_paid']])

    elif report == 'storage':
        data = db.get_storage_rent_report(start_date, end_date)
        writer.writerow(['Customer', 'Outstanding (NPR)'])
        for r in data['by_customer']:
            writer.writerow([r['name'], r['outstanding']])

    csv_data = output.getvalue()
    return Response(csv_data, mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment;filename={report}_{start_date}_{end_date}.csv'})
