"""Tests for authorized SocketIO rooms, isolated multi-shipment tracking, and live GPS broadcasts."""

from app.extensions import socketio


def test_realtime_dashboard_and_authorized_tracking_updates(app, client, admin_headers, driver1_info, socket_client):
    assert socket_client.is_connected()
    socket_client.get_received()

    # 1. Create a shipment assigned to driver 1
    create_resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "Poor Richards Publishing",
            "destination": "New York, NY",
            "product_name": "Brochure Paper",
            "quantity": 15,
            "driver_id": driver1_info["driver_id"],
            "access_code": "4321",
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    tracking_id = create_resp.get_json()["shipment"]["tracking_id"]

    events = socket_client.get_received()
    event_names = [e["name"] for e in events]
    assert "shipment_created" in event_names
    assert "stats_updated" in event_names

    # 2. Unauthorized SocketIO room join without valid tracking_token must be rejected
    socket_client.emit("join_tracking", {"tracking_id": tracking_id, "tracking_token": "forged-token"})
    unauth_events = socket_client.get_received()
    assert any(e["name"] == "tracking_error" for e in unauth_events)

    # 3. Authorize customer via /api/track/<id>?code=4321 and join room
    track_resp = client.get(f"/api/track/{tracking_id}?code=4321")
    assert track_resp.status_code == 200
    tracking_token = track_resp.get_json()["tracking_token"]

    socket_client.emit("join_tracking", {"tracking_id": tracking_id, "tracking_token": tracking_token})
    joined_events = socket_client.get_received()
    assert any(e["name"] == "tracking_joined" for e in joined_events)

    # 4. Push live GPS coordinate as assigned driver and verify targeted room update
    gps_resp = client.post(
        f"/api/driver/shipments/{tracking_id}/location",
        json={
            "latitude": 40.98676,
            "longitude": -75.19462,
            "accuracy": 12.0,
            "speed": 22.0,
        },
        headers=driver1_info["headers"],
    )
    assert gps_resp.status_code == 200

    gps_events = socket_client.get_received()
    gps_event = next((e for e in gps_events if e["name"] == "gps_location_updated"), None)
    assert gps_event is not None
    assert gps_event["args"][0]["location"]["latitude"] == 40.98676
    assert gps_event["args"][0]["shipment"]["tracking_id"] == tracking_id


def test_multiple_shipment_sessions_do_not_leak_locations(app, client, admin_headers, driver1_info, driver2_info):
    # Create two separate shipments with different access codes and drivers
    s1 = client.post(
        "/api/shipments",
        json={
            "customer_name": "Customer Alpha",
            "destination": "Dunmore, PA",
            "product_name": "Copy Paper",
            "quantity": 10,
            "driver_id": driver1_info["driver_id"],
            "access_code": "1111",
        },
        headers=admin_headers,
    ).get_json()["shipment"]

    s2 = client.post(
        "/api/shipments",
        json={
            "customer_name": "Customer Beta",
            "destination": "Utica, NY",
            "product_name": "Legal Pads",
            "quantity": 20,
            "driver_id": driver2_info["driver_id"],
            "access_code": "2222",
        },
        headers=admin_headers,
    ).get_json()["shipment"]

    token1 = client.get(f"/api/track/{s1['tracking_id']}?code=1111").get_json()["tracking_token"]
    token2 = client.get(f"/api/track/{s2['tracking_id']}?code=2222").get_json()["tracking_token"]

    sock_a = socketio.test_client(app)
    sock_b = socketio.test_client(app)
    try:
        sock_a.emit("join_tracking", {"tracking_id": s1["tracking_id"], "tracking_token": token1})
        sock_b.emit("join_tracking", {"tracking_id": s2["tracking_id"], "tracking_token": token2})
        sock_a.get_received()
        sock_b.get_received()

        # Driver 1 transmits GPS for Shipment 1
        client.post(
            f"/api/driver/shipments/{s1['tracking_id']}/location",
            json={"latitude": 41.415, "longitude": -75.640, "accuracy": 10.0, "speed": 14.0},
            headers=driver1_info["headers"],
        )

        events_a = sock_a.get_received()
        events_b = sock_b.get_received()
        assert any(e["name"] == "gps_location_updated" for e in events_a)
        assert not any(e["name"] == "gps_location_updated" for e in events_b)
    finally:
        sock_a.disconnect()
        sock_b.disconnect()
