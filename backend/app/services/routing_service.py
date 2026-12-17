"""OSRM routing, Haversine distance, travelled path, and realistic ETA calculations."""

import logging
import math
from datetime import timedelta

import requests
from flask import current_app

from app.models.user import utc_now

logger = logging.getLogger(__name__)

EARTH_RADIUS_M = 6_371_000.0
FALLBACK_SPEED_MPS = 15.28  # ~55 km/h regional average road speed
FALLBACK_ROAD_FACTOR = 1.25


def haversine_meters(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in meters between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return EARTH_RADIUS_M * c


def compute_travelled_distance_m(locations: list) -> float:
    """Sum Haversine distances along chronological GPS breadcrumbs."""
    if len(locations) < 2:
        return 0.0
    total = 0.0
    prev = locations[0]
    for loc in locations[1:]:
        segment = haversine_meters(prev.latitude, prev.longitude, loc.latitude, loc.longitude)
        # Filter tiny stationary GPS jitter (< 3m) when summing travelled distance
        if segment >= 3.0:
            total += segment
            prev = loc
    return round(total, 1)


def _fallback_route(start_lat: float, start_lng: float, end_lat: float, end_lng: float, reason: str) -> dict:
    straight_m = haversine_meters(start_lat, start_lng, end_lat, end_lng)
    road_m = round(straight_m * FALLBACK_ROAD_FACTOR, 1)
    duration_s = int(round(road_m / FALLBACK_SPEED_MPS)) if road_m > 0 else 0
    return {
        "coordinates": [[start_lat, start_lng], [end_lat, end_lng]],
        "distance_m": road_m,
        "duration_s": duration_s,
        "source": "fallback",
        "note": f"Approximate straight-line road estimate ({reason}).",
    }


def fetch_osrm_route(start_lat: float, start_lng: float, end_lat: float, end_lng: float) -> dict:
    """Query OSRM driving route between two points with graceful offline fallback."""
    if haversine_meters(start_lat, start_lng, end_lat, end_lng) < 15.0:
        return {
            "coordinates": [[start_lat, start_lng], [end_lat, end_lng]],
            "distance_m": 0.0,
            "duration_s": 0,
            "source": "osrm",
            "note": "Vehicle is at destination.",
        }

    try:
        base_url = current_app.config.get("OSRM_BASE_URL", "https://router.project-osrm.org").rstrip("/")
        timeout_s = float(current_app.config.get("OSRM_TIMEOUT_SECONDS", 4.0))
    except RuntimeError:
        base_url = "https://router.project-osrm.org"
        timeout_s = 4.0

    url = (
        f"{base_url}/route/v1/driving/"
        f"{start_lng:.6f},{start_lat:.6f};{end_lng:.6f},{end_lat:.6f}"
        "?overview=full&geometries=geojson&steps=true"
    )
    try:
        resp = requests.get(url, timeout=timeout_s)
        resp.raise_for_status()
        payload = resp.json()
        routes = payload.get("routes") or []
        if payload.get("code") != "Ok" or not routes:
            return _fallback_route(start_lat, start_lng, end_lat, end_lng, "no road route returned")

        best = routes[0]
        raw_coords = (best.get("geometry") or {}).get("coordinates") or []
        # GeoJSON coordinates are [lng, lat]; Leaflet expects [lat, lng]
        latlngs = [[float(pt[1]), float(pt[0])] for pt in raw_coords if len(pt) >= 2]
        if not latlngs:
            latlngs = [[start_lat, start_lng], [end_lat, end_lng]]

        steps_out = []
        for leg in best.get("legs") or []:
            for step in leg.get("steps") or []:
                maneuver = step.get("maneuver") or {}
                m_type = str(maneuver.get("type", "")).replace("_", " ").title()
                m_mod = str(maneuver.get("modifier", "")).strip()
                road = str(step.get("name", "")).strip() or "local road"
                instruction = f"{m_type} {m_mod}".strip()
                if road:
                    instruction = f"{instruction} onto {road}" if instruction else f"Continue on {road}"
                steps_out.append({
                    "instruction": instruction,
                    "road": road,
                    "distance_m": round(float(step.get("distance", 0.0)), 1),
                    "duration_s": int(round(float(step.get("duration", 0.0)))),
                })

        return {
            "coordinates": latlngs,
            "distance_m": round(float(best.get("distance", 0.0)), 1),
            "duration_s": int(round(float(best.get("duration", 0.0)))),
            "steps": steps_out[:25],
            "source": "osrm",
            "note": "Estimated via OSRM road speed profile (live traffic not included).",
        }
    except requests.RequestException as exc:
        logger.warning("OSRM routing unavailable (%s); using Haversine fallback.", exc)
        return _fallback_route(start_lat, start_lng, end_lat, end_lng, "routing service unavailable")


def is_vehicle_stopped(shipment, locations: list) -> bool:
    """Detect whether a vehicle appears stationary from speed or recent breadcrumbs."""
    if shipment.latest_speed is not None and shipment.latest_speed < 0.5:
        return True
    if len(locations) >= 3:
        recent = locations[-3:]
        span_seconds = (recent[-1].recorded_at - recent[0].recorded_at).total_seconds()
        moved = haversine_meters(
            recent[0].latitude, recent[0].longitude,
            recent[-1].latitude, recent[-1].longitude,
        )
        if span_seconds >= 60 and moved < 15.0:
            return True
    return False


def evaluate_eta_and_remaining(shipment, locations: list, fetch_planned: bool = False) -> dict:
    """Recalculate remaining route, ETA, and explicit reliability/accuracy state."""
    planned_route = None
    if fetch_planned or shipment.total_distance_m is None:
        planned_route = fetch_osrm_route(
            shipment.origin_lat,
            shipment.origin_lng,
            shipment.dest_lat,
            shipment.dest_lng,
        )
        shipment.total_distance_m = planned_route["distance_m"]

    travelled_m = compute_travelled_distance_m(locations)

    if shipment.current_status == "Delivered":
        shipment.remaining_distance_m = 0.0
        shipment.eta_seconds = 0
        shipment.eta_timestamp = utc_now()
        shipment.eta_status = "arrived"
        return {
            "planned_route": planned_route,
            "remaining_route": None,
            "travelled_distance_m": travelled_m,
            "eta_note": "Delivered at destination.",
        }

    if shipment.latest_lat is None or shipment.latest_lng is None:
        shipment.remaining_distance_m = shipment.total_distance_m
        shipment.eta_seconds = None
        shipment.eta_timestamp = None
        shipment.eta_status = "unavailable"
        return {
            "planned_route": planned_route,
            "remaining_route": None,
            "travelled_distance_m": travelled_m,
            "eta_note": "ETA unavailable until the driver transmits an initial GPS fix.",
        }

    remaining_route = fetch_osrm_route(
        shipment.latest_lat,
        shipment.latest_lng,
        shipment.dest_lat,
        shipment.dest_lng,
    )
    shipment.remaining_distance_m = remaining_route["distance_m"]
    duration_s = remaining_route["duration_s"]

    freshness = shipment.gps_freshness()
    try:
        low_acc = float(current_app.config.get("LOW_ACCURACY_METERS", 150.0))
    except RuntimeError:
        low_acc = 150.0

    stopped = is_vehicle_stopped(shipment, locations)
    low_accuracy = shipment.latest_accuracy is not None and shipment.latest_accuracy > low_acc

    if freshness["is_stale"]:
        shipment.eta_status = "stale"
        eta_note = f"Approximate ETA from last known location ({freshness['age_seconds']}s ago; GPS signal stale)."
    elif stopped:
        shipment.eta_status = "stopped"
        eta_note = "Vehicle appears stopped; ETA is approximate until movement resumes."
    elif low_accuracy or remaining_route["source"] == "fallback":
        shipment.eta_status = "approximate"
        reasons = []
        if low_accuracy:
            reasons.append(f"low GPS accuracy ±{int(round(shipment.latest_accuracy))}m")
        if remaining_route["source"] == "fallback":
            reasons.append("routing fallback")
        eta_note = f"Approximate ETA ({', '.join(reasons)})."
    else:
        shipment.eta_status = "live"
        eta_note = remaining_route["note"]

    shipment.eta_seconds = duration_s
    shipment.eta_timestamp = utc_now() + timedelta(seconds=duration_s)

    return {
        "planned_route": planned_route,
        "remaining_route": remaining_route,
        "travelled_distance_m": travelled_m,
        "eta_note": eta_note,
    }
