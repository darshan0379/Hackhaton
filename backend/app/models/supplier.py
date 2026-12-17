"""Supplier model for inventory lead times and procurement sources."""

from app.extensions import db
from app.models.user import utc_now


class Supplier(db.Model):
    """Represents a paper/packaging supplier with lead time configuration."""

    __tablename__ = "suppliers"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    contact_name = db.Column(db.String(120), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    phone = db.Column(db.String(40), nullable=True)
    lead_time_days = db.Column(db.Integer, nullable=False, default=3)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    products = db.relationship("Product", back_populates="supplier")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "contact_name": self.contact_name or "",
            "email": self.email or "",
            "phone": self.phone or "",
            "lead_time_days": self.lead_time_days,
            "created_at": f"{self.created_at.isoformat()}Z",
        }
