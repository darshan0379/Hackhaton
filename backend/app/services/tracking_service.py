"""Unique tracking ID generator for Dunder Mifflin shipments."""

import secrets
from datetime import datetime, timezone

from app.models.shipment import Shipment

# Exclude easily confused characters (0, O, 1, I) for human-friendly tracking IDs
ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def generate_unique_tracking_id(max_attempts: int = 10) -> str:
    """Generate a collision-free tracking ID in format DM-YYYY-XXXXXX."""
    year = datetime.now(timezone.utc).year
    for _ in range(max_attempts):
        suffix = "".join(secrets.choice(ALPHABET) for _ in range(6))
        candidate = f"DM-{year}-{suffix}"
        exists = Shipment.query.filter_by(tracking_id=candidate).first()
        if not exists:
            return candidate
    raise RuntimeError("Unable to generate a unique tracking ID after multiple attempts.")
