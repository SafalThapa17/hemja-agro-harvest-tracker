"""
routes/monitor.py — Cold room conditions (sensor readings and Good/Watch/Act).
"""
import hmac
import os
from db_path import is_public

from flask import Blueprint, jsonify, render_template, request

import price_model
import storage_monitor as sm

monitor_bp = Blueprint('monitor', __name__)


@monitor_bp.route('/')
def index():
    rooms, stock = sm.room_overview(hours=72, with_summary=True)
    order = {"act": 0, "watch": 1, "good": 2, "no_data": 3}
    rooms.sort(key=lambda r: (order.get(r["assessment"]["status"], 9), r["id"]))
    counts = {k: sum(r["assessment"]["status"] == k for r in rooms) for k in order}
    return render_template(
        'monitor.html',
        rooms=rooms,
        counts=counts,
        metrics=sm.METRICS,
        profiles=sm.PROFILES,
        series=price_model.SERIES,
        simulated=any(r["scenario"] != "normal" for r in rooms) or bool(rooms),
        stock=stock,
        total_kg=sum(r["quantity_kg"] for r in rooms),
        capacity_kg=sum(r["capacity_kg"] for r in rooms),
    )


@monitor_bp.route('/simulate', methods=['POST'])
def simulate():
    n = sm.simulate()
    return jsonify({'success': True, 'message': f'Demo rooms reset with {n:,} simulated readings'})


@monitor_bp.route('/rooms/<int:room_id>', methods=['POST'])
def update_room(room_id):
    d = request.get_json(silent=True) or {}
    key = d.get('series_key')
    if key not in price_model.SERIES:
        return jsonify({'success': False, 'message': 'Choose a product'}), 400
    conn = sm.get_conn()
    conn.execute("UPDATE cold_rooms SET series_key = ? WHERE id = ?", (key, room_id))
    if d.get('quantity_kg') not in (None, ''):
        try:
            qty = float(d['quantity_kg'])
            if qty < 0:
                raise ValueError
        except (TypeError, ValueError):
            conn.close()
            return jsonify({'success': False, 'message': 'Enter a valid quantity'}), 400
        conn.execute("UPDATE cold_rooms SET quantity_kg = ? WHERE id = ?", (qty, room_id))
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'message': 'Room updated'})


@monitor_bp.route('/api/readings', methods=['POST'])
def api_readings():
    """For real sensors: POST JSON {"room_id": 1, "ts": "2026-12-13T14:15" (optional),
    "temp_c": 3.6, "rh_pct": 93, "co2_ppm": 3400, "ethylene_ppm": 0.2, "voc_ppm": 2, "o2_pct": 20.6}.
    A list of such objects is also accepted."""
    key = os.environ.get('HARVEST_SENSOR_KEY', '')
    if (key or is_public()) and not (key and hmac.compare_digest(request.headers.get('X-Sensor-Key', ''), key)):
        return jsonify({'success': False, 'message': 'Missing or wrong X-Sensor-Key header'}), 403
    payload = request.get_json(silent=True)
    items = payload if isinstance(payload, list) else [payload]
    saved = 0
    try:
        for it in items:
            if not isinstance(it, dict) or 'room_id' not in it:
                raise ValueError('Each reading needs a room_id')
            sm.add_reading(int(it['room_id']), it, ts=it.get('ts'))
            saved += 1
    except (ValueError, TypeError) as e:
        return jsonify({'success': False, 'saved': saved, 'message': str(e)}), 400
    return jsonify({'success': True, 'saved': saved})
