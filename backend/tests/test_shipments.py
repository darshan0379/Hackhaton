"""Tests for shipment creation, unique tracking IDs, search, status updates, and history."""

from app.models import Shipment, ShipmentUpdate
from app.services.tracking_service import generate_unique_tracking_id


def test_create_shipment_and_initial_history(client, admin_headers):
    payload = {
        "customer_name": "Vance Refrigeration",
        "destination": "Scranton Business Park, Suite 210",
        "product_name": "20lb Copy Paper (Cases)",
        "quantity": 25,
        "notes": "Packed by Darryl.",
    }
    resp = client.post("/api/shipments", json=payload, headers=admin_headers)
    assert resp.status_code == 201

    data = resp.get_json()["shipment"]
    assert data["tracking_id"].startswith("DM-")
    assert data["customer_name"] == "Vance Refrigeration"
    assert data["current_status"] == "Created"
    assert data["quantity"] == 25
    assert len(data["history"]) == 1
    assert data["history"][0]["status"] == "Created"
    assert data["history"][0]["notes"] == "Packed by Darryl."


def test_unique_tracking_id_generation(app):
    with app.app_context():
        generated = {generate_unique_tracking_id() for _ in range(30)}
        assert len(generated) == 30
        for tid in generated:
            assert tid.startswith("DM-")
            assert len(tid) == 14


def test_search_shipments_by_tracking_id_and_customer(client, admin_headers):
    resp1 = client.post(
        "/api/shipments",
        json={
            "customer_name": "Schrute Farms",
            "destination": "Honesdale, PA",
            "product_name": "Parchment Paper",
            "quantity": 10,
        },
        headers=admin_headers,
    )
    resp2 = client.post(
        "/api/shipments",
        json={
            "customer_name": "Utica Hospital",
            "destination": "Utica, NY",
            "product_name": "Thermal Rolls",
            "quantity": 50,
        },
        headers=admin_headers,
    )
    tid1 = resp1.get_json()["shipment"]["tracking_id"]
    tid2 = resp2.get_json()["shipment"]["tracking_id"]

    # Search by exact tracking ID endpoint
    lookup = client.get(f"/api/shipments/{tid1}")
    assert lookup.status_code == 200
    assert lookup.get_json()["shipment"]["customer_name"] == "Schrute Farms"

    # Search by partial customer name via list endpoint
    list_resp = client.get("/api/shipments?search=Utica")
    assert list_resp.status_code == 200
    results = list_resp.get_json()["shipments"]
    assert len(results) == 1
    assert results[0]["tracking_id"] == tid2


def test_update_shipment_status_preserves_history(app, client, admin_headers):
    create_resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "Harper Law Firm",
            "destination": "Philadelphia, PA",
            "product_name": "Premium Cardstock",
            "quantity": 12,
        },
        headers=admin_headers,
    )
    tracking_id = create_resp.get_json()["shipment"]["tracking_id"]

    updates = [
        ("Picked Up", "Scranton Freight Dock", "Loaded on truck #9"),
        ("In Transit", "Allentown Hub, PA", "Cleared sorting hub"),
        ("Delayed", "I-476 South Mile 32", "Heavy fog hold"),
        ("Delivered", "Philadelphia, PA", "Signed at reception"),
    ]
    for status, location, notes in updates:
        res = client.patch(
            f"/api/shipments/{tracking_id}/status",
            json={"status": status, "location": location, "notes": notes},
            headers=admin_headers,
        )
        assert res.status_code == 200
        updated = res.get_json()["shipment"]
        assert updated["current_status"] == status
        assert updated["current_location"] == location

    # Verify full append-only history (1 initial Created + 4 updates = 5 entries)
    detail_resp = client.get(f"/api/shipments/{tracking_id}")
    assert detail_resp.status_code == 200
    history = detail_resp.get_json()["shipment"]["history"]
    assert [entry["status"] for entry in history] == [
        "Created",
        "Picked Up",
        "In Transit",
        "Delayed",
        "Delivered",
    ]

    with app.app_context():
        shipment = Shipment.query.filter_by(tracking_id=tracking_id).first()
        assert ShipmentUpdate.query.filter_by(shipment_id=shipment.id).count() == 5
