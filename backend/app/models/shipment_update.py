"""ShipmentUpdate model for immutable shipment status history."""

from app.extensions import db
from app.models.shipment import VALID_STATUSES
from app.models.user import utc_now


class ShipmentUpdate(db.Model):
    """Stores every historical status and location update for a shipment."""

    __tablename__ = "shipment_updates"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    shipment_id = db.Column(
        db.Integer,
        db.ForeignKey("shipments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status = db.Column(
        db.Enum(*VALID_STATUSES, name="shipment_update_status_enum"),
        nullable=False,
    )
    location = db.Column(db.String(150), nullable=False)
    notes = db.Column(db.String(500), nullable=True)
    updated_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)

    shipment = db.relationship("Shipment", back_populates="updates")
    author = db.relationship("User", foreign_keys=[updated_by], lazy="joined")

    def to_dict(self) -> dict:
        """Serialize a single status timeline entry."""
        return {
            "id": self.id,
            "shipment_id": self.shipment_id,
            "status": self.status,
            "location": self.location,
            "notes": self.notes or "",
            "updated_by": self.author.username if self.author else "System",
            "updated_at": f"{self.updated_at.isoformat()}Z",
        }
