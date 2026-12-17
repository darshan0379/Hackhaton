import {
  apiRequest,
  clearAuthSession,
  escapeHtml,
  formatTimestamp,
  getAuthToken,
  saveAuthSession,
  setupMobileNav,
  statusBadgeClass,
} from "./api.js";
import { connectSocket, showToast } from "./socket.js";

let adminSearchQuery = "";
let shipmentsCache = [];

function toggleAuthView(user) {
  const loginSection = document.getElementById("loginSection");
  const adminConsole = document.getElementById("adminConsole");

  if (user) {
    loginSection.classList.add("hidden");
    adminConsole.classList.remove("hidden");
    document.getElementById("adminUsernameLabel").textContent = user.username;
    loadAdminShipments();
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
    toggleAuthView(data.user);
  } catch {
    clearAuthSession();
    toggleAuthView(null);
  }
}

function renderAdminTable(shipments) {
  const tbody = document.getElementById("adminShipmentsBody");
  if (!shipments.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No shipments found.</td></tr>`;
    return;
  }

  tbody.innerHTML = shipments
    .map(
      (s) => `
      <tr>
        <td>
          <a class="tracking-link" href="/track.html?id=${encodeURIComponent(s.tracking_id)}">
            ${escapeHtml(s.tracking_id)}
          </a>
        </td>
        <td><strong>${escapeHtml(s.customer_name)}</strong></td>
        <td>${escapeHtml(s.product_name)} (&times;${escapeHtml(s.quantity)})</td>
        <td>${escapeHtml(s.destination)}</td>
        <td>${escapeHtml(s.current_location)}</td>
        <td><span class="${statusBadgeClass(s.current_status)}">${escapeHtml(s.current_status)}</span></td>
        <td>${escapeHtml(formatTimestamp(s.updated_at))}</td>
        <td style="white-space: nowrap;">
          <button type="button" class="btn btn-primary btn-sm" data-action="update" data-id="${escapeHtml(s.tracking_id)}">
            Update
          </button>
          <button type="button" class="btn btn-outline btn-sm" data-action="history" data-id="${escapeHtml(s.tracking_id)}">
            History
          </button>
        </td>
      </tr>
    `
    )
    .join("");
}

async function loadAdminShipments() {
  const query = adminSearchQuery ? `?search=${encodeURIComponent(adminSearchQuery)}` : "";
  try {
    const data = await apiRequest(`/shipments${query}`);
    shipmentsCache = data.shipments || [];
    renderAdminTable(shipmentsCache);
  } catch (err) {
    showToast("Load Failed", err.message, "error");
  }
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
    const data = await apiRequest(`/shipments/${encodeURIComponent(trackingId)}`);
    const history = [...(data.shipment.history || [])].reverse();
    if (!history.length) {
      body.innerHTML = `<div class="empty-state">No updates recorded.</div>`;
      return;
    }
    body.innerHTML = history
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
  } catch (err) {
    body.innerHTML = `<div class="alert-banner alert-error">${escapeHtml(err.message)}</div>`;
  }
}

function setupEventHandlers() {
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

    const payload = {
      customer_name: document.getElementById("customerName").value.trim(),
      destination: document.getElementById("destination").value.trim(),
      product_name: document.getElementById("productName").value.trim(),
      quantity: Number(document.getElementById("quantity").value),
      origin: document.getElementById("origin").value.trim(),
      current_location: document.getElementById("initialLocation").value.trim(),
      notes: document.getElementById("initialNotes").value.trim(),
    };

    try {
      const data = await apiRequest("/shipments", {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      const created = data.shipment;
      alertBox.className = "alert-banner alert-success";
      alertBox.innerHTML = `Created shipment <strong>${escapeHtml(created.tracking_id)}</strong>. <a href="/track.html?id=${encodeURIComponent(created.tracking_id)}" style="text-decoration: underline;">Open tracking page</a>`;
      alertBox.classList.remove("hidden");

      document.getElementById("customerName").value = "";
      document.getElementById("destination").value = "";
      document.getElementById("productName").value = "";
      document.getElementById("quantity").value = "10";
      document.getElementById("initialNotes").value = "";
      loadAdminShipments();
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
    if (btn.dataset.action === "update") openUpdateModal(trackingId);
    if (btn.dataset.action === "history") openHistoryModal(trackingId);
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
  checkExistingSession();

  connectSocket({
    onShipmentCreated: () => {
      if (getAuthToken()) loadAdminShipments();
    },
    onShipmentUpdated: () => {
      if (getAuthToken()) loadAdminShipments();
    },
  });
});
