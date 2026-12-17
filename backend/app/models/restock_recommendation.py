"""RestockRecommendation model storing shortage predictions and admin approval status."""

from app.extensions import db
from app.models.user import utc_now

RISK_LEVELS = ("High", "Medium", "Low")
RECOMMENDATION_STATUSES = ("pending", "approved", "dismissed", "ordered")


class RestockRecommendation(db.Model):
    """Stores statistical shortage forecasts and reorder recommendations awaiting admin approval."""

    __tablename__ = "restock_recommendations"
    __table_args__ = (
        db.Index("idx_restock_product_status", "product_id", "status"),
    )

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    product_id = db.Column(
        db.Integer,
        db.ForeignKey("products.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    supplier_id = db.Column(
        db.Integer,
        db.ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
    )
    current_stock = db.Column(db.Integer, nullable=False)
    avg_daily_demand = db.Column(db.Float, nullable=False, default=0.0)
    days_remaining = db.Column(db.Float, nullable=True)
    risk_level = db.Column(
        db.Enum(*RISK_LEVELS, name="restock_risk_enum"),
        nullable=False,
        default="Low",
        index=True,
    )
    recommended_qty = db.Column(db.Integer, nullable=False, default=0)
    order_by_date = db.Column(db.Date, nullable=True)
    expected_shortage_date = db.Column(db.Date, nullable=True)
    forecast_confidence = db.Column(db.String(30), nullable=False, default="insufficient")
    explanation = db.Column(db.String(800), nullable=False)
    status = db.Column(
        db.Enum(*RECOMMENDATION_STATUSES, name="restock_status_enum"),
        nullable=False,
        default="pending",
        index=True,
    )
    approved_by = db.Column(
        db.Integer,
        db.ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(db.DateTime, nullable=False, default=utc_now, onupdate=utc_now)

    product = db.relationship("Product", back_populates="recommendations")
    supplier = db.relationship("Supplier", foreign_keys=[supplier_id], lazy="joined")
    approver = db.relationship("User", foreign_keys=[approved_by], lazy="joined")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "product_id": self.product_id,
            "product_name": self.product.name if self.product else "",
            "product_sku": self.product.sku if self.product else "",
            "unit": self.product.unit if self.product else "units",
            "supplier_id": self.supplier_id,
            "supplier_name": self.supplier.name if self.supplier else "Unassigned Supplier",
            "lead_time_days": self.supplier.lead_time_days if self.supplier else 3,
            "current_stock": self.current_stock,
            "avg_daily_demand": round(self.avg_daily_demand, 2),
            "days_remaining": round(self.days_remaining, 1) if self.days_remaining is not None else None,
            "risk_level": self.risk_level,
            "recommended_qty": self.recommended_qty,
            "order_by_date": self.order_by_date.isoformat() if self.order_by_date else None,
            "expected_shortage_date": self.expected_shortage_date.isoformat() if self.expected_shortage_date else None,
            "forecast_confidence": self.forecast_confidence,
            "explanation": self.explanation,
            "status": self.status,
            "approved_by": self.approver.username if self.approver else None,
            "approved_at": f"{self.approved_at.isoformat()}Z" if self.approved_at else None,
            "created_at": f"{self.created_at.isoformat()}Z",
            "updated_at": f"{self.updated_at.isoformat()}Z",
        }
