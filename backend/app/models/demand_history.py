"""DemandHistory model storing daily/weekly product consumption."""

from app.extensions import db
from app.models.user import utc_now


class DemandHistory(db.Model):
    """Historical product consumption records used for moving-average shortage forecasting."""

    __tablename__ = "demand_history"
    __table_args__ = (
        db.Index("idx_demand_product_date", "product_id", "recorded_date"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    recorded_date = db.Column(db.Date, nullable=False)
    quantity_consumed = db.Column(db.Float, nullable=False)
    period_type = db.Column(
        db.Enum("daily", "weekly", name="demand_period_enum"),
        nullable=False,
        default="daily",
    )
    is_simulated = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.String(300), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    product = db.relationship("Product", back_populates="demand_records")

    def daily_equivalent(self) -> float:
        """Convert weekly demand rows to a per-day rate when aggregating."""
        if self.period_type == "weekly":
            return round(float(self.quantity_consumed) / 7.0, 2)
        return float(self.quantity_consumed)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "product_id": self.product_id,
            "recorded_date": self.recorded_date.isoformat(),
            "quantity_consumed": self.quantity_consumed,
            "daily_equivalent": self.daily_equivalent(),
            "period_type": self.period_type,
            "is_simulated": self.is_simulated,
            "notes": self.notes or "",
            "created_at": f"{self.created_at.isoformat()}Z",
        }
