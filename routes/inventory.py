from flask import Blueprint, render_template, request, jsonify
import database as db

inventory_bp = Blueprint('inventory', __name__)


def _safe_float(val, default=0.0):
    """Convert to float safely — empty strings and None become default."""
    try:
        return float(val) if val not in (None, '', 'None') else default
    except (ValueError, TypeError):
        return default


@inventory_bp.route('/')
def index():
    products = db.get_all_products()
    return render_template('inventory.html', products=products)


@inventory_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        if not d or not d.get('name', '').strip():
            return jsonify({'success': False, 'message': 'Product name is required'}), 400
        db.add_product(
            name=d['name'].strip(),
            category=d.get('category', ''),
            unit=d.get('unit', 'kg'),
            low_stock_threshold=_safe_float(d.get('low_stock_threshold')),
            storage_rent_rate=_safe_float(d.get('storage_rent_rate')),
            is_potato=bool(d.get('is_potato', False)),
        )
        return jsonify({'success': True, 'message': f"Product '{d['name']}' added"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@inventory_bp.route('/update/<int:product_id>', methods=['POST'])
def update(product_id):
    d = request.get_json()
    try:
        if not d or not d.get('name', '').strip():
            return jsonify({'success': False, 'message': 'Product name is required'}), 400
        db.update_product(
            product_id=product_id,
            name=d['name'].strip(),
            category=d.get('category', ''),
            unit=d.get('unit', 'kg'),
            low_stock_threshold=_safe_float(d.get('low_stock_threshold')),
            storage_rent_rate=_safe_float(d.get('storage_rent_rate')),
            is_potato=bool(d.get('is_potato', False)),
            is_active=int(d.get('is_active', 1)),
        )
        return jsonify({'success': True, 'message': 'Product updated'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@inventory_bp.route('/delete/<int:product_id>', methods=['POST'])
def delete(product_id):
    try:
        db.delete_product(product_id)
        return jsonify({'success': True, 'message': 'Product deleted'})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@inventory_bp.route('/<int:product_id>/history')
def history(product_id):
    product   = db.get_product(product_id)
    purchases = db.get_all_purchases(product_id=product_id)
    sales     = db.get_all_sales(product_id=product_id)
    losses    = db.get_all_losses(product_id=product_id)
    return render_template('inventory_history.html',
                           product=product, purchases=purchases,
                           sales=sales, losses=losses)
