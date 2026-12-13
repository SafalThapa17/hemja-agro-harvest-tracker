from db_path import is_public
import os
from flask import Blueprint, render_template, request, jsonify, send_file, current_app
import database as db

settings_bp = Blueprint('settings', __name__)


@settings_bp.route('/')
def index():
    settings = db.get_all_settings()
    products = db.get_all_products()
    return render_template('settings.html', settings=settings, products=products)


@settings_bp.route('/update', methods=['POST'])
def update():
    d = request.get_json()
    try:
        for key, value in d.items():
            db.update_setting(key, str(value))
        return jsonify({'success': True, 'message': 'Settings saved'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 400


@settings_bp.route('/backup/download')
def backup_download():
    if is_public():
        return jsonify({'success': False, 'message': "Switched off in the public demo."}), 403
    return send_file(
        db.DATABASE_PATH,
        as_attachment=True,
        download_name='harvest_backup.db',
        mimetype='application/octet-stream'
    )


@settings_bp.route('/backup/restore', methods=['POST'])
def backup_restore():
    if is_public():
        return jsonify({'success': False, 'message': "Switched off in the public demo."}), 403
    if 'file' not in request.files:
        return jsonify({'success': False, 'message': 'No file provided'}), 400
    f = request.files['file']
    if not f.filename.endswith('.db'):
        return jsonify({'success': False, 'message': 'File must be a .db file'}), 400
    try:
        f.save(db.DATABASE_PATH)
        return jsonify({'success': True, 'message': 'Database restored successfully'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
