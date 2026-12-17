"""DriverLocation model storing per-driver GPS breadcrumbs tied to active shipments."""

from app.extensions import db
from app.models.user import utc_now


class DriverLocation(db.Model):
    """Stores live driver GPS telemetry indexed by driver and shipment."""

    __tablename__ = "driver_locations"
    __table_args__ = (
        db.Index("idx_driver_loc_driver_time", "driver_id", "recorded_at"),
        db.Index("idx_driver_loc_ship_time", "shipment_id", "recorded_at"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    driver_id = db.Column(
        db.Integer,
        db.ForeignKey("drivers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    shipment_id = db.Column(
        db.Integer,
        db.ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    latitude = db.Column(db.Float, nullable=False)
    longitude = db.Column(db.Float, nullable=False)
    accuracy = db.Column(db.Float, nullable=True)
    speed = db.Column(db.Float, nullable=True)
    heading = db.Column(db.Float, nullable=True)
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    recorded_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    received_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "driver_id": self.driver_id,
            "shipment_id": self.shipment_id,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "accuracy": self.accuracy,
            "speed": self.speed,
            "heading": self.heading,
            "is_simulated": self.is_simulated,
            "recorded_at": f"{self.recorded_at.isoformat()}Z",
            "received_at": f"{self.received_at.isoformat()}Z",
        }
