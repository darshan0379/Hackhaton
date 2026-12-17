"""User model for administrator and driver authentication."""

from datetime import datetime, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utc_now() -> datetime:
    """Return current UTC timestamp without tzinfo for clean MySQL DATETIME storage."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(db.Model):
    """Represents an authorized administrator, staff member, or driver."""

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(
        db.Enum("admin", "staff", "driver", name="user_role_enum"),
        nullable=False,
        default="driver",
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    driver_profile = db.relationship(
        "Driver",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
    )

    def set_password(self, password: str) -> None:
        """Hash and store a plaintext password."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a plaintext password against the stored hash."""
        return check_password_hash(self.password_hash, password)

    def to_dict(self) -> dict:
        """Serialize safe user fields without exposing password_hash."""
        data = {
            "id": self.id,
            "username": self.username,
            "email": self.email,
            "role": self.role,
            "created_at": f"{self.created_at.isoformat()}Z",
        }
        if self.driver_profile:
            data["driver"] = self.driver_profile.to_dict()
        return data
