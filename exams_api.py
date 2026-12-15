"""Drop-in module: serves only exams whose application is still open.
Expired exams vanish automatically (checked on every request, no cron needed)."""
import json, os
from datetime import datetime, timezone, timedelta
from flask import Blueprint, jsonify, request

IST = timezone(timedelta(hours=5, minutes=30))
DATA_FILE = os.path.join(os.path.dirname(__file__), "exams_data.json")
exams_bp = Blueprint("exams", __name__)

def load_open_exams():
    now = datetime.now(IST)
    with open(DATA_FILE, encoding="utf-8") as f:
        items = json.load(f)
    open_items = []
    for e in items:
        deadline = datetime.fromisoformat(e["last_date"])
        if deadline > now:                      # hide once the date is over
            hours = (deadline - now).total_seconds() / 3600
            open_items.append({**e, "closes_in_hours": round(hours, 1)})
    open_items.sort(key=lambda e: e["last_date"])   # closing soonest first
    return open_items

@exams_bp.route("/api/exams")
def list_exams():
    items = load_open_exams()
    cat = request.args.get("category")
    if cat:
        items = [e for e in items if e["category"].lower() == cat.lower()]
    return jsonify({"count": len(items), "exams": items})
