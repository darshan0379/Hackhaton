"""DriverAssignment model tracking shipment assignments, acceptance, and rejections."""

from app.extensions import db
from app.models.user import utc_now

ASSIGNMENT_STATUSES = (
    "Awaiting Driver Acceptance",
    "Driver Accepted",
    "Rejected",
    "Reassigned",
    "Completed",
    "Cancelled",
)


class DriverAssignment(db.Model):
    """Stores every driver assignment, acceptance, rejection, and reassignment audit record."""

    __tablename__ = "driver_assignments"
    __table_args__ = (
        db.Index("idx_assign_shipment_active", "shipment_id", "is_active"),
        db.Index("idx_assign_driver_status", "driver_id", "status"),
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
        db.ForeignKey("drivers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    assigned_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status = db.Column(
        db.Enum(*ASSIGNMENT_STATUSES, name="driver_assignment_status_enum"),
        nullable=False,
        default="Awaiting Driver Acceptance",
    )
    assigned_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    accepted_at = db.Column(db.DateTime, nullable=True)
    rejected_at = db.Column(db.DateTime, nullable=True)
    rejection_reason = db.Column(db.String(500), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)

    shipment = db.relationship("Shipment", back_populates="assignments")
    driver = db.relationship("Driver", back_populates="assignments")
    assigner = db.relationship("User", foreign_keys=[assigned_by], lazy="joined")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "shipment_id": self.shipment_id,
            "driver_id": self.driver_id,
            "driver_name": self.driver.full_name if self.driver else "",
            "vehicle_number": self.driver.vehicle_number if self.driver else "",
            "assigned_by": self.assigner.username if self.assigner else "System",
            "status": self.status,
            "assigned_at": f"{self.assigned_at.isoformat()}Z",
            "accepted_at": f"{self.accepted_at.isoformat()}Z" if self.accepted_at else None,
            "rejected_at": f"{self.rejected_at.isoformat()}Z" if self.rejected_at else None,
            "rejection_reason": self.rejection_reason or "",
            "is_active": self.is_active,
        }
