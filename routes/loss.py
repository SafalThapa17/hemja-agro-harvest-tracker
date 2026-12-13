from flask import Blueprint, render_template, request, jsonify
from datetime import date
import database as db

loss_bp = Blueprint('loss', __name__)

LOSS_REASONS = {
    'storage':    ['Spoilage / Rotting', 'Theft / Unknown'],
    'processing': ['Grading Waste', 'Rejected Produce'],
    'end_of_sale':['Unsold Remainder'],
}


@loss_bp.route('/')
def index():
    product_id = request.args.get('product_id', type=int)
    start_date = request.args.get('start_date')
    end_date   = request.args.get('end_date')

    losses   = db.get_all_losses(product_id=product_id,
                                  start_date=start_date, end_date=end_date)
    summary  = db.get_loss_summary(start_date=start_date, end_date=end_date)
    products = db.get_all_products(active_only=True)
    return render_template('loss.html',
                           losses=losses, summary=summary, products=products,
                           loss_reasons=LOSS_REASONS,
                           filters={'product_id': product_id,
                                    'start_date': start_date, 'end_date': end_date})


@loss_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        db.add_loss(
            product_id=int(d['product_id']),
            quantity_lost_kg=float(d['quantity_lost_kg']),
            loss_stage=d['loss_stage'],
            loss_reason=d['loss_reason'],
            estimated_value_npr=float(d.get('estimated_value_npr', 0) or 0),
            notes=d.get('notes', ''),
            loss_date=d.get('date', date.today().isoformat()),
        )
        prod = db.get_product(int(d['product_id']))
        return jsonify({'success': True,
                        'message': f"Loss of {d['quantity_lost_kg']}kg {prod['name']} recorded"})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@loss_bp.route('/delete/<int:loss_id>', methods=['POST'])
def delete(loss_id):
    try:
        db.delete_loss(loss_id)
        return jsonify({'success': True, 'message': 'Loss record deleted — stock restored'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@loss_bp.route('/api/reasons/<stage>')
def get_reasons(stage):
    return jsonify(LOSS_REASONS.get(stage, []))
