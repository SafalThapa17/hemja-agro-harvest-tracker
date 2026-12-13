from flask import Blueprint, render_template, request, jsonify
from datetime import date
import database as db

purchases_bp = Blueprint('purchases', __name__)


@purchases_bp.route('/')
def index():
    product_id  = request.args.get('product_id', type=int)
    supplier_id = request.args.get('supplier_id', type=int)
    start_date  = request.args.get('start_date')
    end_date    = request.args.get('end_date')

    purchases = db.get_all_purchases(product_id=product_id, supplier_id=supplier_id,
                                     start_date=start_date, end_date=end_date)
    products  = db.get_all_products(active_only=True)
    suppliers = db.get_all_suppliers()
    return render_template('purchases.html',
                           purchases=purchases, products=products,
                           suppliers=suppliers,
                           filters={'product_id': product_id, 'supplier_id': supplier_id,
                                    'start_date': start_date, 'end_date': end_date})


@purchases_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        supplier_id = d.get('supplier_id')
        # Quick-add supplier inline
        if not supplier_id and d.get('supplier_name'):
            supplier_id = db.add_supplier(
                d['supplier_name'],
                d.get('supplier_phone', ''),
                d.get('supplier_type', 'farmer')
            )

        db.add_purchase(
            supplier_id=supplier_id,
            product_id=int(d['product_id']),
            quantity_kg=float(d['quantity_kg']),
            price_per_kg=float(d['price_per_kg']),
            payment_method=d.get('payment_method', 'cash'),
            notes=d.get('notes', ''),
            purchase_date=d.get('date', date.today().isoformat()),
        )
        qty  = d['quantity_kg']
        prod = db.get_product(int(d['product_id']))
        return jsonify({'success': True,
                        'message': f"Bought {qty}kg {prod['name']} — stock updated"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@purchases_bp.route('/delete/<int:purchase_id>', methods=['POST'])
def delete(purchase_id):
    db.delete_purchase(purchase_id)
    return jsonify({'success': True, 'message': 'Purchase deleted'})


@purchases_bp.route('/suppliers/add', methods=['POST'])
def add_supplier():
    d = request.get_json()
    new_id = db.add_supplier(d['name'], d.get('phone', ''), d.get('type', 'farmer'))
    return jsonify({'success': True, 'id': new_id, 'name': d['name']})
