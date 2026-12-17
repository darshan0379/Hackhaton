"""End-to-end tests for Separate Driver Module, RBAC, assignments, live admin map & SocketIO events."""

from app.extensions import socketio
from app.models import DriverAssignment, DriverLocation, ShipmentLocation


def test_complete_admin_assign_driver_accept_gps_workflow_and_inventory(
    app, client, admin_headers, driver1_info, driver2_info
):
    # Setup authenticated Admin & Driver SocketIO clients
    admin_sock = socketio.test_client(app)
    drv1_sock = socketio.test_client(app)
    try:
        admin_sock.emit("join_admin_room", {"token": admin_headers["Authorization"].split(" ")[1]})
        drv1_sock.emit("join_driver_room", {"token": driver1_info["headers"]["Authorization"].split(" ")[1]})
        assert any(e["name"] == "admin_joined" for e in admin_sock.get_received())
        assert any(e["name"] == "driver_joined" for e in drv1_sock.get_received())

        # Create incoming inventory product for Checkpoint 2 sync verification
        prod = client.post(
            "/api/inventory/products",
            json={
                "name": "A4 Bond Paper",
                "sku": "DM-A4-WF",
                "category": "Paper",
                "unit": "packs",
                "available_stock": 40,
                "minimum_threshold": 30,
                "safety_stock": 15,
            },
            headers=admin_headers,
        ).get_json()["product"]

        # 1. Admin creates an incoming shipment (unassigned initially)
        ship = client.post(
            "/api/shipments",
            json={
                "customer_name": "Scranton Warehouse",
                "customer_phone": "+1-570-555-0199",
                "origin": "Delhi",
                "destination": "Karnataka",
                "product_name": "A4 Bond Paper",
                "quantity": 60,
                "product_id": prod["id"],
                "shipment_type": "incoming",
            },
            headers=admin_headers,
        ).get_json()["shipment"]
        tid = ship["tracking_id"]
        assert ship["assignment_status"] == "Unassigned"

        # 2. Admin assigns Driver 1 -> Driver 1 & Admin receive SocketIO notifications immediately
        admin_sock.get_received()
        drv1_sock.get_received()
        assign_resp = client.post(
            f"/api/shipments/{tid}/assign",
            json={"driver_id": driver1_info["driver_id"]},
            headers=admin_headers,
        )
        assert assign_resp.status_code == 200
        assert assign_resp.get_json()["shipment"]["assignment_status"] == "Awaiting Driver Acceptance"

        admin_events = [e["name"] for e in admin_sock.get_received()]
        drv1_events = [e["name"] for e in drv1_sock.get_received()]
        assert "shipment_assigned" in admin_events
        assert "driver_assignment_received" in drv1_events

        # Unrelated Driver 2 cannot accept Driver 1's assignment or view Driver 1's route (403)
        other_accept = client.post(f"/api/driver/assignments/{tid}/accept", headers=driver2_info["headers"])
        assert other_accept.status_code == 403
        other_route = client.get(f"/api/driver/shipments/{tid}/route", headers=driver2_info["headers"])
        assert other_route.status_code == 403

        # Driver 1 can inspect route distance/waypoints before accepting
        d1_route = client.get(f"/api/driver/shipments/{tid}/route", headers=driver1_info["headers"])
        assert d1_route.status_code == 200
        assert d1_route.get_json()["distance_m"] > 0
        assert len(d1_route.get_json()["waypoints"]) >= 2

        # 3. Driver 1 accepts -> Admin notified immediately + accepted_at stored
        accept_resp = client.post(f"/api/driver/assignments/{tid}/accept", headers=driver1_info["headers"])
        assert accept_resp.status_code == 200
        accepted_ship = accept_resp.get_json()["shipment"]
        assert accepted_ship["assignment_status"] == "Driver Accepted"
        assert accepted_ship["accepted_at"] is not None
        assert any(e["name"] == "driver_accepted" for e in admin_sock.get_received())

        # Double-accept blocked (409)
        dup_accept = client.post(f"/api/driver/assignments/{tid}/accept", headers=driver1_info["headers"])
        assert dup_accept.status_code == 409

        # 4. Driver 1 starts GPS tracking & pushes coordinates -> Admin receives driver_location_updated
        assert client.post(f"/api/driver/shipments/{tid}/start", headers=driver1_info["headers"]).status_code == 200
        admin_sock.get_received()
        gps_resp = client.post(
            f"/api/driver/shipments/{tid}/location",
            json={"latitude": 28.6139, "longitude": 77.2090, "accuracy": 10.0, "speed": 18.0},
            headers=driver1_info["headers"],
        )
        assert gps_resp.status_code == 200
        assert any(e["name"] == "driver_location_updated" for e in admin_sock.get_received())

        with app.app_context():
            assert DriverLocation.query.count() == 1
            assert ShipmentLocation.query.count() == 1

        # 5. Validated delivery status workflow transitions -> Admin receives delivery_status_updated & shipment_delivered
        # Invalid jump from In Transit -> Created must fail (400)
        bad_trans = client.patch(
            f"/api/driver/shipments/{tid}/status",
            json={"status": "Created", "location": "Delhi"},
            headers=driver1_info["headers"],
        )
        assert bad_trans.status_code == 400

        for st in ("Out for Delivery", "Delivered"):
            res = client.patch(
                f"/api/driver/shipments/{tid}/status",
                json={"status": st, "location": "Karnataka Hub"},
                headers=driver1_info["headers"],
            )
            assert res.status_code == 200

        post_deliv_events = [e["name"] for e in admin_sock.get_received()]
        assert "delivery_status_updated" in post_deliv_events
        assert "shipment_delivered" in post_deliv_events

        # Incoming inventory synced once (40 + 60 = 100)
        hist = client.get(f"/api/inventory/products/{prod['id']}/history").get_json()
        assert hist["inventory"]["available_stock"] == 100
    finally:
        admin_sock.disconnect()
        drv1_sock.disconnect()


def test_driver_rejects_and_admin_reassigns_to_second_driver(app, client, admin_headers, driver1_info, driver2_info):
    admin_sock = socketio.test_client(app)
    drv2_sock = socketio.test_client(app)
    try:
        admin_sock.emit("join_admin_room", {"token": admin_headers["Authorization"].split(" ")[1]})
        drv2_sock.emit("join_driver_room", {"token": driver2_info["headers"]["Authorization"].split(" ")[1]})
        admin_sock.get_received()
        drv2_sock.get_received()

        ship = client.post(
            "/api/shipments",
            json={
                "customer_name": "Schrute Farms",
                "origin": "Mumbai",
                "destination": "Pune",
                "product_name": "Parchment Paper",
                "quantity": 15,
                "driver_id": driver1_info["driver_id"],
            },
            headers=admin_headers,
        ).get_json()["shipment"]
        tid = ship["tracking_id"]

        # Driver 1 rejects with reason
        rej_resp = client.post(
            f"/api/driver/assignments/{tid}/reject",
            json={"reason": "Vehicle tire flat"},
            headers=driver1_info["headers"],
        )
        assert rej_resp.status_code == 200
        rej_ship = rej_resp.get_json()["shipment"]
        assert rej_ship["assignment_status"] == "Rejected"
        assert rej_ship["rejection_reason"] == "Vehicle tire flat"
        assert rej_ship["driver_id"] is None

        admin_events = admin_sock.get_received()
        assert any(e["name"] == "driver_rejected" for e in admin_events)

        # Admin reassigns to Driver 2 -> Driver 2 notified and accepts
        reassign = client.post(
            f"/api/shipments/{tid}/assign",
            json={"driver_id": driver2_info["driver_id"]},
            headers=admin_headers,
        )
        assert reassign.status_code == 200
        assert any(e["name"] == "driver_assignment_received" for e in drv2_sock.get_received())

        accept2 = client.post(f"/api/driver/assignments/{tid}/accept", headers=driver2_info["headers"])
        assert accept2.status_code == 200
        assert accept2.get_json()["shipment"]["driver_id"] == driver2_info["driver_id"]

        with app.app_context():
            assert DriverAssignment.query.filter_by(shipment_id=ship["id"]).count() == 2
    finally:
        admin_sock.disconnect()
        drv2_sock.disconnect()


def test_rbac_and_multiple_simultaneous_drivers_on_admin_fleet_map(app, client, admin_headers, driver1_info, driver2_info):
    # Customers/unauthenticated cannot access admin or driver endpoints
    assert client.get("/api/admin/fleet").status_code == 401
    assert client.get("/api/admin/fleet", headers=driver1_info["headers"]).status_code == 403
    assert client.post("/api/shipments/DM-2026-100001/assign", json={"driver_id": 1}, headers=driver1_info["headers"]).status_code == 403

    # Unauthorized SocketIO admin/driver room joins rejected
    sock = socketio.test_client(app)
    try:
        sock.emit("join_admin_room", {"token": driver1_info["headers"]["Authorization"].split(" ")[1]})
        assert any(e["name"] == "auth_error" for e in sock.get_received())

        sock.emit("join_driver_room", {"token": admin_headers["Authorization"].split(" ")[1]})
        assert any(e["name"] == "auth_error" for e in sock.get_received())
    finally:
        sock.disconnect()

    # Create and activate two simultaneous drivers on two shipments
    s1 = client.post(
        "/api/shipments",
        json={"customer_name": "Alpha", "origin": "Delhi", "destination": "Karnataka", "product_name": "Paper", "quantity": 5, "driver_id": driver1_info["driver_id"]},
        headers=admin_headers,
    ).get_json()["shipment"]
    s2 = client.post(
        "/api/shipments",
        json={"customer_name": "Beta", "origin": "Mumbai", "destination": "Pune", "product_name": "Paper", "quantity": 8, "driver_id": driver2_info["driver_id"]},
        headers=admin_headers,
    ).get_json()["shipment"]

    client.post(f"/api/driver/assignments/{s1['tracking_id']}/accept", headers=driver1_info["headers"])
    client.post(f"/api/driver/assignments/{s2['tracking_id']}/accept", headers=driver2_info["headers"])
    client.post(f"/api/driver/shipments/{s1['tracking_id']}/location", json={"latitude": 28.61, "longitude": 77.20}, headers=driver1_info["headers"])
    client.post(f"/api/driver/shipments/{s2['tracking_id']}/location", json={"latitude": 19.07, "longitude": 72.87}, headers=driver2_info["headers"])

    fleet = client.get("/api/admin/fleet", headers=admin_headers)
    assert fleet.status_code == 200
    body = fleet.get_json()
    assert len(body["active_deliveries"]) == 2
    assert len(body["drivers"]) == 2
