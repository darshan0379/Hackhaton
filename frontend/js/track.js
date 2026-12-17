import {
  apiRequest,
  escapeHtml,
  formatDistance,
  formatDuration,
  formatSpeed,
  formatTimestamp,
  setupMobileNav,
  statusBadgeClass,
} from "./api.js";
import { connectSocket, showToast } from "./socket.js";

const PIPELINE_STAGES = [
  "Created",
  "Picked Up",
  "In Transit",
  "Out for Delivery",
  "Delivered",
];

let activeTrackingId = null;
let activeTrackingToken = null;
let socketRef = null;
let currentBundle = null;
let freshnessTicker = null;

let map = null;
let originMarker = null;
let destMarker = null;
let vehicleMarker = null;
let travelledPolyline = null;
let remainingPolyline = null;
let travelledPoints = [];

function ensureMap() {
  if (map || typeof window.L === "undefined") return;
  map = window.L.map("customerMap").setView([41.408969, -75.662412], 9);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);
}

function renderMap(bundle, fitBounds = true) {
  ensureMap();
  if (!map || !bundle || !bundle.shipment) return;

  const s = bundle.shipment;
  const originLatLng = [s.origin_lat, s.origin_lng];
  const destLatLng = [s.dest_lat, s.dest_lng];

  if (originMarker) originMarker.remove();
  if (destMarker) destMarker.remove();
  if (travelledPolyline) travelledPolyline.remove();
  if (remainingPolyline) remainingPolyline.remove();

  originMarker = window.L.marker(originLatLng)
    .addTo(map)
    .bindPopup(`<strong>Pickup Origin:</strong> ${escapeHtml(s.origin)}`);
  destMarker = window.L.marker(destLatLng)
    .addTo(map)
    .bindPopup(`<strong>Destination:</strong> ${escapeHtml(s.destination)}`);

  if (Array.isArray(s.locations) && s.locations.length) {
    travelledPoints = s.locations.map((loc) => [loc.latitude, loc.longitude]);
  } else if (s.latest_lat !== null && s.latest_lng !== null && !travelledPoints.length) {
    travelledPoints = [[s.latest_lat, s.latest_lng]];
  }

  if (travelledPoints.length >= 2) {
    travelledPolyline = window.L.polyline(travelledPoints, {
      color: "#2563eb",
      weight: 5,
      opacity: 0.9,
    }).addTo(map);
  }

  const remainingCoords =
    (bundle.remaining_route && bundle.remaining_route.coordinates) ||
    (bundle.planned_route && bundle.planned_route.coordinates) ||
    [originLatLng, destLatLng];

  remainingPolyline = window.L.polyline(remainingCoords, {
    color: "#0284c7",
    weight: 4,
    dashArray: "8, 8",
    opacity: 0.85,
  }).addTo(map);

  if (s.latest_lat !== null && s.latest_lng !== null) {
    const icon = window.L.divIcon({
      className: "",
      html: `<div class="vehicle-marker-icon ${s.is_simulated ? "simulated" : ""}">&#128666;</div>`,
      iconSize: [34, 34],
      iconAnchor: [17, 17],
    });
    const popupHtml = `
      <strong>${s.is_simulated ? "DEMO VEHICLE" : "Delivery Vehicle"}</strong><br/>
      Status: ${escapeHtml(s.current_status)}<br/>
      Speed: ${escapeHtml(formatSpeed(s.latest_speed))}
    `;
    if (!vehicleMarker) {
      vehicleMarker = window.L.marker([s.latest_lat, s.latest_lng], { icon })
        .addTo(map)
        .bindPopup(popupHtml);
    } else {
      vehicleMarker.setLatLng([s.latest_lat, s.latest_lng]);
      vehicleMarker.setIcon(icon);
      vehicleMarker.setPopupContent(popupHtml);
    }
  } else if (vehicleMarker) {
    vehicleMarker.remove();
    vehicleMarker = null;
  }

  if (fitBounds) {
    const pts = [originLatLng, destLatLng];
    if (s.latest_lat !== null && s.latest_lng !== null) {
      pts.push([s.latest_lat, s.latest_lng]);
    }
    map.fitBounds(window.L.latLngBounds(pts).pad(0.18));
    setTimeout(() => map.invalidateSize(), 150);
  } else if (s.latest_lat !== null && s.latest_lng !== null) {
    if (!map.getBounds().contains([s.latest_lat, s.latest_lng])) {
      map.panTo([s.latest_lat, s.latest_lng], { animate: true });
    }
  }
}

function renderStepper(currentStatus) {
  const stepper = document.getElementById("progressStepper");
  const delayedAlert = document.getElementById("delayedAlert");

  const isDelayed = currentStatus === "Delayed";
  delayedAlert.classList.toggle("hidden", !isDelayed);
  const activeIdx = isDelayed ? 2 : PIPELINE_STAGES.indexOf(currentStatus);

  stepper.innerHTML = PIPELINE_STAGES.map((stage, idx) => {
    let cls = "step";
    if (!isDelayed && idx < activeIdx) cls += " completed";
    else if (!isDelayed && idx === activeIdx) cls += " current";
    else if (isDelayed && idx < activeIdx) cls += " completed";

    return `
      <div class="${cls}">
        <div class="step-dot">${idx < activeIdx && !isDelayed ? "&#10003;" : idx + 1}</div>
        <div class="step-label">${escapeHtml(stage)}</div>
      </div>
    `;
  }).join("");
}

function renderTimeline(history = []) {
  const container = document.getElementById("statusTimeline");
  if (!history.length) {
    container.innerHTML = `<div class="empty-state">No status history recorded yet.</div>`;
    return;
  }

  const ordered = [...history].reverse();
  container.innerHTML = ordered
    .map((entry, idx) => {
      const latestCls = idx === 0 ? "latest" : "";
      const notesHtml = entry.notes
        ? `<div class="timeline-notes">${escapeHtml(entry.notes)}</div>`
        : "";
      return `
        <div class="timeline-item ${latestCls}">
          <span class="timeline-marker"></span>
          <div class="timeline-head">
            <span class="${statusBadgeClass(entry.status)}">${escapeHtml(entry.status)}</span>
            <span class="timeline-time">${escapeHtml(formatTimestamp(entry.updated_at))} &bull; by ${escapeHtml(entry.updated_by || "System")}</span>
          </div>
          <div class="timeline-location">${escapeHtml(entry.location)}</div>
          ${notesHtml}
        </div>
      `;
    })
    .join("");
}

function updateFreshnessDisplay() {
  if (!currentBundle || !currentBundle.shipment) return;
  const s = currentBundle.shipment;
  const threshold = currentBundle.stale_threshold_seconds || 30;
  const pill = document.getElementById("gpsFreshnessPill");
  const staleBanner = document.getElementById("staleGpsBanner");

  if (s.current_status === "Delivered") {
    pill.className = "freshness-pill freshness-completed";
    pill.textContent = "Delivered";
    staleBanner.classList.add("hidden");
    return;
  }

  if (!s.latest_gps_at || s.latest_lat === null) {
    pill.className = "freshness-pill freshness-unavailable";
    pill.textContent = "GPS Unavailable";
    staleBanner.textContent = "No live GPS coordinates received yet from the assigned driver.";
    staleBanner.classList.remove("hidden");
    return;
  }

  const ageSec = Math.max(0, Math.floor((Date.now() - new Date(s.latest_gps_at).getTime()) / 1000));
  const isStale = ageSec > threshold || !s.tracking_active;

  if (isStale) {
    pill.className = "freshness-pill freshness-stale";
    pill.textContent = `Stale GPS (${formatDuration(ageSec)} ago)`;
    staleBanner.textContent = `Last known GPS location shown (${formatDuration(ageSec)} ago). Live driver GPS is paused or disconnected.`;
    staleBanner.classList.remove("hidden");
  } else {
    pill.className = "freshness-pill freshness-live";
    pill.textContent = s.is_simulated ? "Live (DEMO)" : `Live GPS (${ageSec}s ago)`;
    staleBanner.classList.add("hidden");
  }
}

function renderBundle(bundle, fitBounds = true) {
  currentBundle = bundle;
  const s = bundle.shipment;
  document.getElementById("shipmentResult").classList.remove("hidden");
  document.getElementById("detailTrackingId").textContent = s.tracking_id;

  const badge = document.getElementById("detailStatusBadge");
  badge.className = statusBadgeClass(s.current_status);
  badge.textContent = s.current_status;

  document.getElementById("demoModeBanner").classList.toggle("hidden", !s.is_simulated);

  document.getElementById("metricTotalDist").textContent = formatDistance(s.total_distance_m);
  document.getElementById("metricTravelledDist").textContent = formatDistance(bundle.travelled_distance_m ?? 0);
  document.getElementById("metricRemainingDist").textContent = `Remaining: ${formatDistance(s.remaining_distance_m)}`;

  if (s.eta_status === "arrived") {
    document.getElementById("metricEtaTime").textContent = "Arrived";
    document.getElementById("metricEtaDuration").textContent = "Delivered";
  } else if (s.eta_timestamp && s.eta_seconds !== null) {
    const approxPrefix = s.eta_status === "live" ? "" : "~";
    document.getElementById("metricEtaTime").textContent = `${approxPrefix}${new Date(s.eta_timestamp).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
    document.getElementById("metricEtaDuration").textContent = `${approxPrefix}${formatDuration(s.eta_seconds)} (${s.eta_status})`;
  } else {
    document.getElementById("metricEtaTime").textContent = "Unavailable";
    document.getElementById("metricEtaDuration").textContent = "Awaiting GPS";
  }

  document.getElementById("metricLastGps").textContent = s.latest_gps_at ? formatTimestamp(s.latest_gps_at) : "Unavailable";
  document.getElementById("metricGpsAccuracy").textContent =
    s.latest_accuracy !== null && s.latest_accuracy !== undefined
      ? `±${Math.round(s.latest_accuracy)}m • ${formatSpeed(s.latest_speed)}`
      : "No active fix";
  document.getElementById("etaNoteText").textContent = bundle.eta_note || "";

  document.getElementById("detailUpdatedAt").textContent = formatTimestamp(s.updated_at);
  document.getElementById("detailCustomer").textContent = s.customer_name;
  document.getElementById("detailProduct").textContent = `${s.product_name} (Qty: ${s.quantity})`;
  document.getElementById("detailDriver").textContent = s.driver
    ? `${s.driver.full_name} (${s.driver.vehicle_number})`
    : "Unassigned";
  document.getElementById("detailOrigin").textContent = s.origin;
  document.getElementById("detailDestination").textContent = s.destination;
  document.getElementById("detailLocation").textContent = s.current_location;

  renderStepper(s.current_status);
  renderTimeline(s.history || []);
  updateFreshnessDisplay();
  renderMap(bundle, fitBounds);

  if (freshnessTicker) clearInterval(freshnessTicker);
  freshnessTicker = setInterval(updateFreshnessDisplay, 5000);
}

function subscribeToAuthorizedRoom(trackingId, trackingToken) {
  if (!socketRef) return;
  if (activeTrackingId && activeTrackingId !== trackingId) {
    socketRef.emit("leave_tracking", { tracking_id: activeTrackingId });
  }
  activeTrackingId = trackingId;
  activeTrackingToken = trackingToken;
  socketRef.emit("join_tracking", {
    tracking_id: trackingId,
    tracking_token: trackingToken,
  });
}

async function lookupAuthorizedShipment(trackingId) {
  const cleanId = trackingId.trim().toUpperCase();
  const errorBox = document.getElementById("trackError");
  const resultSection = document.getElementById("shipmentResult");
  errorBox.classList.add("hidden");

  if (!cleanId) {
    errorBox.textContent = "Please enter a Tracking ID.";
    errorBox.classList.remove("hidden");
    return;
  }

  try {
    const bundle = await apiRequest(`/track/${encodeURIComponent(cleanId)}`);
    travelledPoints = [];
    renderBundle(bundle, true);
    subscribeToAuthorizedRoom(bundle.shipment.tracking_id, bundle.tracking_token);

    const url = new URL(window.location.href);
    url.searchParams.set("id", bundle.shipment.tracking_id);
    url.searchParams.delete("code");
    window.history.replaceState({}, "", url);
  } catch (err) {
    resultSection.classList.add("hidden");
    document.getElementById("demoModeBanner").classList.add("hidden");
    document.getElementById("staleGpsBanner").classList.add("hidden");
    document.getElementById("delayedAlert").classList.add("hidden");
    errorBox.textContent = err.message || "Shipment not found.";
    errorBox.classList.remove("hidden");
  }
}

function setupRealtime() {
  socketRef = connectSocket({
    onConnect: (socket) => {
      if (activeTrackingId && activeTrackingToken) {
        socket.emit("join_tracking", {
          tracking_id: activeTrackingId,
          tracking_token: activeTrackingToken,
        });
      }
    },
    onGpsLocationUpdated: (payload) => {
      if (!payload || !payload.shipment || payload.shipment.tracking_id !== activeTrackingId) return;
      if (payload.location) {
        travelledPoints.push([payload.location.latitude, payload.location.longitude]);
      }
      const merged = {
        ...currentBundle,
        shipment: payload.shipment,
        remaining_route: payload.remaining_route || currentBundle?.remaining_route,
        travelled_distance_m: payload.travelled_distance_m ?? currentBundle?.travelled_distance_m,
        eta_note: payload.eta_note || currentBundle?.eta_note,
      };
      renderBundle(merged, false);
    },
    onTrackingAlert: (payload) => {
      const shipment = payload.shipment;
      if (!shipment || shipment.tracking_id !== activeTrackingId) return;
      const merged = {
        ...currentBundle,
        shipment,
        eta_note: payload.eta_note || currentBundle?.eta_note,
      };
      renderBundle(merged, false);
      const variant = shipment.current_status === "Delayed" ? "warning" : "success";
      showToast(
        "Shipment Status Update",
        `${shipment.current_status} — ${shipment.current_location}`,
        variant
      );
    },
    onTrackingStatusChanged: (payload) => {
      if (!payload || !payload.shipment || payload.shipment.tracking_id !== activeTrackingId) return;
      const merged = { ...currentBundle, shipment: payload.shipment };
      renderBundle(merged, false);
    },
    onTrackingError: (err) => {
      showToast("Tracking Access", err.error || "Unauthorized room access.", "error");
    },
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  setupRealtime();

  const idInput = document.getElementById("trackingIdInput");
  const form = document.getElementById("trackSearchForm");

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    lookupAuthorizedShipment(idInput.value);
  });

  const urlParams = new URLSearchParams(window.location.search);
  const initialId = urlParams.get("id");
  if (initialId) {
    idInput.value = initialId;
    lookupAuthorizedShipment(initialId);
  }
});
