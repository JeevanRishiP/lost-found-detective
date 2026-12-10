/**
 * Lost & Found Detective bootstrap: preferences, shell, report wiring, router, and polling.
 */

import { applyPrefs } from "./a11y-prefs.js";
import * as api from "./api.js";
import { $ } from "./dom.js";
import { renderCoachCard } from "./guided-case.js";
import { navigate, stashCreatedResult } from "./router.js";
import { getUserId, initShell, updateNavUnreadCount, validateUserIdInput } from "./shell.js";
import { initShortcuts } from "./shortcuts.js";
import { wireReportForm } from "./views/report.js";

let pollTimer = null;

async function refreshUnreadBadge() {
  if (document.visibilityState !== "visible") return;
  try {
    const data = await api.listNotifications(getUserId());
    updateNavUnreadCount(data.unread_count);
  } catch {
    /* Keep existing badge on transient polling failure. */
  }
}

function init() {
  applyPrefs();
  initShortcuts();
  initShell({
    onUserChange: () => {
      refreshUnreadBadge();
      navigate(false, refreshUnreadBadge);
    },
  });

  wireReportForm({
    getUserId,
    validateUserIdInput,
    refreshUnreadBadge,
    onItemCreated: stashCreatedResult,
  });

  document.querySelector(".skip-link")?.addEventListener("click", (e) => {
    e.preventDefault();
    $("main")?.focus();
  });

  window.addEventListener("hashchange", () => navigate(true, refreshUnreadBadge));
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshUnreadBadge();
  });

  pollTimer = window.setInterval(refreshUnreadBadge, 10000);
  window.addEventListener("beforeunload", () => {
    if (pollTimer) window.clearInterval(pollTimer);
  });

  renderCoachCard();
  navigate(Boolean(window.location.hash && window.location.hash !== "#home"), refreshUnreadBadge);
  refreshUnreadBadge();
}

init();
