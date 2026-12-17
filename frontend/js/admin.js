import {
  apiRequest,
  clearAuthSession,
  escapeHtml,
  formatDistance,
  formatDuration,
  formatTimestamp,
  getAuthToken,
  saveAuthSession,
  setupMobileNav,
  statusBadgeClass,
} from "./api.js";
import { connectSocket, refreshLowStockBanner, showToast } from "./socket.js";

const FLEET_COLORS = ["#1d4ed8", "#059669", "#d97706", "#7c3aed", "#dc2626", "#0891b2"];

let adminSearchQuery = "";
let shipmentsCache = [];
let inventoryItemsCache = [];
let driversCache = [];
let socketRef = null;

let previewMap = null;
let previewOriginMarker = null;
let previewDestMarker = null;
let previewLine = null;

let fleetMap = null;
let fleetLayersByTracking = new Map();
let activeFleetDeliveries = [];

function ensurePreviewMap() {
  if (previewMap || typeof window.L === "undefined") return;
  const el = document.getElementById("adminPreviewMap");
  if (!el) return;
  previewMap = window.L.map("adminPreviewMap").setView([20.5937, 78.9629], 4);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(previewMap);
}

function ensureFleetMap() {
  if (fleetMap || typeof window.L === "undefined") return;
  const el = document.getElementById("adminFleetMap");
  if (!el) return;
  fleetMap = window.L.map("adminFleetMap").setView([20.5937, 78.9629], 4);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(fleetMap);
}

function updatePreviewMap() {
  ensurePreviewMap();
  if (!previewMap) return;

  const oLat = parseFloat(document.getElementById("originLat").value);
  const oLng = parseFloat(document.getElementById("originLng").value);
  const dLat = parseFloat(document.getElementById("destLat").value);
  const dLng = parseFloat(document.getElementById("destLng").value);

  if (previewOriginMarker) previewOriginMarker.remove();
  if (previewDestMarker) previewDestMarker.remove();
  if (previewLine) previewLine.remove();

  const pts = [];
  if (Number.isFinite(oLat) && Number.isFinite(oLng)) {
    previewOriginMarker = window.L.marker([oLat, oLng])
      .addTo(previewMap)
      .bindPopup(`<strong>Origin:</strong> ${escapeHtml(document.getElementById("origin").value || "Origin")}`);
    pts.push([oLat, oLng]);
  }
  if (Number.isFinite(dLat) && Number.isFinite(dLng)) {
    previewDestMarker = window.L.marker([dLat, dLng])
      .addTo(previewMap)
      .bindPopup(`<strong>Destination:</strong> ${escapeHtml(document.getElementById("destination").value || "Destination")}`);
    pts.push([dLat, dLng]);
  }
  if (pts.length === 2) {
    previewLine = window.L.polyline(pts, { color: "#1d4ed8", weight: 3, dashArray: "6, 6" }).addTo(previewMap);
    previewMap.fitBounds(window.L.latLngBounds(pts).pad(0.22));
  } else if (pts.length === 1) {
    previewMap.setView(pts[0], 10);
  }
  setTimeout(() => previewMap.invalidateSize(), 120);
}

async function resolvePlaceToInputs(text, latInputId, lngInputId) {
  const query = (text || "").trim();
  if (!query) return;
  try {
    const res = await apiRequest(`/geocode?q=${encodeURIComponent(query)}`);
    document.getElementById(latInputId).value = Number(res.latitude).toFixed(6);
    document.getElementById(lngInputId).value = Number(res.longitude).toFixed(6);
    updatePreviewMap();
  } catch {
    // Keep manual or backend fallback
  }
}

function buildFleetPopupHtml(s) {
  const driverLabel = s.driver ? `${s.driver.full_name} (${s.driver.vehicle_number})` : "Unassigned";
  const etaText = s.eta_seconds !== null && s.eta_seconds !== undefined ? formatDuration(s.eta_seconds) : "Unavailable";
  const remDist = s.remaining_distance_m !== null && s.remaining_distance_m !== undefined ? formatDistance(s.remaining_distance_m) : "—";
  const gpsTime = s.latest_gps_at ? formatTimestamp(s.latest_gps_at) : "Awaiting GPS";
  const staleWarn = s.gps_freshness && s.gps_freshness.is_stale && s.latest_gps_at ? " (Stale)" : "";

  return `
    <div style="min-width: 210px;">
      <strong>${escapeHtml(s.tracking_id)}</strong><br/>
      <strong>Driver:</strong> ${escapeHtml(driverLabel)}<br/>
      <strong>Status:</strong> ${escapeHtml(s.current_status)}<br/>
      <strong>Remaining:</strong> ${escapeHtml(remDist)}<br/>
      <strong>ETA:</strong> ${escapeHtml(etaText)}<br/>
      <strong>Last GPS:</strong> ${escapeHtml(gpsTime)}${escapeHtml(staleWarn)}
    </div>
  `;
}

function renderFleetMapAndList(deliveries, fitAll = true) {
  activeFleetDeliveries = deliveries;
  ensureFleetMap();

  const listEl = document.getElementById("activeFleetList");
  if (!deliveries.length) {
    listEl.innerHTML = `<div class="empty-state">No active deliveries right now.</div>`;
  } else {
    listEl.innerHTML = deliveries
      .map((s, idx) => {
        const color = FLEET_COLORS[idx % FLEET_COLORS.length];
        const driverName = s.driver ? `${s.driver.full_name} (${s.driver.vehicle_number})` : "Unassigned";
        const gpsText = s.latest_gps_at ? formatTimestamp(s.latest_gps_at) : "No GPS fix yet";
        const etaText = s.eta_seconds !== null && s.eta_seconds !== undefined ? formatDuration(s.eta_seconds) : "ETA pending";
        const remText = s.remaining_distance_m !== null && s.remaining_distance_m !== undefined ? formatDistance(s.remaining_distance_m) : "—";
        return `
          <div class="fleet-item" data-fleet-id="${escapeHtml(s.tracking_id)}" style="border-left: 4px solid ${color};">
            <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.4rem;">
              <strong class="tracking-link">${escapeHtml(s.tracking_id)}</strong>
              <span class="${statusBadgeClass(s.current_status)}">${escapeHtml(s.current_status)}</span>
            </div>
            <div style="font-size: 0.84rem; font-weight: 600; margin-top: 0.25rem;">${escapeHtml(driverName)}</div>
            <div style="font-size: 0.78rem; color: var(--text-muted);">${escapeHtml(s.origin)} &rarr; ${escapeHtml(s.destination)}</div>
            <div style="font-size: 0.76rem; color: var(--text-secondary); margin-top: 0.25rem;">
              Remaining: ${escapeHtml(remText)} &bull; ETA: ${escapeHtml(etaText)}<br/>
              Last GPS: ${escapeHtml(gpsText)}
            </div>
          </div>
        `;
      })
      .join("");
  }

  if (!fleetMap) return;

  // Clear old layers and draw distinct per-shipment/per-driver layers
  fleetLayersByTracking.forEach((group) => fleetMap.removeLayer(group));
  fleetLayersByTracking.clear();

  const allPts = [];
  deliveries.forEach((s, idx) => {
    const color = FLEET_COLORS[idx % FLEET_COLORS.length];
    const group = window.L.layerGroup().addTo(fleetMap);

    const originPt = [s.origin_lat, s.origin_lng];
    const destPt = [s.dest_lat, s.dest_lng];
    allPts.push(originPt, destPt);

    window.L.circleMarker(originPt, { radius: 6, color, fillColor: "#ffffff", fillOpacity: 1, weight: 3 })
      .addTo(group)
      .bindPopup(`<strong>Pickup (${escapeHtml(s.tracking_id)}):</strong> ${escapeHtml(s.origin)}`);
    window.L.circleMarker(destPt, { radius: 6, color, fillColor: color, fillOpacity: 0.9, weight: 2 })
      .addTo(group)
      .bindPopup(`<strong>Destination (${escapeHtml(s.tracking_id)}):</strong> ${escapeHtml(s.destination)}`);

    const routeCoords = (s.route_coordinates && s.route_coordinates.length >= 2) ? s.route_coordinates : [originPt, destPt];
    window.L.polyline(routeCoords, { color, weight: 3, dashArray: "6, 6", opacity: 0.75 }).addTo(group);

    let driverMarker = null;
    if (s.latest_lat !== null && s.latest_lng !== null) {
      const driverPos = [s.latest_lat, s.latest_lng];
      allPts.push(driverPos);
      const initials = s.driver ? s.driver.full_name.split(" ").map((w) => w[0]).join("").slice(0, 2).toUpperCase() : "TR";
      const icon = window.L.divIcon({
        className: "",
        html: `<div class="vehicle-marker-icon" style="background: ${color}; font-size: 0.72rem; font-weight: 700;">${escapeHtml(initials)}</div>`,
        iconSize: [34, 34],
        iconAnchor: [17, 17],
      });
      driverMarker = window.L.marker(driverPos, { icon }).addTo(group).bindPopup(buildFleetPopupHtml(s));
    }

    fleetLayersByTracking.set(s.tracking_id, { group, driverMarker, color });
  });

  if (fitAll && allPts.length) {
    fleetMap.fitBounds(window.L.latLngBounds(allPts).pad(0.18));
    setTimeout(() => fleetMap.invalidateSize(), 150);
  }
}

async function loadAdminFleet(fitAll = true) {
  try {
    const data = await apiRequest("/admin/fleet", { auth: true });
    renderFleetMapAndList(data.active_deliveries || [], fitAll);
  } catch {
    // Keep silent if fleet fails transiently
  }
}

function updateLiveDriverOnFleetMap(payload) {
  if (!payload || !payload.shipment) return;
  const s = payload.shipment;
  const idx = activeFleetDeliveries.findIndex((item) => item.tracking_id === s.tracking_id);
  if (idx === -1) {
    loadAdminFleet(false);
    return;
  }

  activeFleetDeliveries[idx] = {
    ...activeFleetDeliveries[idx],
    ...s,
    route_coordinates:
      (payload.remaining_route && payload.remaining_route.coordinates) ||
      activeFleetDeliveries[idx].route_coordinates,
  };
  renderFleetMapAndList(activeFleetDeliveries, false);
}

function toggleAuthView(user) {
  const loginSection = document.getElementById("loginSection");
  const adminConsole = document.getElementById("adminConsole");

  if (user) {
    loginSection.classList.add("hidden");
    adminConsole.classList.remove("hidden");
    document.getElementById("adminUsernameLabel").textContent = user.username;
    loadDriversDropdown();
    loadInventoryProductsDropdown();
    loadAdminShipments();
    refreshLowStockBanner();
    loadAdminFleet(true);
    setTimeout(ensurePreviewMap, 150);
    if (socketRef && socketRef.connected) {
      socketRef.emit("join_admin_room", { token: getAuthToken("admin") });
    }
  } else {
    loginSection.classList.remove("hidden");
    adminConsole.classList.add("hidden");
  }
}

async function checkExistingSession() {
  if (!getAuthToken()) {
    toggleAuthView(null);
    return;
  }
  try {
    const data = await apiRequest("/auth/me", { auth: true });
    if (data.user.role === "driver") {
      clearAuthSession();
      toggleAuthView(null);
      return;
    }
    toggleAuthView(data.user);
  } catch {
    clearAuthSession();
    toggleAuthView(null);
  }
}

async function loadDriversDropdown() {
  const select = document.getElementById("driverSelect");
  const modalSelect = document.getElementById("assignDriverSelect");
  try {
    const data = await apiRequest("/drivers", { auth: true });
    const drivers = data.drivers || [];
    driversCache = drivers;
    const optionsHtml = drivers
      .map(
        (d) =>
          `<option value="${escapeHtml(d.id)}">${escapeHtml(d.full_name)} (${escapeHtml(d.vehicle_number)}) — ${escapeHtml(d.availability_status || "available")}</option>`
      )
      .join("");
    select.innerHTML = `<option value="">Unassigned</option>${optionsHtml}`;
    if (modalSelect) {
      modalSelect.innerHTML = optionsHtml || `<option value="">No active drivers</option>`;
    }
  } catch {
    // Keep default Unassigned option
  }
}

async function loadInventoryProductsDropdown() {
  const select = document.getElementById("linkedProductSelect");
  const datalist = document.getElementById("paperProducts");
  if (!select) return;
  try {
    const data = await apiRequest("/inventory/dashboard");
    const items = data.items || [];
    inventoryItemsCache = items;
    const prevValue = select.value;
    select.innerHTML =
      `<option value="">None (Non-inventory shipment)</option>` +
      items
        .map(
          (i) =>
            `<option value="${escapeHtml(i.product.id)}">${escapeHtml(i.product.name)} (Stock: ${escapeHtml(i.inventory.available_stock)} ${escapeHtml(i.product.unit)})</option>`
        )
        .join("");
    if (prevValue && items.some((i) => String(i.product.id) === prevValue)) {
      select.value = prevValue;
    }
    if (datalist) {
      datalist.innerHTML = items.map((i) => `<option value="${escapeHtml(i.product.name)}"></option>`).join("");
    }
  } catch {
    // Keep default None option
  }
}

function renderAdminTable(shipments) {
  const tbody = document.getElementById("adminShipmentsBody");
  if (!shipments.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No shipments found.</td></tr>`;
    return;
  }

  tbody.innerHTML = shipments
    .map((s) => {
      const driverName = s.driver ? `${s.driver.full_name} (${s.driver.vehicle_number})` : "Unassigned";
      const assignBadgeCls = statusBadgeClass(s.assignment_status || "Unassigned");
      const reasonLine =
        s.assignment_status === "Rejected" && s.rejection_reason
          ? `<div style="font-size: 0.74rem; color: #b91c1c; margin-top: 2px;">Reason: ${escapeHtml(s.rejection_reason)}</div>`
          : "";
      const timeNote = s.accepted_at
        ? `<div style="font-size: 0.72rem; color: var(--text-muted);">Accepted: ${escapeHtml(formatTimestamp(s.accepted_at))}</div>`
        : s.rejected_at
        ? `<div style="font-size: 0.72rem; color: #b91c1c;">Rejected: ${escapeHtml(formatTimestamp(s.rejected_at))}</div>`
        : "";

      return `
        <tr>
          <td>
            <a class="tracking-link" href="/track.html?id=${encodeURIComponent(s.tracking_id)}">
              ${escapeHtml(s.tracking_id)}
            </a>
          </td>
          <td><strong>${escapeHtml(s.customer_name)}</strong></td>
          <td>${escapeHtml(s.product_name)} (&times;${escapeHtml(s.quantity)})</td>
          <td>
            <div>${escapeHtml(driverName)}</div>
            <span class="${assignBadgeCls}" style="margin-top: 3px;">${escapeHtml(s.assignment_status || "Unassigned")}</span>
            ${timeNote}
            ${reasonLine}
          </td>
          <td>${escapeHtml(s.current_location)}</td>
          <td><span class="${statusBadgeClass(s.current_status)}">${escapeHtml(s.current_status)}</span></td>
          <td>${escapeHtml(formatTimestamp(s.updated_at))}</td>
          <td style="white-space: nowrap;">
            <button type="button" class="btn btn-accent btn-sm" data-action="assign" data-id="${escapeHtml(s.tracking_id)}">
              ${s.driver_id ? "Reassign" : "Assign"}
            </button>
            <button type="button" class="btn btn-primary btn-sm" data-action="update" data-id="${escapeHtml(s.tracking_id)}">
              Update
            </button>
            <button type="button" class="btn btn-outline btn-sm" data-action="history" data-id="${escapeHtml(s.tracking_id)}">
              History
            </button>
          </td>
        </tr>
      `;
    })
    .join("");
}

async function loadAdminShipments() {
  const query = adminSearchQuery ? `?search=${encodeURIComponent(adminSearchQuery)}` : "";
  try {
    const data = await apiRequest(`/shipments${query}`, { auth: true });
    shipmentsCache = data.shipments || [];
    renderAdminTable(shipmentsCache);
  } catch (err) {
    showToast("Load Failed", err.message, "error");
  }
}

function openAssignModal(trackingId) {
  const shipment = shipmentsCache.find((s) => s.tracking_id === trackingId);
  if (!shipment) return;
  document.getElementById("assignError").classList.add("hidden");
  document.getElementById("assignModalTitle").textContent = `Assign Driver — ${shipment.tracking_id}`;
  document.getElementById("assignTrackingId").value = shipment.tracking_id;
  loadDriversDropdown();
  document.getElementById("assignDriverModal").classList.add("open");
}

function openUpdateModal(trackingId) {
  const shipment = shipmentsCache.find((s) => s.tracking_id === trackingId);
  if (!shipment) return;

  document.getElementById("updateError").classList.add("hidden");
  document.getElementById("updateModalTitle").textContent = `Update ${shipment.tracking_id}`;
  document.getElementById("updateTrackingId").value = shipment.tracking_id;
  document.getElementById("updateStatusSelect").value = shipment.current_status;
  document.getElementById("updateLocationInput").value = shipment.current_location;
  document.getElementById("updateNotesInput").value = "";
  document.getElementById("updateModal").classList.add("open");
}

async function openHistoryModal(trackingId) {
  const modal = document.getElementById("historyModal");
  const body = document.getElementById("historyModalBody");
  document.getElementById("historyModalTitle").textContent = `History: ${trackingId}`;
  body.innerHTML = `<div class="empty-state">Loading history...</div>`;
  modal.classList.add("open");

  try {
    const [shipResp, assignResp] = await Promise.all([
      apiRequest(`/shipments/${encodeURIComponent(trackingId)}`),
      apiRequest(`/shipments/${encodeURIComponent(trackingId)}/assignments`, { auth: true }).catch(() => ({ assignments: [] })),
    ]);

    const assignments = assignResp.assignments || [];
    const assignHtml = assignments.length
      ? `<div style="margin-bottom: 1rem;">
          <h4 style="margin: 0 0 0.45rem;">Driver Assignment Audit</h4>
          ${assignments
            .map(
              (a) => `<div style="font-size: 0.82rem; padding: 0.45rem 0.65rem; background: var(--bg-subtle); border-radius: 6px; margin-bottom: 0.35rem;">
                <strong>${escapeHtml(a.driver_name)}</strong> (${escapeHtml(a.vehicle_number)}) &mdash;
                <span class="${statusBadgeClass(a.status)}">${escapeHtml(a.status)}</span>
                <div style="color: var(--text-muted); margin-top: 2px;">Assigned: ${escapeHtml(formatTimestamp(a.assigned_at))}${a.accepted_at ? ` | Accepted: ${escapeHtml(formatTimestamp(a.accepted_at))}` : ""}${a.rejected_at ? ` | Rejected: ${escapeHtml(formatTimestamp(a.rejected_at))}` : ""}${a.rejection_reason ? ` | Reason: ${escapeHtml(a.rejection_reason)}` : ""}</div>
              </div>`
            )
            .join("")}
        </div>`
      : "";

    const history = [...(shipResp.shipment.history || [])].reverse();
    const timelineHtml = !history.length
      ? `<div class="empty-state">No updates recorded.</div>`
      : history
          .map(
            (entry, idx) => `
            <div class="timeline-item ${idx === 0 ? "latest" : ""}">
              <span class="timeline-marker"></span>
              <div class="timeline-head">
                <span class="${statusBadgeClass(entry.status)}">${escapeHtml(entry.status)}</span>
                <span class="timeline-time">${escapeHtml(formatTimestamp(entry.updated_at))} &bull; ${escapeHtml(entry.updated_by || "System")}</span>
              </div>
              <div class="timeline-location">${escapeHtml(entry.location)}</div>
              ${entry.notes ? `<div class="timeline-notes">${escapeHtml(entry.notes)}</div>` : ""}
            </div>
          `
          )
          .join("");

    body.innerHTML = assignHtml + timelineHtml;
  } catch (err) {
    body.innerHTML = `<div class="alert-banner alert-error">${escapeHtml(err.message)}</div>`;
  }
}

function setupEventHandlers() {
  document.getElementById("routePresetSelect").addEventListener("change", (e) => {
    const val = e.target.value;
    if (val === "auto") {
      resolvePlaceToInputs(document.getElementById("origin").value, "originLat", "originLng");
      resolvePlaceToInputs(document.getElementById("destination").value, "destLat", "destLng");
      return;
    }
    const [oPair, dPair] = val.split("|");
    if (oPair && dPair) {
      const [oLat, oLng] = oPair.split(",");
      const [dLat, dLng] = dPair.split(",");
      document.getElementById("originLat").value = oLat;
      document.getElementById("originLng").value = oLng;
      document.getElementById("destLat").value = dLat;
      document.getElementById("destLng").value = dLng;
      updatePreviewMap();
    }
  });

  document.getElementById("origin").addEventListener("change", (e) => {
    if (document.getElementById("routePresetSelect").value === "auto") {
      resolvePlaceToInputs(e.target.value, "originLat", "originLng");
    }
  });
  document.getElementById("destination").addEventListener("change", (e) => {
    if (document.getElementById("routePresetSelect").value === "auto") {
      resolvePlaceToInputs(e.target.value, "destLat", "destLng");
    }
  });

  document.getElementById("previewRouteBtn").addEventListener("click", async () => {
    await Promise.all([
      resolvePlaceToInputs(document.getElementById("origin").value, "originLat", "originLng"),
      resolvePlaceToInputs(document.getElementById("destination").value, "destLat", "destLng"),
    ]);
    updatePreviewMap();
  });

  ["originLat", "originLng", "destLat", "destLng"].forEach((id) => {
    document.getElementById(id).addEventListener("change", updatePreviewMap);
  });

  document.getElementById("linkedProductSelect").addEventListener("change", (e) => {
    const selectedId = Number(e.target.value);
    const match = inventoryItemsCache.find((i) => i.product.id === selectedId);
    if (match) {
      document.getElementById("productName").value = match.product.name;
    }
  });

  document.getElementById("productName").addEventListener("input", (e) => {
    const typed = e.target.value.trim().toLowerCase();
    const match = inventoryItemsCache.find((i) => i.product.name.toLowerCase() === typed);
    const select = document.getElementById("linkedProductSelect");
    if (match && select) {
      select.value = String(match.product.id);
    }
  });

  document.getElementById("refreshFleetBtn")?.addEventListener("click", () => loadAdminFleet(true));

  document.getElementById("activeFleetList")?.addEventListener("click", (e) => {
    const card = e.target.closest("[data-fleet-id]");
    if (!card || !fleetMap) return;
    const item = activeFleetDeliveries.find((s) => s.tracking_id === card.dataset.fleetId);
    if (!item) return;
    if (item.latest_lat !== null && item.latest_lng !== null) {
      fleetMap.setView([item.latest_lat, item.latest_lng], 11);
      const layerInfo = fleetLayersByTracking.get(item.tracking_id);
      if (layerInfo && layerInfo.driverMarker) layerInfo.driverMarker.openPopup();
    } else {
      fleetMap.fitBounds(window.L.latLngBounds([[item.origin_lat, item.origin_lng], [item.dest_lat, item.dest_lng]]).pad(0.2));
    }
  });

  document.getElementById("loginForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("loginError");
    errorBox.classList.add("hidden");

    const username = document.getElementById("loginUsername").value.trim();
    const password = document.getElementById("loginPassword").value;

    try {
      const data = await apiRequest("/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
      if (data.user.role === "driver") {
        errorBox.textContent = "Please sign in via the Driver GPS page for driver accounts.";
        errorBox.classList.remove("hidden");
        return;
      }
      saveAuthSession(data.token, data.user);
      toggleAuthView(data.user);
      showToast("Signed In", `Welcome back, ${data.user.username}`, "success");
    } catch (err) {
      errorBox.textContent = err.message || "Login failed.";
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("logoutBtn").addEventListener("click", () => {
    clearAuthSession();
    toggleAuthView(null);
  });

  document.getElementById("createShipmentForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const alertBox = document.getElementById("createAlert");
    alertBox.classList.add("hidden");

    const driverIdRaw = document.getElementById("driverSelect").value;
    const productIdRaw = document.getElementById("linkedProductSelect")?.value;
    const shipmentType = document.getElementById("shipmentTypeSelect")?.value || "outgoing";
    const originText = document.getElementById("origin").value.trim();
    const initialLocText = document.getElementById("initialLocation").value.trim() || originText;

    const oLatRaw = document.getElementById("originLat").value.trim();
    const oLngRaw = document.getElementById("originLng").value.trim();
    const dLatRaw = document.getElementById("destLat").value.trim();
    const dLngRaw = document.getElementById("destLng").value.trim();

    const payload = {
      customer_name: document.getElementById("customerName").value.trim(),
      customer_phone: document.getElementById("customerPhone")?.value.trim() || "",
      destination: document.getElementById("destination").value.trim(),
      product_name: document.getElementById("productName").value.trim(),
      quantity: Number(document.getElementById("quantity").value),
      origin: originText,
      current_location: initialLocText,
      driver_id: driverIdRaw ? Number(driverIdRaw) : null,
      product_id: productIdRaw ? Number(productIdRaw) : null,
      shipment_type: shipmentType,
      origin_lat: oLatRaw ? Number(oLatRaw) : null,
      origin_lng: oLngRaw ? Number(oLngRaw) : null,
      dest_lat: dLatRaw ? Number(dLatRaw) : null,
      dest_lng: dLngRaw ? Number(dLngRaw) : null,
      notes: document.getElementById("initialNotes").value.trim(),
    };

    try {
      const data = await apiRequest("/shipments", {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      const created = data.shipment;
      document.getElementById("originLat").value = Number(created.origin_lat).toFixed(6);
      document.getElementById("originLng").value = Number(created.origin_lng).toFixed(6);
      document.getElementById("destLat").value = Number(created.dest_lat).toFixed(6);
      document.getElementById("destLng").value = Number(created.dest_lng).toFixed(6);
      updatePreviewMap();

      alertBox.className = "alert-banner alert-success";
      alertBox.innerHTML = `Created shipment <strong>${escapeHtml(created.tracking_id)}</strong>. <a href="/track.html?id=${encodeURIComponent(created.tracking_id)}" style="text-decoration: underline;">Open live tracking map</a>`;
      alertBox.classList.remove("hidden");

      document.getElementById("customerName").value = "";
      if (document.getElementById("customerPhone")) document.getElementById("customerPhone").value = "";
      document.getElementById("destination").value = "";
      document.getElementById("productName").value = "";
      document.getElementById("quantity").value = "10";
      document.getElementById("initialNotes").value = "";
      document.getElementById("destLat").value = "";
      document.getElementById("destLng").value = "";
      loadAdminShipments();
      loadAdminFleet(true);
    } catch (err) {
      if (err.status === 401) {
        clearAuthSession();
        toggleAuthView(null);
        return;
      }
      alertBox.className = "alert-banner alert-error";
      alertBox.textContent = err.message || "Could not create shipment.";
      alertBox.classList.remove("hidden");
    }
  });

  document.getElementById("adminShipmentsBody").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const trackingId = btn.dataset.id;
    if (btn.dataset.action === "assign") openAssignModal(trackingId);
    if (btn.dataset.action === "update") openUpdateModal(trackingId);
    if (btn.dataset.action === "history") openHistoryModal(trackingId);
  });

  document.getElementById("assignDriverForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("assignError");
    errorBox.classList.add("hidden");
    const trackingId = document.getElementById("assignTrackingId").value;
    const driverId = Number(document.getElementById("assignDriverSelect").value);
    try {
      await apiRequest(`/shipments/${encodeURIComponent(trackingId)}/assign`, {
        method: "POST",
        auth: true,
        body: JSON.stringify({ driver_id: driverId }),
      });
      document.getElementById("assignDriverModal").classList.remove("open");
      showToast("Driver Assigned", `${trackingId} assigned & driver notified.`, "success");
      loadAdminShipments();
      loadAdminFleet(false);
    } catch (err) {
      errorBox.textContent = err.message || "Could not assign driver.";
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("updateStatusForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("updateError");
    errorBox.classList.add("hidden");

    const trackingId = document.getElementById("updateTrackingId").value;
    const payload = {
      status: document.getElementById("updateStatusSelect").value,
      location: document.getElementById("updateLocationInput").value.trim(),
      notes: document.getElementById("updateNotesInput").value.trim(),
    };

    try {
      await apiRequest(`/shipments/${encodeURIComponent(trackingId)}/status`, {
        method: "PATCH",
        auth: true,
        body: JSON.stringify(payload),
      });
      document.getElementById("updateModal").classList.remove("open");
      showToast("Status Updated", `${trackingId} -> ${payload.status}`, "success");
      loadAdminShipments();
      loadAdminFleet(false);
    } catch (err) {
      if (err.status === 401) {
        document.getElementById("updateModal").classList.remove("open");
        clearAuthSession();
        toggleAuthView(null);
        return;
      }
      errorBox.textContent = err.message || "Could not update shipment.";
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("closeAssignModal").addEventListener("click", () => {
    document.getElementById("assignDriverModal").classList.remove("open");
  });
  document.getElementById("closeUpdateModal").addEventListener("click", () => {
    document.getElementById("updateModal").classList.remove("open");
  });
  document.getElementById("closeHistoryModal").addEventListener("click", () => {
    document.getElementById("historyModal").classList.remove("open");
  });

  let searchTimer = null;
  document.getElementById("adminSearchInput").addEventListener("input", (e) => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      adminSearchQuery = e.target.value.trim();
      loadAdminShipments();
    }, 250);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  setupEventHandlers();

  socketRef = connectSocket({
    onConnect: (socket) => {
      const token = getAuthToken("admin");
      if (token) socket.emit("join_admin_room", { token });
    },
    onShipmentCreated: () => {
      if (getAuthToken()) loadAdminShipments();
    },
    onShipmentUpdated: () => {
      if (getAuthToken()) loadAdminShipments();
    },
    onShipmentAssigned: () => {
      if (getAuthToken()) {
        loadAdminShipments();
        loadAdminFleet(false);
      }
    },
    onDriverAccepted: (payload) => {
      if (!getAuthToken()) return;
      const s = payload.shipment;
      showToast("Driver Accepted", `${s.driver?.full_name || "Driver"} accepted ${s.tracking_id}`, "success");
      loadAdminShipments();
      loadDriversDropdown();
      loadAdminFleet(false);
    },
    onDriverRejected: (payload) => {
      if (!getAuthToken()) return;
      const s = payload.shipment;
      showToast(
        "Driver Rejected Assignment",
        `${payload.rejected_by?.full_name || "Driver"} rejected ${s.tracking_id}${payload.reason ? `: ${payload.reason}` : ""}. Please reassign.`,
        "error"
      );
      loadAdminShipments();
      loadDriversDropdown();
      loadAdminFleet(false);
    },
    onDriverLocationUpdated: (payload) => {
      if (!getAuthToken()) return;
      updateLiveDriverOnFleetMap(payload);
    },
    onDeliveryStatusUpdated: () => {
      if (!getAuthToken()) return;
      loadAdminShipments();
      loadAdminFleet(false);
    },
    onShipmentDelivered: (payload) => {
      if (!getAuthToken()) return;
      showToast("Delivery Completed", `${payload.shipment?.tracking_id} was delivered.`, "success");
      loadAdminShipments();
      loadDriversDropdown();
      loadAdminFleet(false);
    },
    onInventoryUpdated: () => {
      if (getAuthToken()) {
        loadInventoryProductsDropdown();
        refreshLowStockBanner();
      }
    },
    onLowStockAlert: (alert) => {
      if (getAuthToken()) {
        showToast(
          `Low Stock Alert (${alert.risk_level})`,
          alert.message,
          alert.risk_level === "High" ? "error" : "warning"
        );
        refreshLowStockBanner();
      }
    },
  });

  checkExistingSession();
});
