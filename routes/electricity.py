from db_path import is_public
import sqlite3
from flask import Blueprint, render_template, request, jsonify
from datetime import date
import database as db
import bill_reader

electricity_bp = Blueprint('electricity', __name__)

_MONTHS_EN = ['Baisakh','Jestha','Ashadh','Shrawan','Bhadra','Ashwin',
              'Kartik','Mangsir','Poush','Magh','Falgun','Chaitra']


@electricity_bp.route('/')
def index():
    bills      = db.get_all_electricity_bills()
    stats      = db.get_electricity_stats()
    chart_mo   = db.get_electricity_monthly_chart()
    chart_yoy  = db.get_electricity_yoy_chart()
    fy_avgs    = db.get_electricity_fy_averages()
    projection = db.get_electricity_projection()
    return render_template('electricity.html',
        bills=bills,
        stats=stats,
        chart_mo=chart_mo,
        chart_yoy=chart_yoy,
        fy_avgs=fy_avgs,
        projection=projection,
        months_en=_MONTHS_EN,
    )


@electricity_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        bs_year   = int(d['bs_year'])
        bs_month  = int(d['bs_month'])
        amount    = float(d['amount_npr'])
        prev_r    = str(d.get('prev_reading') or '').strip()
        curr_r    = str(d.get('curr_reading') or '').strip()
        units_r   = str(d.get('units_kwh') or '').strip()

        prev_reading = float(prev_r) if prev_r else None
        curr_reading = float(curr_r) if curr_r else None

        # Billed units win: meters with a multiplying factor bill more than curr - prev.
        if units_r:
            units = float(units_r)
        elif prev_reading is not None and curr_reading is not None:
            units = curr_reading - prev_reading
        else:
            raise ValueError("Enter units consumed, or both meter readings")

        if units <= 0:
            raise ValueError("Units consumed must be greater than 0")
        if amount <= 0:
            raise ValueError("Amount must be greater than 0")

        db.add_electricity_bill(
            bs_year=bs_year, bs_month=bs_month,
            units_kwh=units, amount_npr=amount,
            prev_reading=prev_reading, curr_reading=curr_reading,
            due_date=d.get('due_date') or None,
            notes=d.get('notes', ''),
        )
        return jsonify({'success': True,
                        'message': f"{_MONTHS_EN[bs_month-1]} {bs_year} — Rs. {amount:,.0f} saved"})
    except sqlite3.IntegrityError:
        return jsonify({'success': False,
                        'message': f"A bill for {_MONTHS_EN[bs_month-1]} {bs_year} is already saved"}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@electricity_bp.route('/read-bill', methods=['POST'])
def read_bill():
    if is_public():
        return jsonify({'success': False, 'message': "Switched off in the public demo: the bill reader sends files to Claude, so it only runs on the owner's computer."}), 403
    f = request.files.get('bill')
    if not f:
        return jsonify({'success': False, 'message': 'No file uploaded'}), 400
    try:
        result = bill_reader.read_bill(f.read())
    except bill_reader.BillReadError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    if not result['is_electricity_bill']:
        return jsonify({'success': False, 'message': "This doesn't look like an electricity bill."}), 400
    return jsonify({'success': True, 'bill': result})


@electricity_bp.route('/delete/<int:bill_id>', methods=['POST'])
def delete(bill_id):
    db.delete_electricity_bill(bill_id)
    return jsonify({'success': True})


@electricity_bp.route('/mark-paid/<int:bill_id>', methods=['POST'])
def mark_paid(bill_id):
    d = request.get_json() or {}
    paid_date = d.get('paid_date') or date.today().isoformat()
    db.mark_electricity_paid(bill_id, paid_date)
    return jsonify({'success': True, 'message': 'Marked as paid'})
