"""Shipment CRUD, authorized customer tracking, history, and statistics API endpoints."""

from flask import Blueprint, g, jsonify, request

from app.models.driver_assignment import DriverAssignment
from app.models.shipment import VALID_STATUSES, Shipment
from app.services.assignment_service import assign_driver_to_shipment, get_admin_fleet_overview
from app.services.auth_service import AuthError, get_user_from_token
from app.services.geocoding_service import geocode_place
from app.services.gps_service import ForbiddenError, get_authorized_tracking_bundle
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


def _is_authenticated_admin() -> bool:
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        return False
    token = auth_header.split(" ", 1)[1].strip()
    try:
        get_user_from_token(token, allowed_roles=("admin", "staff"))
        return True
    except AuthError:
        return False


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


@shipment_bp.get("/geocode")
def geocode_lookup():
    """Resolve an origin or destination place name to latitude/longitude."""
    query = request.args.get("q", "").strip()
    if not query:
        return jsonify({"error": "Query parameter 'q' is required."}), 400
    coords = geocode_place(query)
    if not coords:
        return jsonify({"error": f"Could not locate '{query}'. Enter coordinates manually."}), 404
    return jsonify({"query": query, "latitude": coords[0], "longitude": coords[1]}), 200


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
        if _is_authenticated_admin():
            # Include access_code for authorized admin dispatchers so they can share it with customers
            code_map = {
                s.tracking_id: s.access_code
                for s in Shipment.query.filter(Shipment.tracking_id.in_([i["tracking_id"] for i in items])).all()
            } if items else {}
            for item in items:
                item["access_code"] = code_map.get(item["tracking_id"], "")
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


@shipment_bp.get("/track/<tracking_id>")
def track_shipment_authorized(tracking_id: str):
    """Customer live tracking endpoint returning map, route, ETA, history, and room token."""
    try:
        bundle = get_authorized_tracking_bundle(tracking_id)
        return jsonify(bundle), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.post("/shipments")
@admin_required
def create_new_shipment():
    """Create a new shipment with auto-generated tracking ID and access code (Admin only)."""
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


@shipment_bp.post("/shipments/<tracking_id>/assign")
@admin_required
def assign_shipment_driver(tracking_id: str):
    """Assign or reassign a shipment to a specific driver (Admin only)."""
    payload = request.get_json(silent=True) or {}
    raw_driver_id = payload.get("driver_id")
    try:
        driver_id = int(raw_driver_id)
        if driver_id <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"error": "A valid positive driver_id is required."}), 400

    try:
        result = assign_driver_to_shipment(tracking_id, driver_id, admin_user_id=g.current_user.id)
        return jsonify({**result, "message": "Driver assigned successfully."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.get("/shipments/<tracking_id>/assignments")
@admin_required
def get_shipment_assignments(tracking_id: str):
    """Return full assignment/acceptance/rejection history for a shipment (Admin only)."""
    try:
        shipment = Shipment.query.filter_by(tracking_id=tracking_id.strip().upper()).first()
        if not shipment:
            return jsonify({"error": f"No shipment found with tracking ID '{tracking_id}'."}), 404
        items = (
            DriverAssignment.query.filter_by(shipment_id=shipment.id)
            .order_by(DriverAssignment.assigned_at.desc(), DriverAssignment.id.desc())
            .all()
        )
        return jsonify({"assignments": [a.to_dict() for a in items]}), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@shipment_bp.get("/admin/fleet")
@admin_required
def admin_fleet_map():
    """Return all active deliveries, routes, and driver positions for Admin Live Map."""
    try:
        return jsonify(get_admin_fleet_overview()), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503
