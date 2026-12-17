"""Authentication decorators for protected admin and driver routes."""

from functools import wraps

from flask import g, jsonify, request

from app.services.auth_service import AuthError, get_user_from_token


def _extract_bearer_token() -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return None
    return auth_header.split(" ", 1)[1].strip()


def admin_required(fn):
    """Require a valid Bearer token belonging to an admin or staff user."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = _extract_bearer_token()
        if not token:
            return jsonify({"error": "Authentication required. Provide a Bearer token."}), 401

        try:
            user = get_user_from_token(token, allowed_roles=("admin", "staff"))
        except AuthError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def driver_required(fn):
    """Require a valid Bearer token belonging to a driver (or admin with a driver profile)."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        token = _extract_bearer_token()
        if not token:
            return jsonify({"error": "Driver authentication required."}), 401

        try:
            user = get_user_from_token(token, allowed_roles=("driver", "admin", "staff"))
        except AuthError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        g.current_user = user
        g.current_driver = user.driver_profile
        return fn(*args, **kwargs)

    return wrapper
