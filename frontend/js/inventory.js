import {
  apiRequest,
  escapeHtml,
  formatTimestamp,
  getAuthToken,
  getStoredUser,
  setupMobileNav,
} from "./api.js";
import { connectSocket, refreshLowStockBanner, showToast } from "./socket.js";

let dashboardData = null;
let stockChart = null;
let trendChart = null;
let selectedChartProductId = null;
let recommendationsCache = [];

function riskBadgeClass(risk) {
  return `risk-badge risk-${String(risk || "low").toLowerCase()}`;
}

function updateAdminStatusBanner() {
  const token = getAuthToken("admin");
  const user = getStoredUser("admin");
  const badge = document.getElementById("invAdminBadge");
  const notice = document.getElementById("invNoticeBanner");

  if (token && user && user.role !== "driver") {
    badge.textContent = `Admin: ${user.username}`;
    badge.classList.add("connected");
    notice.classList.add("hidden");
    return true;
  }
  badge.textContent = "Read-Only View (Sign in for Admin Actions)";
  badge.classList.remove("connected");
  notice.classList.remove("hidden");
  return false;
}

function renderKpis(stats) {
  document.getElementById("kpiTotalProducts").textContent = stats.total_products ?? 0;
  document.getElementById("kpiAtRisk").textContent = stats.at_risk ?? 0;
  document.getElementById("kpiRestockNeeded").textContent = stats.restock_needed ?? 0;
  document.getElementById("kpiPendingApprovals").textContent = stats.pending_approvals ?? 0;
}

function renderStockComparisonChart(items) {
  if (typeof window.Chart === "undefined") return;
  const ctx = document.getElementById("stockComparisonChart");
  if (!ctx) return;

  const labels = items.map((i) => i.product.name);
  const stockValues = items.map((i) => i.inventory.available_stock);
  const minValues = items.map((i) => i.inventory.minimum_threshold);
  const barColors = items.map((i) => {
    if (i.forecast.risk_level === "High") return "rgba(220, 38, 38, 0.82)";
    if (i.forecast.risk_level === "Medium") return "rgba(217, 119, 6, 0.82)";
    return "rgba(22, 163, 74, 0.82)";
  });

  if (stockChart) stockChart.destroy();
  stockChart = new window.Chart(ctx, {
    type: "bar",
    data: {
      labels,
      datasets: [
        {
          label: "Available Stock",
          data: stockValues,
          backgroundColor: barColors,
          borderRadius: 6,
        },
        {
          label: "Minimum Threshold",
          data: minValues,
          backgroundColor: "rgba(100, 116, 139, 0.35)",
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { position: "bottom" } },
      scales: { y: { beginAtZero: true } },
    },
  });
}

async function loadDemandTrendChart(productId) {
  if (!productId || typeof window.Chart === "undefined") return;
  const ctx = document.getElementById("demandTrendChart");
  if (!ctx) return;

  const mode = document.getElementById("trendModeSelect")?.value || "stock_trend";

  try {
    const data = await apiRequest(`/inventory/products/${productId}/history`);
    const demand = data.demand_history || [];
    const stockTrend = data.stock_trend || [];
    const hasSimulated = demand.some((d) => d.is_simulated);

    if (mode === "stock_trend") {
      document.getElementById("trendProductBadge").textContent =
        `${data.product.name} • Stock trajectory + projected depletion (Min: ${data.inventory.minimum_threshold})`;

      const labels = stockTrend.map((pt) => pt.label);
      const values = stockTrend.map((pt) => pt.stock);
      const minLine = stockTrend.map(() => data.inventory.minimum_threshold);

      if (trendChart) trendChart.destroy();
      trendChart = new window.Chart(ctx, {
        type: "line",
        data: {
          labels,
          datasets: [
            {
              label: `Stock Balance & Forecast (${data.product.unit})`,
              data: values,
              borderColor: "#1d4ed8",
              backgroundColor: "rgba(29, 78, 216, 0.12)",
              fill: true,
              tension: 0.25,
              segment: {
                borderDash: (s) => (stockTrend[s.p1DataIndex]?.is_projected ? [6, 5] : undefined),
                borderColor: (s) => (stockTrend[s.p1DataIndex]?.is_projected ? "#d97706" : "#1d4ed8"),
              },
            },
            {
              label: "Minimum Threshold",
              data: minLine,
              borderColor: "#dc2626",
              borderDash: [4, 4],
              pointRadius: 0,
              fill: false,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: "bottom" } },
          scales: { y: { beginAtZero: true } },
        },
      });
      return;
    }

    document.getElementById("trendProductBadge").textContent = hasSimulated
      ? `${data.product.name} • Includes SIMULATED demo demand data`
      : `${data.product.name} • ${demand.length} historical record(s)`;

    const labels = demand.map((d) => d.recorded_date);
    const values = demand.map((d) => d.daily_equivalent);

    if (trendChart) trendChart.destroy();
    trendChart = new window.Chart(ctx, {
      type: "line",
      data: {
        labels: labels.length ? labels : ["No History"],
        datasets: [
          {
            label: `Daily Consumption (${data.product.unit})`,
            data: values.length ? values : [0],
            borderColor: "#1d4ed8",
            backgroundColor: "rgba(29, 78, 216, 0.12)",
            fill: true,
            tension: 0.28,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom" } },
        scales: { y: { beginAtZero: true } },
      },
    });
  } catch {
    // Ignore transient chart load errors
  }
}

function renderRecommendationsTable(recommendations) {
  const tbody = document.getElementById("recommendationsBody");
  if (!recommendations.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-state">No restock recommendations generated yet.</td></tr>`;
    return;
  }

  tbody.innerHTML = recommendations
    .map((r) => {
      let actionHtml = "";
      if (r.status === "pending") {
        actionHtml = `
          <button type="button" class="btn btn-primary btn-sm" data-rec-action="approve" data-rec-id="${r.id}">Approve</button>
          <button type="button" class="btn btn-outline btn-sm" data-rec-action="dismiss" data-rec-id="${r.id}">Dismiss</button>
        `;
      } else if (r.status === "approved") {
        actionHtml = `
          <span class="badge badge-delivered">APPROVED${r.approved_by ? ` (${escapeHtml(r.approved_by)})` : ""}</span>
          <button type="button" class="btn btn-accent btn-sm" data-rec-action="create-shipment" data-rec-id="${r.id}">Dispatch Restock</button>
        `;
      } else {
        actionHtml = `<span class="badge ${r.status === "ordered" ? "badge-in-transit" : "badge-created"}">${escapeHtml(r.status.toUpperCase())}${r.approved_by ? ` (${escapeHtml(r.approved_by)})` : ""}</span>`;
      }

      return `
        <tr>
          <td>
            <strong>${escapeHtml(r.product_name)}</strong>
            <div style="font-size: 0.78rem; color: var(--text-muted); max-width: 340px;">${escapeHtml(r.explanation)}</div>
          </td>
          <td><span class="${riskBadgeClass(r.risk_level)}">${escapeHtml(r.risk_level)}</span></td>
          <td>${escapeHtml(r.current_stock)} ${escapeHtml(r.unit)}</td>
          <td>${escapeHtml(r.avg_daily_demand)} / day</td>
          <td>${r.days_remaining !== null ? `${escapeHtml(r.days_remaining)}d` : "N/A"}</td>
          <td>${escapeHtml(r.expected_shortage_date || "Insufficient data")}</td>
          <td>${escapeHtml(r.order_by_date || "—")}</td>
          <td><strong>${escapeHtml(r.recommended_qty)} ${escapeHtml(r.unit)}</strong></td>
          <td style="white-space: nowrap;">${actionHtml}</td>
        </tr>
      `;
    })
    .join("");
}

function renderInventoryTable(items) {
  const tbody = document.getElementById("inventoryTableBody");
  if (!items.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No inventory products found.</td></tr>`;
    return;
  }

  tbody.innerHTML = items
    .map(({ product, inventory, forecast }) => {
      const simTag = forecast.has_simulated_history
        ? `<span style="font-size: 0.72rem; color: #b45309; display: block;">Demo history</span>`
        : "";
      return `
        <tr>
          <td>
            <strong>${escapeHtml(product.name)}</strong>
            <div style="font-size: 0.76rem; color: var(--text-muted); font-family: monospace;">${escapeHtml(product.sku)}</div>
          </td>
          <td>${escapeHtml(product.category)}</td>
          <td><strong>${escapeHtml(inventory.available_stock)}</strong> ${escapeHtml(product.unit)}</td>
          <td>${escapeHtml(inventory.minimum_threshold)} / ${escapeHtml(inventory.safety_stock)}</td>
          <td>${escapeHtml(forecast.avg_daily_demand)} / day ${simTag}</td>
          <td><span class="badge badge-created">${escapeHtml(forecast.forecast_confidence)}</span></td>
          <td><span class="${riskBadgeClass(forecast.risk_level)}">${escapeHtml(forecast.risk_level)}</span></td>
          <td style="white-space: nowrap;">
            <button type="button" class="btn btn-primary btn-sm" data-inv-action="tx" data-id="${product.id}" data-name="${escapeHtml(product.name)}">Stock</button>
            <button type="button" class="btn btn-outline btn-sm" data-inv-action="demand" data-id="${product.id}" data-name="${escapeHtml(product.name)}">Demand</button>
            <button type="button" class="btn btn-outline btn-sm" data-inv-action="history" data-id="${product.id}">History</button>
            <button type="button" class="btn btn-danger btn-sm" data-inv-action="delete" data-id="${product.id}" data-name="${escapeHtml(product.name)}" data-stock="${inventory.available_stock}" data-unit="${escapeHtml(product.unit)}">Delete Stock</button>
          </td>
        </tr>
      `;
    })
    .join("");
}

async function loadBriefing() {
  try {
    const data = await apiRequest("/inventory/assistant/summary");
    document.getElementById("aiBriefingBox").textContent = data.summary || "Inventory analysis complete.";
  } catch (err) {
    document.getElementById("aiBriefingBox").textContent = err.message;
  }
}

async function loadSuppliersDropdown() {
  try {
    const data = await apiRequest("/inventory/suppliers");
    const select = document.getElementById("prodSupplier");
    select.innerHTML = `<option value="">Unassigned (Default 3d lead time)</option>` +
      (data.suppliers || [])
        .map((s) => `<option value="${s.id}">${escapeHtml(s.name)} (${s.lead_time_days}d lead time)</option>`)
        .join("");
  } catch {
    // Ignore
  }
}

async function loadDriversForRestockModal() {
  const select = document.getElementById("dispatchDriverSelect");
  if (!select) return;
  try {
    const data = await apiRequest("/drivers", { auth: true });
    const drivers = data.drivers || [];
    select.innerHTML =
      `<option value="">Select a driver...</option>` +
      drivers
        .map(
          (d) =>
            `<option value="${escapeHtml(d.id)}">${escapeHtml(d.full_name)} (${escapeHtml(d.vehicle_number)}) — ${escapeHtml(d.availability_status || "available")}</option>`
        )
        .join("");
  } catch {
    select.innerHTML = `<option value="">Sign in as Admin to load drivers</option>`;
  }
}

function openDispatchRestockModal(recId) {
  const rec = recommendationsCache.find((r) => String(r.id) === String(recId));
  if (!rec) return;
  document.getElementById("dispatchRestockError").classList.add("hidden");
  document.getElementById("dispatchRestockTitle").textContent = `Dispatch Restock: ${rec.product_name}`;
  document.getElementById("dispatchRecId").value = String(rec.id);
  document.getElementById("dispatchOrigin").value = rec.supplier_name && rec.supplier_name !== "Unassigned Supplier" ? rec.supplier_name : "";
  document.getElementById("dispatchDestination").value = "";
  document.getElementById("dispatchQty").value = String(rec.recommended_qty || 1);
  document.getElementById("dispatchNotes").value = `Approved restock for ${rec.product_name} (Rec #${rec.id}).`;
  loadDriversForRestockModal();
  document.getElementById("dispatchRestockModal").classList.add("open");
}

async function loadInventoryDashboard() {
  try {
    dashboardData = await apiRequest("/inventory/dashboard");
    const items = dashboardData.items || [];
    recommendationsCache = dashboardData.recommendations || [];
    renderKpis(dashboardData.stats || {});
    renderStockComparisonChart(items);
    renderRecommendationsTable(recommendationsCache);
    renderInventoryTable(items);

    const chartSelect = document.getElementById("chartProductSelect");
    if (items.length) {
      const prev = selectedChartProductId;
      chartSelect.innerHTML = items
        .map((i) => `<option value="${i.product.id}">${escapeHtml(i.product.name)}</option>`)
        .join("");
      if (prev && items.some((i) => i.product.id === Number(prev))) {
        chartSelect.value = String(prev);
      } else {
        selectedChartProductId = items[0].product.id;
        chartSelect.value = String(selectedChartProductId);
      }
      await loadDemandTrendChart(selectedChartProductId);
    }
    await loadBriefing();
    await refreshLowStockBanner();
  } catch (err) {
    showToast("Load Error", err.message, "error");
  }
}

async function openHistoryModal(productId) {
  const modal = document.getElementById("invHistoryModal");
  const body = document.getElementById("invHistoryBody");
  body.innerHTML = `<div class="empty-state">Loading history...</div>`;
  modal.classList.add("open");

  try {
    const data = await apiRequest(`/inventory/products/${productId}/history`);
    document.getElementById("invHistoryTitle").textContent = `History: ${data.product.name}`;

    const txRows = (data.transactions || [])
      .map(
        (t) => `
        <tr>
          <td><span class="badge ${t.transaction_type === "incoming" ? "badge-delivered" : t.transaction_type === "damaged" ? "badge-delayed" : "badge-in-transit"}">${escapeHtml(t.transaction_type)}</span></td>
          <td>${escapeHtml(t.quantity)}</td>
          <td>${escapeHtml(t.balance_after)}</td>
          <td>${escapeHtml(t.tracking_id || "—")}</td>
          <td>${escapeHtml(t.notes)}</td>
          <td>${escapeHtml(formatTimestamp(t.created_at))}</td>
        </tr>
      `
      )
      .join("");

    body.innerHTML = `
      <div class="ai-briefing-box">${escapeHtml(data.forecast.explanation)}</div>
      <h4 style="margin: 0 0 0.5rem;">Inventory Transactions</h4>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>Type</th><th>Qty</th><th>Balance</th><th>Shipment</th><th>Notes</th><th>Time</th></tr>
          </thead>
          <tbody>${txRows || `<tr><td colspan="6" class="empty-state">No transactions recorded.</td></tr>`}</tbody>
        </table>
      </div>
    `;
  } catch (err) {
    body.innerHTML = `<div class="alert-banner alert-error">${escapeHtml(err.message)}</div>`;
  }
}

function appendAiMessage(role, text) {
  const log = document.getElementById("aiChatLog");
  const div = document.createElement("div");
  div.className = `ai-msg ${role}`;
  div.textContent = text;
  log.appendChild(div);
  log.scrollTop = log.scrollHeight;
}

async function askAssistant(question) {
  appendAiMessage("user", question);
  try {
    const resp = await apiRequest("/inventory/assistant/ask", {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    appendAiMessage("assistant", resp.answer);
  } catch (err) {
    appendAiMessage("assistant", `Error: ${err.message}`);
  }
}

function bindEvents() {
  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.getElementById(btn.dataset.closeModal).classList.remove("open");
    });
  });

  document.getElementById("chartProductSelect").addEventListener("change", (e) => {
    selectedChartProductId = Number(e.target.value);
    loadDemandTrendChart(selectedChartProductId);
  });

  document.getElementById("trendModeSelect")?.addEventListener("change", () => {
    if (selectedChartProductId) loadDemandTrendChart(selectedChartProductId);
  });

  document.getElementById("refreshBriefingBtn").addEventListener("click", loadInventoryDashboard);

  document.getElementById("openAddSupplierBtn")?.addEventListener("click", () => {
    document.getElementById("addSupplierError").classList.add("hidden");
    document.getElementById("addSupplierModal").classList.add("open");
  });

  document.getElementById("addSupplierForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("addSupplierError");
    errorBox.classList.add("hidden");
    const payload = {
      name: document.getElementById("supName").value.trim(),
      lead_time_days: Number(document.getElementById("supLeadTime").value),
      contact_name: document.getElementById("supContact").value.trim(),
    };
    try {
      await apiRequest("/inventory/suppliers", {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      document.getElementById("addSupplierModal").classList.remove("open");
      document.getElementById("supName").value = "";
      document.getElementById("supContact").value = "";
      showToast("Supplier Added", `${payload.name} (${payload.lead_time_days}d lead time)`, "success");
      loadSuppliersDropdown();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("openAddProductBtn").addEventListener("click", () => {
    document.getElementById("addProductError").classList.add("hidden");
    loadSuppliersDropdown();
    document.getElementById("addProductModal").classList.add("open");
  });

  document.getElementById("addProductForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("addProductError");
    errorBox.classList.add("hidden");

    const dailyVal = document.getElementById("prodDailyDemand").value;
    const supVal = document.getElementById("prodSupplier").value;
    const payload = {
      name: document.getElementById("prodName").value.trim(),
      category: document.getElementById("prodCategory").value.trim(),
      unit: document.getElementById("prodUnit").value.trim(),
      supplier_id: supVal ? Number(supVal) : null,
      available_stock: Number(document.getElementById("prodStock").value),
      minimum_threshold: Number(document.getElementById("prodMin").value),
      safety_stock: Number(document.getElementById("prodSafety").value),
      daily_demand_target: dailyVal ? Number(dailyVal) : null,
    };

    try {
      const created = await apiRequest("/inventory/products", {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      document.getElementById("addProductModal").classList.remove("open");
      showToast("Product Created", `${payload.name} added to inventory.`, "success");
      if (created.low_stock_alert) {
        showToast(
          `Low Stock Alert (${created.low_stock_alert.risk_level})`,
          created.low_stock_alert.message,
          created.low_stock_alert.risk_level === "High" ? "error" : "warning"
        );
      }
      loadInventoryDashboard();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("inventoryTableBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-inv-action]");
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const action = btn.dataset.invAction;

    if (action === "tx") {
      document.getElementById("stockTxError").classList.add("hidden");
      document.getElementById("stockTxTitle").textContent = `Stock Movement: ${btn.dataset.name}`;
      document.getElementById("stockTxProductId").value = String(id);
      document.getElementById("stockTxQty").value = "";
      document.getElementById("stockTxNotes").value = "";
      document.getElementById("stockTxModal").classList.add("open");
    } else if (action === "demand") {
      document.getElementById("demandError").classList.add("hidden");
      document.getElementById("demandModalTitle").textContent = `Record Demand: ${btn.dataset.name}`;
      document.getElementById("demandProductId").value = String(id);
      document.getElementById("demandDate").value = new Date().toISOString().slice(0, 10);
      document.getElementById("demandQty").value = "";
      document.getElementById("demandNotes").value = "";
      document.getElementById("demandModal").classList.add("open");
    } else if (action === "history") {
      openHistoryModal(id);
    } else if (action === "delete") {
      const name = btn.dataset.name;
      const available = Number(btn.dataset.stock || 0);
      const unit = btn.dataset.unit || "units";
      document.getElementById("deleteStockError").classList.add("hidden");
      document.getElementById("deleteStockTitle").textContent = `Delete Stock: ${name}`;
      document.getElementById("deleteStockProductId").value = String(id);
      document.getElementById("deleteStockProductName").value = name;
      document.getElementById("deleteStockAvailableInfo").textContent =
        `Current available stock: ${available} ${unit}. Enter how many ${unit} to remove (e.g., damaged or lost items).`;
      const qtyInput = document.getElementById("deleteStockQty");
      qtyInput.value = "";
      qtyInput.max = available > 0 ? String(available) : "";
      document.getElementById("deleteStockReason").value = "";
      document.getElementById("deleteStockModal").classList.add("open");
    }
  });

  document.getElementById("deleteStockForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("deleteStockError");
    errorBox.classList.add("hidden");
    const productId = Number(document.getElementById("deleteStockProductId").value);
    const productName = document.getElementById("deleteStockProductName").value;
    const qty = Number(document.getElementById("deleteStockQty").value);
    const reason = document.getElementById("deleteStockReason").value.trim() || "Damaged / write-off stock removed";

    try {
      const resp = await apiRequest(`/inventory/products/${productId}/transactions`, {
        method: "POST",
        auth: true,
        body: JSON.stringify({
          transaction_type: "damaged",
          quantity: qty,
          notes: reason,
        }),
      });
      document.getElementById("deleteStockModal").classList.remove("open");
      showToast(
        "Stock Deleted",
        `Removed ${qty} from ${productName}. New balance: ${resp.inventory.available_stock}.`,
        "warning"
      );
      if (resp.low_stock_alert) {
        showToast(
          `Low Stock Alert (${resp.low_stock_alert.risk_level})`,
          resp.low_stock_alert.message,
          resp.low_stock_alert.risk_level === "High" ? "error" : "warning"
        );
      }
      loadInventoryDashboard();
    } catch (err) {
      errorBox.textContent = err.message || "Could not delete stock quantity.";
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("deleteEntireProductBtn")?.addEventListener("click", async () => {
    const productId = Number(document.getElementById("deleteStockProductId").value);
    const name = document.getElementById("deleteStockProductName").value;
    if (!window.confirm(`Permanently remove entire product "${name}" from inventory? Existing shipments will be preserved.`)) {
      return;
    }
    try {
      await apiRequest(`/inventory/products/${productId}`, { method: "DELETE", auth: true });
      document.getElementById("deleteStockModal").classList.remove("open");
      showToast("Product Removed", `${name} deleted from inventory.`, "warning");
      loadInventoryDashboard();
    } catch (err) {
      const errorBox = document.getElementById("deleteStockError");
      errorBox.textContent = err.message || "Could not delete product.";
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("stockTxForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("stockTxError");
    errorBox.classList.add("hidden");
    const productId = Number(document.getElementById("stockTxProductId").value);
    const payload = {
      transaction_type: document.getElementById("stockTxType").value,
      quantity: Number(document.getElementById("stockTxQty").value),
      notes: document.getElementById("stockTxNotes").value.trim(),
    };

    try {
      const txResp = await apiRequest(`/inventory/products/${productId}/transactions`, {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      document.getElementById("stockTxModal").classList.remove("open");
      showToast("Stock Updated", `${payload.transaction_type} (${payload.quantity}) recorded.`, "success");
      if (txResp.low_stock_alert) {
        showToast(
          `Low Stock Alert (${txResp.low_stock_alert.risk_level})`,
          txResp.low_stock_alert.message,
          txResp.low_stock_alert.risk_level === "High" ? "error" : "warning"
        );
      }
      loadInventoryDashboard();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("demandForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("demandError");
    errorBox.classList.add("hidden");
    const productId = Number(document.getElementById("demandProductId").value);
    const payload = {
      period_type: document.getElementById("demandPeriod").value,
      quantity_consumed: Number(document.getElementById("demandQty").value),
      recorded_date: document.getElementById("demandDate").value,
      notes: document.getElementById("demandNotes").value.trim(),
    };

    try {
      await apiRequest(`/inventory/products/${productId}/demand`, {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      document.getElementById("demandModal").classList.remove("open");
      showToast("Demand Recorded", "Shortage forecast recalculated.", "success");
      loadInventoryDashboard();
    } catch (err) {
      errorBox.textContent = err.message;
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("recommendationsBody").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-rec-action]");
    if (!btn) return;
    const recId = btn.dataset.recId;
    const action = btn.dataset.recAction;
    if (action === "create-shipment") {
      openDispatchRestockModal(recId);
      return;
    }
    try {
      await apiRequest(`/inventory/recommendations/${recId}/${action}`, {
        method: "POST",
        auth: true,
      });
      showToast("Recommendation Updated", `Recommendation #${recId} marked ${action}ed.`, "success");
      loadInventoryDashboard();
    } catch (err) {
      showToast("Approval Required", err.message, "error");
    }
  });

  document.getElementById("dispatchRestockForm")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const errorBox = document.getElementById("dispatchRestockError");
    errorBox.classList.add("hidden");
    const recId = document.getElementById("dispatchRecId").value;
    const driverVal = document.getElementById("dispatchDriverSelect").value;
    const payload = {
      origin: document.getElementById("dispatchOrigin").value.trim(),
      destination: document.getElementById("dispatchDestination").value.trim(),
      driver_id: driverVal ? Number(driverVal) : null,
      quantity: Number(document.getElementById("dispatchQty").value),
      notes: document.getElementById("dispatchNotes").value.trim(),
    };
    try {
      const resp = await apiRequest(`/inventory/recommendations/${recId}/create-shipment`, {
        method: "POST",
        auth: true,
        body: JSON.stringify(payload),
      });
      document.getElementById("dispatchRestockModal").classList.remove("open");
      showToast(
        "Restock Dispatched",
        `Incoming shipment ${resp.shipment.tracking_id} assigned & driver notified.`,
        "success"
      );
      loadInventoryDashboard();
    } catch (err) {
      errorBox.textContent = err.message || "Could not dispatch restock shipment.";
      errorBox.classList.remove("hidden");
    }
  });

  document.getElementById("aiAskForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = document.getElementById("aiQuestionInput");
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    askAssistant(q);
  });

  document.querySelectorAll("[data-ai-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => askAssistant(btn.dataset.aiPrompt));
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setupMobileNav();
  updateAdminStatusBanner();
  bindEvents();
  loadInventoryDashboard();

  connectSocket({
    onInventoryUpdated: () => {
      loadInventoryDashboard();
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
});
