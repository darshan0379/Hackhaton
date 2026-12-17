"""Place-name geocoding via OpenStreetMap Nominatim with built-in city/state fallback."""

import logging

import requests

logger = logging.getLogger(__name__)

# Fast offline fallback coordinates for major Indian & US logistics hubs/states
KNOWN_PLACES: dict[str, tuple[float, float]] = {
    # India
    "delhi": (28.613939, 77.209021),
    "new delhi": (28.613939, 77.209021),
    "ncr": (28.613939, 77.209021),
    "karnataka": (15.317277, 75.713890),
    "bengaluru": (12.971599, 77.594563),
    "bangalore": (12.971599, 77.594563),
    "mysuru": (12.295810, 76.639381),
    "mysore": (12.295810, 76.639381),
    "mangaluru": (12.914142, 74.855957),
    "mangalore": (12.914142, 74.855957),
    "hubli": (15.364708, 75.123955),
    "hubballi": (15.364708, 75.123955),
    "belagavi": (15.849695, 74.497674),
    "mumbai": (19.075984, 72.877656),
    "maharashtra": (19.751480, 75.713888),
    "pune": (18.520430, 73.856744),
    "nagpur": (21.145800, 79.088155),
    "hyderabad": (17.385044, 78.486671),
    "telangana": (18.112437, 79.019300),
    "chennai": (13.082680, 80.270718),
    "tamil nadu": (11.127123, 78.656894),
    "kolkata": (22.572646, 88.363895),
    "west bengal": (22.986757, 87.854976),
    "ahmedabad": (23.022505, 72.571362),
    "gujarat": (22.258652, 71.192381),
    "jaipur": (26.912434, 75.787271),
    "rajasthan": (27.023804, 74.217933),
    "lucknow": (26.846694, 80.946166),
    "uttar pradesh": (26.846709, 80.946159),
    "chandigarh": (30.733315, 76.779418),
    "kochi": (9.931233, 76.267304),
    "kerala": (10.850516, 76.271083),
    "indore": (22.719569, 75.857726),
    "bhopal": (23.259933, 77.412615),
    "surat": (21.170240, 72.831061),
    "patna": (25.594095, 85.137565),
    "goa": (15.299326, 74.123996),
    "noida": (28.535516, 77.391029),
    "gurugram": (28.459497, 77.026638),
    "gurgaon": (28.459497, 77.026638),
    # US (Dunder Mifflin defaults)
    "scranton": (41.408969, -75.662412),
    "dunmore": (41.425850, -75.622740),
    "philadelphia": (39.952583, -75.165222),
    "new york": (40.712776, -74.005974),
    "honesdale": (41.572860, -75.258510),
    "utica": (43.100903, -75.232664),
    "allentown": (40.608430, -75.490183),
    "buffalo": (42.886447, -78.878369),
    "nashua": (42.765366, -71.467566),
    "stamford": (41.053430, -73.538734),
}


def _lookup_known_place(place_name: str) -> tuple[float, float] | None:
    cleaned = " ".join(place_name.lower().strip().split())
    if not cleaned:
        return None
    if cleaned in KNOWN_PLACES:
        return KNOWN_PLACES[cleaned]
    # Prefer longest matching known city/state token inside strings like "Delhi Warehouse" or "Bengaluru, Karnataka"
    matches = [
        (len(key), coords)
        for key, coords in KNOWN_PLACES.items()
        if key in cleaned
    ]
    if matches:
        matches.sort(key=lambda item: item[0], reverse=True)
        return matches[0][1]
    return None


def geocode_place(place_name: str | None) -> tuple[float, float] | None:
    """Resolve a city, state, or address string into (latitude, longitude)."""
    if not place_name or not str(place_name).strip():
        return None

    query = str(place_name).strip()
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={"q": query, "format": "json", "limit": 1},
            headers={"User-Agent": "DunderMifflinShipmentTracker/1.0"},
            timeout=3.0,
        )
        if resp.ok:
            results = resp.json()
            if isinstance(results, list) and results:
                return float(results[0]["lat"]), float(results[0]["lon"])
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        logger.debug("Nominatim geocode skipped/failed for %r (%s); checking built-in lookup.", query, exc)

    return _lookup_known_place(query)
