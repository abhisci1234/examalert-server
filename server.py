from flask import Flask, jsonify, send_from_directory
from pathlib import Path
import json
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "data" / "exams.json"
app = Flask(__name__, static_folder=None)

# Allow the separately hosted static frontend to read this API.
@app.after_request
def add_frontend_cors(response):
    response.headers["Access-Control-Allow-Origin"] = "https://examalert-server-2.onrender.com"
    response.headers["Vary"] = "Origin"
    response.headers["Access-Control-Allow-Methods"] = "GET, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return response

@app.get("/")
def home():
    return send_from_directory(ROOT, "index.html")

@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "service": "ExamAlert India"})

@app.get("/api/exams")
def exams():
    if not DATA_FILE.exists():
        return jsonify({"exams": [], "updatedAt": None, "sourceCount": 0})
    try:
        payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        return jsonify(payload)
    except (OSError, json.JSONDecodeError):
        app.logger.exception("Could not read exam data")
        return jsonify({"error": "Exam data is temporarily unavailable"}), 500

@app.get("/<path:path>")
def static_files(path):
    candidate = ROOT / path
    if candidate.is_file() and ROOT in candidate.resolve().parents:
        return send_from_directory(ROOT, path)
    return jsonify({"error": "Not found"}), 404

if __name__ == "__main__":
    app.run(host="0.0.0.0", port= int(__import__("os").environ.get("PORT", "10000")))
