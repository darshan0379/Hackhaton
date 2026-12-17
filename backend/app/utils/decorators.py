"""Authentication decorators for protected admin routes."""

from functools import wraps

from flask import g, jsonify, request

from app.services.auth_service import AuthError, get_user_from_token


def admin_required(fn):
    """Require a valid Bearer token belonging to an admin or staff user."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "Authentication required. Provide a Bearer token."}), 401

        token = auth_header.split(" ", 1)[1].strip()
        try:
            user = get_user_from_token(token)
        except AuthError as exc:
            return jsonify({"error": exc.message}), exc.status_code

        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper
