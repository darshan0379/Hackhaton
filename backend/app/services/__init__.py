"""Business services package."""

from app.services.auth_service import AuthError, authenticate_user, get_user_from_token
from app.services.shipment_service import (
    DatabaseError,
    NotFoundError,
    compute_dashboard_stats,
    create_shipment,
    get_shipment_by_tracking_id,
    list_shipments,
    update_shipment_status,
)
from app.services.tracking_service import generate_unique_tracking_id

__all__ = [
    "AuthError",
    "authenticate_user",
    "get_user_from_token",
    "DatabaseError",
    "NotFoundError",
    "compute_dashboard_stats",
    "create_shipment",
    "get_shipment_by_tracking_id",
    "list_shipments",
    "update_shipment_status",
    "generate_unique_tracking_id",
]
