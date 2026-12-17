import {
  apiRequest,
  clearAuthSession,
  escapeHtml,
  formatDistance,
  formatDuration,
  formatSpeed,
  formatTimestamp,
  getAuthToken,
  saveAuthSession,
  setupMobileNav,
  statusBadgeClass,
} from "./api.js";
import { connectSocket, showToast } from "./socket.js";

const GPS_SEND_INTERVAL_MS = 6000; // 5-10 seconds throttle window

let driverShipments = [];
let selectedShipment = null;
let socketRef = null;
let watchId = null;
let lastSentAtMs = 0;
let pendingGpsBuffer = [];
let demoTimer = null;
let demoWaypoints = [];
let demoStepIndex = 0;

let map = null;
let originMarker = null;
let destMarker = null;
let driverMarker = null;
let accuracyCircle = null;
let plannedPolyline = null;
let driverTravelledPolyline = null;
let driverTravelledPoints = [];

function ensureMapInitialized() {
  if (map || typeof window.L === "undefined") return;
  map = window.L.map("driverMap").setView([20.5937, 78.9629], 5);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);
}

function updateMapForShipment(shipment, coords = null, fitBounds = true) {
  ensureMapInitialized();
  if (!map || !shipment) return;

  const originLatLng = [shipment.origin_lat, shipment.origin_lng];
  const destLatLng = [shipment.dest_lat, shipment.dest_lng];

  if (originMarker) originMarker.remove();
  if (destMarker) destMarker.remove();
  if (plannedPolyline) plannedPolyline.remove();

  originMarker = window.L.marker(originLatLng)
    .addTo(map)
    .bindPopup(`<strong>Pickup:</strong> ${escapeHtml(shipment.origin)}`);
  destMarker = window.L.marker(destLatLng)
    .addTo(map)
    .bindPopup(`<strong>Destination:</strong> ${escapeHtml(shipment.destination)}`);

  if (coords && coords.length >= 2) {
    if (plannedPolyline) plannedPolyline.remove();
    plannedPolyline = window.L.polyline(coords, {
      color: "#0284c7",
      weight: 4,
      dashArray: "8, 8",
    }).addTo(map);
  } else if (!plannedPolyline) {
    plannedPolyline = window.L.polyline([originLatLng, destLatLng], {
      color: "#0284c7",
      weight: 3,
      dashArray: "6, 8",
      opacity: 0.65,
    }).addTo(map);
  }

  if (shipment.latest_lat !== null && shipment.latest_lng !== null) {
    if (fitBounds) {
      updateDriverMarker(shipment.latest_lat, shipment.latest_lng, shipment.latest_accuracy, shipment.is_simulated);
      const bounds = window.L.latLngBounds([originLatLng, destLatLng, [shipment.latest_lat, shipment.latest_lng]]);
      map.fitBounds(bounds.pad(0.18));
    }
  } else if (fitBounds) {
    if (driverMarker) {
      driverMarker.remove();
      driverMarker = null;
    }
    if (accuracyCircle) {
      accuracyCircle.remove();
      accuracyCircle = null;
    }
    map.fitBounds(window.L.latLngBounds([originLatLng, destLatLng]).pad(0.2));
  }
  setTimeout(() => map.invalidateSize(), 150);
}

async function loadPlannedRouteForDriverMap(shipment) {
  if (!shipment) return;
  try {
    const routeData = await apiRequest(`/driver/shipments/${encodeURIComponent(shipment.tracking_id)}/route`, {
      auth: true,
      authScope: "driver",
    });
    if (selectedShipment && selectedShipment.tracking_id === shipment.tracking_id) {
      updateMapForShipment(shipment, routeData.full_coordinates || routeData.waypoints || null, true);
      document.getElementById("routeDistText").textContent = formatDistance(routeData.distance_m);
      document.getElementById("routeDurText").textContent = `Est. Drive: ${formatDuration(routeData.duration_s)} (${routeData.source === "osrm" ? "Road route" : "Approx."})`;

      const dirBox = document.getElementById("routeDirectionsBox");
      const dirList = document.getElementById("routeDirectionsList");
      const steps = routeData.steps || [];
      if (steps.length) {
        dirList.innerHTML = steps
          .map(
            (st) =>
              `<li>${escapeHtml(st.instruction)} <span style="color: var(--text-muted);">(${escapeHtml(formatDistance(st.distance_m))})</span></li>`
          )
          .join("");
        dirBox.classList.remove("hidden");
      } else {
        dirBox.classList.add("hidden");
      }
    }
  } catch {
    // Keep straight-line fallback
  }
}

function updateDriverMarker(lat, lng, accuracy = null, isSimulated = false) {
  ensureMapInitialized();
  if (!map) return;

  const icon = window.L.divIcon({
    className: "",
    html: `<div class="vehicle-marker-icon ${isSimulated ? "simulated" : ""}">&#128666;</div>`,
    iconSize: [34, 34],
    iconAnchor: [17, 17],
  });

  if (!driverMarker) {
    driverMarker = window.L.marker([lat, lng], { icon }).addTo(map);
  } else {
    driverMarker.setLatLng([lat, lng]);
    driverMarker.setIcon(icon);
  }

  const lastPt = driverTravelledPoints[driverTravelledPoints.length - 1];
  if (!lastPt || lastPt[0] !== lat || lastPt[1] !== lng) {
    driverTravelledPoints.push([lat, lng]);
  }
  if (driverTravelledPolyline) driverTravelledPolyline.remove();
  if (driverTravelledPoints.length >= 2) {
    driverTravelledPolyline = window.L.polyline(driverTravelledPoints, {
      color: "#2563eb",
      weight: 5,
      opacity: 0.9,
    }).addTo(map);
  }

  if (accuracyCircle) accuracyCircle.remove();
  if (accuracy !== null && accuracy !== undefined) {
    accuracyCircle = window.L.circle([lat, lng], {
      radius: Math.min(accuracy, 2000),
      color: isSimulated ? "#d97706" : "#2563eb",
      fillOpacity: 0.12,
      weight: 1,
    }).addTo(map);
  }
}

function updateTelemetryReadout(lat, lng, accuracy, speed, timestampIso, isSimulated = false) {
  document.getElementById("driverLatVal").textContent = Number(lat).toFixed(6);
  document.getElementById("driverLngVal").textContent = Number(lng).toFixed(6);
  document.getElementById("driverSpeedVal").textContent = formatSpeed(speed);
  document.getElementById("driverAccVal").textContent =
    accuracy !== null && accuracy !== undefined ? `±${Math.round(accuracy)} m` : "—";
  document.getElementById("driverLastSentVal").textContent = `${isSimulated ? "[DEMO] " : ""}${formatTimestamp(timestampIso)}`;
}

async function checkGpsPermissionStatus() {
  const label = document.getElementById("gpsPermissionLabel");
  if (!("geolocation" in navigator)) {
    label.textContent = "Unsupported in this browser";
    return;
  }
  if (!navigator.permissions || !navigator.permissions.query) {
    label.textContent = "Ready (prompt on start)";
    return;
  }
  try {
    const status = await navigator.permissions.query({ name: "geolocation" });
    label.textContent = status.state.toUpperCase();
    status.onchange = () => {
      label.textContent = status.state.toUpperCase();
    };
  } catch {
    label.textContent = "Ready";
  }
}

function toggleDriverAuth(user) {
  const loginSec = document.getElementById("driverLoginSection");
  const workspace = document.getElementById("driverWorkspace");
  if (user) {
    if (user.role !== "driver" || !user.driver) {
      clearAuthSession("driver");
      loginSec.classList.remove("hidden");
      workspace.classList.add("hidden");
      return;
    }
    loginSec.classList.add("hidden");
    workspace.classList.remove("hidden");
    document.getElementById("driverIdentityLabel").textContent = `${user.driver.full_name} (${user.username})`;
    document.getElementById("driverVehicleLabel").textContent = `${user.driver.vehicle_number}${user.driver.license_plate ? ` • ${user.driver.license_plate}` : ""}`;
    document.getElementById("driverAvailabilityLabel").textContent = (user.driver.availability_status || "available").toUpperCase();
    checkGpsPermissionStatus();
    loadAssignedShipments();
    if (socketRef && socketRef.connected) {
      socketRef.emit("join_driver_room", { token: getAuthToken("driver") });
    }
  } else {
    stopRealGpsWatch(false);
    stopDemoSimulation();
    loginSec.classList.remove("hidden");
    workspace.classList.add("hidden");
  }
}

async function verifyDriverSession() {
  if (!getAuthToken("driver")) {
    toggleDriverAuth(null);
    return;
  }
  try {
    const data = await apiRequest("/auth/me", { auth: true, authScope: "driver" });
    toggleDriverAuth(data.user);
  } catch {
    clearAuthSession("driver");
    toggleDriverAuth(null);
  }
}

function renderAssignedList() {
  const list = document.getElementById("assignedShipmentsList");
  if (!driverShipments.length) {
    list.innerHTML = `<div class="empty-state">No shipments assigned to your vehicle.</div>`;
    return;
  }

  const sorted = [...driverShipments].sort((a, b) => {
    const aAwait = a.assignment_status === "Awaiting Driver Acceptance" ? 0 : 1;
    const bAwait = b.assignment_status === "Awaiting Driver Acceptance" ? 0 : 1;
    return aAwait - bAwait;
  });

  list.innerHTML = sorted
    .map((s) => {
      const selectedCls = selectedShipment && selectedShipment.tracking_id === s.tracking_id ? "selected" : "";
      const awaitingBadge = s.assignment_status === "Awaiting Driver Acceptance"
        ? `<div style="font-size: 0.74rem; color: #b45309; font-weight: 700; margin-top: 2px;">NEW ASSIGNMENT &mdash; Accept / Reject</div>`
        : "";
      return `
        <div class="shipment-select-item ${selectedCls}" data-tracking="${escapeHtml(s.tracking_id)}">
          <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.5rem;">
            <strong class="tracking-link">${escapeHtml(s.tracking_id)}</strong>
            <span class="${statusBadgeClass(s.current_status)}">${escapeHtml(s.current_status)}</span>
          </div>
          ${awaitingBadge}
          <div style="font-size: 0.88rem; font-weight: 600; margin-top: 0.25rem;">${escapeHtml(s.customer_name)}</div>
          <div style="font-size: 0.78rem; color: var(--text-secondary);">${escapeHtml(s.product_name)} (&times;${escapeHtml(s.quantity)})</div>
          <div style="font-size: 0.78rem; color: var(--text-muted);">${escapeHtml(s.origin)} &rarr; ${escapeHtml(s.destination)}</div>
        </div>
      `;
    })
    .join("");
}

async function loadAssignedShipments() {
  try {
    const data = await apiRequest("/driver/shipments", { auth: true, authScope: "driver" });
    driverShipments = data.shipments || [];
    if (selectedShipment) {
      const refreshed = driverShipments.find((s) => s.tracking_id === selectedShipment.tracking_id);
      selectedShipment = refreshed || null;
    }
    if (!selectedShipment && driverShipments.length) {
      const firstActionable =
        driverShipments.find((s) => s.assignment_status === "Awaiting Driver Acceptance") ||
        driverShipments.find((s) => s.current_status !== "Delivered" && s.current_status !== "Cancelled") ||
        driverShipments[0];
      selectedShipment = firstActionable;
    }
    renderAssignedList();
    if (selectedShipment) {
      renderSelectedShipment(selectedShipment);
      loadPlannedRouteForDriverMap(selectedShipment);
    }
  } catch (err) {
    showToast("Load Error", err.message, "error");
  }
}

function renderSelectedShipment(shipment, fitBounds = true) {
  document.getElementById("noShipmentSelected").classList.add("hidden");
  document.getElementById("activeDriverPanel").classList.remove("hidden");
  document.getElementById("activeTrackingTitle").textContent = `${shipment.tracking_id} — ${shipment.customer_name}`;
  document.getElementById("activeShipmentMeta").textContent =
    `${shipment.product_name} (×${shipment.quantity}) • ${shipment.origin} → ${shipment.destination}${shipment.customer_phone ? ` • Customer Phone: ${shipment.customer_phone}` : ""}`;

  document.getElementById("routeOriginText").textContent = shipment.origin;
  document.getElementById("routeDestText").textContent = shipment.destination;
  const startLat = shipment.latest_lat !== null ? shipment.latest_lat : shipment.origin_lat;
  const startLng = shipment.latest_lng !== null ? shipment.latest_lng : shipment.origin_lng;
  document.getElementById("openMapsNavLink").href =
    `https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(`${startLat},${startLng}`)}&destination=${encodeURIComponent(`${shipment.dest_lat},${shipment.dest_lng}`)}&travelmode=driving`;

  const awaitingAcceptance = shipment.assignment_status === "Awaiting Driver Acceptance";
  const isTerminal = ["Delivered", "Cancelled", "Rejected"].includes(shipment.current_status);
  const hideOperationalControls = awaitingAcceptance || isTerminal;

  document.getElementById("pendingAcceptanceCard").classList.toggle("hidden", !awaitingAcceptance);
  document.getElementById("rejectReasonBox").classList.add("hidden");
  document.getElementById("driverActionControls").classList.toggle("hidden", hideOperationalControls);
  document.getElementById("driverStatusForm").closest(".card").classList.toggle("hidden", hideOperationalControls);
  document.getElementById("demoSimulatorCard")?.classList.toggle("hidden", hideOperationalControls);

  const completedBanner = document.getElementById("completedShipmentBanner");
  if (completedBanner) {
    if (isTerminal) {
      completedBanner.className = `alert-banner ${shipment.current_status === "Delivered" ? "alert-success" : "alert-warning"}`;
      completedBanner.textContent =
        shipment.current_status === "Delivered"
          ? "Delivery Completed — This shipment has been Delivered and GPS tracking is closed."
          : `Shipment ${shipment.current_status} — GPS tracking and status updates are closed.`;
      completedBanner.classList.remove("hidden");
    } else {
      completedBanner.classList.add("hidden");
    }
  }

  const alreadyStarted = ["Delivery Started", "In Transit", "Out for Delivery"].includes(shipment.current_status);
  document.getElementById("startDeliveryBtn").classList.toggle("hidden", alreadyStarted || hideOperationalControls);

  const badge = document.getElementById("activeStatusBadge");
  badge.className = statusBadgeClass(shipment.current_status);
  badge.textContent = shipment.current_status;

  document.getElementById("driverLocationLabel").value = shipment.current_location || "";
  const statusSelect = document.getElementById("driverStatusSelect");
  if ([...statusSelect.options].some((o) => o.value === shipment.current_status)) {
    statusSelect.value = shipment.current_status;
  }

  if (shipment.latest_lat !== null && shipment.latest_lng !== null) {
    updateTelemetryReadout(
      shipment.latest_lat,
      shipment.latest_lng,
      shipment.latest_accuracy,
      shipment.latest_speed,
      shipment.latest_gps_at,
      shipment.is_simulated
    );
  } else {
    document.getElementById("driverLatVal").textContent = "—";
    document.getElementById("driverLngVal").textContent = "—";
    document.getElementById("driverSpeedVal").textContent = "—";
    document.getElementById("driverAccVal").textContent = "—";
    document.getElementById("driverLastSentVal").textContent = "Awaiting GPS fix";
  }

  updateMapForShipment(shipment, null, fitBounds);
}

async function flushPendingGpsBuffer() {
  if (!pendingGpsBuffer.length || !selectedShipment) return;
  const offlineBanner = document.getElementById("gpsOfflineQueueBanner");
  const item = pendingGpsBuffer[pendingGpsBuffer.length - 1];
  try {
    const resp = await apiRequest(`/driver/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/location`, {
      method: "POST",
      auth: true,
      authScope: "driver",
      body: JSON.stringify(item),
    });
    pendingGpsBuffer = [];
    offlineBanner.classList.add("hidden");
    selectedShipment = resp.shipment;
  } catch {
    offlineBanner.textContent = `Network offline: queued ${pendingGpsBuffer.length} GPS update(s) for automatic retry.`;
    offlineBanner.classList.remove("hidden");
  }
}

async function transmitGpsFix(position) {
  if (!selectedShipment) return;
  const nowMs = Date.now();
  if (nowMs - lastSentAtMs < GPS_SEND_INTERVAL_MS) return;
  lastSentAtMs = nowMs;

  const { latitude, longitude, accuracy, speed, heading } = position.coords;
  const timestampIso = new Date(position.timestamp || nowMs).toISOString();

  updateTelemetryReadout(latitude, longitude, accuracy, speed, timestampIso, false);
  updateDriverMarker(latitude, longitude, accuracy, false);
  if (map) map.panTo([latitude, longitude]);

  const payload = {
    latitude,
    longitude,
    accuracy,
    speed,
    heading,
    timestamp: timestampIso,
  };

  const offlineBanner = document.getElementById("gpsOfflineQueueBanner");
  try {
    const resp = await apiRequest(`/driver/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/location`, {
      method: "POST",
      auth: true,
      authScope: "driver",
      body: JSON.stringify(payload),
    });
    offlineBanner.classList.add("hidden");
    pendingGpsBuffer = [];
    selectedShipment = resp.shipment;
    const badge = document.getElementById("activeStatusBadge");
    badge.className = statusBadgeClass(selectedShipment.current_status);
    badge.textContent = selectedShipment.current_status;
  } catch (err) {
    if (err.status === 403 || err.status === 400) {
      stopRealGpsWatch(false);
      showToast("GPS Rejected", err.message, "error");
      return;
    }
    pendingGpsBuffer.push(payload);
    offlineBanner.textContent = `Connectivity issue: buffered ${pendingGpsBuffer.length} GPS fix(es). Will retry automatically.`;
    offlineBanner.classList.remove("hidden");
  }
}

function handleGpsError(error) {
  const errorBox = document.getElementById("gpsErrorBanner");
  let msg = "Unable to read GPS coordinates.";
  if (error.code === error.PERMISSION_DENIED) {
    msg = "Location permission denied. Please enable GPS/Location access in your browser settings (HTTPS required on mobile devices).";
    document.getElementById("gpsPermissionLabel").textContent = "DENIED";
    stopRealGpsWatch(false);
  } else if (error.code === error.POSITION_UNAVAILABLE) {
    msg = "GPS signal unavailable. Showing last known location until satellite/network fix recovers.";
  } else if (error.code === error.TIMEOUT) {
    msg = "GPS fix timed out. Retrying automatically when signal improves.";
  }
  errorBox.textContent = msg;
  errorBox.classList.remove("hidden");
}

function startRealGpsWatch() {
  if (!selectedShipment) return;
  if (demoTimer) stopDemoSimulation();

  const errorBox = document.getElementById("gpsErrorBanner");
  errorBox.classList.add("hidden");

  if (!("geolocation" in navigator)) {
    errorBox.textContent = "Geolocation API is not supported by this browser. Use Demo Mode for simulation.";
    errorBox.classList.remove("hidden");
    return;
  }

  if (watchId !== null) return;
  lastSentAtMs = 0;

  watchId = navigator.geolocation.watchPosition(transmitGpsFix, handleGpsError, {
    enableHighAccuracy: true,
    maximumAge: 5000,
    timeout: 10000,
  });

  document.getElementById("startGpsBtn").classList.add("hidden");
  document.getElementById("stopGpsBtn").classList.remove("hidden");
  showToast("GPS Active", `Streaming live location for ${selectedShipment.tracking_id}`, "success");
}

async function stopRealGpsWatch(notifyServer = true) {
  if (watchId !== null && "geolocation" in navigator) {
    navigator.geolocation.clearWatch(watchId);
    watchId = null;
  }
  document.getElementById("startGpsBtn").classList.remove("hidden");
  document.getElementById("stopGpsBtn").classList.add("hidden");

  if (notifyServer && selectedShipment) {
    try {
      const resp = await apiRequest(`/driver/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/stop`, {
        method: "POST",
        auth: true,
        authScope: "driver",
      });
      selectedShipment = resp.shipment;
      showToast("Tracking Stopped", "Live GPS broadcasting paused.", "info");
    } catch {
      // Ignore if already delivered or stopped
    }
  }
}

async function startDemoSimulation() {
  if (!selectedShipment) return;
  if (watchId !== null) await stopRealGpsWatch(false);
  if (demoTimer) stopDemoSimulation();

  const progressText = document.getElementById("demoProgressText");
  progressText.textContent = "Loading OSRM road route...";

  try {
    const routeData = await apiRequest(`/demo/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/route`, {
      auth: true,
      authScope: "driver",
    });
    demoWaypoints = routeData.waypoints || [];
    if (!demoWaypoints.length) {
      progressText.textContent = "No route waypoints available.";
      return;
    }

    demoStepIndex = 0;
    updateMapForShipment(selectedShipment, demoWaypoints);
    document.getElementById("driverDemoBanner").classList.remove("hidden");
    document.getElementById("startDemoBtn").classList.add("hidden");
    document.getElementById("stopDemoBtn").classList.remove("hidden");

    const pushStep = async () => {
      if (!selectedShipment || demoStepIndex >= demoWaypoints.length) {
        stopDemoSimulation();
        progressText.textContent = "Demo route completed.";
        return;
      }

      const [lat, lng] = demoWaypoints[demoStepIndex];
      const payload = {
        latitude: lat,
        longitude: lng,
        accuracy: 10.0,
        speed: 22.5,
        timestamp: new Date().toISOString(),
        is_simulated: true,
      };

      try {
        const resp = await apiRequest(`/demo/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/location`, {
          method: "POST",
          auth: true,
          authScope: "driver",
          body: JSON.stringify(payload),
        });
        selectedShipment = resp.shipment;
        updateTelemetryReadout(lat, lng, 10.0, 22.5, payload.timestamp, true);
        updateDriverMarker(lat, lng, 10.0, true);
        if (map && !map.getBounds().contains([lat, lng])) {
          map.panTo([lat, lng], { animate: true });
        }
        progressText.textContent = `DEMO MODE step ${demoStepIndex + 1} / ${demoWaypoints.length}`;
        demoStepIndex += 1;
      } catch (err) {
        stopDemoSimulation();
        progressText.textContent = `Demo stopped: ${err.message}`;
      }
    };

    await pushStep();
    demoTimer = setInterval(pushStep, 2500);
  } catch (err) {
    progressText.textContent = err.message;
  }
}

function stopDemoSimulation() {
  if (demoTimer) {
    clearInterval(demoTimer);
    demoTimer = null;
  }
  document.getElementById("driverDemoBanner").classList.add("hidden");
  document.getElementById("startDemoBtn").classList.remove("hidden");
  document.getElementById("stopDemoBtn").classList.add("hidden");
}

function bindEvents() {
  document.getElementById("driverLoginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("driverLoginError");
    errorBox.classList.add("hidden");
    const username = document.getElementById("driverUsername").value.trim();
    const password = document.getElementById("driverPassword").value;

    try {
      const data = await apiRequest("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      if (data.user.role !== "driver" || !data.user.driver) {
        errorBox.textContent = "Please use the Admin Portal for administrator accounts.";
        errorBox.classList.remove("hidden");
        return;
      }
      saveAuthSession(data.token, data.user, "driver");
      toggleDriverAuth(data.user);
      showToast("Driver Signed In", `Welcome, ${data.user.driver.full_name}`, "success");
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("driverLogoutBtn").addEventListener("click", () => {
    clearAuthSession("driver");
    toggleDriverAuth(null);
  });

  document.getElementById("refreshDriverShipments").addEventListener("click", loadAssignedShipments);

  document.getElementById("assignedShipmentsList").addEventListener("click", async (e) => {
    const card = e.target.closest("[data-tracking]");
    if (!card) return;
    const trackingId = card.dataset.tracking;
    const found = driverShipments.find((s) => s.tracking_id === trackingId);
    if (!found) return;

    if (watchId !== null) await stopRealGpsWatch(true);
    stopDemoSimulation();
    driverTravelledPoints = [];
    if (driverTravelledPolyline) {
      driverTravelledPolyline.remove();
      driverTravelledPolyline = null;
    }
    if (plannedPolyline) {
      plannedPolyline.remove();
      plannedPolyline = null;
    }
    selectedShipment = found;
    renderAssignedList();
    renderSelectedShipment(found, true);
    loadPlannedRouteForDriverMap(found);
  });

  document.getElementById("acceptDeliveryBtn")?.addEventListener("click", async () => {
    if (!selectedShipment) return;
    try {
      const resp = await apiRequest(`/driver/assignments/${encodeURIComponent(selectedShipment.tracking_id)}/accept`, {
        method: "POST",
        auth: true,
        authScope: "driver",
      });
      selectedShipment = resp.shipment;
      document.getElementById("driverAvailabilityLabel").textContent = "ON_DELIVERY";
      await loadAssignedShipments();
      showToast("Delivery Accepted", `${selectedShipment.tracking_id} accepted. You can now start GPS tracking.`, "success");
    } catch (err) {
      showToast("Accept Failed", err.message, "error");
    }
  });

  document.getElementById("rejectDeliveryBtn")?.addEventListener("click", () => {
    document.getElementById("rejectReasonBox").classList.remove("hidden");
  });

  document.getElementById("cancelRejectBtn")?.addEventListener("click", () => {
    document.getElementById("rejectReasonBox").classList.add("hidden");
  });

  document.getElementById("confirmRejectBtn")?.addEventListener("click", async () => {
    if (!selectedShipment) return;
    const reason = document.getElementById("rejectReasonInput").value.trim();
    try {
      await apiRequest(`/driver/assignments/${encodeURIComponent(selectedShipment.tracking_id)}/reject`, {
        method: "POST",
        auth: true,
        authScope: "driver",
        body: JSON.stringify({ reason }),
      });
      showToast("Delivery Rejected", `${selectedShipment.tracking_id} rejected; Admin notified to reassign.`, "warning");
      selectedShipment = null;
      document.getElementById("activeDriverPanel").classList.add("hidden");
      document.getElementById("noShipmentSelected").classList.remove("hidden");
      await loadAssignedShipments();
    } catch (err) {
      showToast("Reject Failed", err.message, "error");
    }
  });

  document.getElementById("startDeliveryBtn").addEventListener("click", async () => {
    if (!selectedShipment) return;
    try {
      const resp = await apiRequest(`/driver/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/start`, {
        method: "POST",
        auth: true,
        authScope: "driver",
      });
      selectedShipment = resp.shipment;
      await loadAssignedShipments();
      showToast("Delivery Started", `${selectedShipment.tracking_id} is now ${selectedShipment.current_status}`, "success");
      startRealGpsWatch();
    } catch (err) {
      showToast("Start Failed", err.message, "error");
    }
  });

  document.getElementById("startGpsBtn").addEventListener("click", startRealGpsWatch);
  document.getElementById("stopGpsBtn").addEventListener("click", () => stopRealGpsWatch(true));

  document.getElementById("driverStatusForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!selectedShipment) return;
    const status = document.getElementById("driverStatusSelect").value;
    const location = document.getElementById("driverLocationLabel").value.trim();
    const notes = document.getElementById("driverStatusNotes").value.trim();

    try {
      const resp = await apiRequest(`/driver/shipments/${encodeURIComponent(selectedShipment.tracking_id)}/status`, {
        method: "PATCH",
        auth: true,
        authScope: "driver",
        body: JSON.stringify({ status, location, notes }),
      });
      selectedShipment = resp.shipment;
      if (status === "Delivered") {
        await stopRealGpsWatch(false);
        stopDemoSimulation();
      }
      await loadAssignedShipments();
      showToast("Status Updated", `${selectedShipment.tracking_id} -> ${status}`, "success");
    } catch (err) {
      showToast("Status Error", err.message, "error");
    }
  });

  document.getElementById("startDemoBtn").addEventListener("click", startDemoSimulation);
  document.getElementById("stopDemoBtn").addEventListener("click", stopDemoSimulation);
  document.getElementById("stopDemoBtnBanner").addEventListener("click", stopDemoSimulation);

  window.addEventListener("online", flushPendingGpsBuffer);
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  bindEvents();

  socketRef = connectSocket({
    onConnect: (socket) => {
      const token = getAuthToken("driver");
      if (token) socket.emit("join_driver_room", { token });
    },
    onDriverAssignmentReceived: (payload) => {
      const s = payload.shipment;
      if (!s) return;
      showToast(
        "New Delivery Assigned",
        `${s.tracking_id}: ${s.product_name} (${s.origin} → ${s.destination})`,
        "warning"
      );
      loadAssignedShipments();
    },
  });

  verifyDriverSession();
});
