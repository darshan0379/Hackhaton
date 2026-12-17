"""Shipment model, supported status constants, and GPS freshness helpers."""

from flask import current_app

from app.extensions import db
from app.models.user import utc_now

VALID_STATUSES = (
    "Created",
    "Driver Assigned",
    "Awaiting Driver Acceptance",
    "Driver Accepted",
    "Driver Reached Pickup Location",
    "Package Picked Up",
    "Picked Up",
    "Delivery Started",
    "In Transit",
    "Out for Delivery",
    "Delivered",
    "Rejected",
    "Delayed",
    "Cancelled",
)

IN_TRANSIT_STATUSES = (
    "Driver Reached Pickup Location",
    "Package Picked Up",
    "Picked Up",
    "Delivery Started",
    "In Transit",
    "Out for Delivery",
)

DEFAULT_ORIGIN_LAT = 41.408969
DEFAULT_ORIGIN_LNG = -75.662412
DEFAULT_DEST_LAT = 40.712776
DEFAULT_DEST_LNG = -74.005974


class Shipment(db.Model):
    """Represents a Dunder Mifflin paper supply shipment with live GPS state."""

    __tablename__ = "shipments"
    __table_args__ = (
        db.CheckConstraint("quantity > 0", name="chk_shipments_quantity"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tracking_id = db.Column(db.String(32), unique=True, nullable=False, index=True)
    access_code = db.Column(db.String(16), nullable=False, default="1000")
    customer_name = db.Column(db.String(150), nullable=False)
    customer_phone = db.Column(db.String(40), nullable=True)
    origin = db.Column(db.String(150), nullable=False, default="Scranton, PA Warehouse")
    origin_lat = db.Column(db.Float, nullable=False, default=DEFAULT_ORIGIN_LAT)
    origin_lng = db.Column(db.Float, nullable=False, default=DEFAULT_ORIGIN_LNG)
    destination = db.Column(db.String(150), nullable=False)
    dest_lat = db.Column(db.Float, nullable=False, default=DEFAULT_DEST_LAT)
    dest_lng = db.Column(db.Float, nullable=False, default=DEFAULT_DEST_LNG)
    product_name = db.Column(db.String(150), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    shipment_type = db.Column(
        db.Enum("outgoing", "incoming", name="shipment_type_enum"),
        nullable=False,
        default="outgoing",
    )
    inventory_synced = db.Column(db.Boolean, nullable=False, default=False)
    driver_id = db.Column(
        db.Integer,
        db.ForeignKey("drivers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    assignment_status = db.Column(db.String(40), nullable=False, default="Unassigned", index=True)
    accepted_at = db.Column(db.DateTime, nullable=True)
    rejected_at = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.String(500), nullable=True)
    current_status = db.Column(
        db.Enum(*VALID_STATUSES, name="shipment_status_enum"),
        nullable=False,
        default="Created",
        index=True,
    )
    current_location = db.Column(db.String(150), nullable=False)
    latest_lat = db.Column(db.Float, nullable=True)
    latest_lng = db.Column(db.Float, nullable=True)
    latest_accuracy = db.Column(db.Float, nullable=True)
    latest_speed = db.Column(db.Float, nullable=True)
    latest_gps_at = db.Column(db.DateTime, nullable=True)
    tracking_active = db.Column(db.Boolean, nullable=False, default=False)
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    total_distance_m = db.Column(db.Float, nullable=True)
    remaining_distance_m = db.Column(db.Float, nullable=True)
    eta_seconds = db.Column(db.Integer, nullable=True)
    eta_timestamp = db.Column(db.DateTime, nullable=True)
    eta_status = db.Column(db.String(40), nullable=False, default="unavailable")
    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        index=True,
    )

    driver = db.relationship("Driver", back_populates="shipments", lazy="joined")
    updates = db.relationship(
        "ShipmentUpdate",
        back_populates="shipment",
        order_by="ShipmentUpdate.updated_at.asc(), ShipmentUpdate.id.asc()",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    locations = db.relationship(
        "ShipmentLocation",
        back_populates="shipment",
        order_by="ShipmentLocation.recorded_at.asc(), ShipmentLocation.id.asc()",
        cascade="all, delete-orphan",
        lazy="select",
    )
    assignments = db.relationship(
        "DriverAssignment",
        back_populates="shipment",
        order_by="DriverAssignment.assigned_at.desc(), DriverAssignment.id.desc()",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def gps_freshness(self, stale_seconds: int | None = None) -> dict:
        """Evaluate whether the latest GPS coordinate is live, stale, or missing."""
        if self.latest_lat is None or self.latest_lng is None or self.latest_gps_at is None:
            return {"status": "unavailable", "age_seconds": None, "is_stale": True}

        threshold = stale_seconds
        if threshold is None:
            try:
                threshold = int(current_app.config.get("STALE_GPS_SECONDS", 30))
            except RuntimeError:
                threshold = 30

        age = max(0, int((utc_now() - self.latest_gps_at).total_seconds()))
        is_stale = age > threshold
        if self.current_status == "Delivered":
            state = "completed"
        elif is_stale or not self.tracking_active:
            state = "stale"
        else:
            state = "live"
        return {"status": state, "age_seconds": age, "is_stale": is_stale}

    def to_dict(
        self,
        include_history: bool = False,
        include_locations: bool = False,
        include_access_code: bool = False,
    ) -> dict:
        """Serialize shipment details, GPS telemetry, and optional trails."""
        freshness = self.gps_freshness()
        data = {
            "id": self.id,
            "tracking_id": self.tracking_id,
            "customer_name": self.customer_name,
            "customer_phone": self.customer_phone or "",
            "origin": self.origin,
            "origin_lat": self.origin_lat,
            "origin_lng": self.origin_lng,
            "destination": self.destination,
            "dest_lat": self.dest_lat,
            "dest_lng": self.dest_lng,
            "product_name": self.product_name,
            "quantity": self.quantity,
            "product_id": self.product_id,
            "shipment_type": self.shipment_type,
            "inventory_synced": self.inventory_synced,
            "driver_id": self.driver_id,
            "assignment_status": self.assignment_status,
            "accepted_at": f"{self.accepted_at.isoformat()}Z" if self.accepted_at else None,
            "rejected_at": f"{self.rejected_at.isoformat()}Z" if self.rejected_at else None,
            "rejection_reason": self.rejection_reason or "",
            "driver": (
                {
                    "id": self.driver.id,
                    "full_name": self.driver.full_name,
                    "vehicle_number": self.driver.vehicle_number,
                    "license_plate": self.driver.license_plate or "",
                }
                if self.driver
                else None
            ),
            "current_status": self.current_status,
            "current_location": self.current_location,
            "latest_lat": self.latest_lat,
            "latest_lng": self.latest_lng,
            "latest_accuracy": self.latest_accuracy,
            "latest_speed": self.latest_speed,
            "latest_gps_at": f"{self.latest_gps_at.isoformat()}Z" if self.latest_gps_at else None,
            "gps_freshness": freshness,
            "tracking_active": self.tracking_active,
            "is_simulated": self.is_simulated,
            "total_distance_m": self.total_distance_m,
            "remaining_distance_m": self.remaining_distance_m,
            "eta_seconds": self.eta_seconds,
            "eta_timestamp": f"{self.eta_timestamp.isoformat()}Z" if self.eta_timestamp else None,
            "eta_status": self.eta_status,
            "created_by": self.created_by,
            "created_at": f"{self.created_at.isoformat()}Z",
            "updated_at": f"{self.updated_at.isoformat()}Z",
        }
        if include_access_code:
            data["access_code"] = self.access_code
        if include_history:
            data["history"] = [update.to_dict() for update in self.updates]
        if include_locations:
            data["locations"] = [loc.to_dict() for loc in self.locations]
        return data
