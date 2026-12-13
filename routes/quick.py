"""Quick entry by voice or text: turn a sentence into a pre-filled form (nothing is saved here)."""
from flask import Blueprint, jsonify, request

import quick_entry

quick_bp = Blueprint('quick', __name__)


@quick_bp.route('/parse', methods=['POST'])
def parse():
    text = (request.get_json(silent=True) or {}).get('text', '')
    try:
        return jsonify(quick_entry.parse(text))
    except Exception as e:  # never break the page over a parse
        return jsonify({'ok': False, 'message': f"Couldn't read that ({type(e).__name__}). Try rephrasing."})
