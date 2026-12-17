"""Authentication API endpoints for admin and driver users."""

from flask import Blueprint, jsonify, request

from app.services.auth_service import AuthError, authenticate_user, get_user_from_token

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@auth_bp.post("/login")
def login():
    """Authenticate an admin or driver user and return a signed Bearer token."""
    payload = request.get_json(silent=True) or {}
    try:
        result = authenticate_user(payload.get("username", ""), payload.get("password", ""))
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify(result), 200


@auth_bp.get("/me")
def current_user():
    """Return the currently authenticated user's profile (admin or driver)."""
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return jsonify({"error": "Authentication required."}), 401
    token = auth_header.split(" ", 1)[1].strip()
    try:
        user = get_user_from_token(token, allowed_roles=("admin", "staff", "driver"))
    except AuthError as exc:
        return jsonify({"error": exc.message}), exc.status_code

    return jsonify({"user": user.to_dict()}), 200
