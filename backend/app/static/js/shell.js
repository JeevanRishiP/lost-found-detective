/**
 * Clear Glass App Shell controller: responsive sidebar drawer, topbar breadcrumb/scroll title,
 * Acting-as segmented control, Custom ID <dialog> sheet, Appearance switcher, and badges.
 */

import { getEffectivePrefs, onPrefsChange, setPref } from "./a11y-prefs.js";
import * as dom from "./dom.js";

const { $, setStatus, setFieldError } = dom;
const USER_ID_RE = /^[A-Za-z0-9_.@-]{3,64}$/;
const SESSION_ID_KEY = "lfd_session_user_id";
const DESKTOP_MEDIA = typeof window.matchMedia === "function" ? window.matchMedia("(min-width: 1024px)") : null;

let userChangeHandler = null;

function readInitialUserId() {
  try {
    const saved = window.sessionStorage.getItem(SESSION_ID_KEY) || "";
    if (USER_ID_RE.test(saved)) return saved;
  } catch {
    /* Ignore storage errors. */
  }
  return "demo-claimant";
}

export function getUserId() {
  const input = $("user-id-input");
  const raw = (input?.value || "").trim();
  return USER_ID_RE.test(raw) ? raw : "demo-claimant";
}

export function validateUserIdInput() {
  const input = $("user-id-input");
  const raw = (input?.value || "").trim();
  const ok = USER_ID_RE.test(raw);
  setFieldError(
    "user-id-input",
    "user-id-error",
    ok ? "" : "User ID must be 3–64 characters using letters, numbers, or . _ @ -.",
  );
  return ok ? raw : null;
}

export function syncActorControls(userId) {
  const ownerRadio = $("role-owner");
  const finderRadio = $("role-finder");
  const btn = $("custom-id-btn");
  const btnLabel = $("custom-id-btn-label");
  const sidebarId = $("sidebar-active-id");
  const input = $("user-id-input");
  const isPreset = userId === "demo-claimant" || userId === "demo-finder";

  if (input && input.value !== userId) input.value = userId;
  if (ownerRadio) ownerRadio.checked = userId === "demo-claimant";
  if (finderRadio) finderRadio.checked = userId === "demo-finder";
  if (btnLabel) btnLabel.textContent = isPreset ? "Custom ID" : `ID: ${userId}`;
  if (btn) btn.classList.toggle("is-custom", !isPreset);
  if (sidebarId) sidebarId.textContent = userId;
}

export function applyUserId(nextId, { silent = false } = {}) {
  const clean = USER_ID_RE.test(nextId) ? nextId : "demo-claimant";
  if ($("user-id-input")) $("user-id-input").value = clean;
  setFieldError("user-id-input", "user-id-error", "");
  syncActorControls(clean);
  try {
    window.sessionStorage.setItem(SESSION_ID_KEY, clean);
  } catch {
    /* Ignore session storage errors. */
  }
  if (!silent) {
    setStatus(`Now acting as ${clean}`);
    if (userChangeHandler) userChangeHandler(clean);
  }
}

export function updateNavCurrent(routeName) {
  const navIds = {
    home: "nav-home",
    report: "nav-report",
    items: "nav-items",
    matches: "nav-matches",
    notifications: "nav-notifications",
    accessibility: "nav-accessibility",
    privacy: "nav-privacy",
    help: "nav-help",
  };
  Object.values(navIds).forEach((id) => $(id)?.removeAttribute("aria-current"));
  if (navIds[routeName]) $(navIds[routeName])?.setAttribute("aria-current", "page");

  const tabIds = {
    home: "tab-home",
    report: "tab-report",
    items: "tab-items",
    notifications: "tab-notifications",
  };
  Object.values(tabIds).forEach((id) => $(id)?.removeAttribute("aria-current"));
  if (tabIds[routeName]) $(tabIds[routeName])?.setAttribute("aria-current", "page");
}

export function updateTopbarContext(crumbLabel, pageTitle) {
  const crumb = $("topbar-breadcrumb");
  const scrollTitle = $("topbar-scroll-title");
  if (crumb) crumb.textContent = `Lost & Found Detective / ${crumbLabel}`;
  if (scrollTitle) scrollTitle.textContent = pageTitle || crumbLabel;
}

let lastUnreadCount = 0;

export function updateNavUnreadCount(unreadCount) {
  const navPill = $("nav-notif-count");
  const navLink = $("nav-notifications");
  const tabPill = $("tab-notif-count");
  const tabLink = $("tab-notifications");
  const hasUnread = unreadCount > 0;
  const label = hasUnread ? `Notifications, ${unreadCount} unread` : "";
  const shouldPulse = unreadCount > lastUnreadCount;
  lastUnreadCount = unreadCount;

  [navPill, tabPill].forEach((pill) => {
    if (!pill) return;
    pill.textContent = hasUnread ? String(unreadCount) : "";
    pill.hidden = !hasUnread;
    if (shouldPulse && hasUnread) {
      pill.classList.remove("is-pulsing");
      void pill.offsetWidth;
      pill.classList.add("is-pulsing");
    }
  });
  [navLink, tabLink].forEach((link) => {
    if (!link) return;
    if (hasUnread) link.setAttribute("aria-label", label);
    else link.removeAttribute("aria-label");
  });
}

function syncSidebarInert() {
  const sidebar = $("app-sidebar");
  if (!sidebar) return;
  const isDesktop = DESKTOP_MEDIA ? DESKTOP_MEDIA.matches : window.innerWidth >= 1024;
  const isOpen = document.body.classList.contains("sidebar-open");
  sidebar.inert = !isDesktop && !isOpen;
  if (isDesktop && isOpen) {
    document.body.classList.remove("sidebar-open");
    const backdrop = $("sidebar-backdrop");
    if (backdrop) backdrop.hidden = true;
    $("sidebar-toggle")?.setAttribute("aria-expanded", "false");
  }
}

export function setSidebarOpen(open, { returnFocus = false } = {}) {
  const toggle = $("sidebar-toggle");
  const backdrop = $("sidebar-backdrop");
  document.body.classList.toggle("sidebar-open", open);
  if (backdrop) backdrop.hidden = !open;
  if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
  syncSidebarInert();
  if (open) {
    $("sidebar-close")?.focus();
  } else if (returnFocus) {
    toggle?.focus();
  }
}

function wireSidebarDrawer() {
  $("sidebar-toggle")?.addEventListener("click", () => {
    const isOpen = document.body.classList.contains("sidebar-open");
    setSidebarOpen(!isOpen);
  });
  $("sidebar-close")?.addEventListener("click", () => setSidebarOpen(false, { returnFocus: true }));
  $("sidebar-backdrop")?.addEventListener("click", () => setSidebarOpen(false, { returnFocus: true }));

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && document.body.classList.contains("sidebar-open")) {
      setSidebarOpen(false, { returnFocus: true });
    }
  });

  $("primary-nav")?.addEventListener("click", (e) => {
    if (e.target.closest("a") && DESKTOP_MEDIA && !DESKTOP_MEDIA.matches) {
      setSidebarOpen(false);
    }
  });

  if (DESKTOP_MEDIA && typeof DESKTOP_MEDIA.addEventListener === "function") {
    DESKTOP_MEDIA.addEventListener("change", syncSidebarInert);
  }
  syncSidebarInert();
}

function wireCustomIdDialog() {
  const dialog = $("custom-id-dialog");
  const trigger = $("custom-id-btn");
  if (!dialog || !trigger) return;

  trigger.addEventListener("click", () => {
    setFieldError("user-id-input", "user-id-error", "");
    if ($("user-id-input")) $("user-id-input").value = getUserId();
    if (typeof dialog.showModal === "function") dialog.showModal();
    $("user-id-input")?.focus();
  });

  const closeDialog = () => {
    if (dialog.open) dialog.close();
    trigger.focus();
  };

  $("custom-id-close")?.addEventListener("click", closeDialog);
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) closeDialog();
  });
  dialog.addEventListener("cancel", (e) => {
    e.preventDefault();
    closeDialog();
  });

  $("preset-owner-btn")?.addEventListener("click", () => {
    applyUserId("demo-claimant");
    closeDialog();
  });
  $("preset-finder-btn")?.addEventListener("click", () => {
    applyUserId("demo-finder");
    closeDialog();
  });
  $("custom-id-apply")?.addEventListener("click", () => {
    const valid = validateUserIdInput();
    if (!valid) {
      $("user-id-input")?.focus();
      return;
    }
    applyUserId(valid);
    closeDialog();
  });
  $("user-id-input")?.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      $("custom-id-apply")?.click();
    }
  });
}

function wireAppearanceControl() {
  const select = $("appearance-select");
  if (!select) return;
  const syncSelect = (eff) => {
    if (select.value !== eff.theme) select.value = eff.theme;
  };
  syncSelect(getEffectivePrefs());
  onPrefsChange(syncSelect);
  select.addEventListener("change", () => {
    setPref("theme", select.value);
    setStatus(`Appearance set to ${select.value}.`, { silentToast: true });
  });
}

function wireScrollTopbar() {
  const topbar = document.querySelector(".top-bar");
  if (!topbar) return;
  const syncHeight = () => {
    const h = Math.ceil(topbar.getBoundingClientRect().height + 16);
    document.documentElement.style.setProperty("--topbar-h", `${h}px`);
  };
  if (typeof ResizeObserver === "function") {
    new ResizeObserver(syncHeight).observe(topbar);
  }
  syncHeight();
  const onScroll = () => {
    topbar.classList.toggle("is-scrolled", window.scrollY > 44);
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
}

export function initShell({ onUserChange } = {}) {
  userChangeHandler = onUserChange || null;
  const initialId = readInitialUserId();
  applyUserId(initialId, { silent: true });

  [$("role-owner"), $("role-finder")].forEach((radio) => {
    radio?.addEventListener("change", () => {
      if (radio.checked) applyUserId(radio.value);
    });
  });

  wireSidebarDrawer();
  wireCustomIdDialog();
  wireAppearanceControl();
  wireScrollTopbar();
}
