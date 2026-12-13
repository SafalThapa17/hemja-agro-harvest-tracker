#!/bin/bash
# Start Harvest Tracker on the DEMO database (data/demo.db)
cd "$(dirname "$0")" && source venv/bin/activate && HARVEST_DB=demo python app.py
