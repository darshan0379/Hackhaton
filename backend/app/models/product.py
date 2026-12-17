"""Product catalog model for Dunder Mifflin paper inventory."""

from app.extensions import db
from app.models.user import utc_now


class Product(db.Model):
    """Represents an inventory product tracked in the warehouse."""

    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    sku = db.Column(db.String(40), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False, unique=True)
    category = db.Column(db.String(80), nullable=False, index=True)
    unit = db.Column(db.String(40), nullable=False, default="packs")
    supplier_id = db.Column(
        db.Integer,
        db.ForeignKey("suppliers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    supplier = db.relationship("Supplier", back_populates="products", lazy="joined")
    inventory = db.relationship(
        "Inventory",
        back_populates="product",
        uselist=False,
        cascade="all, delete-orphan",
    )
    transactions = db.relationship(
        "InventoryTransaction",
        back_populates="product",
        order_by="InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc()",
        cascade="all, delete-orphan",
    )
    demand_records = db.relationship(
        "DemandHistory",
        back_populates="product",
        order_by="DemandHistory.recorded_date.asc(), DemandHistory.id.asc()",
        cascade="all, delete-orphan",
    )
    recommendations = db.relationship(
        "RestockRecommendation",
        back_populates="product",
        order_by="RestockRecommendation.created_at.desc(), RestockRecommendation.id.desc()",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sku": self.sku,
            "name": self.name,
            "category": self.category,
            "unit": self.unit,
            "supplier_id": self.supplier_id,
            "supplier": self.supplier.to_dict() if self.supplier else None,
            "created_at": f"{self.created_at.isoformat()}Z",
        }
