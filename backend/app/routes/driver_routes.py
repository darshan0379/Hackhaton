"""Driver GPS telemetry, delivery lifecycle, and Demo Mode simulation endpoints."""

from flask import Blueprint, g, jsonify, request

from app.models.driver import Driver
from app.models.shipment import Shipment
from app.services.assignment_service import accept_driver_assignment, reject_driver_assignment
from app.services.gps_service import (
    ForbiddenError,
    get_demo_route_waypoints,
    list_driver_shipments,
    record_driver_location,
    start_driver_delivery,
    stop_driver_tracking,
)
from app.services.shipment_service import DatabaseError, NotFoundError, update_shipment_status
from app.utils.decorators import admin_required, driver_required
from app.utils.validators import ValidationError, validate_tracking_id

driver_bp = Blueprint("driver", __name__, url_prefix="/api")


@driver_bp.get("/drivers")
@admin_required
def list_drivers():
    """Return all active drivers for admin shipment assignment."""
    drivers = Driver.query.filter_by(is_active=True).order_by(Driver.full_name.asc()).all()
    return jsonify({"drivers": [d.to_dict() for d in drivers]}), 200


@driver_bp.get("/driver/shipments")
@driver_required
def driver_shipments():
    """List shipments assigned to the signed-in driver (or all for admins)."""
    is_admin = g.current_user.role in ("admin", "staff")
    try:
        items = list_driver_shipments(g.current_driver, is_admin=is_admin)
        return jsonify({"shipments": items, "count": len(items)}), 200
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.post("/driver/assignments/<tracking_id>/accept")
@driver_required
def accept_assignment(tracking_id: str):
    """Allow the assigned driver to accept an incoming delivery assignment."""
    try:
        result = accept_driver_assignment(tracking_id, g.current_driver)
        return jsonify({**result, "message": "Delivery accepted."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 409
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.post("/driver/assignments/<tracking_id>/reject")
@driver_required
def reject_assignment(tracking_id: str):
    """Allow the assigned driver to reject an assignment with an optional reason."""
    payload = request.get_json(silent=True) or {}
    reason = str(payload.get("reason", ""))
    try:
        result = reject_driver_assignment(tracking_id, g.current_driver, reason=reason)
        return jsonify({**result, "message": "Delivery rejected."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.post("/driver/shipments/<tracking_id>/start")
@driver_required
def start_delivery(tracking_id: str):
    """Start live GPS delivery tracking for an assigned shipment."""
    try:
        result = start_driver_delivery(tracking_id, g.current_driver)
        return jsonify(result), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.post("/driver/shipments/<tracking_id>/stop")
@driver_required
def stop_tracking(tracking_id: str):
    """Stop active GPS tracking for an assigned shipment."""
    try:
        result = stop_driver_tracking(tracking_id, g.current_driver)
        return jsonify(result), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.post("/driver/shipments/<tracking_id>/location")
@driver_required
def push_live_gps(tracking_id: str):
    """Ingest real GPS coordinates from an assigned driver's device."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    # Real GPS endpoint never allows simulated coordinates
    clean_payload = dict(payload)
    clean_payload["is_simulated"] = False

    try:
        result = record_driver_location(
            tracking_id,
            clean_payload,
            g.current_driver,
            allow_demo_admin=False,
        )
        return jsonify(result), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.patch("/driver/shipments/<tracking_id>/status")
@driver_required
def driver_update_status(tracking_id: str):
    """Allow an assigned driver to update shipment status (auto-stops GPS on Delivered)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    try:
        normalized_id = validate_tracking_id(tracking_id)
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            return jsonify({"error": f"No shipment found with tracking ID '{normalized_id}'."}), 404
        if not g.current_driver or shipment.driver_id != g.current_driver.id:
            return jsonify({"error": "You are not assigned to this shipment."}), 403

        updated = update_shipment_status(
            normalized_id,
            payload,
            user_id=g.current_user.id,
            enforce_driver_transitions=True,
        )
        return jsonify({"shipment": updated, "message": "Shipment status updated."}), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.get("/driver/shipments/<tracking_id>/route")
@driver_required
def driver_shipment_route(tracking_id: str):
    """Return planned road route, distance, duration, and turn steps for the assigned driver."""
    try:
        normalized_id = validate_tracking_id(tracking_id)
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            return jsonify({"error": f"No shipment found with tracking ID '{normalized_id}'."}), 404
        if not g.current_driver or shipment.driver_id != g.current_driver.id:
            return jsonify({"error": "You are not assigned to this shipment."}), 403
        data = get_demo_route_waypoints(normalized_id)
        return jsonify(data), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.get("/demo/shipments/<tracking_id>/route")
@driver_required
def demo_route(tracking_id: str):
    """Return road waypoints between origin and destination for DEMO MODE simulation."""
    try:
        data = get_demo_route_waypoints(tracking_id)
        return jsonify(data), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503


@driver_bp.post("/demo/shipments/<tracking_id>/location")
@driver_required
def demo_push_location(tracking_id: str):
    """Record a simulated GPS step explicitly tagged is_simulated=True (DEMO MODE)."""
    payload = request.get_json(silent=True)
    if payload is None:
        return jsonify({"error": "Request body must be valid JSON."}), 400

    sim_payload = dict(payload)
    sim_payload["is_simulated"] = True
    is_admin = g.current_user.role in ("admin", "staff")

    try:
        result = record_driver_location(
            tracking_id,
            sim_payload,
            g.current_driver,
            allow_demo_admin=True,
            is_admin=is_admin,
        )
        return jsonify(result), 200
    except ValidationError as exc:
        return jsonify({"error": exc.message, "details": exc.errors}), 400
    except NotFoundError as exc:
        return jsonify({"error": str(exc)}), 404
    except ForbiddenError as exc:
        return jsonify({"error": str(exc)}), 403
    except DatabaseError as exc:
        return jsonify({"error": str(exc)}), 503
