"""Flask application factory for Dunder Mifflin - Real-Time Shipment Tracker."""

import logging
import os

from flask import Flask, jsonify
from sqlalchemy.exc import SQLAlchemyError

from app.config import CONFIG_MAP
from app.extensions import cors, db, socketio
from app.routes import auth_bp, driver_bp, inventory_bp, shipment_bp, web_bp


def _configure_logging(app: Flask) -> None:
    log_level = getattr(logging, str(app.config.get("LOG_LEVEL", "INFO")).upper(), logging.INFO)
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def _register_error_handlers(app: Flask) -> None:
    @app.errorhandler(404)
    def not_found(_err):
        return jsonify({"error": "Requested resource was not found."}), 404

    @app.errorhandler(405)
    def method_not_allowed(_err):
        return jsonify({"error": "HTTP method not allowed for this endpoint."}), 405

    @app.errorhandler(SQLAlchemyError)
    def handle_sqlalchemy_error(err):
        app.logger.exception("Unhandled SQLAlchemy error: %s", err)
        db.session.rollback()
        return jsonify({"error": "A database error occurred. Please try again later."}), 503

    @app.errorhandler(Exception)
    def handle_unexpected_error(err):
        app.logger.exception("Unhandled server exception: %s", err)
        return jsonify({"error": "An unexpected internal server error occurred."}), 500


def create_app(config_name: str | None = None) -> Flask:
    """Create and configure a Flask application instance."""
    env_name = (config_name or os.environ.get("FLASK_ENV") or "development").lower()
    config_cls = CONFIG_MAP.get(env_name, CONFIG_MAP["development"])

    app = Flask(__name__)
    app.config.from_object(config_cls)
    if hasattr(config_cls, "validate"):
        config_cls.validate()

    _configure_logging(app)

    db.init_app(app)
    cors.init_app(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    socketio.init_app(app, cors_allowed_origins=app.config["CORS_ORIGINS"])

    # Import models and register socket handlers on each app instance
    from app import models  # noqa: F401
    from app.sockets import register_socket_handlers

    register_socket_handlers(socketio)

    app.register_blueprint(auth_bp)
    app.register_blueprint(driver_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(shipment_bp)
    app.register_blueprint(web_bp)

    _register_error_handlers(app)
    return app
