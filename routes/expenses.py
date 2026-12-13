from flask import Blueprint, render_template, request, jsonify
from datetime import date
import database as db

expenses_bp = Blueprint('expenses', __name__)


@expenses_bp.route('/')
def index():
    category   = request.args.get('category')
    start_date = request.args.get('start_date')
    end_date   = request.args.get('end_date')

    expenses = db.get_all_expenses(category=category,
                                   start_date=start_date, end_date=end_date)
    summary  = db.get_expense_summary_by_category(start_date=start_date, end_date=end_date)
    return render_template('expenses.html',
                           expenses=expenses, summary=summary,
                           categories=db.EXPENSE_CATEGORIES,
                           filters={'category': category,
                                    'start_date': start_date, 'end_date': end_date})


@expenses_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        db.add_expense(
            category=d['category'],
            amount_npr=float(d['amount_npr']),
            description=d.get('description', ''),
            expense_date=d.get('date', date.today().isoformat()),
        )
        return jsonify({'success': True,
                        'message': f"Expense of Rs. {float(d['amount_npr']):,.0f} recorded"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@expenses_bp.route('/delete/<int:expense_id>', methods=['POST'])
def delete(expense_id):
    db.delete_expense(expense_id)
    return jsonify({'success': True, 'message': 'Expense deleted'})


@expenses_bp.route('/api/summary')
def api_summary():
    start_date = request.args.get('start_date')
    end_date   = request.args.get('end_date')
    summary    = db.get_expense_summary_by_category(start_date=start_date, end_date=end_date)
    return jsonify([dict(r) for r in summary])
