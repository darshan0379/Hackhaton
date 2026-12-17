"""GPS location ingestion, driver authorization, simulation, and customer tracking service."""

import hmac
import logging

from flask import current_app
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db, socketio
from app.models.driver import Driver
from app.models.driver_assignment import DriverAssignment
from app.models.driver_location import DriverLocation
from app.models.shipment import Shipment
from app.models.shipment_location import ShipmentLocation
from app.models.shipment_update import ShipmentUpdate
from app.models.user import utc_now
from app.services.auth_service import generate_tracking_token
from app.services.routing_service import evaluate_eta_and_remaining, fetch_osrm_route
from app.services.shipment_service import DatabaseError, NotFoundError, compute_dashboard_stats
from app.utils.validators import validate_gps_payload, validate_tracking_id

logger = logging.getLogger(__name__)


class ForbiddenError(Exception):
    """Raised when an actor attempts to access or modify an unauthorized shipment."""


def _emit_to_tracking_room(event_name: str, tracking_id: str, payload: dict) -> None:
    """Emit GPS or status events strictly to the authorized shipment tracking room."""
    try:
        socketio.emit(event_name, payload, to=f"shipment:{tracking_id}")
    except Exception:
        logger.exception("Failed emitting %s to shipment:%s", event_name, tracking_id)


def _assert_driver_ownership(shipment: Shipment, driver: Driver | None, allow_admin_override: bool = False, is_admin: bool = False) -> None:
    if allow_admin_override and is_admin:
        return
    if not driver or shipment.driver_id != driver.id:
        raise ForbiddenError("You are not assigned to this shipment.")


def list_driver_shipments(driver: Driver | None, is_admin: bool = False) -> list[dict]:
    """Return shipments assigned to the authenticated driver (or all active if admin in demo/supervision)."""
    try:
        query = Shipment.query
        if not is_admin:
            if not driver:
                return []
            query = query.filter(Shipment.driver_id == driver.id)
        shipments = query.order_by(Shipment.updated_at.desc(), Shipment.id.desc()).all()
        return [s.to_dict(include_history=False, include_locations=False) for s in shipments]
    except SQLAlchemyError as exc:
        logger.exception("Failed loading driver shipments.")
        raise DatabaseError("Unable to load assigned shipments.") from exc


def start_driver_delivery(tracking_id: str, driver: Driver | None, is_admin: bool = False) -> dict:
    """Mark delivery active, transition Created/Picked Up -> Out for Delivery, and enable GPS tracking."""
    normalized_id = validate_tracking_id(tracking_id)
    now = utc_now()

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        _assert_driver_ownership(shipment, driver, allow_admin_override=False, is_admin=is_admin)

        if shipment.current_status in ("Delivered", "Cancelled", "Rejected"):
            raise ForbiddenError(f"Cannot start tracking on a shipment with status '{shipment.current_status}'.")

        auto_accepted = False
        if shipment.assignment_status == "Awaiting Driver Acceptance":
            shipment.assignment_status = "Driver Accepted"
            shipment.accepted_at = now
            active_assign = DriverAssignment.query.filter_by(shipment_id=shipment.id, is_active=True).first()
            if active_assign:
                active_assign.status = "Driver Accepted"
                active_assign.accepted_at = now
            if driver:
                driver.availability_status = "on_delivery"
            auto_accepted = True

        shipment.tracking_active = True
        if shipment.current_status in ("Created", "Awaiting Driver Acceptance", "Driver Accepted", "Picked Up", "Package Picked Up"):
            new_status = "Delivery Started" if shipment.current_status in ("Created", "Awaiting Driver Acceptance", "Driver Accepted") else "Out for Delivery"
            shipment.current_status = new_status
            shipment.updated_at = now
            db.session.add(
                ShipmentUpdate(
                    shipment_id=shipment.id,
                    status=new_status,
                    location=shipment.current_location,
                    notes="Driver started live GPS delivery tracking.",
                    updated_by=driver.user_id if driver else None,
                    updated_at=now,
                )
            )

        inv_sync = None
        if shipment.product_id is not None and shipment.shipment_type == "outgoing" and not shipment.inventory_synced:
            from app.services.inventory_service import sync_outgoing_shipment_to_inventory

            inv_sync = sync_outgoing_shipment_to_inventory(
                shipment,
                user_id=driver.user_id if driver else None,
            )

        locations = ShipmentLocation.query.filter_by(shipment_id=shipment.id).order_by(
            ShipmentLocation.recorded_at.asc(), ShipmentLocation.id.asc()
        ).all()
        route_info = evaluate_eta_and_remaining(shipment, locations, fetch_planned=True)
        db.session.commit()
        db.session.refresh(shipment)
    except (NotFoundError, ForbiddenError):
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error starting delivery for %s", normalized_id)
        raise DatabaseError("Unable to start delivery tracking.") from exc

    payload = {
        "shipment": shipment.to_dict(include_history=True),
        "eta_note": route_info["eta_note"],
    }
    _emit_to_tracking_room("tracking_alert", shipment.tracking_id, payload)
    try:
        socketio.emit("delivery_status_updated", payload, to="admins")
        if auto_accepted:
            socketio.emit("driver_accepted", payload, to="admins")
    except Exception:
        logger.exception("Failed emitting delivery start events.")
    if inv_sync is not None:
        from app.services.inventory_service import emit_low_stock_if_needed

        try:
            socketio.emit("inventory_updated", {"tracking_id": shipment.tracking_id, **inv_sync})
        except Exception:
            logger.exception("Failed emitting inventory_updated.")
        emit_low_stock_if_needed(inv_sync["forecast"])
    try:
        socketio.emit("stats_updated", compute_dashboard_stats())
    except Exception:
        logger.exception("Failed emitting stats_updated.")
    return payload


def stop_driver_tracking(tracking_id: str, driver: Driver | None, is_admin: bool = False) -> dict:
    """Stop active GPS transmission for a shipment without pretending coordinates are live."""
    normalized_id = validate_tracking_id(tracking_id)
    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        _assert_driver_ownership(shipment, driver, allow_admin_override=False, is_admin=is_admin)
        shipment.tracking_active = False
        db.session.commit()
        db.session.refresh(shipment)
    except (NotFoundError, ForbiddenError):
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error stopping tracking for %s", normalized_id)
        raise DatabaseError("Unable to stop GPS tracking.") from exc

    payload = {"shipment": shipment.to_dict(include_history=False)}
    _emit_to_tracking_room("tracking_status_changed", shipment.tracking_id, payload)
    return payload


def record_driver_location(
    tracking_id: str,
    raw_payload: dict | None,
    driver: Driver | None,
    allow_demo_admin: bool = False,
    is_admin: bool = False,
) -> dict:
    """Validate, store, recalculate ETA/route, and broadcast a GPS update to the shipment room."""
    normalized_id = validate_tracking_id(tracking_id)
    gps = validate_gps_payload(raw_payload)

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
        if not shipment:
            raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

        _assert_driver_ownership(shipment, driver, allow_admin_override=allow_demo_admin, is_admin=is_admin)

        if shipment.current_status in ("Delivered", "Cancelled", "Rejected"):
            shipment.tracking_active = False
            db.session.commit()
            raise ForbiddenError(f"Shipment is {shipment.current_status}; GPS tracking is not permitted.")

        now = utc_now()
        effective_driver_id = driver.id if driver else shipment.driver_id
        loc_row = ShipmentLocation(
            shipment_id=shipment.id,
            driver_id=effective_driver_id,
            latitude=gps["latitude"],
            longitude=gps["longitude"],
            accuracy=gps["accuracy"],
            speed=gps["speed"],
            heading=gps["heading"],
            is_simulated=gps["is_simulated"],
            recorded_at=gps["recorded_at"],
            received_at=now,
        )
        db.session.add(loc_row)

        if effective_driver_id:
            db.session.add(
                DriverLocation(
                    driver_id=effective_driver_id,
                    shipment_id=shipment.id,
                    latitude=gps["latitude"],
                    longitude=gps["longitude"],
                    accuracy=gps["accuracy"],
                    speed=gps["speed"],
                    heading=gps["heading"],
                    is_simulated=gps["is_simulated"],
                    recorded_at=gps["recorded_at"],
                    received_at=now,
                )
            )
            driver_row = driver or db.session.get(Driver, effective_driver_id)
            if driver_row:
                driver_row.current_lat = gps["latitude"]
                driver_row.current_lng = gps["longitude"]
                driver_row.last_gps_at = gps["recorded_at"]

        shipment.latest_lat = gps["latitude"]
        shipment.latest_lng = gps["longitude"]
        shipment.latest_accuracy = gps["accuracy"]
        shipment.latest_speed = gps["speed"]
        shipment.latest_gps_at = gps["recorded_at"]
        shipment.tracking_active = True
        shipment.is_simulated = gps["is_simulated"]
        shipment.updated_at = now
        if shipment.current_status in ("Created", "Driver Accepted", "Delivery Started"):
            shipment.current_status = "In Transit"
            db.session.add(
                ShipmentUpdate(
                    shipment_id=shipment.id,
                    status="In Transit",
                    location=f"GPS ({gps['latitude']:.4f}, {gps['longitude']:.4f})",
                    notes="Simulated GPS transit started (DEMO MODE)."
                    if gps["is_simulated"]
                    else "Live GPS telemetry active.",
                    updated_by=driver.user_id if driver else None,
                    updated_at=now,
                )
            )
        shipment.current_location = (
            f"GPS ({gps['latitude']:.4f}, {gps['longitude']:.4f})"
            if not gps["is_simulated"]
            else f"Demo Route ({gps['latitude']:.4f}, {gps['longitude']:.4f})"
        )

        db.session.flush()
        locations = ShipmentLocation.query.filter_by(shipment_id=shipment.id).order_by(
            ShipmentLocation.recorded_at.asc(), ShipmentLocation.id.asc()
        ).all()
        route_info = evaluate_eta_and_remaining(shipment, locations)
        db.session.commit()
        db.session.refresh(shipment)
    except (NotFoundError, ForbiddenError):
        raise
    except SQLAlchemyError as exc:
        db.session.rollback()
        logger.exception("Database error recording GPS location for %s", normalized_id)
        raise DatabaseError("Unable to store GPS coordinates.") from exc

    event_payload = {
        "shipment": shipment.to_dict(include_history=True),
        "location": loc_row.to_dict(),
        "remaining_route": route_info["remaining_route"],
        "travelled_distance_m": route_info["travelled_distance_m"],
        "eta_note": route_info["eta_note"],
    }
    # Broadcast strictly to this shipment's authorized tracking room AND authorized admins room
    _emit_to_tracking_room("gps_location_updated", shipment.tracking_id, event_payload)
    try:
        socketio.emit("driver_location_updated", event_payload, to="admins")
    except Exception:
        logger.exception("Failed emitting driver_location_updated to admins room.")
    return event_payload


def get_authorized_tracking_bundle(tracking_id: str, access_code: str | None = None) -> dict:
    """Return live map, route, ETA, history, and scoped SocketIO token for a valid tracking ID."""
    normalized_id = validate_tracking_id(tracking_id)

    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
    except SQLAlchemyError as exc:
        logger.exception("Database error loading tracking bundle for %s", normalized_id)
        raise DatabaseError("Unable to retrieve tracking information.") from exc

    if not shipment:
        raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

    if access_code is not None and str(access_code).strip():
        if not hmac.compare_digest(str(shipment.access_code), str(access_code).strip()):
            raise ForbiddenError("Invalid tracking access code for this shipment.")

    locations = ShipmentLocation.query.filter_by(shipment_id=shipment.id).order_by(
        ShipmentLocation.recorded_at.asc(), ShipmentLocation.id.asc()
    ).all()

    route_info = evaluate_eta_and_remaining(shipment, locations, fetch_planned=True)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()

    tracking_token = generate_tracking_token(shipment.tracking_id)
    stale_seconds = int(current_app.config.get("STALE_GPS_SECONDS", 30))

    return {
        "shipment": shipment.to_dict(include_history=True, include_locations=True),
        "planned_route": route_info["planned_route"],
        "remaining_route": route_info["remaining_route"],
        "travelled_distance_m": route_info["travelled_distance_m"],
        "eta_note": route_info["eta_note"],
        "stale_threshold_seconds": stale_seconds,
        "tracking_token": tracking_token,
    }


def get_demo_route_waypoints(tracking_id: str) -> dict:
    """Fetch road route coordinates for Demo Mode GPS simulation."""
    normalized_id = validate_tracking_id(tracking_id)
    try:
        shipment = Shipment.query.filter_by(tracking_id=normalized_id).first()
    except SQLAlchemyError as exc:
        logger.exception("Database error loading demo route for %s", normalized_id)
        raise DatabaseError("Unable to load demo route.") from exc

    if not shipment:
        raise NotFoundError(f"No shipment found with tracking ID '{normalized_id}'.")

    route = fetch_osrm_route(
        shipment.origin_lat,
        shipment.origin_lng,
        shipment.dest_lat,
        shipment.dest_lng,
    )
    coords = route["coordinates"]
    # Downsample very dense OSRM polylines to ~35 smooth simulation steps
    if len(coords) > 35:
        step = max(1, len(coords) // 35)
        sampled = coords[::step]
        if sampled[-1] != coords[-1]:
            sampled.append(coords[-1])
        coords = sampled
    elif len(coords) == 2:
        # Interpolate fallback straight-line route into 18 steps so Demo Mode moves smoothly even offline
        lat1, lng1 = coords[0]
        lat2, lng2 = coords[1]
        coords = [
            [
                round(lat1 + (lat2 - lat1) * (i / 17.0), 6),
                round(lng1 + (lng2 - lng1) * (i / 17.0), 6),
            ]
            for i in range(18)
        ]

    return {
        "tracking_id": shipment.tracking_id,
        "origin": shipment.origin,
        "destination": shipment.destination,
        "origin_lat": shipment.origin_lat,
        "origin_lng": shipment.origin_lng,
        "dest_lat": shipment.dest_lat,
        "dest_lng": shipment.dest_lng,
        "waypoints": coords,
        "full_coordinates": route["coordinates"],
        "steps": route.get("steps", []),
        "distance_m": route["distance_m"],
        "duration_s": route["duration_s"],
        "source": route["source"],
    }
