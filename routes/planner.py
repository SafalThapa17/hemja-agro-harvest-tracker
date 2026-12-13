"""
routes/planner.py — Next-season planner page.
"""

import json

from flask import Blueprint, jsonify, render_template, request

import database as db
import planner

planner_bp = Blueprint('planner', __name__)


@planner_bp.route('/')
def index():
    h = planner.history()
    if request.args.get('reset'):
        inp = planner.default_inputs(h)
    elif request.args:
        inp = planner.parse_form(request.args, h)
    else:
        inp = planner.load_inputs(h)
    result = planner.compute(inp, h)
    return render_template('planner.html', h=h, inp=inp, r=result,
                           edited=bool(request.args) and not request.args.get('reset'))


@planner_bp.route('/save', methods=['POST'])
def save():
    h = planner.history()
    inp = planner.parse_form(request.form, h)
    db.update_setting('planner_inputs', json.dumps(inp))
    return jsonify({'success': True, 'message': f"Plan for the {inp['season']} season saved"})
