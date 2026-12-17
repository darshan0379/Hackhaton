"""InventoryTransaction model for incoming/outgoing stock audit logs."""

from app.extensions import db
from app.models.user import utc_now

TRANSACTION_TYPES = ("incoming", "outgoing", "damaged", "adjustment")


class InventoryTransaction(db.Model):
    """Records every stock movement including deliveries from Checkpoint 1 shipments."""

    __tablename__ = "inventory_transactions"
    __table_args__ = (
        db.Index("idx_inv_tx_product_time", "product_id", "created_at"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    transaction_type = db.Column(
        db.Enum(*TRANSACTION_TYPES, name="inventory_tx_type_enum"),
        nullable=False,
    )
    quantity = db.Column(db.Integer, nullable=False)
    balance_after = db.Column(db.Integer, nullable=False)
    shipment_id = db.Column(
        db.Integer,
        db.ForeignKey("shipments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    notes = db.Column(db.String(500), nullable=True)
    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    product = db.relationship("Product", back_populates="transactions")
    shipment = db.relationship("Shipment", foreign_keys=[shipment_id], lazy="joined")
    author = db.relationship("User", foreign_keys=[created_by], lazy="joined")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else "",
            "transaction_type": self.transaction_type,
            "quantity": self.quantity,
            "balance_after": self.balance_after,
            "shipment_id": self.shipment_id,
            "tracking_id": self.shipment.tracking_id if self.shipment else None,
            "notes": self.notes or "",
            "created_by": self.author.username if self.author else "System",
            "created_at": f"{self.created_at.isoformat()}Z",
        }
