"""Tests for GPS ingestion, authorization, OSRM/fallback ETA, stale detection, and Demo Mode."""

from datetime import timedelta

import requests

from app.extensions import db
from app.models import Shipment
from app.models.user import utc_now


def _create_assigned_shipment(client, admin_headers, driver_id, access_code="7777"):
    resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "Lackawanna Schools",
            "origin": "Scranton, PA Warehouse",
            "origin_lat": 41.408969,
            "origin_lng": -75.662412,
            "destination": "Philadelphia, PA",
            "dest_lat": 39.952583,
            "dest_lng": -75.165222,
            "product_name": "Copy Paper",
            "quantity": 100,
            "driver_id": driver_id,
            "access_code": access_code,
        },
        headers=admin_headers,
    )
    assert resp.status_code == 201
    return resp.get_json()["shipment"]


def test_unauthorized_driver_cannot_update_another_drivers_shipment(client, admin_headers, driver1_info, driver2_info):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"])
    tid = shipment["tracking_id"]

    # Driver 2 attempts to start or push GPS for Driver 1's shipment -> 403
    start_resp = client.post(f"/api/driver/shipments/{tid}/start", headers=driver2_info["headers"])
    assert start_resp.status_code == 403

    gps_resp = client.post(
        f"/api/driver/shipments/{tid}/location",
        json={"latitude": 41.2, "longitude": -75.5, "accuracy": 10},
        headers=driver2_info["headers"],
    )
    assert gps_resp.status_code == 403

    status_resp = client.patch(
        f"/api/driver/shipments/{tid}/status",
        json={"status": "Delivered", "location": "Philadelphia, PA"},
        headers=driver2_info["headers"],
    )
    assert status_resp.status_code == 403


def test_invalid_gps_coordinates_rejected(client, admin_headers, driver1_info):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"])
    tid = shipment["tracking_id"]

    bad_resp = client.post(
        f"/api/driver/shipments/{tid}/location",
        json={"latitude": 120.5, "longitude": -200.0, "accuracy": -5},
        headers=driver1_info["headers"],
    )
    assert bad_resp.status_code == 400
    details = bad_resp.get_json()["details"]
    assert "latitude" in details
    assert "longitude" in details
    assert "accuracy" in details


def test_customer_tracking_by_tracking_id_returns_route_and_room_token(client, admin_headers, driver1_info):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"])
    tid = shipment["tracking_id"]

    # Invalid/missing tracking ID rejected cleanly
    assert client.get("/api/track/INVALID!!").status_code == 400
    assert client.get("/api/track/DM-2026-999999").status_code == 404

    # Valid tracking ID succeeds without requiring a separate access code
    valid_resp = client.get(f"/api/track/{tid}")
    assert valid_resp.status_code == 200
    body = valid_resp.get_json()
    assert body["tracking_token"]
    assert body["planned_route"]["distance_m"] > 0


def test_eta_calculation_with_osrm_and_fallback_plus_stopped_vehicle(client, admin_headers, driver1_info, monkeypatch):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"], access_code="5544")
    tid = shipment["tracking_id"]

    class FakeOSRMResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 120500.0,
                        "duration": 5400.0,
                        "geometry": {
                            "coordinates": [
                                [-75.662412, 41.408969],
                                [-75.490183, 40.608430],
                                [-75.165222, 39.952583],
                            ]
                        },
                    }
                ],
            }

    monkeypatch.setattr(requests, "get", lambda *_a, **_kw: FakeOSRMResp())

    # Moving vehicle -> live ETA from OSRM
    res1 = client.post(
        f"/api/driver/shipments/{tid}/location",
        json={"latitude": 40.608430, "longitude": -75.490183, "accuracy": 15.0, "speed": 25.0},
        headers=driver1_info["headers"],
    )
    assert res1.status_code == 200
    s1 = res1.get_json()["shipment"]
    assert s1["eta_status"] == "live"
    assert s1["remaining_distance_m"] == 120500.0
    assert s1["eta_seconds"] == 5400

    # Stopped vehicle (speed < 0.5 m/s) -> eta_status == 'stopped'
    res2 = client.post(
        f"/api/driver/shipments/{tid}/location",
        json={"latitude": 40.608430, "longitude": -75.490183, "accuracy": 15.0, "speed": 0.0},
        headers=driver1_info["headers"],
    )
    assert res2.status_code == 200
    s2 = res2.get_json()["shipment"]
    assert s2["eta_status"] == "stopped"
    assert "stopped" in res2.get_json()["eta_note"].lower()


def test_stale_gps_detection_and_stop_tracking(app, client, admin_headers, driver1_info):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"], access_code="3322")
    tid = shipment["tracking_id"]

    # Start delivery & push initial GPS fix
    assert client.post(f"/api/driver/shipments/{tid}/start", headers=driver1_info["headers"]).status_code == 200
    assert (
        client.post(
            f"/api/driver/shipments/{tid}/location",
            json={"latitude": 41.0, "longitude": -75.5, "accuracy": 12.0, "speed": 20.0},
            headers=driver1_info["headers"],
        ).status_code
        == 200
    )

    # Stop tracking -> freshness becomes stale rather than pretending live
    stop_resp = client.post(f"/api/driver/shipments/{tid}/stop", headers=driver1_info["headers"])
    assert stop_resp.status_code == 200
    assert stop_resp.get_json()["shipment"]["tracking_active"] is False

    # Age latest_gps_at beyond STALE_GPS_SECONDS (30s)
    with app.app_context():
        row = Shipment.query.filter_by(tracking_id=tid).first()
        row.latest_gps_at = utc_now() - timedelta(minutes=5)
        db.session.commit()

    track_resp = client.get(f"/api/track/{tid}?code=3322").get_json()
    assert track_resp["shipment"]["gps_freshness"]["is_stale"] is True
    assert track_resp["shipment"]["gps_freshness"]["status"] == "stale"
    assert track_resp["shipment"]["eta_status"] == "stale"


def test_delivered_auto_stops_tracking_and_blocks_further_gps(client, admin_headers, driver1_info):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"])
    tid = shipment["tracking_id"]

    client.post(f"/api/driver/shipments/{tid}/start", headers=driver1_info["headers"])
    done = client.patch(
        f"/api/driver/shipments/{tid}/status",
        json={"status": "Delivered", "location": "Philadelphia, PA"},
        headers=driver1_info["headers"],
    )
    assert done.status_code == 200
    assert done.get_json()["shipment"]["tracking_active"] is False
    assert done.get_json()["shipment"]["eta_status"] == "arrived"

    # Further GPS coordinates after delivery are rejected cleanly
    after = client.post(
        f"/api/driver/shipments/{tid}/location",
        json={"latitude": 39.95, "longitude": -75.16},
        headers=driver1_info["headers"],
    )
    assert after.status_code == 403


def test_demo_simulation_mode_marks_simulated_flag(client, admin_headers, driver1_info):
    shipment = _create_assigned_shipment(client, admin_headers, driver1_info["driver_id"], access_code="6611")
    tid = shipment["tracking_id"]

    route_resp = client.get(f"/api/demo/shipments/{tid}/route", headers=admin_headers)
    assert route_resp.status_code == 200
    waypoints = route_resp.get_json()["waypoints"]
    assert len(waypoints) >= 2

    # Even if someone sends is_simulated=false to demo endpoint, backend enforces is_simulated=True
    step_resp = client.post(
        f"/api/demo/shipments/{tid}/location",
        json={"latitude": waypoints[1][0], "longitude": waypoints[1][1], "speed": 20.0, "is_simulated": False},
        headers=admin_headers,
    )
    assert step_resp.status_code == 200
    body = step_resp.get_json()
    assert body["shipment"]["is_simulated"] is True
    assert body["location"]["is_simulated"] is True

    # Real GPS endpoint rejects/strips simulated flag
    real_resp = client.post(
        f"/api/driver/shipments/{tid}/location",
        json={"latitude": waypoints[1][0], "longitude": waypoints[1][1], "speed": 20.0, "is_simulated": True},
        headers=driver1_info["headers"],
    )
    assert real_resp.status_code == 200
    assert real_resp.get_json()["location"]["is_simulated"] is False


def test_auto_geocoding_delhi_to_karnataka_on_shipment_create(client, admin_headers, driver1_info):
    geo_resp = client.get("/api/geocode?q=Delhi")
    assert geo_resp.status_code == 200
    assert 28.0 < geo_resp.get_json()["latitude"] < 29.0

    # Create shipment with only city/state names (no explicit lat/lng)
    create_resp = client.post(
        "/api/shipments",
        json={
            "customer_name": "Karnataka Paper Distributors",
            "origin": "Delhi",
            "destination": "Karnataka",
            "product_name": "A4 Paper",
            "quantity": 100,
            "driver_id": driver1_info["driver_id"],
            "access_code": "2468",
        },
        headers=admin_headers,
    )
    assert create_resp.status_code == 201
    s = create_resp.get_json()["shipment"]

    # Origin resolved to Delhi (~28.61, 77.20) and Destination to Karnataka (~15.31, 75.71)
    assert 28.0 < s["origin_lat"] < 29.0
    assert 76.5 < s["origin_lng"] < 78.0
    assert 12.0 < s["dest_lat"] < 16.5
    assert 74.5 < s["dest_lng"] < 78.0
