import {
  apiRequest,
  escapeHtml,
  formatDistance,
  formatDuration,
  formatTimestamp,
  setupMobileNav,
  statusBadgeClass,
} from "./api.js";
import { connectSocket } from "./socket.js";

const DRIVER_COLORS = ["#1d4ed8", "#059669", "#d97706", "#7c3aed", "#dc2626", "#0891b2"];

let fleetMap = null;
let fleetLayerGroup = null;
let driversData = [];
let markerByDriverId = new Map();

function ensureFleetMap() {
  if (fleetMap || typeof window.L === "undefined") return;
  fleetMap = window.L.map("publicFleetMap").setView([20.5937, 78.9629], 4);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(fleetMap);
  fleetLayerGroup = window.L.layerGroup().addTo(fleetMap);
}

function renderDriversAndMap(drivers, fitAll = true) {
  driversData = drivers;
  ensureFleetMap();

  const rosterEl = document.getElementById("driversRosterList");
  if (!drivers.length) {
    rosterEl.innerHTML = `<div class="empty-state">No active drivers registered.</div>`;
  } else {
    rosterEl.innerHTML = drivers
      .map((d, idx) => {
        const color = DRIVER_COLORS[idx % DRIVER_COLORS.length];
        const activeList = d.active_shipments || [];
        const primaryShip = activeList[0] || null;

        let locationLine = "No GPS fix recorded yet";
        if (primaryShip && primaryShip.latest_lat !== null && primaryShip.latest_lng !== null) {
          locationLine = `${primaryShip.current_location} (${Number(primaryShip.latest_lat).toFixed(4)}, ${Number(primaryShip.latest_lng).toFixed(4)})`;
        } else if (d.current_lat !== null && d.current_lng !== null) {
          locationLine = `Last GPS: ${Number(d.current_lat).toFixed(4)}, ${Number(d.current_lng).toFixed(4)}`;
        } else if (primaryShip) {
          locationLine = `Origin: ${primaryShip.origin}`;
        }

        const shipInfoHtml = activeList.length
          ? activeList
              .map(
                (s) => `
                <div style="margin-top: 0.4rem; padding: 0.45rem 0.55rem; background: var(--bg-subtle); border-radius: 6px; font-size: 0.78rem;">
                  <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.35rem;">
                    <a class="tracking-link" href="/track.html?id=${encodeURIComponent(s.tracking_id)}">${escapeHtml(s.tracking_id)}</a>
                    <span class="${statusBadgeClass(s.current_status)}">${escapeHtml(s.current_status)}</span>
                  </div>
                  <div style="margin-top: 2px;">${escapeHtml(s.origin)} &rarr; ${escapeHtml(s.destination)}</div>
                  ${s.remaining_distance_m !== null && s.remaining_distance_m !== undefined ? `<div style="color: var(--text-muted);">Remaining: ${escapeHtml(formatDistance(s.remaining_distance_m))} &bull; ETA: ${escapeHtml(formatDuration(s.eta_seconds))}</div>` : ""}
                </div>
              `
              )
              .join("")
          : `<div style="font-size: 0.8rem; color: var(--text-muted); margin-top: 0.35rem;">Idle &mdash; Ready for assignment</div>`;

        return `
          <div class="fleet-item" data-driver-id="${d.id}" style="border-left: 4px solid ${color};">
            <div style="display: flex; justify-content: space-between; align-items: center; gap: 0.4rem;">
              <strong>${escapeHtml(d.full_name)}</strong>
              <span class="badge ${d.availability_status === "on_delivery" ? "badge-in-transit" : "badge-delivered"}">
                ${escapeHtml(String(d.availability_status || "available").replace("_", " ").toUpperCase())}
              </span>
            </div>
            <div style="font-size: 0.8rem; color: var(--text-secondary); margin-top: 2px;">
              Vehicle: <strong>${escapeHtml(d.vehicle_number)}</strong>${d.license_plate ? ` (${escapeHtml(d.license_plate)})` : ""}
            </div>
            <div style="font-size: 0.78rem; color: var(--text-muted); margin-top: 3px;">
              ${escapeHtml(locationLine)}
            </div>
            ${shipInfoHtml}
          </div>
        `;
      })
      .join("");
  }

  if (!fleetMap || !fleetLayerGroup) return;
  fleetLayerGroup.clearLayers();
  markerByDriverId.clear();

  const boundsPts = [];
  drivers.forEach((d, idx) => {
    const color = DRIVER_COLORS[idx % DRIVER_COLORS.length];
    const activeList = d.active_shipments || [];
    const initials = d.full_name
      .split(" ")
      .map((w) => w[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();

    let driverLat = d.current_lat;
    let driverLng = d.current_lng;
    let gpsTime = d.last_gps_at;

    activeList.forEach((s) => {
      const originPt = [s.origin_lat, s.origin_lng];
      const destPt = [s.dest_lat, s.dest_lng];
      boundsPts.push(originPt, destPt);

      window.L.circleMarker(originPt, { radius: 5, color, fillColor: "#fff", fillOpacity: 1, weight: 2 })
        .addTo(fleetLayerGroup)
        .bindPopup(`<strong>Pickup (${escapeHtml(s.tracking_id)}):</strong> ${escapeHtml(s.origin)}`);
      window.L.circleMarker(destPt, { radius: 5, color, fillColor: color, fillOpacity: 0.9, weight: 2 })
        .addTo(fleetLayerGroup)
        .bindPopup(`<strong>Destination (${escapeHtml(s.tracking_id)}):</strong> ${escapeHtml(s.destination)}`);
      window.L.polyline([originPt, destPt], { color, weight: 3, dashArray: "6, 6", opacity: 0.65 }).addTo(fleetLayerGroup);

      if (s.latest_lat !== null && s.latest_lng !== null) {
        driverLat = s.latest_lat;
        driverLng = s.latest_lng;
        gpsTime = s.latest_gps_at;
      }
    });

    if (driverLat !== null && driverLng !== null) {
      const pos = [driverLat, driverLng];
      boundsPts.push(pos);
      const icon = window.L.divIcon({
        className: "",
        html: `<div class="vehicle-marker-icon" style="background: ${color}; font-size: 0.72rem; font-weight: 700;">${escapeHtml(initials)}</div>`,
        iconSize: [34, 34],
        iconAnchor: [17, 17],
      });
      const shipSummary = activeList.length
        ? `<br/><strong>Shipment:</strong> ${escapeHtml(activeList[0].tracking_id)} (${escapeHtml(activeList[0].current_status)})`
        : "<br/><strong>Status:</strong> Available / Idle";
      const marker = window.L.marker(pos, { icon })
        .addTo(fleetLayerGroup)
        .bindPopup(
          `<strong>${escapeHtml(d.full_name)}</strong> (${escapeHtml(d.vehicle_number)})${shipSummary}<br/><strong>Last GPS:</strong> ${escapeHtml(gpsTime ? formatTimestamp(gpsTime) : "—")}`
        );
      markerByDriverId.set(d.id, marker);
    }
  });

  if (fitAll && boundsPts.length) {
    fleetMap.fitBounds(window.L.latLngBounds(boundsPts).pad(0.2));
    setTimeout(() => fleetMap.invalidateSize(), 120);
  }
}

async function loadFleetOverview(fitAll = true) {
  try {
    const data = await apiRequest("/fleet/overview");
    renderDriversAndMap(data.drivers || [], fitAll);
  } catch {
    // Keep silent on transient error
  }
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  loadFleetOverview(true);

  document.getElementById("refreshFleetBtn")?.addEventListener("click", () => loadFleetOverview(true));

  document.getElementById("driversRosterList")?.addEventListener("click", (e) => {
    if (e.target.closest("a.tracking-link")) return;
    const card = e.target.closest("[data-driver-id]");
    if (!card || !fleetMap) return;
    const driverId = Number(card.dataset.driverId);
    const marker = markerByDriverId.get(driverId);
    if (marker) {
      fleetMap.setView(marker.getLatLng(), 11);
      marker.openPopup();
      return;
    }
    const driver = driversData.find((d) => d.id === driverId);
    if (driver && driver.active_shipments && driver.active_shipments.length) {
      const s = driver.active_shipments[0];
      fleetMap.fitBounds(window.L.latLngBounds([[s.origin_lat, s.origin_lng], [s.dest_lat, s.dest_lng]]).pad(0.2));
    }
  });

  connectSocket({
    onStatsUpdated: () => loadFleetOverview(false),
    onShipmentUpdated: () => loadFleetOverview(false),
  });

  setInterval(() => loadFleetOverview(false), 10000);
});
