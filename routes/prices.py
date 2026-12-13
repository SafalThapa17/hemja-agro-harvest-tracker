"""
routes/prices.py — "When to sell": Kalimati price forecasts and sell/hold advice.
"""
from db_path import is_public

import threading

from flask import Blueprint, jsonify, render_template, request

import database as db
import market_data
import price_model
import storage_monitor

prices_bp = Blueprint('prices', __name__)
_update_lock = threading.Lock()


@prices_bp.route('/')
def index():
    settings = db.get_all_settings()
    results = price_model.forecast_all(settings, storage_monitor.rooms_by_series())
    return render_template(
        'prices.html',
        results=results,
        metrics=price_model.load_metrics(),
        train_info=price_model.train_info(),
        data_status=market_data.status(),
        horizons=price_model.HORIZONS,
        min_confidence=price_model.MIN_CONFIDENCE,
    )


@prices_bp.route('/update', methods=['POST'])
def update():
    """Download any missing days from Kalimati, then retrain the models."""
    if is_public():
        return jsonify({'success': False, 'message': "Switched off in the public demo: prices are a fixed snapshot." }), 403
    if not _update_lock.acquire(blocking=False):
        return jsonify({'success': False, 'message': 'An update is already running'}), 409
    try:
        counts = market_data.update_recent()
        price_model.train_all()
        new_days = counts.get('ok', 0)
        return jsonify({'success': True,
                        'message': f"{new_days} new day{'s' if new_days != 1 else ''} of prices; forecasts updated"})
    except Exception as e:
        return jsonify({'success': False, 'message': f'Update failed: {e}'}), 500
    finally:
        _update_lock.release()


@prices_bp.route('/costs/<key>', methods=['POST'])
def save_costs(key):
    if key not in price_model.SERIES:
        return jsonify({'success': False, 'message': 'Unknown product'}), 404
    d = request.get_json(silent=True) or {}
    try:
        values = {f: float(d[f]) for f in price_model.COST_FIELDS}
    except (KeyError, TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Every field needs a number'}), 400
    if any(v < 0 for v in values.values()):
        return jsonify({'success': False, 'message': 'Values cannot be negative'}), 400
    for f, v in values.items():
        db.update_setting(f'price_{key}_{f}', str(v))
    return jsonify({'success': True, 'message': 'Saved'})
