"""ShipmentLocation model storing historical GPS coordinates."""

from app.extensions import db
from app.models.user import utc_now


class ShipmentLocation(db.Model):
    """Append-only GPS coordinate record transmitted by driver devices or demo simulator."""

    __tablename__ = "shipment_locations"
    __table_args__ = (
        db.Index("idx_locations_shipment_time", "shipment_id", "recorded_at"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    shipment_id = db.Column(
        db.Integer,
        db.ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    driver_id = db.Column(
        db.Integer,
        db.ForeignKey("drivers.id", ondelete="SET NULL"),
        nullable=True,
    )
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy = db.Column(db.Float, nullable=True)
    speed = db.Column(db.Float, nullable=True)
    heading = db.Column(db.Float, nullable=True)
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    recorded_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    received_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    shipment = db.relationship("Shipment", back_populates="locations")

    def to_dict(self) -> dict:
        """Serialize a single GPS breadcrumb."""
        return {
            "id": self.id,
            "shipment_id": self.shipment_id,
            "driver_id": self.driver_id,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "accuracy": self.accuracy,
            "speed": self.speed,
            "heading": self.heading,
            "is_simulated": self.is_simulated,
            "recorded_at": f"{self.recorded_at.isoformat()}Z",
            "received_at": f"{self.received_at.isoformat()}Z",
        }
