"""Shared pytest fixtures for Dunder Mifflin - Live GPS Shipment Tracking System tests."""

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app import create_app  # noqa: E402
from app.extensions import db, socketio  # noqa: E402
from app.models import Driver, User  # noqa: E402
from app.services.auth_service import generate_token  # noqa: E402


@pytest.fixture()
def app():
    """Create a fresh Flask app backed by an in-memory SQLite database."""
    flask_app = create_app("testing")
    with flask_app.app_context():
        db.create_all()

        admin = User(username="test_admin", email="admin@dundermifflin.test", role="admin")
        admin.set_password("paper-test-pass")
        db.session.add(admin)

        driver_user_1 = User(username="driver_darryl", email="darryl@dundermifflin.test", role="driver")
        driver_user_1.set_password("driver-pass-1")
        db.session.add(driver_user_1)

        driver_user_2 = User(username="driver_dwight", email="dwight@dundermifflin.test", role="driver")
        driver_user_2.set_password("driver-pass-2")
        db.session.add(driver_user_2)
        db.session.flush()

        d1 = Driver(
            user_id=driver_user_1.id,
            full_name="Darryl Philbin",
            phone="570-555-0101",
            vehicle_number="DM-VAN-04",
            license_plate="PA-04",
        )
        d2 = Driver(
            user_id=driver_user_2.id,
            full_name="Dwight Schrute",
            phone="570-555-0102",
            vehicle_number="DM-TRK-07",
            license_plate="PA-07",
        )
        db.session.add_all([d1, d2])
        db.session.commit()

    yield flask_app

    with flask_app.app_context():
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
        return {"Authorization": f"Bearer {generate_token(admin)}"}


@pytest.fixture()
def driver1_info(app):
    """Return driver 1 record ID and Bearer auth headers."""
    with app.app_context():
        user = User.query.filter_by(username="driver_darryl").first()
        return {
            "driver_id": user.driver_profile.id,
            "headers": {"Authorization": f"Bearer {generate_token(user)}"},
        }


@pytest.fixture()
def driver2_info(app):
    """Return driver 2 record ID and Bearer auth headers."""
    with app.app_context():
        user = User.query.filter_by(username="driver_dwight").first()
        return {
            "driver_id": user.driver_profile.id,
            "headers": {"Authorization": f"Bearer {generate_token(user)}"},
        }


@pytest.fixture()
def socket_client(app):
    """Flask-SocketIO test client connected to the test app."""
    test_sock = socketio.test_client(app)
    yield test_sock
    if test_sock.is_connected():
        test_sock.disconnect()
