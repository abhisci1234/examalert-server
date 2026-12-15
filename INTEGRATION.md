# Add to your repo (abhisci1234/examalert-server)
1. Copy `exams_api.py` and `exams_data.json` next to `app.py`.
2. In `app.py` add:
       from exams_api import exams_bp
       app.register_blueprint(exams_bp)
3. Commit + push to `main` (Render auto-deploys).
4. Point your frontend list at `GET /api/exams`.
Update `exams_data.json` when new forms open; expired ones hide by themselves.
