/**
 * Socket.IO client wrapper for real-time updates, authorized GPS rooms, and low-stock notifications.
 */
import { apiRequest, escapeHtml } from "./api.js";

let socketInstance = null;

export function showToast(title, message, variant = "info") {
  let container = document.getElementById("toastContainer");
  if (!container) {
    container = document.createElement("div");
    container.id = "toastContainer";
    container.className = "toast-container";
    document.body.appendChild(container);
  }

  const toast = document.createElement("div");
  toast.className = `toast ${variant}`;
  toast.innerHTML = `
    <div style="display: flex; justify-content: space-between; align-items: flex-start; gap: 0.75rem;">
      <div>
        <strong>${escapeHtml(title)}</strong>
        <div style="margin-top: 2px; opacity: 0.92;">${escapeHtml(message)}</div>
      </div>
      <button type="button" aria-label="Dismiss notification" style="background: transparent; border: none; color: #fff; font-weight: 700; cursor: pointer; font-size: 1rem; line-height: 1;">&times;</button>
    </div>
  `;
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  container.appendChild(toast);

  const durationMs = variant === "error" || variant === "warning" ? 8000 : 5000;
  setTimeout(() => {
    toast.remove();
  }, durationMs);
}

export async function refreshLowStockBanner(containerId = "lowStockBanner") {
  const banner = document.getElementById(containerId);
  if (!banner) return;

  try {
    const data = await apiRequest("/inventory/dashboard");
    const items = data.items || [];
    const lowItems = items.filter(
      (i) =>
        i.inventory.available_stock <= i.inventory.minimum_threshold ||
        i.inventory.available_stock <= i.inventory.safety_stock ||
        i.forecast.risk_level === "High" ||
        i.forecast.risk_level === "Medium"
    );

    if (!lowItems.length) {
      banner.classList.add("hidden");
      banner.innerHTML = "";
      return;
    }

    const hasHigh = lowItems.some((i) => i.forecast.risk_level === "High");
    banner.className = `alert-banner ${hasHigh ? "alert-error" : "alert-warning"}`;
    const summaryList = lowItems
      .map((i) => {
        const reason =
          i.inventory.available_stock <= i.inventory.minimum_threshold
            ? `${i.inventory.available_stock} ${i.product.unit} left, min ${i.inventory.minimum_threshold}`
            : i.forecast.days_remaining !== null
            ? `${i.inventory.available_stock} ${i.product.unit} left (~${i.forecast.days_remaining}d before shortage)`
            : `${i.inventory.available_stock} ${i.product.unit} left (${i.forecast.risk_level} risk)`;
        return `<strong>${escapeHtml(i.product.name)}</strong> (${escapeHtml(reason)})`;
      })
      .join(" &bull; ");
    banner.innerHTML = `
      <div style="display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 0.75rem;">
        <div>
          <strong>Low Stock Notification (${lowItems.length}):</strong> ${summaryList}
        </div>
        <a href="/inventory.html" class="btn btn-outline btn-sm">Review &amp; Restock</a>
      </div>
    `;
  } catch {
    // Keep silent if dashboard endpoint fails
  }
}

export function connectSocket(handlers = {}) {
  if (typeof window.io !== "function") {
    return null;
  }

  if (!socketInstance) {
    socketInstance = window.io({
      transports: ["websocket", "polling"],
    });
  }

  const pill = document.getElementById("liveStatusPill");
  const pillText = document.getElementById("liveStatusText");

  const setConnected = (isConnected) => {
    if (!pill || !pillText) return;
    pill.classList.toggle("connected", isConnected);
    pillText.textContent = isConnected ? "Live Sync" : "Reconnecting...";
  };

  socketInstance.on("connect", () => {
    setConnected(true);
    if (handlers.onConnect) handlers.onConnect(socketInstance);
  });

  socketInstance.on("disconnect", () => {
    setConnected(false);
    if (handlers.onDisconnect) handlers.onDisconnect();
  });

  if (handlers.onStatsUpdated) {
    socketInstance.on("stats_updated", handlers.onStatsUpdated);
  }
  if (handlers.onShipmentCreated) {
    socketInstance.on("shipment_created", handlers.onShipmentCreated);
  }
  if (handlers.onShipmentUpdated) {
    socketInstance.on("shipment_updated", handlers.onShipmentUpdated);
  }
  if (handlers.onTrackingAlert) {
    socketInstance.on("tracking_alert", handlers.onTrackingAlert);
  }
  if (handlers.onGpsLocationUpdated) {
    socketInstance.on("gps_location_updated", handlers.onGpsLocationUpdated);
  }
  if (handlers.onTrackingStatusChanged) {
    socketInstance.on("tracking_status_changed", handlers.onTrackingStatusChanged);
  }
  if (handlers.onTrackingError) {
    socketInstance.on("tracking_error", handlers.onTrackingError);
  }
  if (handlers.onInventoryUpdated) {
    socketInstance.on("inventory_updated", handlers.onInventoryUpdated);
  }
  if (handlers.onLowStockAlert) {
    socketInstance.on("low_stock_alert", handlers.onLowStockAlert);
  }
  if (handlers.onShipmentAssigned) {
    socketInstance.on("shipment_assigned", handlers.onShipmentAssigned);
  }
  if (handlers.onDriverAssignmentReceived) {
    socketInstance.on("driver_assignment_received", handlers.onDriverAssignmentReceived);
  }
  if (handlers.onDriverAccepted) {
    socketInstance.on("driver_accepted", handlers.onDriverAccepted);
  }
  if (handlers.onDriverRejected) {
    socketInstance.on("driver_rejected", handlers.onDriverRejected);
  }
  if (handlers.onDriverLocationUpdated) {
    socketInstance.on("driver_location_updated", handlers.onDriverLocationUpdated);
  }
  if (handlers.onDeliveryStatusUpdated) {
    socketInstance.on("delivery_status_updated", handlers.onDeliveryStatusUpdated);
  }
  if (handlers.onShipmentDelivered) {
    socketInstance.on("shipment_delivered", handlers.onShipmentDelivered);
  }
  if (handlers.onAuthError) {
    socketInstance.on("auth_error", handlers.onAuthError);
  }

  return socketInstance;
}
