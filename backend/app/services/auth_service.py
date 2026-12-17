"""Authentication and signed token management service for admins, drivers, and tracking rooms."""

import logging

from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.user import User

logger = logging.getLogger(__name__)


class AuthError(Exception):
    """Raised when authentication or token verification fails."""

    def __init__(self, message: str, status_code: int = 401):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _serializer(salt: str = "dunder-admin-auth") -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"], salt=salt)


def generate_token(user: User) -> str:
    """Create a signed, expiring auth token for an authenticated user."""
    return _serializer().dumps({"user_id": user.id, "role": user.role})


def get_user_from_token(token: str, allowed_roles: tuple[str, ...] = ("admin", "staff", "driver")) -> User:
    """Validate token signature/expiry and return the corresponding User."""
    if not token:
        raise AuthError("Missing authentication token.", 401)
    max_age = current_app.config.get("TOKEN_EXPIRY_SECONDS", 43200)
    try:
        data = _serializer().loads(token, max_age=max_age)
    except SignatureExpired as exc:
        raise AuthError("Session expired. Please sign in again.", 401) from exc
    except BadSignature as exc:
        raise AuthError("Invalid authentication token.", 401) from exc

    try:
        user = db.session.get(User, data.get("user_id"))
    except SQLAlchemyError as exc:
        logger.exception("Database error while verifying auth user.")
        raise AuthError("Database service unavailable.", 503) from exc

    if not user or user.role not in allowed_roles:
        raise AuthError("User account is unauthorized for this resource.", 403)
    return user


def generate_tracking_token(tracking_id: str) -> str:
    """Create a signed room-authorization token scoped to a single tracking ID."""
    return _serializer(salt="dunder-customer-tracking").dumps({"tracking_id": tracking_id})


def verify_tracking_token(token: str | None, tracking_id: str) -> bool:
    """Verify that a tracking token is valid and matches the requested tracking ID."""
    if not token or not tracking_id:
        return False
    max_age = current_app.config.get("TOKEN_EXPIRY_SECONDS", 43200)
    try:
        data = _serializer(salt="dunder-customer-tracking").loads(token, max_age=max_age)
    except (SignatureExpired, BadSignature):
        return False
    return str(data.get("tracking_id", "")).upper() == tracking_id.upper()


def authenticate_user(username: str, password: str) -> dict:
    """Verify user credentials and issue an access token."""
    clean_username = (username or "").strip()
    if not clean_username or not password:
        raise AuthError("Username and password are required.", 400)

    try:
        user = User.query.filter_by(username=clean_username).first()
    except SQLAlchemyError as exc:
        logger.exception("Database error during login for username=%s", clean_username)
        raise AuthError("Database connection error during login.", 503) from exc

    if not user or not user.check_password(password):
        raise AuthError("Invalid username or password.", 401)

    return {
        "token": generate_token(user),
        "user": user.to_dict(),
    }
