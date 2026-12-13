from flask import Blueprint, render_template, request, jsonify
from datetime import date, datetime
import database as db

storage_bp = Blueprint('storage', __name__)


def calc_daily_rent(sacks, monthly_rate, date_in_str, as_of_str=None):
    """Calculate accrued daily rent for non-potato products."""
    date_in = datetime.strptime(date_in_str, '%Y-%m-%d').date()
    as_of   = datetime.strptime(as_of_str, '%Y-%m-%d').date() if as_of_str else date.today()
    days    = (as_of - date_in).days
    return round(sacks * monthly_rate * (days / 30), 2)


@storage_bp.route('/')
def index():
    active   = db.get_all_storage_records(status='active')
    settings = db.get_all_settings()
    return render_template('storage.html',
                           active=active, settings=settings,
                           today=date.today().isoformat())


@storage_bp.route('/outstanding')
def outstanding():
    records  = db.get_outstanding_storage()
    settings = db.get_all_settings()
    return render_template('storage_outstanding.html',
                           records=records, settings=settings)


@storage_bp.route('/intake/add', methods=['POST'])
def add_intake():
    d = request.get_json()
    try:
        customer_id = d.get('customer_id')
        if not customer_id and d.get('customer_name'):
            customer_id = db.add_customer(
                d['customer_name'], d.get('customer_phone', ''), d.get('customer_type', 'wholesaler')
            )

        product   = db.get_product(int(d['product_id']))
        sacks_in  = int(d['sacks_in'])
        is_potato = bool(product['is_potato'])
        settings  = db.get_all_settings()

        if is_potato:
            pricing_model         = 'season'
            rate_per_sack         = float(d.get('rate_per_sack_npr') or settings.get('potato_rate_per_sack', 500))
            season_start          = d.get('season_start') or settings.get('potato_season_start')
            season_end            = d.get('season_end')   or settings.get('potato_season_end')
            monthly_rate          = None
            total_due             = sacks_in * rate_per_sack
        else:
            pricing_model         = 'daily'
            rate_per_sack         = None
            season_start          = None
            season_end            = None
            monthly_rate          = float(d.get('monthly_rate_per_sack_npr') or product['storage_rent_rate_npr'] or 0)
            total_due             = 0  # accrues over time

        upfront = float(d.get('upfront_paid_npr', 0) or 0)

        db.add_storage_record(
            customer_id=customer_id,
            product_id=int(d['product_id']),
            sacks_in=sacks_in,
            weight_kg=float(d.get('weight_kg', 0) or 0),
            date_in=d.get('date_in', date.today().isoformat()),
            pricing_model=pricing_model,
            season_start=season_start,
            season_end=season_end,
            rate_per_sack_npr=rate_per_sack,
            monthly_rate_per_sack_npr=monthly_rate,
            upfront_paid_npr=upfront,
            total_due_npr=total_due,
            notes=d.get('notes', ''),
        )
        return jsonify({'success': True,
                        'message': f"{sacks_in} sacks of {product['name']} stored for customer"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@storage_bp.route('/withdraw/add', methods=['POST'])
def add_withdrawal():
    d = request.get_json()
    try:
        record_id      = int(d['storage_record_id'])
        sacks_out      = int(d['sacks_withdrawn'])
        rent_due       = float(d['rent_due_npr'])
        amount_paid    = float(d.get('amount_paid_npr', 0) or 0)
        outstanding    = max(0, rent_due - amount_paid)
        w_date         = d.get('withdrawal_date', date.today().isoformat())

        record = db.get_storage_record(record_id)
        if sacks_out > record['sacks_remaining']:
            return jsonify({'success': False,
                            'message': f"Only {record['sacks_remaining']} sacks remaining"}), 400

        db.add_withdrawal(record_id, sacks_out, rent_due, amount_paid, outstanding, w_date,
                          d.get('notes', ''))
        return jsonify({'success': True,
                        'message': f"{sacks_out} sacks withdrawn — Rs. {amount_paid:,.0f} collected"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@storage_bp.route('/record/<int:record_id>')
def record_detail(record_id):
    record      = db.get_storage_record(record_id)
    withdrawals = db.get_storage_withdrawals(record_id)
    payments    = db.get_storage_payments(record_id)
    return jsonify({
        'record':      dict(record),
        'withdrawals': [dict(w) for w in withdrawals],
        'payments':    [dict(p) for p in payments],
    })


@storage_bp.route('/api/calc-rent')
def calc_rent():
    """Live rent calculation for withdrawal form."""
    record_id   = request.args.get('record_id', type=int)
    sacks_out   = request.args.get('sacks', type=int, default=0)
    as_of       = request.args.get('as_of', date.today().isoformat())

    record = db.get_storage_record(record_id)
    if not record:
        return jsonify({'error': 'Record not found'}), 404

    if record['pricing_model'] == 'season':
        rent = sacks_out * record['rate_per_sack_npr']
    else:
        rent = calc_daily_rent(sacks_out, record['monthly_rate_per_sack_npr'],
                               record['date_in'], as_of)

    return jsonify({'rent_due': rent})


@storage_bp.route('/intake/delete/<int:record_id>', methods=['POST'])
def delete_storage(record_id):
    try:
        db.delete_storage_record(record_id)
        return jsonify({'success': True, 'message': 'Storage record deleted'})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@storage_bp.route('/withdraw/delete/<int:withdrawal_id>', methods=['POST'])
def delete_withdrawal_route(withdrawal_id):
    try:
        db.delete_withdrawal(withdrawal_id)
        return jsonify({'success': True, 'message': 'Withdrawal deleted — sacks restored'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@storage_bp.route('/customers/add', methods=['POST'])
def add_customer():
    d = request.get_json()
    new_id = db.add_customer(d['name'], d.get('phone', ''), d.get('type', 'wholesaler'))
    return jsonify({'success': True, 'id': new_id, 'name': d['name']})
