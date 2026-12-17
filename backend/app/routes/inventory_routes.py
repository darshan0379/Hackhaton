"""Inventory management, statistical shortage forecasting, restock approvals, and AI assistant API."""

from flask import Blueprint, g, jsonify, request

from app.extensions import db, socketio
from app.models.restock_recommendation import RestockRecommendation
from app.services.assistant_service import (
    answer_inventory_question,
    decide_recommendation,
    generate_inventory_briefing,
)
from app.services.inventory_service import (
    create_product_with_inventory,
    create_supplier,
    delete_product,
    emit_low_stock_if_needed,
    get_inventory_dashboard_summary,
    get_product_history_and_trends,
    list_suppliers,
    record_demand_entry,
    record_stock_transaction,
)
from app.services.shipment_service import DatabaseError, NotFoundError, create_shipment
from app.utils.decorators import admin_required
from app.utils.validators import ValidationError

inventory_bp = Blueprint("inventory", __name__, url_prefix="/api/inventory")


@inventory_bp.get("/dashboard")
def inventory_dashboard():
    """Return KPI stats, product forecasts, chart series, and restock recommendations."""
    try:
        summary = get_inventory_dashboard_summary()
        return jsonify(summary), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.get("/suppliers")
def get_suppliers():
    """List suppliers with lead times."""
    try:
        return jsonify({"suppliers": list_suppliers()}), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/suppliers")
@admin_required
def add_supplier():
    """Create a supplier record (Admin only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400
    try:
        supplier = create_supplier(payload)
        return jsonify({"supplier": supplier}), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/products")
@admin_required
def add_product():
    """Add an inventory product with initial stock and thresholds (Admin only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400
    try:
        created = create_product_with_inventory(payload, user_id=g.current_user.id)
        socketio.emit("inventory_updated", {"product_id": created["product"]["id"]})
        alert = emit_low_stock_if_needed(created["forecast"])
        if alert:
            created["low_stock_alert"] = alert
        return jsonify(created), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.delete("/products/<int:product_id>")
@admin_required
def remove_product(product_id: int):
    """Delete an inventory product and its stock/forecast records (Admin only)."""
    try:
        deleted = delete_product(product_id)
        socketio.emit("inventory_updated", {"deleted_product_id": product_id})
        return jsonify({"deleted": deleted, "message": f"Product '{deleted['name']}' deleted."}), 200
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.get("/products/<int:product_id>/history")
def product_history(product_id: int):
    """Fetch inventory transactions, demand history, and stock-level trends for a product."""
    try:
        data = get_product_history_and_trends(product_id)
        return jsonify(data), 200
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/products/<int:product_id>/transactions")
@admin_required
def add_stock_transaction(product_id: int):
    """Record incoming, outgoing, or adjustment stock movement (Admin only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400
    try:
        result = record_stock_transaction(product_id, payload, user_id=g.current_user.id)
        socketio.emit("inventory_updated", {"product_id": product_id})
        alert = emit_low_stock_if_needed(result["forecast"])
        if alert:
            result["low_stock_alert"] = alert
        return jsonify(result), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/products/<int:product_id>/demand")
@admin_required
def add_demand_history(product_id: int):
    """Record daily or weekly product demand and recalculate shortage forecast (Admin only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400
    try:
        result = record_demand_entry(product_id, payload)
        socketio.emit("inventory_updated", {"product_id": product_id})
        alert = emit_low_stock_if_needed(result["forecast"])
        if alert:
            result["low_stock_alert"] = alert
        return jsonify(result), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/recommendations/<int:rec_id>/approve")
@admin_required
def approve_recommendation(rec_id: int):
    """Explicitly approve a restock recommendation (Admin approval required)."""
    try:
        rec = decide_recommendation(rec_id, "approve", user_id=g.current_user.id)
        socketio.emit("inventory_updated", {"recommendation_id": rec_id})
        return jsonify({"recommendation": rec, "message": "Restock recommendation approved."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/recommendations/<int:rec_id>/dismiss")
@admin_required
def dismiss_recommendation(rec_id: int):
    """Dismiss a restock recommendation (Admin only)."""
    try:
        rec = decide_recommendation(rec_id, "dismiss", user_id=g.current_user.id)
        socketio.emit("inventory_updated", {"recommendation_id": rec_id})
        return jsonify({"recommendation": rec, "message": "Restock recommendation dismissed."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/recommendations/<int:rec_id>/create-shipment")
@admin_required
def create_shipment_from_recommendation(rec_id: int):
    """Create a Checkpoint 1 incoming restock shipment from an Admin-approved recommendation."""
    rec = db.session.get(RestockRecommendation, rec_id)
    if not rec:
        return jsonify({"error": f"Recommendation #{rec_id} not found."}), 404
    if rec.status != "approved":
        return jsonify({"error": "Recommendation must be explicitly approved by an Administrator first."}), 400
    if rec.recommended_qty <= 0:
        return jsonify({"error": "Recommended reorder quantity must be positive."}), 400

    body = request.get_json(silent=True) or {}
    origin = (body.get("origin") or (rec.supplier.name if rec.supplier else "Supplier Hub")).strip()
    destination = (body.get("destination") or "Scranton, PA Warehouse").strip()
    raw_driver_id = body.get("driver_id")
    driver_id = int(raw_driver_id) if raw_driver_id not in (None, "") else None
    raw_qty = body.get("quantity")
    try:
        quantity = int(raw_qty) if raw_qty not in (None, "") else rec.recommended_qty
        if quantity <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "Quantity must be a positive whole number."}), 400
    notes = (body.get("notes") or f"Approved restock order from Recommendation #{rec.id}.").strip()

    try:
        shipment = create_shipment(
            {
                "customer_name": "Dunder Mifflin Warehouse (Approved Restock)",
                "origin": origin,
                "destination": destination,
                "product_name": rec.product.name,
                "quantity": quantity,
                "product_id": rec.product_id,
                "shipment_type": "incoming",
                "driver_id": driver_id,
                "notes": notes,
            },
            user_id=g.current_user.id,
        )
        rec.status = "ordered"
        db.session.commit()
        socketio.emit("inventory_updated", {"recommendation_id": rec.id})
        return jsonify({
            "shipment": shipment,
            "recommendation": rec.to_dict(),
            "message": f"Incoming restock shipment {shipment['tracking_id']} created.",
        }), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.get("/assistant/summary")
def assistant_summary():
    """Return Agentic AI executive briefing of at-risk products and pending approvals."""
    try:
        return jsonify(generate_inventory_briefing()), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@inventory_bp.post("/assistant/ask")
def assistant_ask():
    """Answer natural-language inventory, shortage, and reorder questions."""
    payload = request.get_json(silent=True) or {}
    try:
        response = answer_inventory_question(payload.get("question", ""))
        return jsonify(response), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message}), 400
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503
