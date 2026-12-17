"""Shipment CRUD, tracking, history, and statistics API endpoints."""

from flask import Blueprint, g, jsonify, request

from app.models.shipment import VALID_STATUSES
from app.services.shipment_service import (
    DatabaseError,
    NotFoundError,
    compute_dashboard_stats,
    create_shipment,
    get_shipment_by_tracking_id,
    list_shipments,
    update_shipment_status,
)
from app.utils.decorators import admin_required
from app.utils.validators import ValidationError

shipment_bp = Blueprint("shipments", __name__, url_prefix="/api")


@shipment_bp.get("/stats")
def get_stats():
    """Return live dashboard counts across shipment statuses."""
    try:
        stats = compute_dashboard_stats()
        return jsonify(stats), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.get("/statuses")
def get_statuses():
    """Return the ordered list of valid shipment statuses."""
    return jsonify({"statuses": list(VALID_STATUSES)}), 200


@shipment_bp.get("/shipments")
def get_shipments():
    """List recent shipments with optional search and status filters."""
    search = request.args.get("search")
    status = request.args.get("status")
    raw_limit = request.args.get("limit", "50")
    try:
        limit = int(raw_limit)
    except ValueError:
        return jsonify({"error": "Query parameter 'limit' must be an integer."}), 400

    try:
        items = list_shipments(search=search, status=status, limit=limit)
        return jsonify({"shipments": items, "count": len(items)}), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.get("/shipments/<tracking_id>")
def get_shipment(tracking_id: str):
    """Fetch shipment details and complete status history by tracking ID."""
    try:
        shipment = get_shipment_by_tracking_id(tracking_id, include_history=True)
        return jsonify({"shipment": shipment}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.post("/shipments")
@admin_required
def create_new_shipment():
    """Create a new shipment with auto-generated tracking ID (Admin only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    try:
        shipment = create_shipment(payload, user_id=g.current_user.id)
        return jsonify({"shipment": shipment, "message": "Shipment created successfully."}), 201
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.patch("/shipments/<tracking_id>/status")
@admin_required
def update_status(tracking_id: str):
    """Append a new status and location update to a shipment (Admin only)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    try:
        shipment = update_shipment_status(tracking_id, payload, user_id=g.current_user.id)
        return jsonify({"shipment": shipment, "message": "Shipment status updated."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503
