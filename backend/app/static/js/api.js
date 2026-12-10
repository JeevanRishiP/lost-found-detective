/**
 * Shared REST API client with AbortController timeout, RFC 7807 error parsing,
 * X-Request-ID capture, and session-scoped item caching.
 */

const REQUEST_TIMEOUT_MS = 20000;

export class ApiError extends Error {
  constructor({ status, title, detail, fieldErrors, requestId }) {
    super(detail || title || "Request failed.");
    this.name = "ApiError";
    this.status = status;
    this.title = title;
    this.detail = detail;
    this.fieldErrors = Array.isArray(fieldErrors) ? fieldErrors : [];
    this.requestId = requestId || "";
  }
}

const itemsCache = new Map();
const itemDetailCache = new Map();

export function invalidateItemsCache(userId) {
  if (userId) {
    itemsCache.delete(userId);
  } else {
    itemsCache.clear();
  }
  itemDetailCache.clear();
}

export async function request(path, options = {}) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);

  const fetchOptions = {
    method: options.method || "GET",
    headers: { ...(options.headers || {}) },
    signal: controller.signal,
  };

  if (options.body instanceof FormData) {
    fetchOptions.body = options.body;
  } else if (options.body !== undefined) {
    fetchOptions.headers["Content-Type"] = "application/json";
    fetchOptions.body = JSON.stringify(options.body);
  }

  try {
    const response = await fetch(path, fetchOptions);
    const headerReqId = response.headers.get("X-Request-ID") || "";

    if (!response.ok) {
      let parsed = null;
      try {
        parsed = await response.json();
      } catch {
        parsed = null;
      }
      throw new ApiError({
        status: response.status,
        title: parsed?.title || `Error ${response.status}`,
        detail: parsed?.detail || "The request could not be completed.",
        fieldErrors: parsed?.field_errors || [],
        requestId: parsed?.request_id || headerReqId,
      });
    }

    if (response.status === 204) {
      return null;
    }
    return await response.json();
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    if (err && err.name === "AbortError") {
      throw new ApiError({
        status: 408,
        title: "Request Timed Out",
        detail: "The request took too long. Check your connection and try again.",
        fieldErrors: [],
        requestId: "",
      });
    }
    throw new ApiError({
      status: 0,
      title: "Network Error",
      detail: "Unable to reach the server. Check that the service is running and try again.",
      fieldErrors: [],
      requestId: "",
    });
  } finally {
    window.clearTimeout(timer);
  }
}

export async function createItem(formData, reporterId) {
  const data = await request("/api/v1/items", { method: "POST", body: formData });
  invalidateItemsCache(reporterId);
  return data;
}

export async function listMyItems(reporterId, force = false) {
  if (!force && itemsCache.has(reporterId)) {
    return itemsCache.get(reporterId);
  }
  const params = new URLSearchParams({ reporter_id: reporterId, limit: "50" });
  const data = await request(`/api/v1/items?${params.toString()}`);
  itemsCache.set(reporterId, data.items);
  return data.items;
}

export async function getItem(itemId, force = false) {
  if (!force && itemDetailCache.has(itemId)) {
    return itemDetailCache.get(itemId);
  }
  const item = await request(`/api/v1/items/${encodeURIComponent(itemId)}`);
  itemDetailCache.set(itemId, item);
  return item;
}

export async function hydrateMatches(matches) {
  const ids = new Set();
  (matches || []).forEach((m) => {
    if (m.lost_item_id) ids.add(m.lost_item_id);
    if (m.found_item_id) ids.add(m.found_item_id);
  });
  const entries = await Promise.all(
    Array.from(ids).map(async (id) => [id, await getItem(id).catch(() => null)]),
  );
  return new Map(entries);
}

export async function getItemMatches(itemId) {
  return request(`/api/v1/items/${encodeURIComponent(itemId)}/matches`);
}

export async function listMatchesForUser(reporterId, force = false) {
  const items = await listMyItems(reporterId, force);
  const candidateItems = items.filter((item) => item.status !== "OPEN");
  const groups = await Promise.all(
    candidateItems.map((item) => getItemMatches(item.id).catch(() => [])),
  );
  const byId = new Map();
  groups.flat().forEach((match) => {
    if (!byId.has(match.id)) byId.set(match.id, match);
  });
  return { items, matches: Array.from(byId.values()) };
}

export async function deleteItem(itemId, reporterId) {
  const data = await request(`/api/v1/items/${encodeURIComponent(itemId)}`, {
    method: "DELETE",
    headers: { "X-Reporter-ID": reporterId },
  });
  invalidateItemsCache(reporterId);
  return data;
}

export async function startVerification(matchId, claimantId) {
  return request(`/api/v1/matches/${encodeURIComponent(matchId)}/verify/start`, {
    method: "POST",
    body: { claimant_id: claimantId },
  });
}

export async function submitVerification(matchId, claimantId, answers) {
  const data = await request(`/api/v1/matches/${encodeURIComponent(matchId)}/verify/submit`, {
    method: "POST",
    body: { claimant_id: claimantId, answers },
  });
  invalidateItemsCache();
  return data;
}

export async function confirmHandover(matchId, finderId, pin) {
  const data = await request(`/api/v1/matches/${encodeURIComponent(matchId)}/handover/confirm`, {
    method: "POST",
    body: { finder_id: finderId, pin },
  });
  invalidateItemsCache();
  return data;
}

export async function getMatchTrace(matchId) {
  return request(`/api/v1/matches/${encodeURIComponent(matchId)}/trace`);
}

export async function listNotifications(userId) {
  const params = new URLSearchParams({ user_id: userId });
  return request(`/api/v1/notifications?${params.toString()}`);
}

export async function markNotificationRead(notificationId, userId) {
  return request(`/api/v1/notifications/${encodeURIComponent(notificationId)}/read`, {
    method: "PATCH",
    body: { user_id: userId },
  });
}

export async function seedDemoData() {
  const data = await request("/api/v1/demo/seed", { method: "POST" });
  invalidateItemsCache();
  return data;
}
