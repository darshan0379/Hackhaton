"""Flask-SocketIO event handlers with authorized customer tracking rooms."""

import logging

from flask_socketio import emit, join_room, leave_room

from app.services.auth_service import verify_tracking_token

logger = logging.getLogger(__name__)


def register_socket_handlers(sio) -> None:
    """Register Socket.IO event handlers on the initialized SocketIO server."""

    @sio.on("connect")
    def handle_connect():
        """Acknowledge client connection to real-time updates."""
        logger.debug("SocketIO client connected.")

    @sio.on("join_tracking")
    def handle_join_tracking(data):
        """Authorize and subscribe a customer socket to a single shipment tracking room."""
        if not isinstance(data, dict):
            emit("tracking_error", {"error": "Invalid tracking subscription payload."})
            return

        tracking_id = str(data.get("tracking_id", "")).strip().upper()
        tracking_token = data.get("tracking_token")

        if not tracking_id or not verify_tracking_token(tracking_token, tracking_id):
            logger.warning("Rejected unauthorized SocketIO join for tracking_id=%s", tracking_id)
            emit("tracking_error", {"error": "Unauthorized tracking room access."})
            return

        join_room(f"shipment:{tracking_id}")
        emit("tracking_joined", {"tracking_id": tracking_id})
        logger.debug("Client joined authorized room shipment:%s", tracking_id)

    @sio.on("leave_tracking")
    def handle_leave_tracking(data):
        """Unsubscribe a client socket from a shipment tracking room."""
        if not isinstance(data, dict):
            return
        tracking_id = str(data.get("tracking_id", "")).strip().upper()
        if tracking_id:
            leave_room(f"shipment:{tracking_id}")
            logger.debug("Client left tracking room shipment:%s", tracking_id)
