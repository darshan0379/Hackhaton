"""Business services package."""

from app.services.assignment_service import (
    ALLOWED_DRIVER_TRANSITIONS,
    accept_driver_assignment,
    assign_driver_to_shipment,
    get_admin_fleet_overview,
    reject_driver_assignment,
    validate_driver_status_transition,
)
from app.services.assistant_service import (
    answer_inventory_question,
    decide_recommendation,
    generate_inventory_briefing,
)
from app.services.auth_service import (
    AuthError,
    authenticate_user,
    generate_tracking_token,
    get_user_from_token,
    verify_tracking_token,
)
from app.services.forecasting_service import calculate_forecast, sync_restock_recommendation
from app.services.gps_service import (
    ForbiddenError,
    get_authorized_tracking_bundle,
    get_demo_route_waypoints,
    list_driver_shipments,
    record_driver_location,
    start_driver_delivery,
    stop_driver_tracking,
)
from app.services.inventory_service import (
    create_product_with_inventory,
    create_supplier,
    get_inventory_dashboard_summary,
    get_product_history_and_trends,
    list_suppliers,
    record_demand_entry,
    record_stock_transaction,
    sync_delivered_shipment_to_inventory,
)
from app.services.routing_service import evaluate_eta_and_remaining, fetch_osrm_route, haversine_meters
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
    "generate_tracking_token",
    "verify_tracking_token",
    "ForbiddenError",
    "get_authorized_tracking_bundle",
    "get_demo_route_waypoints",
    "list_driver_shipments",
    "record_driver_location",
    "start_driver_delivery",
    "stop_driver_tracking",
    "evaluate_eta_and_remaining",
    "fetch_osrm_route",
    "haversine_meters",
    "DatabaseError",
    "NotFoundError",
    "compute_dashboard_stats",
    "create_shipment",
    "get_shipment_by_tracking_id",
    "list_shipments",
    "update_shipment_status",
    "generate_unique_tracking_id",
    "calculate_forecast",
    "sync_restock_recommendation",
    "create_supplier",
    "list_suppliers",
    "create_product_with_inventory",
    "record_stock_transaction",
    "record_demand_entry",
    "sync_delivered_shipment_to_inventory",
    "get_product_history_and_trends",
    "get_inventory_dashboard_summary",
    "generate_inventory_briefing",
    "answer_inventory_question",
    "decide_recommendation",
    "ALLOWED_DRIVER_TRANSITIONS",
    "accept_driver_assignment",
    "assign_driver_to_shipment",
    "get_admin_fleet_overview",
    "reject_driver_assignment",
    "validate_driver_status_transition",
]
