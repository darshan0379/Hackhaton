"""Shared Flask extensions initialized in the application factory."""

from flask_cors import CORS
from flask_socketio import SocketIO
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
cors = CORS()
# 'threading' mode avoids eventlet monkey-patching issues on newer Python versions
socketio = SocketIO(cors_allowed_origins="*", async_mode="threading")
