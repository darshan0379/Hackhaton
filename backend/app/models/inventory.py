"""Inventory stock level and threshold model."""

from app.extensions import db
from app.models.user import utc_now


class Inventory(db.Model):
    """Tracks current warehouse stock, thresholds, and baseline demand targets per product."""

    __tablename__ = "inventory"
    __table_args__ = (
        db.CheckConstraint("available_stock >= 0", name="chk_inventory_stock_nonneg"),
        db.CheckConstraint("minimum_threshold >= 0", name="chk_inventory_min_nonneg"),
        db.CheckConstraint("safety_stock >= 0", name="chk_inventory_safety_nonneg"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    available_stock = db.Column(db.Integer, nullable=False, default=0)
    minimum_threshold = db.Column(db.Integer, nullable=False, default=50)
    safety_stock = db.Column(db.Integer, nullable=False, default=30)
    daily_demand_target = db.Column(db.Float, nullable=True)
    weekly_demand_target = db.Column(db.Float, nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    product = db.relationship("Product", back_populates="inventory")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "product_id": self.product_id,
            "available_stock": self.available_stock,
            "minimum_threshold": self.minimum_threshold,
            "safety_stock": self.safety_stock,
            "daily_demand_target": self.daily_demand_target,
            "weekly_demand_target": self.weekly_demand_target,
            "updated_at": f"{self.updated_at.isoformat()}Z",
        }
