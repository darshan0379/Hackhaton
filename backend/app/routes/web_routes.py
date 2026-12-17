"""Frontend static page serving and health-check routes."""

from pathlib import Path

from flask import Blueprint, jsonify, send_from_directory
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db

FRONTEND_DIR = Path(__file__).resolve().parents[3] / "frontend"

web_bp = Blueprint("web", __name__)


@web_bp.get("/api/health")
def health_check():
    """Verify Flask API and database connectivity."""
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "connected"}), 200
    except SQLAlchemyError:
        return jsonify({"status": "degraded", "database": "disconnected"}), 503


@web_bp.get("/")
@web_bp.get("/index.html")
def serve_dashboard():
    return send_from_directory(FRONTEND_DIR, "index.html")


@web_bp.get("/track")
@web_bp.get("/track.html")
def serve_tracking_page():
    return send_from_directory(FRONTEND_DIR, "track.html")


@web_bp.get("/driver")
@web_bp.get("/driver.html")
def serve_driver_page():
    return send_from_directory(FRONTEND_DIR, "driver.html")


@web_bp.get("/fleet")
@web_bp.get("/fleet.html")
def serve_fleet_page():
    return send_from_directory(FRONTEND_DIR, "fleet.html")


@web_bp.get("/admin")
@web_bp.get("/admin.html")
def serve_admin_page():
    return send_from_directory(FRONTEND_DIR, "admin.html")


@web_bp.get("/inventory")
@web_bp.get("/inventory.html")
def serve_inventory_page():
    return send_from_directory(FRONTEND_DIR, "inventory.html")


@web_bp.get("/<path:asset_path>")
def serve_frontend_assets(asset_path: str):
    return send_from_directory(FRONTEND_DIR, asset_path)
