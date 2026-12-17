/**
 * Socket.IO client wrapper for real-time updates and toast notifications.
 */
import { escapeHtml } from "./api.js";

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
    <strong>${escapeHtml(title)}</strong>
    <div style="margin-top: 2px; opacity: 0.92;">${escapeHtml(message)}</div>
  `;
  container.appendChild(toast);

  setTimeout(() => {
    toast.remove();
  }, 5000);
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

  return socketInstance;
}
