"""Flask blueprint registration."""

from app.routes.auth_routes import auth_bp
from app.routes.driver_routes import driver_bp
from app.routes.inventory_routes import inventory_bp
from app.routes.shipment_routes import shipment_bp
from app.routes.web_routes import web_bp

__all__ = ["auth_bp", "driver_bp", "inventory_bp", "shipment_bp", "web_bp"]
