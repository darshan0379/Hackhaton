"""Core shipment business logic, database transactions, and real-time broadcasts."""

import logging
import secrets

from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.extensions import db, socketio
from app.models.driver import Driver
from app.models.driver_assignment import DriverAssignment
from app.models.product import Product
from app.models.shipment import (
    DEFAULT_DEST_LAT,
    DEFAULT_DEST_LNG,
    DEFAULT_ORIGIN_LAT,
    DEFAULT_ORIGIN_LNG,
    IN_TRANSIT_STATUSES,
    VALID_STATUSES,
    Shipment,
)
from app.models.shipment_update import ShipmentUpdate
from app.models.user import utc_now
from app.services.geocoding_service import geocode_place
from app.services.tracking_service import generate_unique_tracking_id
from app.utils.validators import (
    ValidationError,
    validate_shipment_create,
    validate_shipment_update,
    validate_tracking_id,
)

logger = logging.getLogger(__name__)


class NotFoundError(Exception):
    """Raised when a requested shipment cannot be found."""


class DatabaseError(Exception):
    """Raised when a database connection or transaction error occurs."""


def compute_dashboard_stats() -> dict:
    """Compute aggregate shipment metrics directly from the database."""
    try:
        rows = (
            db.session.query(Shipment.current_status, func.count(Shipment.id))
            .group_by(Shipment.current_status)
            .all()
        )
    except SQLAlchemyError as exc:
        logger.exception("Failed to query dashboard statistics.")
        raise DatabaseError("Unable to fetch shipment statistics from database.") from exc

    by_status = {status: 0 for status in VALID_STATUSES}
    for status, count in rows:
        by_status[status] = int(count)

    total = sum(by_status.values())
    delivered = by_status["Delivered"]
    in_transit = sum(by_status[s] for s in IN_TRANSIT_STATUSES)
    delayed = by_status["Delayed"]

    return {
        "total": total,
        "delivered": delivered,
        "in_transit": in_transit,
        "delayed": delayed,
        "created": by_status["Created"],
        "by_status": by_status,
    }


def list_shipments(search: str | None = None, status: str | None = None, limit: int = 50) -> list[dict]:
    """List shipments with optional search query and status filter."""
    try:
        query = Shipment.query
        if status and status in VALID_STATUSES:
            query = query.filter(Shipment.current_status == status)

        if search and search.strip():
            term = f"%{search.strip()}%"
            query = query.filter(
                or_(
                    Shipment.tracking_id.ilike(term),
                    Shipment.customer_name.ilike(term),
                    Shipment.destination.ilike(term),
                    Shipment.product_name.ilike(term),
                )
            )

        safe_limit = max(1, min(int(limit), 200))
        shipments = (
            query.order_by(Shipment.updated_at.desc(), Shipment.id.desc())
            .limit(safe_limit)
            .all()
        )
        return [shipment.to_dict(include_history=False) for shipment in shipments]
    except SQLAlchemyError as exc:
        logger.exception("Failed to list shipments.")
        raise DatabaseError("Unable to retrieve shipments from database.") from exc


def get_shipment_by_tracking_id(tracking_id: str, include_history: bool = True) -> dict:
    """Fetch a single shipment and its chronological status timeline."""
    normalized_id = validate_tracking_id(tracking_id)
    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
    except SQLAlchemyError as exc:
        logger.exception("Database error while looking up tracking_id=%s", normalized_id)
        raise DatabaseError("Unable to query shipment from database.") from exc

    if not shipment:
        raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

    return shipment.to_dict(include_history=include_history)


def _broadcast_event(event_name: str, payload: dict, tracking_id: str | None = None) -> None:
    """Emit Socket.IO events safely; keep targeted customer alerts scoped to tracking rooms."""
    try:
        if event_name == "shipment_updated" and tracking_id:
            socketio.emit("tracking_alert", payload, to=f"shipment:{tracking_id}")
            # Send only non-GPS summary to dashboard listeners (no lat/lng broadcast)
            summary_shipment = dict(payload.get("shipment") or {})
            for gps_key in ("latest_lat", "latest_lng", "latest_accuracy", "latest_speed"):
                summary_shipment.pop(gps_key, None)
            socketio.emit(
                "shipment_updated",
                {"shipment": summary_shipment, "latest_update": payload.get("latest_update")},
            )
        else:
            socketio.emit(event_name, payload)
        stats = compute_dashboard_stats()
        socketio.emit("stats_updated", stats)
    except Exception:
        logger.exception("Failed to broadcast SocketIO event=%s", event_name)


def create_shipment(payload: dict | None, user_id: int | None = None) -> dict:
    """Create a new shipment, record its initial 'Created' history entry, and broadcast."""
    data = validate_shipment_create(payload)
    now = utc_now()
    access_code = data["access_code"] or str(secrets.randbelow(9000) + 1000)

    try:
        driver = None
        if data["driver_id"] is not None:
            driver = db.session.get(Driver, data["driver_id"])
            if not driver:
                raise ValidationError("Assigned driver not found.", {"driver_id": "Driver does not exist."})

        if data["product_id"] is not None:
            linked_product = db.session.get(Product, data["product_id"])
            if not linked_product:
                raise ValidationError("Linked inventory product not found.", {"product_id": "Product does not exist."})

        origin_lat = data["origin_lat"]
        origin_lng = data["origin_lng"]
        if origin_lat is None or origin_lng is None:
            resolved_origin = geocode_place(data["origin"])
            if resolved_origin:
                origin_lat, origin_lng = resolved_origin
            else:
                origin_lat, origin_lng = DEFAULT_ORIGIN_LAT, DEFAULT_ORIGIN_LNG

        dest_lat = data["dest_lat"]
        dest_lng = data["dest_lng"]
        if dest_lat is None or dest_lng is None:
            resolved_dest = geocode_place(data["destination"])
            if resolved_dest:
                dest_lat, dest_lng = resolved_dest
            else:
                dest_lat, dest_lng = DEFAULT_DEST_LAT, DEFAULT_DEST_LNG

        initial_status = "Awaiting Driver Acceptance" if driver else "Created"
        initial_assignment_status = "Awaiting Driver Acceptance" if driver else "Unassigned"

        tracking_id = generate_unique_tracking_id()
        shipment = Shipment(
            tracking_id=tracking_id,
            access_code=access_code,
            customer_name=data["customer_name"],
            customer_phone=data["customer_phone"] or None,
            origin=data["origin"],
            origin_lat=origin_lat,
            origin_lng=origin_lng,
            destination=data["destination"],
            dest_lat=dest_lat,
            dest_lng=dest_lng,
            product_name=data["product_name"],
            quantity=data["quantity"],
            product_id=data["product_id"],
            shipment_type=data["shipment_type"],
            driver_id=data["driver_id"],
            assignment_status=initial_assignment_status,
            current_status=initial_status,
            current_location=data["current_location"],
            created_by=user_id,
            created_at=now,
            updated_at=now,
        )
        db.session.add(shipment)
        db.session.flush()

        db.session.add(
            ShipmentUpdate(
                shipment_id=shipment.id,
                status="Created",
                location=data["current_location"],
                notes=data["notes"],
                updated_by=user_id,
                updated_at=now,
            )
        )

        assignment = None
        if driver:
            assignment = DriverAssignment(
                shipment_id=shipment.id,
                driver_id=driver.id,
                assigned_by=user_id,
                status="Awaiting Driver Acceptance",
                assigned_at=now,
                is_active=True,
            )
            db.session.add(assignment)
            db.session.add(
                ShipmentUpdate(
                    shipment_id=shipment.id,
                    status="Driver Assigned",
                    location=data["current_location"],
                    notes=f"Assigned to driver {driver.full_name} ({driver.vehicle_number}).",
                    updated_by=user_id,
                    updated_at=now,
                )
            )
            db.session.add(
                ShipmentUpdate(
                    shipment_id=shipment.id,
                    status="Awaiting Driver Acceptance",
                    location=data["current_location"],
                    notes=f"Waiting for {driver.full_name} to accept delivery.",
                    updated_by=user_id,
                    updated_at=now,
                )
            )

        inv_sync = None
        if shipment.product_id is not None and shipment.shipment_type == "outgoing":
            from app.services.inventory_service import sync_outgoing_shipment_to_inventory

            inv_sync = sync_outgoing_shipment_to_inventory(shipment, user_id=user_id)

        db.session.commit()
    except ValidationError:
        db.session.rollback()
        raise
    except IntegrityError as exc:
        db.session.rollback()
        logger.exception("Integrity error while creating shipment.")
        raise DatabaseError("Duplicate or invalid shipment constraint encountered.") from exc
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error while creating shipment.")
        raise DatabaseError("Unable to save shipment to database.") from exc

    result = shipment.to_dict(include_history=True, include_access_code=True)
    _broadcast_event("shipment_created", shipment.to_dict(include_history=True), tracking_id=shipment.tracking_id)
    if assignment and driver:
        assign_payload = {"shipment": shipment.to_dict(include_history=True), "assignment": assignment.to_dict()}
        try:
            socketio.emit("shipment_assigned", assign_payload, to="admins")
            socketio.emit("driver_assignment_received", assign_payload, to=f"driver:{driver.id}")
        except Exception:
            logger.exception("Failed emitting assignment events on shipment creation.")
    if inv_sync is not None:
        from app.services.inventory_service import emit_low_stock_if_needed

        try:
            socketio.emit("inventory_updated", {"tracking_id": shipment.tracking_id, **inv_sync})
        except Exception:
            logger.exception("Failed to emit inventory_updated event.")
        emit_low_stock_if_needed(inv_sync["forecast"])
    logger.info("Created shipment %s for %s", shipment.tracking_id, shipment.customer_name)
    return result


def update_shipment_status(
    tracking_id: str,
    payload: dict | None,
    user_id: int | None = None,
    enforce_driver_transitions: bool = False,
) -> dict:
    """Append a new status/location update to shipment history and broadcast changes."""
    normalized_id = validate_tracking_id(tracking_id)
    data = validate_shipment_update(payload)
    now = utc_now()

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        if enforce_driver_transitions:
            from app.services.assignment_service import validate_driver_status_transition

            validate_driver_status_transition(shipment.current_status, data["status"])

        update_entry = ShipmentUpdate(
            shipment_id=shipment.id,
            status=data["status"],
            location=data["location"],
            notes=data["notes"],
            updated_by=user_id,
            updated_at=now,
        )
        shipment.current_status = data["status"]
        shipment.current_location = data["location"]
        shipment.updated_at = now

        # Sync inventory for outgoing (if not yet deducted) or incoming (on Delivered)
        inv_sync = None
        if shipment.product_id is not None and not shipment.inventory_synced:
            if shipment.shipment_type == "outgoing" and data["status"] in (
                "Driver Reached Pickup Location",
                "Package Picked Up",
                "Picked Up",
                "Delivery Started",
                "In Transit",
                "Out for Delivery",
                "Delivered",
            ):
                from app.services.inventory_service import sync_outgoing_shipment_to_inventory

                inv_sync = sync_outgoing_shipment_to_inventory(shipment, user_id=user_id)
            elif shipment.shipment_type == "incoming" and data["status"] == "Delivered":
                from app.services.inventory_service import sync_delivered_shipment_to_inventory

                inv_sync = sync_delivered_shipment_to_inventory(shipment, user_id=user_id)

        # Stop live GPS tracking automatically when delivery completes or is cancelled
        if data["status"] in ("Delivered", "Cancelled"):
            shipment.tracking_active = False
            if data["status"] == "Delivered":
                shipment.remaining_distance_m = 0.0
                shipment.eta_seconds = 0
                shipment.eta_timestamp = now
                shipment.eta_status = "arrived"
                shipment.assignment_status = "Completed"
            else:
                shipment.assignment_status = "Cancelled"

            active_assign = DriverAssignment.query.filter_by(shipment_id=shipment.id, is_active=True).first()
            if active_assign:
                active_assign.status = "Completed" if data["status"] == "Delivered" else "Cancelled"
                active_assign.is_active = False
            if shipment.driver:
                shipment.driver.availability_status = "available"

        db.session.add(update_entry)
        db.session.commit()
        db.session.refresh(shipment)
    except (NotFoundError, ValidationError):
        db.session.rollback()
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error while updating shipment %s", normalized_id)
        raise DatabaseError("Unable to update shipment in database.") from exc

    result = shipment.to_dict(include_history=True)
    event_payload = {
        "shipment": result,
        "latest_update": update_entry.to_dict(),
    }
    _broadcast_event("shipment_updated", event_payload, tracking_id=shipment.tracking_id)
    try:
        socketio.emit("delivery_status_updated", event_payload, to="admins")
        socketio.emit("delivery_status_updated", event_payload, to=f"shipment:{shipment.tracking_id}")
        if data["status"] == "Delivered":
            socketio.emit("shipment_delivered", event_payload, to="admins")
            socketio.emit("shipment_delivered", event_payload, to=f"shipment:{shipment.tracking_id}")
    except Exception:
        logger.exception("Failed emitting delivery lifecycle events.")
    if inv_sync is not None:
        from app.services.inventory_service import emit_low_stock_if_needed

        try:
            socketio.emit("inventory_updated", {"tracking_id": shipment.tracking_id, **inv_sync})
        except Exception:
            logger.exception("Failed to emit inventory_updated event.")
        emit_low_stock_if_needed(inv_sync["forecast"])
    logger.info(
        "Updated shipment %s -> %s at %s",
        shipment.tracking_id,
        shipment.current_status,
        shipment.current_location,
    )
    return result
