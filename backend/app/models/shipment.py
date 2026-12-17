"""Shipment model and supported status constants."""

from app.extensions import db
from app.models.user import utc_now

VALID_STATUSES = (
    "Created",
    "Picked Up",
    "In Transit",
    "Out for Delivery",
    "Delivered",
    "Delayed",
)

IN_TRANSIT_STATUSES = ("Picked Up", "In Transit", "Out for Delivery")


class Shipment(db.Model):
    """Represents a Dunder Mifflin paper supply shipment."""

    __tablename__ = "shipments"
    __table_args__ = (
        db.CheckConstraint("quantity > 0", name="chk_shipments_quantity"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    tracking_id = db.Column(db.String(32), unique=True, nullable=False, index=True)
    customer_name = db.Column(db.String(150), nullable=False)
    origin = db.Column(db.String(150), nullable=False, default="Scranton, PA Warehouse")
    destination = db.Column(db.String(150), nullable=False)
    product_name = db.Column(db.String(150), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    current_status = db.Column(
        db.Enum(*VALID_STATUSES, name="shipment_status_enum"),
        nullable=False,
        default="Created",
        index=True,
    )
    current_location = db.Column(db.String(150), nullable=False)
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

    updates = db.relationship(
        "ShipmentUpdate",
        back_populates="shipment",
        order_by="ShipmentUpdate.updated_at.asc(), ShipmentUpdate.id.asc()",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def to_dict(self, include_history: bool = False) -> dict:
        """Serialize shipment details, optionally including full update timeline."""
        data = {
            "id": self.id,
            "tracking_id": self.tracking_id,
            "customer_name": self.customer_name,
            "origin": self.origin,
            "destination": self.destination,
            "product_name": self.product_name,
            "quantity": self.quantity,
            "current_status": self.current_status,
            "current_location": self.current_location,
            "created_by": self.created_by,
            "created_at": f"{self.created_at.isoformat()}Z",
            "updated_at": f"{self.updated_at.isoformat()}Z",
        }
        if include_history:
            data["history"] = [update.to_dict() for update in self.updates]
        return data
