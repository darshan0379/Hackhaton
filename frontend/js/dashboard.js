import {
  apiRequest,
  escapeHtml,
  formatTimestamp,
  setupMobileNav,
  statusBadgeClass,
} from "./api.js";
import { connectSocket, refreshLowStockBanner, showToast } from "./socket.js";

let activeStatusFilter = "";
let activeSearchQuery = "";
let currentShipments = [];

function renderStats(stats) {
  document.getElementById("statTotal").textContent = stats.total ?? 0;
  document.getElementById("statDelivered").textContent = stats.delivered ?? 0;
  document.getElementById("statInTransit").textContent = stats.in_transit ?? 0;
  document.getElementById("statDelayed").textContent = stats.delayed ?? 0;
}

function renderShipmentsTable(shipments, highlightTrackingId = null) {
  const tbody = document.getElementById("shipmentsTableBody");
  if (!shipments.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="empty-state">
          No shipments match the current filter.
        </td>
      </tr>
    `;
    return;
  }

  tbody.innerHTML = shipments
    .map((s) => {
      const flashClass =
        highlightTrackingId && s.tracking_id === highlightTrackingId
          ? "row-flash"
          : "";
      return `
        <tr class="${flashClass}" data-tracking-id="${escapeHtml(s.tracking_id)}">
          <td>
            <a class="tracking-link" href="/track.html?id=${encodeURIComponent(s.tracking_id)}">
              ${escapeHtml(s.tracking_id)}
            </a>
          </td>
          <td><strong>${escapeHtml(s.customer_name)}</strong></td>
          <td>${escapeHtml(s.product_name)} <span style="color: var(--text-muted);">(&times;${escapeHtml(s.quantity)})</span></td>
          <td>${escapeHtml(s.destination)}</td>
          <td>${escapeHtml(s.current_location)}</td>
          <td><span class="${statusBadgeClass(s.current_status)}">${escapeHtml(s.current_status)}</span></td>
          <td>${escapeHtml(formatTimestamp(s.updated_at))}</td>
          <td>
            <a class="btn btn-outline btn-sm" href="/track.html?id=${encodeURIComponent(s.tracking_id)}">
              View Timeline
            </a>
          </td>
        </tr>
      `;
    })
    .join("");
}

async function loadDashboardData(highlightTrackingId = null) {
  const errorBox = document.getElementById("dashboardError");
  errorBox.classList.add("hidden");

  const params = new URLSearchParams();
  if (activeStatusFilter) params.set("status", activeStatusFilter);
  if (activeSearchQuery) params.set("search", activeSearchQuery);
  const queryStr = params.toString() ? `?${params.toString()}` : "";

  try {
    const [statsData, shipmentsData] = await Promise.all([
      apiRequest("/stats"),
      apiRequest(`/shipments${queryStr}`),
    ]);
    renderStats(statsData);
    currentShipments = shipmentsData.shipments || [];
    renderShipmentsTable(currentShipments, highlightTrackingId);
  } catch (err) {
    errorBox.textContent = err.message || "Failed to load dashboard data.";
    errorBox.classList.remove("hidden");
  }
}

function setupInteractions() {
  const quickForm = document.getElementById("quickTrackForm");
  const quickInput = document.getElementById("quickTrackInput");
  quickForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const trackingId = quickInput.value.trim().toUpperCase();
    if (!trackingId) return;
    window.location.href = `/track.html?id=${encodeURIComponent(trackingId)}`;
  });

  const filterGroup = document.getElementById("statusFilters");
  filterGroup.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill-btn");
    if (!btn) return;
    filterGroup.querySelectorAll(".pill-btn").forEach((el) => el.classList.remove("active"));
    btn.classList.add("active");
    activeStatusFilter = btn.dataset.status || "";
    loadDashboardData();
  });

  let searchTimer = null;
  const tableSearch = document.getElementById("tableSearchInput");
  tableSearch.addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      activeSearchQuery = tableSearch.value.trim();
      loadDashboardData();
    }, 250);
  });
}

function initRealtime() {
  connectSocket({
    onStatsUpdated: (stats) => {
      renderStats(stats);
    },
    onShipmentCreated: (shipment) => {
      showToast(
        "New Shipment Created",
        `${shipment.tracking_id} for ${shipment.customer_name}`,
        "success"
      );
      loadDashboardData(shipment.tracking_id);
    },
    onShipmentUpdated: (payload) => {
      const shipment = payload.shipment;
      if (!shipment) return;
      const variant = shipment.current_status === "Delayed" ? "warning" : "info";
      showToast(
        `Shipment ${shipment.tracking_id} Updated`,
        `${shipment.current_status} — ${shipment.current_location}`,
        variant
      );
      loadDashboardData(shipment.tracking_id);
    },
    onInventoryUpdated: () => {
      refreshLowStockBanner();
    },
    onLowStockAlert: (alert) => {
      showToast(
        `Low Stock Alert (${alert.risk_level})`,
        alert.message,
        alert.risk_level === "High" ? "error" : "warning"
      );
      refreshLowStockBanner();
    },
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  setupInteractions();
  loadDashboardData();
  refreshLowStockBanner();
  initRealtime();
});
