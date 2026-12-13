from flask import Blueprint, render_template, request, jsonify
from datetime import date
import database as db

sales_bp = Blueprint('sales', __name__)


@sales_bp.route('/')
def index():
    product_id  = request.args.get('product_id', type=int)
    customer_id = request.args.get('customer_id', type=int)
    start_date  = request.args.get('start_date')
    end_date    = request.args.get('end_date')

    sales        = db.get_all_sales(product_id=product_id, customer_id=customer_id,
                                    start_date=start_date, end_date=end_date)
    products     = db.get_all_products(active_only=True)
    customers    = db.get_all_customers()
    receivables  = db.get_receivables_by_customer()
    total_recv   = db.get_total_receivables()
    return render_template('sales.html',
                           sales=sales, products=products, customers=customers,
                           receivables=receivables, total_receivables=total_recv,
                           filters={'product_id': product_id, 'customer_id': customer_id,
                                    'start_date': start_date, 'end_date': end_date})


@sales_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        customer_id = d.get('customer_id')
        # Quick-add customer inline
        if not customer_id and d.get('customer_name'):
            customer_id = db.add_customer(
                d['customer_name'],
                d.get('customer_phone', ''),
                d.get('customer_type', 'retailer')
            )

        db.add_sale(
            customer_id=customer_id,
            product_id=int(d['product_id']),
            quantity_kg=float(d['quantity_kg']),
            price_per_kg=float(d['price_per_kg']),
            payment_method=d.get('payment_method', 'cash'),
            notes=d.get('notes', ''),
            sale_date=d.get('date', date.today().isoformat()),
        )
        prod  = db.get_product(int(d['product_id']))
        total = float(d['quantity_kg']) * float(d['price_per_kg'])
        return jsonify({'success': True,
                        'message': f"Sold {d['quantity_kg']}kg {prod['name']} — Rs. {total:,.0f} recorded"})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@sales_bp.route('/delete/<int:sale_id>', methods=['POST'])
def delete(sale_id):
    db.delete_sale(sale_id)
    return jsonify({'success': True, 'message': 'Sale deleted'})


@sales_bp.route('/collect/<int:sale_id>', methods=['POST'])
def collect(sale_id):
    d = request.get_json()
    try:
        db.add_sale_payment(
            sale_id      = sale_id,
            amount_paid  = float(d['amount_paid']),
            payment_date = d.get('payment_date', date.today().isoformat()),
            payment_mode = d.get('payment_mode', 'cash'),
            notes        = d.get('notes', ''),
        )
        return jsonify({'success': True, 'message': f"Collected Rs. {float(d['amount_paid']):,.0f}"})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@sales_bp.route('/payment/delete/<int:payment_id>', methods=['POST'])
def delete_payment(payment_id):
    try:
        db.delete_sale_payment(payment_id)
        return jsonify({'success': True, 'message': 'Payment record deleted'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@sales_bp.route('/customers/add', methods=['POST'])
def add_customer():
    d = request.get_json()
    new_id = db.add_customer(d['name'], d.get('phone', ''), d.get('type', 'retailer'))
    return jsonify({'success': True, 'id': new_id, 'name': d['name']})
