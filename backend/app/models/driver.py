"""Driver model linked to User accounts with live availability and coordinates."""

from app.extensions import db
from app.models.user import utc_now

DRIVER_AVAILABILITY = ("available", "on_delivery", "offline")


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
    availability_status = db.Column(
        db.Enum(*DRIVER_AVAILABILITY, name="driver_availability_enum"),
        nullable=False,
        default="available",
    )
    current_lat = db.Column(db.Float, nullable=True)
    current_lng = db.Column(db.Float, nullable=True)
    last_gps_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    user = db.relationship("User", back_populates="driver_profile")
    shipments = db.relationship("Shipment", back_populates="driver")
    assignments = db.relationship(
        "DriverAssignment",
        back_populates="driver",
        order_by="DriverAssignment.assigned_at.desc(), DriverAssignment.id.desc()",
    )

    def to_dict(self) -> dict:
        """Serialize driver details for assignment, profile, and live fleet map views."""
        return {
            "id": self.id,
            "user_id": self.user_id,
            "full_name": self.full_name,
            "phone": self.phone or "",
            "vehicle_number": self.vehicle_number,
            "license_plate": self.license_plate or "",
            "is_active": self.is_active,
            "availability_status": self.availability_status,
            "current_lat": self.current_lat,
            "current_lng": self.current_lng,
            "last_gps_at": f"{self.last_gps_at.isoformat()}Z" if self.last_gps_at else None,
        }
