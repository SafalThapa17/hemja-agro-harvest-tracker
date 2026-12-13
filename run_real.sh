#!/bin/bash
# Start Harvest Tracker on your REAL records (data/harvest.db)
cd "$(dirname "$0")" && source venv/bin/activate && python app.py
