"""
routes/assistant.py — "Ask your business" chat page, answered by the built-in
chatbot in local_bot.py (runs on this computer; no sign-in needed).
"""

import uuid

from flask import Blueprint, jsonify, render_template, request

import local_bot

assistant_bp = Blueprint('assistant', __name__)

EXAMPLES = [
    "Which cold rooms need attention?",
    "What's wrong in chamber 2?",
    "Should I sell potato red now?",
    "Potato red price in December over the last 5 years",
    "How much do farmers owe us?",
    "Electricity bills for the last 3 months",
    "चेम्बर ५ मा के समस्या छ?",
]


@assistant_bp.route('/')
def index():
    return render_template('assistant.html', examples=EXAMPLES)


@assistant_bp.route('/ask', methods=['POST'])
def ask():
    d = request.get_json(silent=True) or {}
    question = (d.get('question') or '').strip()
    if len(question) > 1000:
        return jsonify({'success': False, 'message': 'Keep the question under 1,000 characters.'}), 400
    conv = d.get('conversation_id') or uuid.uuid4().hex
    result = local_bot.ask(question, conv)
    return jsonify({'success': True, 'conversation_id': conv, **result})
