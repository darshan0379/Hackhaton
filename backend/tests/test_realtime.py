"""Tests for real-time Flask-SocketIO dashboard and tracking broadcasts."""


def test_realtime_dashboard_and_tracking_updates(client, admin_headers, socket_client):
    assert socket_client.is_connected()
    # Clear any initial connect packets
    socket_client.get_received()

    # 1. Create a shipment and verify broadcast events
    create_resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "Poor Richards Publishing",
            "destination": "New York, NY",
            "product_name": "Brochure Paper",
            "quantity": 15,
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    tracking_id = create_resp.get_json()["shipment"]["tracking_id"]

    events = socket_client.get_received()
    event_names = [e["name"] for e in events]
    assert "shipment_created" in event_names
    assert "stats_updated" in event_names

    stats_event = next(e for e in events if e["name"] == "stats_updated")
    assert stats_event["args"][0]["total"] == 1
    assert stats_event["args"][0]["created"] == 1

    # 2. Join tracking room for that specific shipment
    socket_client.emit("join_tracking", {"tracking_id": tracking_id})
    socket_client.get_received()

    # 3. Update status to In Transit and verify targeted + dashboard events
    patch_resp = client.patch(
        f"/api/shipments/{tracking_id}/status",
        json={
            "status": "In Transit",
            "location": "Stroudsburg, PA",
            "notes": "Departed I-80 East",
        },
        headers=admin_headers,
    )
    assert patch_resp.status_code == 200

    update_events = socket_client.get_received()
    update_names = [e["name"] for e in update_events]
    assert "shipment_updated" in update_names
    assert "tracking_alert" in update_names
    assert "stats_updated" in update_names

    alert = next(e for e in update_events if e["name"] == "tracking_alert")
    assert alert["args"][0]["shipment"]["current_status"] == "In Transit"
    assert alert["args"][0]["shipment"]["current_location"] == "Stroudsburg, PA"

    latest_stats = next(e for e in update_events if e["name"] == "stats_updated")
    assert latest_stats["args"][0]["in_transit"] == 1
