from flask import Blueprint, render_template, request, jsonify
from datetime import date
import database as db

employees_bp = Blueprint('employees', __name__)


@employees_bp.route('/')
def index():
    employees = db.get_all_employees()
    payments  = db.get_wage_payments()
    return render_template('employees.html', employees=employees, payments=payments)


@employees_bp.route('/add', methods=['POST'])
def add():
    d = request.get_json()
    try:
        db.add_employee(
            name=d['name'],
            role=d.get('role', ''),
            daily_wage_npr=float(d['daily_wage_npr']),
            phone=d.get('phone', ''),
            pay_type=d.get('pay_type', 'daily'),
        )
        return jsonify({'success': True, 'message': f"Employee '{d['name']}' added"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@employees_bp.route('/update/<int:employee_id>', methods=['POST'])
def update(employee_id):
    d = request.get_json()
    db.update_employee(
        employee_id=employee_id,
        name=d['name'],
        role=d.get('role', ''),
        daily_wage_npr=float(d['daily_wage_npr']),
        phone=d.get('phone', ''),
        is_active=int(d.get('is_active', 1)),
        pay_type=d.get('pay_type', 'daily'),
    )
    return jsonify({'success': True, 'message': 'Employee updated'})


@employees_bp.route('/wage/add', methods=['POST'])
def add_wage():
    d = request.get_json()
    try:
        db.add_wage_payment(
            employee_id=int(d['employee_id']),
            days_worked=float(d['days_worked']),
            total_amount_npr=float(d['total_amount_npr']),
            payment_date=d.get('payment_date', date.today().isoformat()),
            notes=d.get('notes', ''),
        )
        emp = db.get_employee(int(d['employee_id']))
        return jsonify({'success': True,
                        'message': f"Wage of Rs. {float(d['total_amount_npr']):,.0f} paid to {emp['name']}"})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@employees_bp.route('/delete/<int:employee_id>', methods=['POST'])
def delete(employee_id):
    try:
        db.delete_employee(employee_id)
        return jsonify({'success': True, 'message': 'Employee deleted'})
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@employees_bp.route('/wage/delete/<int:payment_id>', methods=['POST'])
def delete_wage(payment_id):
    try:
        db.delete_wage_payment(payment_id)
        return jsonify({'success': True, 'message': 'Wage payment deleted'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@employees_bp.route('/<int:employee_id>/payments')
def employee_payments(employee_id):
    employee = db.get_employee(employee_id)
    payments = db.get_wage_payments(employee_id=employee_id)
    return jsonify({'employee': dict(employee), 'payments': [dict(p) for p in payments]})
