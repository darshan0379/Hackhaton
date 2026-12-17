"""Flask-SocketIO event handlers with role-authenticated Admin, Driver, and Customer rooms."""

import logging

from flask_socketio import emit, join_room, leave_room

from app.services.auth_service import AuthError, get_user_from_token, verify_tracking_token

logger = logging.getLogger(__name__)


def register_socket_handlers(sio) -> None:
    """Register Socket.IO event handlers on the initialized SocketIO server."""

    @sio.on("connect")
    def handle_connect():
        """Acknowledge client connection to real-time updates."""
        logger.debug("SocketIO client connected.")

    @sio.on("join_admin_room")
    def handle_join_admin_room(data):
        """Authorize and subscribe an Admin client to live fleet, assignment, and status events."""
        token = (data or {}).get("token") if isinstance(data, dict) else None
        try:
            user = get_user_from_token(token, allowed_roles=("admin", "staff"))
        except AuthError as exc:
            emit("auth_error", {"error": exc.message})
            return

        join_room("admins")
        emit("admin_joined", {"username": user.username})
        logger.debug("Admin %s joined admins SocketIO room.", user.username)

    @sio.on("join_driver_room")
    def handle_join_driver_room(data):
        """Authorize and subscribe a Driver client to their personal assignment notifications."""
        token = (data or {}).get("token") if isinstance(data, dict) else None
        try:
            user = get_user_from_token(token, allowed_roles=("driver",))
        except AuthError as exc:
            emit("auth_error", {"error": exc.message})
            return

        if not user.driver_profile:
            emit("auth_error", {"error": "No driver profile linked to this account."})
            return

        room_name = f"driver:{user.driver_profile.id}"
        join_room(room_name)
        emit("driver_joined", {"driver_id": user.driver_profile.id, "username": user.username})
        logger.debug("Driver %s joined room %s.", user.username, room_name)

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
