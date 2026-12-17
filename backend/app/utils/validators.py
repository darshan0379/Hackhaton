"""Input validation helpers for shipment and auth payloads."""

import re

from app.models.shipment import VALID_STATUSES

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


def validate_shipment_create(payload: dict | None) -> dict:
    """Validate and normalize payload for creating a new shipment."""
    if not isinstance(payload, dict):
        raise ValidationError("Request body must be a valid JSON object.")

    errors: dict[str, str] = {}
    customer_name = _clean_text(payload.get("customer_name"), "customer_name", 150, True, errors)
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
        "origin": origin or "Scranton, PA Warehouse",
        "destination": destination,
        "product_name": product_name,
        "quantity": quantity,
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
