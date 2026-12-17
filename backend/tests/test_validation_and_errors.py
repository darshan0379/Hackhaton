"""Tests for validation errors, invalid tracking IDs, auth, and DB failure handling."""

from sqlalchemy.exc import OperationalError

from app.extensions import db


def test_invalid_tracking_id_formats_and_not_found(client):
    # Malformed tracking ID
    bad_resp = client.get("/api/shipments/INVALID!!")
    assert bad_resp.status_code == 400
    assert "Invalid tracking ID" in bad_resp.get_json()["error"]

    # Well-formed tracking ID that does not exist
    missing_resp = client.get("/api/shipments/DM-2026-999999")
    assert missing_resp.status_code == 404
    assert "No shipment found" in missing_resp.get_json()["error"]


def test_invalid_shipment_create_data(client, admin_headers):
    # Missing required fields and invalid quantity
    resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "",
            "destination": "Buffalo, NY",
            "product_name": "Copy Paper",
            "quantity": -5,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 400
    body = resp.get_json()
    assert body["error"] == "Invalid shipment data."
    assert "customer_name" in body["details"]
    assert "quantity" in body["details"]


def test_invalid_status_update_payload(client, admin_headers):
    created = client.post(
        "/api/shipments",
        json={
            "customer_name": "Nashua Branch",
            "destination": "Nashua, NH",
            "product_name": "Legal Pads",
            "quantity": 18,
        },
        headers=admin_headers,
    ).get_json()["shipment"]

    resp = client.patch(
        f"/api/shipments/{created['tracking_id']}/status",
        json={"status": "LostInSpace", "location": ""},
        headers=admin_headers,
    )
    assert resp.status_code == 400
    details = resp.get_json()["details"]
    assert "status" in details
    assert "location" in details


def test_unauthenticated_admin_endpoints_rejected(client):
    resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "Test Co",
            "destination": "Scranton, PA",
            "product_name": "Paper",
            "quantity": 5,
        },
    )
    assert resp.status_code == 401


def test_database_connection_failure_returns_503(app, client, monkeypatch):
    def broken_query(*_args, **_kwargs):
        raise OperationalError("SELECT 1", {}, Exception("Simulated MySQL connection lost"))

    monkeypatch.setattr(db.session, "query", broken_query)
    resp = client.get("/api/stats")
    assert resp.status_code == 503
    assert "Unable to fetch shipment statistics" in resp.get_json()["error"]
