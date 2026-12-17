"""Shared pytest fixtures for Dunder Mifflin - Real-Time Shipment Tracker tests."""

import sys
from pathlib import Path

import pytest

# Ensure backend/ is importable when running pytest from project root or backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from app.extensions import db, socketio  # noqa: E402
from app.models import User  # noqa: E402
from app.services.auth_service import generate_token  # noqa: E402


@pytest.fixture()
def app():
    """Create a fresh Flask app backed by an in-memory SQLite database."""
    flask_app = create_app("testing")
    with flask_app.app_context():
        db.create_all()
        admin = User(
            username="test_admin",
            email="admin@dundermifflin.test",
            role="admin",
        )
        admin.set_password("paper-test-pass")
        db.session.add(admin)
        db.session.commit()
        yield flask_app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    """HTTP test client."""
    return app.test_client()


@pytest.fixture()
def admin_headers(app):
    """Authorization headers containing a valid admin Bearer token."""
    with app.app_context():
        admin = User.query.filter_by(username="test_admin").first()
        token = generate_token(admin)
        return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def socket_client(app):
    """Flask-SocketIO test client connected to the test app."""
    test_sock = socketio.test_client(app)
    yield test_sock
    if test_sock.is_connected():
        test_sock.disconnect()
