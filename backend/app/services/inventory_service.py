"""Inventory management, stock movements, demand history, and Checkpoint 1 delivery sync."""

import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db, socketio
from app.models.demand_history import DemandHistory
from app.models.inventory import Inventory
from app.models.inventory_transaction import InventoryTransaction
from app.models.product import Product
from app.models.restock_recommendation import RestockRecommendation
from app.models.supplier import Supplier
from app.models.user import utc_now
from app.services.forecasting_service import calculate_forecast, sync_restock_recommendation
from app.services.shipment_service import DatabaseError, NotFoundError
from app.utils.validators import (
    ValidationError,
    validate_demand_entry,
    validate_product_create,
    validate_stock_transaction,
)

logger = logging.getLogger(__name__)


def build_low_stock_alert(forecast: dict) -> dict | None:
    """Return a structured low-stock alert payload when stock is at or below risk thresholds."""
    if not forecast:
        return None
    is_low = (
        forecast["current_stock"] <= forecast["minimum_threshold"]
        or forecast["current_stock"] <= forecast["safety_stock"]
        or forecast["risk_level"] in ("High", "Medium")
    )
    if not is_low:
        return None
    return {
        "product_id": forecast["product_id"],
        "product_name": forecast["product_name"],
        "sku": forecast["sku"],
        "available_stock": forecast["current_stock"],
        "minimum_threshold": forecast["minimum_threshold"],
        "safety_stock": forecast["safety_stock"],
        "unit": forecast["unit"],
        "risk_level": forecast["risk_level"],
        "days_remaining": forecast["days_remaining"],
        "recommended_qty": forecast["recommended_qty"],
        "message": (
            f"Low Stock ({forecast['risk_level']} Risk): {forecast['product_name']} has "
            f"{forecast['current_stock']} {forecast['unit']} (min: {forecast['minimum_threshold']})."
        ),
    }


def emit_low_stock_if_needed(forecast: dict) -> dict | None:
    """Emit a real-time Socket.IO low_stock_alert event if product stock is low."""
    alert = build_low_stock_alert(forecast)
    if alert:
        try:
            socketio.emit("low_stock_alert", alert)
        except Exception:
            logger.exception("Failed emitting low_stock_alert for product_id=%s", forecast.get("product_id"))
    return alert


def _generate_sku(name: str) -> str:
    prefix = "".join(ch for ch in name.upper() if ch.isalnum())[:4] or "ITEM"
    suffix = secrets.token_hex(2).upper()
    return f"DM-{prefix}-{suffix}"


def list_suppliers() -> list[dict]:
    try:
        suppliers = Supplier.query.order_by(Supplier.name.asc()).all()
        return [s.to_dict() for s in suppliers]
    except SQLAlchemyError as exc:
        logger.exception("Failed to list suppliers.")
        raise DatabaseError("Unable to retrieve suppliers.") from exc


def create_supplier(payload: dict | None) -> dict:
    if not isinstance(payload, dict) or not str(payload.get("name", "")).strip():
        raise ValidationError("Supplier name is required.", {"name": "Supplier name is required."})

    try:
        lead_time = int(payload.get("lead_time_days", 3))
        if lead_time < 0 or lead_time > 365:
            raise ValidationError("Lead time must be between 0 and 365 days.")
    except (TypeError, ValueError) as exc:
        raise ValidationError("Lead time must be a whole number of days.") from exc

    supplier = Supplier(
        name=str(payload["name"]).strip(),
        contact_name=str(payload.get("contact_name", "")).strip() or None,
        email=str(payload.get("email", "")).strip() or None,
        phone=str(payload.get("phone", "")).strip() or None,
        lead_time_days=lead_time,
    )
    try:
        db.session.add(supplier)
        db.session.commit()
        return supplier.to_dict()
    except IntegrityError as exc:
        db.session.rollback()
        raise ValidationError("A supplier with that name already exists.") from exc
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Failed creating supplier.")
        raise DatabaseError("Unable to save supplier.") from exc


def create_product_with_inventory(payload: dict | None, user_id: int | None = None) -> dict:
    """Create a product, its initial Inventory row, initial stock transaction, and forecast."""
    data = validate_product_create(payload)
    sku = data["sku"] or _generate_sku(data["name"])

    try:
        if data["supplier_id"] is not None:
            supplier = db.session.get(Supplier, data["supplier_id"])
            if not supplier:
                raise ValidationError("Selected supplier not found.", {"supplier_id": "Invalid supplier."})

        product = Product(
            sku=sku,
            name=data["name"],
            category=data["category"],
            unit=data["unit"],
            supplier_id=data["supplier_id"],
        )
        db.session.add(product)
        db.session.flush()

        inventory = Inventory(
            product_id=product.id,
            available_stock=data["available_stock"],
            minimum_threshold=data["minimum_threshold"],
            safety_stock=data["safety_stock"],
            daily_demand_target=data["daily_demand_target"],
            weekly_demand_target=data["weekly_demand_target"],
        )
        db.session.add(inventory)

        if data["available_stock"] > 0:
            db.session.add(
                InventoryTransaction(
                    product_id=product.id,
                    transaction_type="incoming",
                    quantity=data["available_stock"],
                    balance_after=data["available_stock"],
                    notes="Initial warehouse stock recorded.",
                    created_by=user_id,
                )
            )

        db.session.flush()
        db.session.refresh(product)
        forecast, _ = sync_restock_recommendation(product)
        db.session.commit()
    except ValidationError:
        db.session.rollback()
        raise
    except IntegrityError as exc:
        db.session.rollback()
        raise ValidationError("Product with that name or SKU already exists.") from exc
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error creating product.")
        raise DatabaseError("Unable to create product.") from exc

    return {
        "product": product.to_dict(),
        "inventory": product.inventory.to_dict(),
        "forecast": forecast,
    }


def record_stock_transaction(
    product_id: int,
    payload: dict | None,
    user_id: int | None = None,
    shipment_id: int | None = None,
) -> dict:
    """Record incoming, outgoing, or adjustment stock movement and update forecasts."""
    data = validate_stock_transaction(payload)

    try:
        product = db.session.get(Product, product_id)
        if not product or not product.inventory:
            raise NotFoundError(f"Product #{product_id} not found.")

        inv = product.inventory
        current = inv.available_stock
        qty = data["quantity"]
        tx_type = data["transaction_type"]

        if tx_type == "incoming":
            new_balance = current + qty
        elif tx_type in ("outgoing", "damaged"):
            if qty > current:
                raise ValidationError(
                    f"Insufficient stock: available {current} {product.unit}, requested removal {qty}.",
                    {"quantity": "Removal quantity exceeds available stock."},
                )
            new_balance = current - qty
        else:
            new_balance = qty

        inv.available_stock = new_balance
        inv.updated_at = utc_now()

        tx = InventoryTransaction(
            product_id=product.id,
            transaction_type=tx_type,
            quantity=qty,
            balance_after=new_balance,
            shipment_id=shipment_id,
            notes=data["notes"] or f"{tx_type.title()} stock movement recorded.",
            created_by=user_id,
        )
        db.session.add(tx)

        if tx_type == "outgoing" and data["record_demand"]:
            db.session.add(
                DemandHistory(
                    product_id=product.id,
                    recorded_date=datetime.now(timezone.utc).date(),
                    quantity_consumed=float(qty),
                    period_type="daily",
                    is_simulated=False,
                    notes=data["notes"] or "Recorded from outgoing stock consumption.",
                )
            )

        db.session.flush()
        db.session.refresh(product)
        forecast, _ = sync_restock_recommendation(product)
        db.session.commit()
    except (NotFoundError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error recording stock transaction for product_id=%s", product_id)
        raise DatabaseError("Unable to record inventory transaction.") from exc

    return {
        "transaction": tx.to_dict(),
        "inventory": inv.to_dict(),
        "forecast": forecast,
    }


def delete_product(product_id: int) -> dict:
    """Delete an inventory product and its inventory/transactions/recommendations."""
    try:
        product = db.session.get(Product, product_id)
        if not product:
            raise NotFoundError(f"Product #{product_id} not found.")
        deleted_info = {"id": product.id, "name": product.name, "sku": product.sku}
        # Detach any historical shipments before deleting product so shipments stay preserved
        from app.models.shipment import Shipment

        Shipment.query.filter_by(product_id=product.id).update({"product_id": None})
        db.session.delete(product)
        db.session.commit()
        logger.info("Deleted inventory product %s (%s)", deleted_info["name"], deleted_info["sku"])
        return deleted_info
    except NotFoundError:
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error deleting product_id=%s", product_id)
        raise DatabaseError("Unable to delete product.") from exc


def record_demand_entry(product_id: int, payload: dict | None) -> dict:
    """Record a daily or weekly demand observation and recalculate predictions."""
    data = validate_demand_entry(payload)
    try:
        product = db.session.get(Product, product_id)
        if not product or not product.inventory:
            raise NotFoundError(f"Product #{product_id} not found.")

        entry = DemandHistory(
            product_id=product.id,
            recorded_date=data["recorded_date"],
            quantity_consumed=data["quantity_consumed"],
            period_type=data["period_type"],
            is_simulated=data["is_simulated"],
            notes=data["notes"],
        )
        db.session.add(entry)
        db.session.flush()
        db.session.refresh(product)
        forecast, _ = sync_restock_recommendation(product)
        db.session.commit()
    except (NotFoundError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Failed recording demand entry for product_id=%s", product_id)
        raise DatabaseError("Unable to record demand history.") from exc

    return {
        "demand": entry.to_dict(),
        "forecast": forecast,
    }


def sync_outgoing_shipment_to_inventory(shipment, user_id: int | None = None) -> dict | None:
    """Deduct stock once when an outgoing shipment linked to an inventory product is created/dispatched."""
    if (
        not shipment
        or shipment.product_id is None
        or shipment.shipment_type != "outgoing"
        or shipment.inventory_synced
    ):
        return None

    product = db.session.get(Product, shipment.product_id)
    if not product or not product.inventory:
        return None

    inv = product.inventory
    if shipment.quantity > inv.available_stock:
        raise ValidationError(
            f"Insufficient stock for {product.name}: available {inv.available_stock} {product.unit}, "
            f"requested {shipment.quantity} {product.unit}.",
            {"quantity": "Requested shipment quantity exceeds available inventory stock."},
        )

    inv.available_stock -= shipment.quantity
    inv.updated_at = utc_now()
    shipment.inventory_synced = True

    tx = InventoryTransaction(
        product_id=product.id,
        transaction_type="outgoing",
        quantity=shipment.quantity,
        balance_after=inv.available_stock,
        shipment_id=shipment.id,
        notes=f"Dispatched via outgoing shipment {shipment.tracking_id}.",
        created_by=user_id,
    )
    db.session.add(tx)
    db.session.add(
        DemandHistory(
            product_id=product.id,
            recorded_date=datetime.now(timezone.utc).date(),
            quantity_consumed=float(shipment.quantity),
            period_type="daily",
            is_simulated=False,
            notes=f"Recorded from outgoing shipment {shipment.tracking_id}.",
        )
    )
    db.session.flush()
    db.session.refresh(product)
    forecast, _ = sync_restock_recommendation(product)
    logger.info(
        "Synced outgoing shipment %s (-%s %s) from product %s",
        shipment.tracking_id,
        shipment.quantity,
        product.unit,
        product.name,
    )
    return {"transaction": tx.to_dict(), "forecast": forecast}


def sync_delivered_shipment_to_inventory(shipment, user_id: int | None = None) -> dict | None:
    """Automatically add stock when an incoming linked shipment is marked Delivered."""
    if (
        not shipment
        or shipment.product_id is None
        or shipment.shipment_type != "incoming"
        or shipment.inventory_synced
    ):
        return None

    product = db.session.get(Product, shipment.product_id)
    if not product or not product.inventory:
        return None

    inv = product.inventory
    inv.available_stock += shipment.quantity
    inv.updated_at = utc_now()
    shipment.inventory_synced = True

    tx = InventoryTransaction(
        product_id=product.id,
        transaction_type="incoming",
        quantity=shipment.quantity,
        balance_after=inv.available_stock,
        shipment_id=shipment.id,
        notes=f"Auto-restocked from delivered incoming shipment {shipment.tracking_id}.",
        created_by=user_id,
    )
    db.session.add(tx)
    db.session.flush()
    db.session.refresh(product)
    forecast, _ = sync_restock_recommendation(product)
    logger.info(
        "Synced delivered shipment %s (+%s %s) to product %s",
        shipment.tracking_id,
        shipment.quantity,
        product.unit,
        product.name,
    )
    return {"transaction": tx.to_dict(), "forecast": forecast}


def get_product_history_and_trends(product_id: int) -> dict:
    """Return full transaction history, demand history, and stock-level trend series for charts."""
    try:
        product = db.session.get(Product, product_id)
        if not product or not product.inventory:
            raise NotFoundError(f"Product #{product_id} not found.")

        forecast = calculate_forecast(product)
        transactions = [t.to_dict() for t in product.transactions[:40]]
        demand_records = [d.to_dict() for d in product.demand_records[-30:]]

        # Build chronological stock trend from transactions, plus projected depletion curve
        tx_chrono = list(reversed(product.transactions[-20:]))
        stock_trend = [
            {
                "label": t.created_at.strftime("%b %d %H:%M"),
                "stock": t.balance_after,
                "type": t.transaction_type,
                "is_projected": False,
            }
            for t in tx_chrono
        ]
        if not stock_trend:
            stock_trend = [
                {
                    "label": "Current",
                    "stock": product.inventory.available_stock,
                    "type": "snapshot",
                    "is_projected": False,
                }
            ]

        if forecast["avg_daily_demand"] > 0:
            horizon = min(14, max(5, int((forecast["days_remaining"] or 7) + 2)))
            cur = float(product.inventory.available_stock)
            today_d = datetime.now(timezone.utc).date()
            for day_offset in range(1, horizon + 1):
                cur = max(0.0, cur - forecast["avg_daily_demand"])
                proj_date = today_d + timedelta(days=day_offset)
                stock_trend.append(
                    {
                        "label": f"{proj_date.strftime('%b %d')} (Proj)",
                        "stock": round(cur, 1),
                        "type": "projected",
                        "is_projected": True,
                    }
                )
                if cur <= 0:
                    break

        return {
            "product": product.to_dict(),
            "inventory": product.inventory.to_dict(),
            "forecast": forecast,
            "transactions": transactions,
            "demand_history": demand_records,
            "stock_trend": stock_trend,
        }
    except NotFoundError:
        raise
    except SQLAlchemyError as exc:
        logger.exception("Database error loading product history for product_id=%s", product_id)
        raise DatabaseError("Unable to retrieve product inventory history.") from exc


def get_inventory_dashboard_summary() -> dict:
    """Return aggregate KPIs, per-product predictions, chart data, and recommendations."""
    try:
        products = Product.query.order_by(Product.name.asc()).all()
        items = []
        high_risk = 0
        medium_risk = 0
        restock_needed = 0

        for product in products:
            if not product.inventory:
                continue
            forecast = calculate_forecast(product)
            if forecast["risk_level"] == "High":
                high_risk += 1
            elif forecast["risk_level"] == "Medium":
                medium_risk += 1
            if forecast["needs_restock"]:
                restock_needed += 1

            items.append({
                "product": product.to_dict(),
                "inventory": product.inventory.to_dict(),
                "forecast": forecast,
            })

        recommendations = (
            RestockRecommendation.query.order_by(
                RestockRecommendation.status.asc(),
                RestockRecommendation.created_at.desc(),
            )
            .limit(50)
            .all()
        )
        pending_count = sum(1 for r in recommendations if r.status == "pending")

        return {
            "stats": {
                "total_products": len(items),
                "at_risk": high_risk + medium_risk,
                "high_risk": high_risk,
                "medium_risk": medium_risk,
                "restock_needed": restock_needed,
                "pending_approvals": pending_count,
            },
            "items": items,
            "recommendations": [r.to_dict() for r in recommendations],
        }
    except SQLAlchemyError as exc:
        logger.exception("Database error loading inventory dashboard.")
        raise DatabaseError("Unable to load inventory dashboard data.") from exc
