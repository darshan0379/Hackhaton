"""Inventory management, statistical shortage forecasting, restock approvals, and AI assistant API."""

from flask import Blueprint, g, jsonify, request

from app.extensions import socketio
from app.services.assistant_service import (
    answer_inventory_question,
    decide_recommendation,
    generate_inventory_briefing,
)
from app.services.inventory_service import (
    create_product_with_inventory,
    create_supplier,
    get_inventory_dashboard_summary,
    get_product_history_and_trends,
    list_suppliers,
    record_demand_entry,
    record_stock_transaction,
)
from app.services.shipment_service import DatabaseError, NotFoundError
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
        return jsonify(created), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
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
