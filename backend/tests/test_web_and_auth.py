"""Tests for frontend route serving, health check, auth login, and dashboard stats."""


def test_frontend_routes_and_health_check(client):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.get_json()["status"] == "ok"

    for path in ("/", "/track.html", "/driver.html", "/fleet.html", "/inventory.html", "/admin.html", "/css/styles.css", "/js/dashboard.js", "/js/driver.js", "/js/fleet.js", "/js/inventory.js"):
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 for {path}"

    fleet_api = client.get("/api/fleet/overview")
    assert fleet_api.status_code == 200
    assert fleet_api.get_json()["count"] == 2


def test_admin_login_and_me_endpoint(client):
    bad_login = client.post(
        "/api/auth/login",
        json={"username": "test_admin", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401

    good_login = client.post(
        "/api/auth/login",
        json={"username": "test_admin", "password": "paper-test-pass"},
    )
    assert good_login.status_code == 200
    token = good_login.get_json()["token"]

    me_resp = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    assert me_resp.get_json()["user"]["username"] == "test_admin"


def test_dashboard_stats_aggregation(client, admin_headers):
    created_ids = []
    for i in range(4):
        resp = client.post(
            "/api/shipments",
            json={
                "customer_name": f"Client {i}",
                "destination": "Scranton, PA",
                "product_name": "Copy Paper",
                "quantity": 5 + i,
            },
            headers=admin_headers,
        )
        created_ids.append(resp.get_json()["shipment"]["tracking_id"])

    client.patch(
        f"/api/shipments/{created_ids[0]}/status",
        json={"status": "Delivered", "location": "Client Site"},
        headers=admin_headers,
    )
    client.patch(
        f"/api/shipments/{created_ids[1]}/status",
        json={"status": "In Transit", "location": "Allentown Hub"},
        headers=admin_headers,
    )
    client.patch(
        f"/api/shipments/{created_ids[2]}/status",
        json={"status": "Delayed", "location": "I-80 Hold"},
        headers=admin_headers,
    )

    stats = client.get("/api/stats").get_json()
    assert stats["total"] == 4
    assert stats["delivered"] == 1
    assert stats["in_transit"] == 1
    assert stats["delayed"] == 1
    assert stats["created"] == 1
