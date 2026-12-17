"""Application entrypoint for running Dunder Mifflin - Real-Time Shipment Tracker."""

import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from project root .env before importing app config
ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

from app import create_app  # noqa: E402
from app.extensions import socketio  # noqa: E402
from app.utils.db_migrations import ensure_schema_extensions  # noqa: E402

app = create_app()


if __name__ == "__main__":
    with app.app_context():
        try:
            ensure_schema_extensions()
        except Exception as exc:
            app.logger.warning("Could not verify/create tables on startup: %s", exc)

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "true").lower() == "true"
    socketio.run(app, host=host, port=port, debug=debug, allow_unsafe_werkzeug=True)
