"""Driver model linked to User accounts."""

from app.extensions import db
from app.models.user import utc_now


class Driver(db.Model):
    """Represents a delivery driver assigned to shipments."""

    __tablename__ = "drivers"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    full_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(40), nullable=True)
    vehicle_number = db.Column(db.String(40), nullable=False)
    license_plate = db.Column(db.String(30), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="driver_profile")
    shipments = db.relationship("Shipment", back_populates="driver")

    def to_dict(self) -> dict:
        """Serialize driver details for assignment and tracking views."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "full_name": self.full_name,
            "phone": self.phone or "",
            "vehicle_number": self.vehicle_number,
            "license_plate": self.license_plate or "",
            "is_active": self.is_active,
        }
