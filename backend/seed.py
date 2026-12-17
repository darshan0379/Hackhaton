"""Idempotent database seed script for users, drivers, shipments, GPS trails, and status history."""

import os
import sys
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[1]
load_dotenv(ROOT_DIR / ".env")

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    DemandHistory,
    Driver,
    Inventory,
    InventoryTransaction,
    Product,
    Shipment,
    ShipmentLocation,
    ShipmentUpdate,
    Supplier,
    User,
)
from app.models.user import utc_now  # noqa: E402
from app.services.forecasting_service import sync_restock_recommendation  # noqa: E402

SAMPLE_DRIVERS = [
    {
        "username": "darryl.philbin",
        "email": "darryl.philbin@dundermifflin.com",
        "password": os.environ.get("SEED_DRIVER_PASSWORD", "dunder-driver-1"),
        "full_name": "Darryl Philbin",
        "phone": "(570) 555-0142",
        "vehicle_number": "DM-VAN-04",
        "license_plate": "PA-DMP-404",
    },
    {
        "username": "dwight.schrute",
        "email": "dwight.schrute@dundermifflin.com",
        "password": os.environ.get("SEED_DRIVER_PASSWORD", "dunder-driver-1"),
        "full_name": "Dwight Schrute",
        "phone": "(570) 555-0188",
        "vehicle_number": "DM-TRK-07",
        "license_plate": "PA-BEET-07",
    },
]

SAMPLE_SHIPMENTS = [
    {
        "tracking_id": "DM-2026-100001",
        "access_code": "1001",
        "customer_name": "Vance Refrigeration",
        "origin": "Scranton, PA Warehouse",
        "origin_lat": 41.408969,
        "origin_lng": -75.662412,
        "destination": "Scranton Business Park, Suite 210",
        "dest_lat": 41.416500,
        "dest_lng": -75.641200,
        "product_name": "20lb Copy Paper (Cases)",
        "quantity": 40,
        "driver_username": "darryl.philbin",
        "locations": [
            (41.408969, -75.662412, 12.0, 0.0, 24),
            (41.412100, -75.653800, 10.0, 11.2, 5),
            (41.416500, -75.641200, 8.0, 0.0, 3),
        ],
        "history": [
            ("Created", "Scranton, PA Warehouse", "Order verified by warehouse team.", 48),
            ("Picked Up", "Scranton, PA Warehouse", "Loaded onto Delivery Van DM-VAN-04.", 24),
            ("Out for Delivery", "Scranton Business Park, PA", "Driver arriving at Suite 210.", 5),
            ("Delivered", "Scranton Business Park, Suite 210", "Signed by Bob Vance.", 3),
        ],
    },
    {
        "tracking_id": "DM-2026-100002",
        "access_code": "1002",
        "customer_name": "Lackawanna County School District",
        "origin": "Scranton, PA Warehouse",
        "origin_lat": 41.408969,
        "origin_lng": -75.662412,
        "destination": "Dunmore High School, PA",
        "dest_lat": 41.425850,
        "dest_lng": -75.622740,
        "product_name": "Recycled Printer Paper (Reams)",
        "quantity": 250,
        "driver_username": "darryl.philbin",
        "locations": [
            (41.408969, -75.662412, 14.0, 0.0, 12),
            (41.414800, -75.648500, 11.0, 14.5, 4),
            (41.420100, -75.635200, 9.0, 12.1, 1),
        ],
        "history": [
            ("Created", "Scranton, PA Warehouse", "Bulk educational order packed on pallets.", 24),
            ("Picked Up", "Scranton North Loading Dock", "Dispatched with regional driver.", 12),
            ("In Transit", "Scranton-Dunmore Express Route", "En route to Dunmore local hub.", 4),
            ("Out for Delivery", "Dunmore Local Depot, PA", "Out on morning school route truck.", 1),
        ],
    },
    {
        "tracking_id": "DM-2026-100003",
        "access_code": "1003",
        "customer_name": "Harper & Associates Law Firm",
        "origin": "Scranton, PA Warehouse",
        "origin_lat": 41.408969,
        "origin_lng": -75.662412,
        "destination": "Philadelphia, PA",
        "dest_lat": 39.952583,
        "dest_lng": -75.165222,
        "product_name": "Premium Cardstock 110lb (Boxes)",
        "quantity": 30,
        "driver_username": "darryl.philbin",
        "locations": [
            (41.408969, -75.662412, 15.0, 0.0, 12),
            (41.104500, -75.735100, 18.0, 26.8, 6),
            (40.608430, -75.490183, 12.0, 24.5, 2),
        ],
        "history": [
            ("Created", "Scranton, PA Warehouse", "Order queued for regional dispatch.", 18),
            ("Picked Up", "Scranton Freight Terminal", "Scanned onto I-476 South carrier.", 12),
            ("In Transit", "Allentown Distribution Hub, PA", "Cleared regional sorting facility.", 2),
        ],
    },
    {
        "tracking_id": "DM-2026-100004",
        "access_code": "1004",
        "customer_name": "Poor Richards Publishing",
        "origin": "Scranton, PA Warehouse",
        "origin_lat": 41.408969,
        "origin_lng": -75.662412,
        "destination": "New York, NY",
        "dest_lat": 40.712776,
        "dest_lng": -74.005974,
        "product_name": "Glossy Brochure Paper (Pallets)",
        "quantity": 12,
        "driver_username": "dwight.schrute",
        "locations": [
            (41.408969, -75.662412, 15.0, 0.0, 20),
            (40.986760, -75.194620, 22.0, 24.0, 14),
            (40.916500, -74.985200, 19.0, 0.0, 1),
        ],
        "history": [
            ("Created", "Scranton, PA Warehouse", "Palletized for NYC delivery.", 40),
            ("Picked Up", "Scranton Freight Terminal", "Departed eastbound on I-80.", 20),
            ("In Transit", "Stroudsburg, PA", "Crossing Delaware Water Gap.", 14),
            ("Delayed", "I-80 East Weigh Station, NJ (Weather Hold)", "Heavy sleet delaying highway transit.", 1),
        ],
    },
    {
        "tracking_id": "DM-2026-100005",
        "access_code": "1005",
        "customer_name": "Schrute Farms Bed & Breakfast",
        "origin": "Scranton, PA Warehouse",
        "origin_lat": 41.408969,
        "origin_lng": -75.662412,
        "destination": "Honesdale, PA",
        "dest_lat": 41.572860,
        "dest_lng": -75.258510,
        "product_name": "Heavyweight Parchment Stock (Packs)",
        "quantity": 15,
        "driver_username": "dwight.schrute",
        "locations": [
            (41.408969, -75.662412, 12.0, 0.0, 1),
        ],
        "history": [
            ("Created", "Scranton, PA Warehouse", "Specialty paper order packed.", 6),
            ("Picked Up", "Scranton North Loading Dock", "Picked up by courier DM-TRK-07.", 1),
        ],
    },
    {
        "tracking_id": "DM-2026-100006",
        "access_code": "1006",
        "customer_name": "Utica Civic Hospital",
        "origin": "Scranton, PA Warehouse",
        "origin_lat": 41.408969,
        "origin_lng": -75.662412,
        "destination": "Utica, NY",
        "dest_lat": 43.100903,
        "dest_lng": -75.232664,
        "product_name": "Medical Thermal Rolls & Legal Pads",
        "quantity": 85,
        "driver_username": "darryl.philbin",
        "locations": [],
        "history": [
            ("Created", "Scranton, PA Warehouse", "Awaiting morning freight manifest.", 1),
        ],
    },
]


def seed_database(reset: bool = False) -> None:
    """Create tables, admin/driver accounts, and sample GPS shipments if absent."""
    app = create_app()
    with app.app_context():
        if reset:
            db.drop_all()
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

        drivers_by_username: dict[str, Driver] = {}
        for d_info in SAMPLE_DRIVERS:
            u = User.query.filter_by(username=d_info["username"]).first()
            if not u:
                u = User(username=d_info["username"], email=d_info["email"], role="driver")
                u.set_password(d_info["password"])
                db.session.add(u)
                db.session.flush()
                print(f"Created driver user '{d_info['username']}'.")
            driver = Driver.query.filter_by(user_id=u.id).first()
            if not driver:
                driver = Driver(
                    user_id=u.id,
                    full_name=d_info["full_name"],
                    phone=d_info["phone"],
                    vehicle_number=d_info["vehicle_number"],
                    license_plate=d_info["license_plate"],
                )
                db.session.add(driver)
                db.session.flush()
            drivers_by_username[d_info["username"]] = driver

        now = utc_now()
        created_count = 0
        for item in SAMPLE_SHIPMENTS:
            existing = Shipment.query.filter_by(tracking_id=item["tracking_id"]).first()
            if existing:
                continue

            history = item["history"]
            locs = item["locations"]
            first_ts = now - timedelta(hours=history[0][3])
            last_status, last_location, _, last_hours = history[-1]
            last_ts = now - timedelta(hours=last_hours)
            assigned_driver = drivers_by_username.get(item["driver_username"])

            latest_lat = locs[-1][0] if locs else None
            latest_lng = locs[-1][1] if locs else None
            latest_acc = locs[-1][2] if locs else None
            latest_spd = locs[-1][3] if locs else None
            latest_gps_at = (now - timedelta(hours=locs[-1][4])) if locs else None

            shipment = Shipment(
                tracking_id=item["tracking_id"],
                access_code=item["access_code"],
                customer_name=item["customer_name"],
                origin=item["origin"],
                origin_lat=item["origin_lat"],
                origin_lng=item["origin_lng"],
                destination=item["destination"],
                dest_lat=item["dest_lat"],
                dest_lng=item["dest_lng"],
                product_name=item["product_name"],
                quantity=item["quantity"],
                driver_id=assigned_driver.id if assigned_driver else None,
                current_status=last_status,
                current_location=last_location,
                latest_lat=latest_lat,
                latest_lng=latest_lng,
                latest_accuracy=latest_acc,
                latest_speed=latest_spd,
                latest_gps_at=latest_gps_at,
                tracking_active=False,
                is_simulated=False,
                eta_status="arrived" if last_status == "Delivered" else ("stale" if locs else "unavailable"),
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

            for lat, lng, acc, spd, hours_ago in locs:
                ts = now - timedelta(hours=hours_ago)
                db.session.add(
                    ShipmentLocation(
                        shipment_id=shipment.id,
                        driver_id=assigned_driver.id if assigned_driver else None,
                        latitude=lat,
                        longitude=lng,
                        accuracy=acc,
                        speed=spd,
                        is_simulated=False,
                        recorded_at=ts,
                        received_at=ts,
                    )
                )

            created_count += 1

        db.session.commit()
        print(f"Seed complete. Inserted {created_count} sample shipments.")

        # ------------------------------------------------------------------
        # Checkpoint 2: Suppliers, Products, Inventory & Simulated Demand
        # ------------------------------------------------------------------
        sample_suppliers = [
            {
                "name": "Hammermill Paper Co.",
                "contact_name": "Karen Filippelli",
                "email": "orders@hammermill.example",
                "phone": "(814) 555-0190",
                "lead_time_days": 3,
            },
            {
                "name": "Mohawk Fine Papers",
                "contact_name": "Andy Bernard",
                "email": "supply@mohawk.example",
                "phone": "(518) 555-0123",
                "lead_time_days": 5,
            },
            {
                "name": "Georgia-Pacific Logistics",
                "contact_name": "Nate Nickerson",
                "email": "freight@gp.example",
                "phone": "(404) 555-0177",
                "lead_time_days": 2,
            },
        ]
        suppliers_map: dict[str, Supplier] = {}
        for s_info in sample_suppliers:
            sup = Supplier.query.filter_by(name=s_info["name"]).first()
            if not sup:
                sup = Supplier(**s_info)
                db.session.add(sup)
                db.session.flush()
            suppliers_map[s_info["name"]] = sup

        sample_products = [
            {
                "sku": "DM-A4-001",
                "name": "A4 Paper",
                "category": "Copy & Printer Paper",
                "unit": "packs",
                "supplier": "Hammermill Paper Co.",
                "stock": 120,
                "min_threshold": 100,
                "safety_stock": 50,
                "daily_series": [58, 62, 59, 61, 60, 57, 63, 60, 59, 61, 60, 62, 58, 60],
            },
            {
                "sku": "DM-CP20-002",
                "name": "20lb Copy Paper (Cases)",
                "category": "Copy & Printer Paper",
                "unit": "cases",
                "supplier": "Hammermill Paper Co.",
                "stock": 42,
                "min_threshold": 50,
                "safety_stock": 25,
                "daily_series": [14, 16, 15, 18, 15, 17, 15, 16, 14, 15, 16, 15, 17, 15],
            },
            {
                "sku": "DM-CARD-003",
                "name": "Premium Cardstock 110lb",
                "category": "Specialty Stock",
                "unit": "boxes",
                "supplier": "Mohawk Fine Papers",
                "stock": 95,
                "min_threshold": 40,
                "safety_stock": 30,
                "daily_series": [10, 12, 11, 9, 13, 12, 11, 10, 12, 11, 12, 10, 11, 12],
            },
            {
                "sku": "DM-RECY-004",
                "name": "Recycled Printer Paper",
                "category": "Eco Paper",
                "unit": "reams",
                "supplier": "Georgia-Pacific Logistics",
                "stock": 620,
                "min_threshold": 120,
                "safety_stock": 60,
                "daily_series": [18, 20, 19, 22, 21, 18, 20, 19, 21, 20, 19, 22, 20, 20],
            },
            {
                "sku": "DM-THERM-005",
                "name": "Medical Thermal Rolls",
                "category": "Specialty Rolls",
                "unit": "rolls",
                "supplier": "Georgia-Pacific Logistics",
                "stock": 140,
                "min_threshold": 40,
                "safety_stock": 20,
                "daily_series": [],  # Intentionally empty to demonstrate insufficient history handling
            },
        ]

        today_date = now.date()
        seeded_products = 0
        a4_product = None
        for p_info in sample_products:
            prod = Product.query.filter_by(sku=p_info["sku"]).first()
            if not prod:
                sup = suppliers_map[p_info["supplier"]]
                prod = Product(
                    sku=p_info["sku"],
                    name=p_info["name"],
                    category=p_info["category"],
                    unit=p_info["unit"],
                    supplier_id=sup.id,
                )
                db.session.add(prod)
                db.session.flush()

                inv = Inventory(
                    product_id=prod.id,
                    available_stock=p_info["stock"],
                    minimum_threshold=p_info["min_threshold"],
                    safety_stock=p_info["safety_stock"],
                )
                db.session.add(inv)

                db.session.add(
                    InventoryTransaction(
                        product_id=prod.id,
                        transaction_type="incoming",
                        quantity=p_info["stock"] + 60,
                        balance_after=p_info["stock"] + 60,
                        notes="Initial warehouse receiving (seeded demo data).",
                        created_by=admin.id,
                        created_at=now - timedelta(days=3),
                    )
                )
                db.session.add(
                    InventoryTransaction(
                        product_id=prod.id,
                        transaction_type="outgoing",
                        quantity=60,
                        balance_after=p_info["stock"],
                        notes="Recent outgoing fulfillment batch.",
                        created_by=admin.id,
                        created_at=now - timedelta(hours=6),
                    )
                )

                for idx, qty in enumerate(p_info["daily_series"]):
                    days_back = len(p_info["daily_series"]) - idx
                    db.session.add(
                        DemandHistory(
                            product_id=prod.id,
                            recorded_date=today_date - timedelta(days=days_back),
                            quantity_consumed=float(qty),
                            period_type="daily",
                            is_simulated=True,
                            notes="Simulated historical demand for hackathon forecast demo.",
                        )
                    )

                db.session.flush()
                db.session.refresh(prod)
                sync_restock_recommendation(prod)
                seeded_products += 1
            if p_info["sku"] == "DM-A4-001":
                a4_product = prod

        # Sample incoming supplier shipment linked to A4 Paper (auto-restocks when marked Delivered)
        if a4_product and not Shipment.query.filter_by(tracking_id="DM-2026-100007").first():
            darryl = drivers_by_username.get("darryl.philbin")
            incoming = Shipment(
                tracking_id="DM-2026-100007",
                access_code="1007",
                customer_name="Dunder Mifflin Scranton Warehouse (Incoming Restock)",
                origin="Hammermill Mill, Erie, PA",
                origin_lat=42.129224,
                origin_lng=-80.085059,
                destination="Scranton, PA Warehouse",
                dest_lat=41.408969,
                dest_lng=-75.662412,
                product_name="A4 Paper",
                quantity=500,
                product_id=a4_product.id,
                shipment_type="incoming",
                inventory_synced=False,
                driver_id=darryl.id if darryl else None,
                current_status="In Transit",
                current_location="Williamsport Freight Corridor, PA",
                latest_lat=41.241190,
                latest_lng=-77.001079,
                latest_accuracy=14.0,
                latest_speed=24.0,
                latest_gps_at=now - timedelta(minutes=20),
                tracking_active=False,
                is_simulated=False,
                eta_status="stale",
                created_by=admin.id,
                created_at=now - timedelta(hours=10),
                updated_at=now - timedelta(minutes=20),
            )
            db.session.add(incoming)
            db.session.flush()
            db.session.add(
                ShipmentUpdate(
                    shipment_id=incoming.id,
                    status="In Transit",
                    location="Williamsport Freight Corridor, PA",
                    notes="Incoming 500 packs A4 Paper restock shipment en route to Scranton.",
                    updated_by=admin.id,
                    updated_at=now - timedelta(minutes=20),
                )
            )

        db.session.commit()
        print(f"Checkpoint 2 seed complete. Inserted {seeded_products} inventory products.")


if __name__ == "__main__":
    seed_database(reset="--reset" in sys.argv)
