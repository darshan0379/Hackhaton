import {
  apiRequest,
  escapeHtml,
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
let socketRef = null;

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

  // Show newest update at the top for quick customer readability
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

function renderShipment(shipment) {
  document.getElementById("shipmentResult").classList.remove("hidden");
  document.getElementById("detailTrackingId").textContent = shipment.tracking_id;

  const badge = document.getElementById("detailStatusBadge");
  badge.className = statusBadgeClass(shipment.current_status);
  badge.textContent = shipment.current_status;

  document.getElementById("detailUpdatedAt").textContent = formatTimestamp(shipment.updated_at);
  document.getElementById("detailCustomer").textContent = shipment.customer_name;
  document.getElementById("detailProduct").textContent = `${shipment.product_name} (Qty: ${shipment.quantity})`;
  document.getElementById("detailLocation").textContent = shipment.current_location;
  document.getElementById("detailOrigin").textContent = shipment.origin;
  document.getElementById("detailDestination").textContent = shipment.destination;
  document.getElementById("detailCreatedAt").textContent = formatTimestamp(shipment.created_at);

  renderStepper(shipment.current_status);
  renderTimeline(shipment.history || []);
}

function subscribeToTrackingRoom(trackingId) {
  if (!socketRef) return;
  if (activeTrackingId && activeTrackingId !== trackingId) {
    socketRef.emit("leave_tracking", { tracking_id: activeTrackingId });
  }
  activeTrackingId = trackingId;
  socketRef.emit("join_tracking", { tracking_id: trackingId });
}

async function lookupShipment(trackingId) {
  const cleanId = trackingId.trim().toUpperCase();
  const errorBox = document.getElementById("trackError");
  const resultSection = document.getElementById("shipmentResult");
  errorBox.classList.add("hidden");

  if (!cleanId) return;

  try {
    const data = await apiRequest(`/shipments/${encodeURIComponent(cleanId)}`);
    const shipment = data.shipment;
    renderShipment(shipment);
    subscribeToTrackingRoom(shipment.tracking_id);

    const url = new URL(window.location.href);
    url.searchParams.set("id", shipment.tracking_id);
    window.history.replaceState({}, "", url);
  } catch (err) {
    resultSection.classList.add("hidden");
    document.getElementById("delayedAlert").classList.add("hidden");
    errorBox.textContent = err.message || "Shipment not found.";
    errorBox.classList.remove("hidden");
  }
}

function setupRealtime() {
  socketRef = connectSocket({
    onConnect: (socket) => {
      if (activeTrackingId) {
        socket.emit("join_tracking", { tracking_id: activeTrackingId });
      }
    },
    onTrackingAlert: (payload) => {
      const shipment = payload.shipment;
      if (!shipment || shipment.tracking_id !== activeTrackingId) return;
      renderShipment(shipment);
      const variant = shipment.current_status === "Delayed" ? "warning" : "success";
      showToast(
        "Live Shipment Update",
        `Status is now ${shipment.current_status} at ${shipment.current_location}`,
        variant
      );
    },
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  setupRealtime();

  const input = document.getElementById("trackingIdInput");
  const form = document.getElementById("trackSearchForm");

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    lookupShipment(input.value);
  });

  document.querySelectorAll("[data-sample]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const sampleId = btn.dataset.sample;
      input.value = sampleId;
      lookupShipment(sampleId);
    });
  });

  const urlParams = new URLSearchParams(window.location.search);
  const initialId = urlParams.get("id");
  if (initialId) {
    input.value = initialId;
    lookupShipment(initialId);
  }
});
