/**
 * Shared API client, formatting helpers, and scoped auth token storage.
 */
const API_BASE = "/api";

function storageKeys(scope = "admin") {
  if (scope === "driver") {
    return { token: "dm_driver_token", user: "dm_driver_user" };
  }
  return { token: "dm_admin_token", user: "dm_admin_user" };
}

export function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function formatTimestamp(isoString) {
  if (!isoString) return "—";
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) return isoString;
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function formatDistance(meters) {
  if (meters === null || meters === undefined || Number.isNaN(Number(meters))) return "—";
  const m = Number(meters);
  if (m < 1000) return `${Math.round(m)} m`;
  const km = m / 1000;
  const mi = km * 0.621371;
  return `${km.toFixed(1)} km (${mi.toFixed(1)} mi)`;
}

export function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) return "Unavailable";
  const totalSec = Math.max(0, Math.round(Number(seconds)));
  if (totalSec < 60) return `${totalSec} sec`;
  const mins = Math.round(totalSec / 60);
  if (mins < 60) return `${mins} min`;
  const hrs = Math.floor(mins / 60);
  const remMins = mins % 60;
  return remMins ? `${hrs}h ${remMins}m` : `${hrs}h`;
}

export function formatSpeed(mps) {
  if (mps === null || mps === undefined || Number.isNaN(Number(mps))) return "N/A";
  const kmh = Number(mps) * 3.6;
  const mph = Number(mps) * 2.23694;
  return `${kmh.toFixed(1)} km/h (${mph.toFixed(1)} mph)`;
}

export function statusBadgeClass(status) {
  const slug = String(status || "")
    .toLowerCase()
    .replace(/\s+/g, "-");
  return `badge badge-${slug}`;
}

export function getAuthToken(scope = "admin") {
  return localStorage.getItem(storageKeys(scope).token) || "";
}

export function getStoredUser(scope = "admin") {
  try {
    const raw = localStorage.getItem(storageKeys(scope).user);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function saveAuthSession(token, user, scope = "admin") {
  const keys = storageKeys(scope);
  localStorage.setItem(keys.token, token);
  localStorage.setItem(keys.user, JSON.stringify(user));
}

export function clearAuthSession(scope = "admin") {
  const keys = storageKeys(scope);
  localStorage.removeItem(keys.token);
  localStorage.removeItem(keys.user);
}

export async function apiRequest(path, options = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };

  if (options.auth) {
    const scope = options.authScope || "admin";
    const token = getAuthToken(scope);
    if (token) {
      headers.Authorization = `Bearer ${token}`;
    }
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detailText = data.details
      ? Object.values(data.details).join(" ")
      : "";
    const message = detailText || data.error || `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    error.data = data;
    throw error;
  }
  return data;
}

export function setupMobileNav() {
  const toggleBtn = document.getElementById("menuToggle");
  const navLinks = document.getElementById("navLinks");
  if (!toggleBtn || !navLinks) return;
  toggleBtn.addEventListener("click", () => {
    navLinks.classList.toggle("open");
  });
}
