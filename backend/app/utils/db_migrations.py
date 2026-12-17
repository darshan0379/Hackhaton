"""Idempotent SQLite/MySQL additive schema helper preserving existing rows."""

from sqlalchemy import inspect, text

from app.extensions import db


def ensure_schema_extensions() -> None:
    """Create missing tables and safely add new columns on existing SQLite dev databases."""
    db.create_all()
    engine = db.engine
    if engine.dialect.name != "sqlite":
        return

    inspector = inspect(engine)
    driver_cols = {c["name"] for c in inspector.get_columns("drivers")}
    shipment_cols = {c["name"] for c in inspector.get_columns("shipments")}

    stmts = []
    if "availability_status" not in driver_cols:
        stmts.append("ALTER TABLE drivers ADD COLUMN availability_status VARCHAR(20) NOT NULL DEFAULT 'available'")
    if "current_lat" not in driver_cols:
        stmts.append("ALTER TABLE drivers ADD COLUMN current_lat FLOAT")
    if "current_lng" not in driver_cols:
        stmts.append("ALTER TABLE drivers ADD COLUMN current_lng FLOAT")
    if "last_gps_at" not in driver_cols:
        stmts.append("ALTER TABLE drivers ADD COLUMN last_gps_at DATETIME")

    if "customer_phone" not in shipment_cols:
        stmts.append("ALTER TABLE shipments ADD COLUMN customer_phone VARCHAR(40)")
    if "assignment_status" not in shipment_cols:
        stmts.append("ALTER TABLE shipments ADD COLUMN assignment_status VARCHAR(40) NOT NULL DEFAULT 'Unassigned'")
    if "accepted_at" not in shipment_cols:
        stmts.append("ALTER TABLE shipments ADD COLUMN accepted_at DATETIME")
    if "rejected_at" not in shipment_cols:
        stmts.append("ALTER TABLE shipments ADD COLUMN rejected_at DATETIME")
    if "rejection_reason" not in shipment_cols:
        stmts.append("ALTER TABLE shipments ADD COLUMN rejection_reason VARCHAR(500)")

    for sql in stmts:
        db.session.execute(text(sql))
    if stmts:
        db.session.commit()
