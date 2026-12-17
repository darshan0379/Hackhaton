"""Driver assignment lifecycle, accept/reject handling, status transition checks, and admin fleet state."""

import logging

from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db, socketio
from app.models.driver import Driver
from app.models.driver_assignment import DriverAssignment
from app.models.shipment import Shipment
from app.models.shipment_update import ShipmentUpdate
from app.models.user import utc_now
from app.services.gps_service import ForbiddenError
from app.services.routing_service import fetch_osrm_route
from app.services.shipment_service import DatabaseError, NotFoundError, compute_dashboard_stats
from app.utils.validators import ValidationError, validate_tracking_id

logger = logging.getLogger(__name__)

# Validated delivery workflow transitions for drivers
ALLOWED_DRIVER_TRANSITIONS: dict[str, set[str]] = {
    "Driver Accepted": {
        "Driver Reached Pickup Location",
        "Package Picked Up",
        "Picked Up",
        "Delivery Started",
        "In Transit",
        "Out for Delivery",
        "Delayed",
        "Cancelled",
    },
    "Driver Reached Pickup Location": {
        "Package Picked Up",
        "Picked Up",
        "Delivery Started",
        "In Transit",
        "Delayed",
        "Cancelled",
    },
    "Package Picked Up": {
        "Delivery Started",
        "In Transit",
        "Out for Delivery",
        "Delivered",
        "Delayed",
        "Cancelled",
    },
    "Picked Up": {
        "Delivery Started",
        "In Transit",
        "Out for Delivery",
        "Delivered",
        "Delayed",
        "Cancelled",
    },
    "Delivery Started": {
        "In Transit",
        "Out for Delivery",
        "Delivered",
        "Delayed",
        "Cancelled",
    },
    "In Transit": {
        "Out for Delivery",
        "Delivered",
        "Delayed",
        "Cancelled",
    },
    "Out for Delivery": {
        "Delivered",
        "Delayed",
        "Cancelled",
    },
    "Delayed": {
        "Driver Reached Pickup Location",
        "Package Picked Up",
        "Picked Up",
        "Delivery Started",
        "In Transit",
        "Out for Delivery",
        "Delivered",
        "Cancelled",
    },
    # Legacy/direct creation compatibility
    "Created": {
        "Picked Up",
        "Package Picked Up",
        "Delivery Started",
        "In Transit",
        "Out for Delivery",
        "Delivered",
        "Delayed",
        "Cancelled",
    },
}


def validate_driver_status_transition(current_status: str, next_status: str) -> None:
    """Enforce allowed delivery workflow transitions for drivers."""
    if current_status == next_status:
        return
    if current_status == "Awaiting Driver Acceptance":
        raise ValidationError(
            "Driver must accept the assignment before updating delivery status.",
            {"status": "Assignment is still awaiting driver acceptance."},
        )
    if current_status in ("Delivered", "Cancelled", "Rejected"):
        raise ValidationError(
            f"Cannot change status after shipment is {current_status}.",
            {"status": f"Shipment is already {current_status}."},
        )
    allowed = ALLOWED_DRIVER_TRANSITIONS.get(current_status, set())
    if next_status not in allowed:
        raise ValidationError(
            f"Invalid status transition from '{current_status}' to '{next_status}'.",
            {"status": f"Allowed next statuses: {', '.join(sorted(allowed))}."},
        )


def _emit_assignment_events(event_name: str, payload: dict, driver_id: int | None = None, tracking_id: str | None = None) -> None:
    """Emit assignment and workflow events strictly to authorized admin, driver, and tracking rooms."""
    try:
        socketio.emit(event_name, payload, to="admins")
        if event_name in ("driver_accepted", "driver_rejected", "delivery_status_updated", "shipment_delivered") and tracking_id:
            socketio.emit(event_name, payload, to=f"shipment:{tracking_id}")
        if event_name == "shipment_assigned" and driver_id:
            socketio.emit("driver_assignment_received", payload, to=f"driver:{driver_id}")
        socketio.emit("stats_updated", compute_dashboard_stats())
    except Exception:
        logger.exception("Failed emitting assignment SocketIO event=%s", event_name)


def assign_driver_to_shipment(tracking_id: str, driver_id: int, admin_user_id: int | None = None) -> dict:
    """Assign or reassign a shipment to a specific driver and notify both Admin and Driver."""
    normalized_id = validate_tracking_id(tracking_id)
    now = utc_now()

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        if shipment.current_status in ("Delivered", "Cancelled"):
            raise ValidationError(f"Cannot assign a driver to a {shipment.current_status} shipment.")

        if shipment.assignment_status == "Driver Accepted" and shipment.driver_id and shipment.driver_id != driver_id:
            raise ValidationError(
                "Shipment has already been accepted by another driver and cannot be reassigned while active."
            )

        driver = db.session.get(Driver, driver_id)
        if not driver or not driver.is_active:
            raise NotFoundError("Selected driver not found or inactive.")

        # Mark any previous active assignment as Reassigned
        previous_active = DriverAssignment.query.filter_by(shipment_id=shipment.id, is_active=True).all()
        for prev in previous_active:
            prev.status = "Reassigned"
            prev.is_active = False

        assignment = DriverAssignment(
            shipment_id=shipment.id,
            driver_id=driver.id,
            assigned_by=admin_user_id,
            status="Awaiting Driver Acceptance",
            assigned_at=now,
            is_active=True,
        )
        db.session.add(assignment)

        shipment.driver_id = driver.id
        shipment.assignment_status = "Awaiting Driver Acceptance"
        shipment.current_status = "Awaiting Driver Acceptance"
        shipment.accepted_at = None
        shipment.rejected_at = None
        shipment.rejection_reason = None
        shipment.updated_at = now

        db.session.add(
            ShipmentUpdate(
                shipment_id=shipment.id,
                status="Driver Assigned",
                location=shipment.current_location,
                notes=f"Assigned to driver {driver.full_name} ({driver.vehicle_number}).",
                updated_by=admin_user_id,
                updated_at=now,
            )
        )
        db.session.add(
            ShipmentUpdate(
                shipment_id=shipment.id,
                status="Awaiting Driver Acceptance",
                location=shipment.current_location,
                notes=f"Waiting for {driver.full_name} to accept or reject delivery.",
                updated_by=admin_user_id,
                updated_at=now,
            )
        )

        db.session.commit()
        db.session.refresh(shipment)
        db.session.refresh(assignment)
    except (NotFoundError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error assigning driver to %s", normalized_id)
        raise DatabaseError("Unable to assign driver.") from exc

    shipment_dict = shipment.to_dict(include_history=True)
    assignment_dict = assignment.to_dict()
    event_payload = {"shipment": shipment_dict, "assignment": assignment_dict}
    _emit_assignment_events(
        "shipment_assigned",
        event_payload,
        driver_id=driver.id,
        tracking_id=shipment.tracking_id,
    )
    _emit_assignment_events("delivery_status_updated", event_payload, tracking_id=shipment.tracking_id)
    return event_payload


def accept_driver_assignment(tracking_id: str, driver: Driver | None) -> dict:
    """Allow only the currently assigned driver to accept an assignment once."""
    normalized_id = validate_tracking_id(tracking_id)
    if not driver:
        raise ForbiddenError("A valid driver profile is required to accept deliveries.")
    now = utc_now()

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        assignment = DriverAssignment.query.filter_by(shipment_id=shipment.id, is_active=True).first()
        if shipment.driver_id != driver.id or (assignment and assignment.driver_id != driver.id):
            raise ForbiddenError("Only the currently assigned driver can accept this shipment.")

        if shipment.assignment_status == "Driver Accepted":
            raise ValidationError("This shipment has already been accepted.")
        if shipment.current_status in ("Delivered", "Cancelled", "Rejected"):
            raise ValidationError(f"Cannot accept a shipment with status '{shipment.current_status}'.")

        if assignment:
            assignment.status = "Driver Accepted"
            assignment.accepted_at = now
        else:
            assignment = DriverAssignment(
                shipment_id=shipment.id,
                driver_id=driver.id,
                status="Driver Accepted",
                assigned_at=now,
                accepted_at=now,
                is_active=True,
            )
            db.session.add(assignment)

        shipment.assignment_status = "Driver Accepted"
        shipment.current_status = "Driver Accepted"
        shipment.accepted_at = now
        shipment.updated_at = now
        driver.availability_status = "on_delivery"

        db.session.add(
            ShipmentUpdate(
                shipment_id=shipment.id,
                status="Driver Accepted",
                location=shipment.current_location,
                notes=f"Driver {driver.full_name} ({driver.vehicle_number}) accepted the delivery.",
                updated_by=driver.user_id,
                updated_at=now,
            )
        )
        db.session.commit()
        db.session.refresh(shipment)
        db.session.refresh(assignment)
    except (NotFoundError, ForbiddenError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error accepting assignment for %s", normalized_id)
        raise DatabaseError("Unable to accept delivery assignment.") from exc

    payload = {"shipment": shipment.to_dict(include_history=True), "assignment": assignment.to_dict()}
    _emit_assignment_events("driver_accepted", payload, tracking_id=shipment.tracking_id)
    _emit_assignment_events("delivery_status_updated", payload, tracking_id=shipment.tracking_id)
    return payload


def reject_driver_assignment(tracking_id: str, driver: Driver | None, reason: str = "") -> dict:
    """Allow the assigned driver to reject a pending assignment and notify Admin for reassignment."""
    normalized_id = validate_tracking_id(tracking_id)
    if not driver:
        raise ForbiddenError("A valid driver profile is required to reject deliveries.")

    clean_reason = (reason or "").strip()[:500]
    now = utc_now()

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        assignment = DriverAssignment.query.filter_by(shipment_id=shipment.id, is_active=True).first()
        if shipment.driver_id != driver.id or (assignment and assignment.driver_id != driver.id):
            raise ForbiddenError("Only the currently assigned driver can reject this shipment.")

        if shipment.assignment_status == "Driver Accepted":
            raise ValidationError("Cannot reject an assignment after accepting it.")

        if assignment:
            assignment.status = "Rejected"
            assignment.rejected_at = now
            assignment.rejection_reason = clean_reason
            assignment.is_active = False

        shipment.assignment_status = "Rejected"
        shipment.current_status = "Rejected"
        shipment.rejected_at = now
        shipment.rejection_reason = clean_reason
        shipment.driver_id = None
        shipment.tracking_active = False
        shipment.updated_at = now

        note_text = (
            f"Driver {driver.full_name} rejected delivery: {clean_reason}"
            if clean_reason
            else f"Driver {driver.full_name} rejected delivery."
        )
        db.session.add(
            ShipmentUpdate(
                shipment_id=shipment.id,
                status="Rejected",
                location=shipment.current_location,
                notes=note_text,
                updated_by=driver.user_id,
                updated_at=now,
            )
        )
        db.session.commit()
        db.session.refresh(shipment)
    except (NotFoundError, ForbiddenError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error rejecting assignment for %s", normalized_id)
        raise DatabaseError("Unable to reject delivery assignment.") from exc

    payload = {
        "shipment": shipment.to_dict(include_history=True),
        "assignment": assignment.to_dict() if assignment else None,
        "rejected_by": driver.to_dict(),
        "reason": clean_reason,
    }
    _emit_assignment_events("driver_rejected", payload, tracking_id=shipment.tracking_id)
    _emit_assignment_events("delivery_status_updated", payload, tracking_id=shipment.tracking_id)
    return payload


def get_admin_fleet_overview() -> dict:
    """Return active deliveries, driver positions, and planned routes for the Admin Live Map."""
    try:
        drivers = Driver.query.filter_by(is_active=True).order_by(Driver.full_name.asc()).all()
        shipments = (
            Shipment.query.filter(Shipment.current_status.notin_(("Delivered", "Cancelled")))
            .order_by(Shipment.updated_at.desc())
            .all()
        )
        active_deliveries = []
        for s in shipments:
            s_dict = s.to_dict(include_history=False, include_access_code=True)
            route = fetch_osrm_route(s.origin_lat, s.origin_lng, s.dest_lat, s.dest_lng)
            s_dict["route_coordinates"] = route["coordinates"]
            active_deliveries.append(s_dict)

        return {
            "drivers": [d.to_dict() for d in drivers],
            "active_deliveries": active_deliveries,
        }
    except SQLAlchemyError as exc:
        logger.exception("Database error fetching admin fleet overview.")
        raise DatabaseError("Unable to load admin fleet overview.") from exc
