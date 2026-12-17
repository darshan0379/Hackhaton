"""Idempotent database seed script for demonstration shipments and admin user."""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import Shipment, ShipmentUpdate, User  # noqa: E402
from app.models.user import utc_now  # noqa: E402

SAMPLE_SHIPMENTS = [
    {
        "tracking_id": "DM-2026-100001",
        "customer_name": "Vance Refrigeration",
        "origin": "Scranton, PA Warehouse",
        "destination": "Scranton Business Park, Suite 210",
        "product_name": "20lb Copy Paper (Cases)",
        "quantity": 40,
        "history": [
            ("Created", "Scranton, PA Warehouse", "Order verified by warehouse team (Darryl Philbin).", 48),
            ("Picked Up", "Scranton, PA Warehouse", "Loaded onto Delivery Van #4.", 24),
            ("Out for Delivery", "Scranton Business Park, PA", "Driver arriving at Suite 210.", 5),
            ("Delivered", "Scranton Business Park, Suite 210", "Signed by Bob Vance.", 3),
        ],
    },
    {
        "tracking_id": "DM-2026-100002",
        "customer_name": "Lackawanna County School District",
        "origin": "Scranton, PA Warehouse",
        "destination": "Dunmore High School, PA",
        "product_name": "Recycled Printer Paper (Reams)",
        "quantity": 250,
        "history": [
            ("Created", "Scranton, PA Warehouse", "Bulk educational order packed on pallets.", 24),
            ("Picked Up", "Scranton North Loading Dock", "Dispatched with regional driver.", 12),
            ("In Transit", "Scranton-Dunmore Express Route", "En route to Dunmore local hub.", 4),
            ("Out for Delivery", "Dunmore Local Depot, PA", "Out on morning school route truck.", 1),
        ],
    },
    {
        "tracking_id": "DM-2026-100003",
        "customer_name": "Harper & Associates Law Firm",
        "origin": "Scranton, PA Warehouse",
        "destination": "Philadelphia, PA",
        "product_name": "Premium Cardstock 110lb (Boxes)",
        "quantity": 30,
        "history": [
            ("Created", "Scranton, PA Warehouse", "Order queued for regional dispatch.", 18),
            ("Picked Up", "Scranton Freight Terminal", "Scanned onto I-476 South carrier.", 12),
            ("In Transit", "Allentown Distribution Hub, PA", "Cleared regional sorting facility.", 2),
        ],
    },
    {
        "tracking_id": "DM-2026-100004",
        "customer_name": "Poor Richards Publishing",
        "origin": "Scranton, PA Warehouse",
        "destination": "New York, NY",
        "product_name": "Glossy Brochure Paper (Pallets)",
        "quantity": 12,
        "history": [
            ("Created", "Scranton, PA Warehouse", "Palletized for NYC delivery.", 40),
            ("Picked Up", "Scranton Freight Terminal", "Departed eastbound on I-80.", 20),
            ("In Transit", "Stroudsburg, PA", "Crossing Delaware Water Gap.", 14),
            ("Delayed", "I-80 East Weigh Station, NJ (Weather Hold)", "Heavy sleet delaying highway transit by ~4 hours.", 1),
        ],
    },
    {
        "tracking_id": "DM-2026-100005",
        "customer_name": "Schrute Farms Bed & Breakfast",
        "origin": "Scranton, PA Warehouse",
        "destination": "Honesdale, PA",
        "product_name": "Heavyweight Parchment Stock (Packs)",
        "quantity": 15,
        "history": [
            ("Created", "Scranton, PA Warehouse", "Specialty paper order packed.", 6),
            ("Picked Up", "Scranton North Loading Dock", "Picked up by local courier.", 1),
        ],
    },
    {
        "tracking_id": "DM-2026-100006",
        "customer_name": "Utica Civic Hospital",
        "origin": "Scranton, PA Warehouse",
        "destination": "Utica, NY",
        "product_name": "Medical Thermal Rolls & Legal Pads",
        "quantity": 85,
        "history": [
            ("Created", "Scranton, PA Warehouse", "Awaiting morning freight manifest.", 1),
        ],
    },
]


def seed_database() -> None:
    """Create tables, default admin account, and sample shipments if absent."""
    app = create_app()
    with app.app_context():
        db.create_all()

        username = os.environ.get("SEED_ADMIN_USERNAME", "michael.scott")
        email = os.environ.get("SEED_ADMIN_EMAIL", "michael.scott@dundermifflin.com")
        password = os.environ.get("SEED_ADMIN_PASSWORD", "dunder-paper-admin")

        admin = User.query.filter_by(username=username).first()
        if not admin:
            admin = User(username=username, email=email, role="admin")
            admin.set_password(password)
            db.session.add(admin)
            db.session.flush()
            print(f"Created admin user '{username}'.")
        else:
            print(f"Admin user '{username}' already exists.")

        now = utc_now()
        created_count = 0
        for item in SAMPLE_SHIPMENTS:
            existing = Shipment.query.filter_by(tracking_id=item["tracking_id"]).first()
            if existing:
                continue

            history = item["history"]
            first_ts = now - timedelta(hours=history[0][3])
            last_status, last_location, _, last_hours = history[-1]
            last_ts = now - timedelta(hours=last_hours)

            shipment = Shipment(
                tracking_id=item["tracking_id"],
                customer_name=item["customer_name"],
                origin=item["origin"],
                destination=item["destination"],
                product_name=item["product_name"],
                quantity=item["quantity"],
                current_status=last_status,
                current_location=last_location,
                created_by=admin.id,
                created_at=first_ts,
                updated_at=last_ts,
            )
            db.session.add(shipment)
            db.session.flush()

            for status, location, notes, hours_ago in history:
                db.session.add(
                    ShipmentUpdate(
                        shipment_id=shipment.id,
                        status=status,
                        location=location,
                        notes=notes,
                        updated_by=admin.id,
                        updated_at=now - timedelta(hours=hours_ago),
                    )
                )
            created_count += 1

        db.session.commit()
        print(f"Seed complete. Inserted {created_count} sample shipments.")


if __name__ == "__main__":
    seed_database()
