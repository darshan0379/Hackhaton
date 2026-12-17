"""Authentication API endpoints for admin users."""

from flask import Blueprint, g, jsonify, request

from app.services.auth_service import AuthError, authenticate_user
from app.utils.decorators import admin_required

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.post("/login")
def login():
    """Authenticate an admin user and return a signed Bearer token."""
    payload = request.get_json(silent=True) or {}
    try:
        result = authenticate_user(payload.get("username", ""), payload.get("password", ""))
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify(result), 200


@auth_bp.get("/me")
@admin_required
def current_user():
    """Return the currently authenticated admin user's profile."""
    return jsonify({"user": g.current_user.to_dict()}), 200
