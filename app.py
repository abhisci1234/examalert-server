# Compatibility entry point for Render services configured as "gunicorn app:app".
# The Flask application itself lives in server.py.
from server import app

__all__ = ["app"]
