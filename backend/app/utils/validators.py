"""Input validation helpers for shipment, auth, and GPS telemetry payloads."""

import math
import re
from datetime import datetime, timezone

from app.models.shipment import (
    DEFAULT_DEST_LAT,
    DEFAULT_DEST_LNG,
    DEFAULT_ORIGIN_LAT,
    DEFAULT_ORIGIN_LNG,
    VALID_STATUSES,
)

TRACKING_ID_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9\-]{3,30}[A-Z0-9]$")


class ValidationError(Exception):
    """Raised when request payload or parameter validation fails."""

    def __init__(self, message: str, errors: dict | None = None):
        super().__init__(message)
        self.message = message
        self.errors = errors or {}


def _clean_text(value, field: str, max_len: int, required: bool = True, errors: dict | None = None) -> str:
    if value is None:
        if required and errors is not None:
            errors[field] = f"{field.replace('_', ' ').title()} is required."
        return ""
    if not isinstance(value, str):
        if errors is not None:
            errors[field] = f"{field.replace('_', ' ').title()} must be text."
        return ""
    cleaned = value.strip()
    if required and not cleaned:
        if errors is not None:
            errors[field] = f"{field.replace('_', ' ').title()} cannot be empty."
        return ""
    if len(cleaned) > max_len:
        if errors is not None:
            errors[field] = f"{field.replace('_', ' ').title()} must be at most {max_len} characters."
        return ""
    return cleaned


def _parse_float(value, field: str, min_val: float, max_val: float, required: bool, default: float | None, errors: dict) -> float | None:
    if value is None or value == "":
        if required:
            errors[field] = f"{field.replace('_', ' ').title()} is required."
            return None
        return default
    if isinstance(value, bool):
        errors[field] = f"{field.replace('_', ' ').title()} must be a number."
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        errors[field] = f"{field.replace('_', ' ').title()} must be a valid number."
        return None
    if not math.isfinite(parsed) or parsed < min_val or parsed > max_val:
        errors[field] = f"{field.replace('_', ' ').title()} must be between {min_val} and {max_val}."
        return None
    return parsed


def validate_shipment_create(payload: dict | None) -> dict:
    """Validate and normalize payload for creating a new shipment."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")

    errors: dict[str, str] = {}
    customer_name = _clean_text(payload.get("customer_name"), "customer_name", 150, True, errors)
    customer_phone = _clean_text(payload.get("customer_phone", ""), "customer_phone", 40, False, errors)
    destination = _clean_text(payload.get("destination"), "destination", 150, True, errors)
    product_name = _clean_text(payload.get("product_name"), "product_name", 150, True, errors)
    origin = _clean_text(
        payload.get("origin") if payload.get("origin") is not None else "Scranton, PA Warehouse",
        "origin",
        150,
        True,
        errors,
    )
    current_location = _clean_text(
        payload.get("current_location") if payload.get("current_location") is not None else origin,
        "current_location",
        150,
        True,
        errors,
    )
    notes = _clean_text(payload.get("notes", ""), "notes", 500, False, errors)
    access_code = _clean_text(payload.get("access_code", ""), "access_code", 16, False, errors)

    origin_lat = _parse_float(payload.get("origin_lat"), "origin_lat", -90.0, 90.0, False, None, errors)
    origin_lng = _parse_float(payload.get("origin_lng"), "origin_lng", -180.0, 180.0, False, None, errors)
    dest_lat = _parse_float(payload.get("dest_lat"), "dest_lat", -90.0, 90.0, False, None, errors)
    dest_lng = _parse_float(payload.get("dest_lng"), "dest_lng", -180.0, 180.0, False, None, errors)

    driver_id = None
    if payload.get("driver_id") not in (None, ""):
        try:
            driver_id = int(payload["driver_id"])
            if driver_id <= 0:
                errors["driver_id"] = "Driver ID must be a positive integer."
        except (TypeError, ValueError):
            errors["driver_id"] = "Driver ID must be a valid integer."

    product_id = None
    if payload.get("product_id") not in (None, ""):
        try:
            product_id = int(payload["product_id"])
            if product_id <= 0:
                errors["product_id"] = "Product ID must be a positive integer."
        except (TypeError, ValueError):
            errors["product_id"] = "Product ID must be a valid integer."

    shipment_type = (payload.get("shipment_type") or "outgoing").strip().lower()
    if shipment_type not in ("outgoing", "incoming"):
        errors["shipment_type"] = "Shipment type must be 'outgoing' or 'incoming'."

    raw_qty = payload.get("quantity")
    quantity = None
    if raw_qty is None or isinstance(raw_qty, bool):
        errors["quantity"] = "Quantity is required and must be a positive whole number."
    else:
        try:
            quantity = int(raw_qty)
            if quantity <= 0 or quantity > 1_000_000:
                errors["quantity"] = "Quantity must be between 1 and 1,000,000."
        except (TypeError, ValueError):
            errors["quantity"] = "Quantity must be a positive whole number."

    if errors:
        raise ValidationError("Invalid shipment data.", errors)

    return {
        "customer_name": customer_name,
        "customer_phone": customer_phone,
        "origin": origin or "Scranton, PA Warehouse",
        "origin_lat": origin_lat,
        "origin_lng": origin_lng,
        "destination": destination,
        "dest_lat": dest_lat,
        "dest_lng": dest_lng,
        "product_name": product_name,
        "quantity": quantity,
        "product_id": product_id,
        "shipment_type": shipment_type,
        "driver_id": driver_id,
        "access_code": access_code,
        "current_location": current_location or origin or "Scranton, PA Warehouse",
        "notes": notes or "Shipment created and awaiting carrier pickup.",
    }


def validate_shipment_update(payload: dict | None) -> dict:
    """Validate and normalize payload for updating shipment status and location."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")

    errors: dict[str, str] = {}
    status = payload.get("status")
    if not isinstance(status, str) or status.strip() not in VALID_STATUSES:
        errors["status"] = f"Status must be one of: {', '.join(VALID_STATUSES)}."
        normalized_status = ""
    else:
        normalized_status = status.strip()

    location = _clean_text(payload.get("location"), "location", 150, True, errors)
    notes = _clean_text(payload.get("notes", ""), "notes", 500, False, errors)

    if errors:
        raise ValidationError("Invalid shipment update data.", errors)

    return {
        "status": normalized_status,
        "location": location,
        "notes": notes,
    }


def validate_tracking_id(tracking_id: str | None) -> str:
    """Normalize and validate a tracking ID format."""
    if not isinstance(tracking_id, str):
        raise ValidationError("Tracking ID is required.", {"tracking_id": "Invalid tracking ID."})
    cleaned = tracking_id.strip().upper()
    if not TRACKING_ID_PATTERN.match(cleaned):
        raise ValidationError(
            "Invalid tracking ID format. Expected format like DM-2026-100001.",
            {"tracking_id": "Invalid tracking ID format."},
        )
    return cleaned


def validate_gps_payload(payload: dict | None) -> dict:
    """Validate incoming driver GPS telemetry coordinates."""
    if not isinstance(payload, dict):
        raise ValidationError("GPS payload must be a valid JSON object.")

    errors: dict[str, str] = {}
    latitude = _parse_float(payload.get("latitude"), "latitude", -90.0, 90.0, True, None, errors)
    longitude = _parse_float(payload.get("longitude"), "longitude", -180.0, 180.0, True, None, errors)
    accuracy = _parse_float(payload.get("accuracy"), "accuracy", 0.0, 100_000.0, False, None, errors)
    speed = _parse_float(payload.get("speed"), "speed", 0.0, 150.0, False, None, errors)
    heading = _parse_float(payload.get("heading"), "heading", 0.0, 360.0, False, None, errors)

    raw_ts = payload.get("timestamp")
    recorded_at = datetime.now(timezone.utc).replace(tzinfo=None)
    if raw_ts is not None and raw_ts != "":
        try:
            if isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool):
                # Support milliseconds or seconds epoch timestamps
                epoch_s = float(raw_ts) / 1000.0 if float(raw_ts) > 1e12 else float(raw_ts)
                recorded_at = datetime.fromtimestamp(epoch_s, tz=timezone.utc).replace(tzinfo=None)
            elif isinstance(raw_ts, str):
                parsed = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
                recorded_at = parsed
            else:
                errors["timestamp"] = "Timestamp must be an ISO-8601 string or epoch number."
        except (ValueError, OSError, OverflowError):
            errors["timestamp"] = "Invalid GPS timestamp format."

    is_simulated = bool(payload.get("is_simulated", False))

    if errors:
        raise ValidationError("Invalid GPS coordinates.", errors)

    return {
        "latitude": latitude,
        "longitude": longitude,
        "accuracy": accuracy,
        "speed": speed,
        "heading": heading,
        "is_simulated": is_simulated,
        "recorded_at": recorded_at,
    }


def _parse_int(value, field: str, min_val: int, max_val: int, required: bool, default: int | None, errors: dict) -> int | None:
    if value is None or value == "":
        if required:
            errors[field] = f"{field.replace('_', ' ').title()} is required."
            return None
        return default
    if isinstance(value, bool):
        errors[field] = f"{field.replace('_', ' ').title()} must be a whole number."
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        errors[field] = f"{field.replace('_', ' ').title()} must be a whole number."
        return None
    if parsed < min_val or parsed > max_val:
        errors[field] = f"{field.replace('_', ' ').title()} must be between {min_val} and {max_val}."
        return None
    return parsed


def validate_product_create(payload: dict | None) -> dict:
    """Validate payload for adding an inventory product and initial stock/thresholds."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")

    errors: dict[str, str] = {}
    name = _clean_text(payload.get("name"), "name", 150, True, errors)
    sku = _clean_text(payload.get("sku"), "sku", 40, False, errors).upper()
    category = _clean_text(payload.get("category"), "category", 80, True, errors)
    unit = _clean_text(payload.get("unit") or "packs", "unit", 40, True, errors)

    available_stock = _parse_int(payload.get("available_stock", 0), "available_stock", 0, 10_000_000, True, 0, errors)
    minimum_threshold = _parse_int(payload.get("minimum_threshold", 50), "minimum_threshold", 0, 10_000_000, True, 50, errors)
    safety_stock = _parse_int(payload.get("safety_stock", 30), "safety_stock", 0, 10_000_000, True, 30, errors)
    supplier_id = _parse_int(payload.get("supplier_id"), "supplier_id", 1, 10_000_000, False, None, errors)

    daily_demand_target = _parse_float(payload.get("daily_demand_target"), "daily_demand_target", 0.0, 1_000_000.0, False, None, errors)
    weekly_demand_target = _parse_float(payload.get("weekly_demand_target"), "weekly_demand_target", 0.0, 7_000_000.0, False, None, errors)

    if errors:
        raise ValidationError("Invalid product data.", errors)

    return {
        "name": name,
        "sku": sku,
        "category": category,
        "unit": unit or "packs",
        "available_stock": available_stock,
        "minimum_threshold": minimum_threshold,
        "safety_stock": safety_stock,
        "supplier_id": supplier_id,
        "daily_demand_target": daily_demand_target,
        "weekly_demand_target": weekly_demand_target,
    }


def validate_stock_transaction(payload: dict | None) -> dict:
    """Validate incoming, outgoing, or adjustment stock movement."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")

    errors: dict[str, str] = {}
    tx_type = (payload.get("transaction_type") or "").strip().lower()
    if tx_type not in ("incoming", "outgoing", "damaged", "adjustment"):
        errors["transaction_type"] = "Transaction type must be 'incoming', 'outgoing', 'damaged', or 'adjustment'."

    min_qty = 0 if tx_type == "adjustment" else 1
    quantity = _parse_int(payload.get("quantity"), "quantity", min_qty, 10_000_000, True, None, errors)
    notes = _clean_text(payload.get("notes", ""), "notes", 500, False, errors)

    if errors:
        raise ValidationError("Invalid stock transaction.", errors)

    return {
        "transaction_type": tx_type,
        "quantity": quantity,
        "notes": notes,
        "record_demand": bool(payload.get("record_demand", tx_type == "outgoing")) if tx_type != "damaged" else False,
    }


def validate_demand_entry(payload: dict | None) -> dict:
    """Validate daily or weekly consumption entry."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")

    errors: dict[str, str] = {}
    period_type = (payload.get("period_type") or "daily").strip().lower()
    if period_type not in ("daily", "weekly"):
        errors["period_type"] = "Period type must be 'daily' or 'weekly'."

    qty = _parse_float(payload.get("quantity_consumed"), "quantity_consumed", 0.0, 10_000_000.0, True, None, errors)
    notes = _clean_text(payload.get("notes", ""), "notes", 300, False, errors)

    raw_date = payload.get("recorded_date")
    recorded_date = datetime.now(timezone.utc).date()
    if raw_date:
        try:
            recorded_date = datetime.strptime(str(raw_date).strip(), "%Y-%m-%d").date()
        except ValueError:
            errors["recorded_date"] = "Recorded date must use YYYY-MM-DD format."

    if errors:
        raise ValidationError("Invalid demand history entry.", errors)

    return {
        "period_type": period_type,
        "quantity_consumed": qty,
        "recorded_date": recorded_date,
        "is_simulated": bool(payload.get("is_simulated", False)),
        "notes": notes,
    }
