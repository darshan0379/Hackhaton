"""Flask-SocketIO event handlers for live shipment tracking rooms."""

import logging

from flask_socketio import join_room, leave_room

from app.extensions import socketio

logger = logging.getLogger(__name__)


@socketio.on("connect")
def handle_connect():
    """Acknowledge client connection to real-time updates."""
    logger.debug("SocketIO client connected.")


@socketio.on("join_tracking")
def handle_join_tracking(data):
    """Subscribe a client socket to updates for a specific tracking ID."""
    if not isinstance(data, dict):
        return
    tracking_id = str(data.get("tracking_id", "")).strip().upper()
    if tracking_id:
        join_room(f"shipment:{tracking_id}")
        logger.debug("Client joined tracking room shipment:%s", tracking_id)


@socketio.on("leave_tracking")
def handle_leave_tracking(data):
    """Unsubscribe a client socket from a shipment tracking room."""
    if not isinstance(data, dict):
        return
    tracking_id = str(data.get("tracking_id", "")).strip().upper()
    if tracking_id:
        leave_room(f"shipment:{tracking_id}")
        logger.debug("Client left tracking room shipment:%s", tracking_id)
