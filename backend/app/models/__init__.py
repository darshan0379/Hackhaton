"""Database models package."""

from app.models.demand_history import DemandHistory
from app.models.driver import DRIVER_AVAILABILITY, Driver
from app.models.driver_assignment import ASSIGNMENT_STATUSES, DriverAssignment
from app.models.driver_location import DriverLocation
from app.models.inventory import Inventory
from app.models.inventory_transaction import TRANSACTION_TYPES, InventoryTransaction
from app.models.product import Product
from app.models.restock_recommendation import (
    RECOMMENDATION_STATUSES,
    RISK_LEVELS,
    RestockRecommendation,
)
from app.models.shipment import (
    DEFAULT_DEST_LAT,
    DEFAULT_DEST_LNG,
    DEFAULT_ORIGIN_LAT,
    DEFAULT_ORIGIN_LNG,
    IN_TRANSIT_STATUSES,
    VALID_STATUSES,
    Shipment,
)
from app.models.shipment_location import ShipmentLocation
from app.models.shipment_update import ShipmentUpdate
from app.models.supplier import Supplier
from app.models.user import User

__all__ = [
    "User",
    "Driver",
    "DriverAssignment",
    "DriverLocation",
    "Supplier",
    "Product",
    "Inventory",
    "InventoryTransaction",
    "DemandHistory",
    "RestockRecommendation",
    "Shipment",
    "ShipmentLocation",
    "ShipmentUpdate",
    "DRIVER_AVAILABILITY",
    "ASSIGNMENT_STATUSES",
    "VALID_STATUSES",
    "IN_TRANSIT_STATUSES",
    "TRANSACTION_TYPES",
    "RISK_LEVELS",
    "RECOMMENDATION_STATUSES",
    "DEFAULT_ORIGIN_LAT",
    "DEFAULT_ORIGIN_LNG",
    "DEFAULT_DEST_LAT",
    "DEFAULT_DEST_LNG",
]
