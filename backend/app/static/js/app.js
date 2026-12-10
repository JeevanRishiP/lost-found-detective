/**
 * Lost & Found Detective controller: hash routing, live regions, form handling, polling.
 */

import * as api from "./api.js";
import * as dom from "./dom.js";
import * as views from "./views.js";
import { renderNotFoundView, renderPrivacyView } from "./views_info.js";

const { $, setStatus, clearAlert, setFieldError } = dom;
const MAX_PHOTO_BYTES = 5 * 1024 * 1024;
const USER_ID_RE = /^[A-Za-z0-9_.@-]{3,64}$/;
const isApiError = (err) => err instanceof api.ApiError;
const showAlert = (err) => dom.showAlert(err, isApiError);
const runBusyAction = (viewEl, btn, busyText, idleText, fn) =>
  dom.runBusyAction(viewEl, btn, busyText, idleText, fn, isApiError);

let pollTimer = null;
let previewUrl = null;

function validateUserIdInput() {
  const raw = ($("user-id-input").value || "").trim();
  const ok = USER_ID_RE.test(raw);
  setFieldError("user-id-input", "user-id-error", ok ? "" : "User ID must be 3-64 characters using letters, numbers, or . _ @ -.");
  return ok ? raw : null;
}

function getUserId() {
  const val = ($("user-id-input").value || "").trim();
  return USER_ID_RE.test(val) ? val : "demo-claimant";
}

function updateNavCurrent(routeName) {
  const navMap = { report: $("nav-report"), items: $("nav-items"), notifications: $("nav-notifications") };
  Object.values(navMap).forEach((link) => link.removeAttribute("aria-current"));
  if (navMap[routeName]) navMap[routeName].setAttribute("aria-current", "page");
}

function clearPreview() {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  const wrap = $("photo-preview-wrap");
  wrap.replaceChildren();
  wrap.hidden = true;
}

function showPreviewImage(src, altText) {
  const wrap = $("photo-preview-wrap");
  const img = views.el("img", { className: "item-thumb", src, alt: altText });
  wrap.replaceChildren(img);
  wrap.hidden = false;
}

async function refreshUnreadBadge() {
  if (document.visibilityState !== "visible") return;
  try {
    const data = await api.listNotifications(getUserId());
    $("nav-notifications").textContent = data.unread_count > 0 ? `Notifications (${data.unread_count})` : "Notifications";
  } catch { /* Keep badge on transient poll error. */ }
}

async function navigate(focusHeading = true) {
  clearAlert();
  const [route, param] = (window.location.hash || "#report").slice(1).split("/");
  if (route === "main") { $("main")?.focus(); return; }
  const userId = getUserId();
  const viewReport = $("view-report");
  const viewDyn = $("view-dynamic");

  if (!route || route === "report") {
    viewDyn.hidden = true;
    viewReport.hidden = false;
    updateNavCurrent("report");
    document.title = "Report an item — Lost & Found Detective";
    if (focusHeading) $("heading-report").focus();
    return;
  }

  viewReport.hidden = true;
  viewDyn.hidden = false;
  viewDyn.setAttribute("aria-busy", "true");
  viewDyn.replaceChildren(views.el("p", { text: "Loading view…" }));
  updateNavCurrent(route);

  try {
    let heading = null;
    if (route === "items") {
      document.title = "My items — Lost & Found Detective";
      const items = await api.listMyItems(userId);
      viewDyn.replaceChildren();
      heading = views.renderItemsView(
        viewDyn,
        items,
        userId,
        async () => {
          await api.listMyItems(userId, true);
          navigate();
        },
        async (item, confirmBtn, cancelBtn, confirmPanel, deleteTrigger) => {
          clearAlert();
          confirmBtn.disabled = true;
          cancelBtn.disabled = true;
          confirmBtn.textContent = "Deleting…";
          try {
            await api.deleteItem(item.id, userId);
            setStatus(`Deleted '${item.title}'.`);
            refreshUnreadBadge();
            await navigate(true);
          } catch (err) {
            showAlert(err);
            confirmBtn.disabled = false;
            cancelBtn.disabled = false;
            confirmBtn.textContent = "Delete";
            confirmPanel.hidden = true;
            deleteTrigger.focus();
          }
        },
      );
    } else if (route === "matches" && param) {
      document.title = "Matches — Lost & Found Detective";
      const [item, matches] = await Promise.all([api.getItem(param), api.getItemMatches(param)]);
      viewDyn.replaceChildren();
      heading = views.renderMatchesView(viewDyn, item, matches, userId);
    } else if (route === "verify" && param) {
      document.title = "Prove ownership — Lost & Found Detective";
      const session = await api.startVerification(param, userId);
      viewDyn.replaceChildren();
      heading = views.renderVerifyView(viewDyn, session, (answers, btn, resultWrap, attemptsMeta) =>
        runBusyAction(viewDyn, btn, "Checking answers…", "Submit answers", async () => {
          const out = await api.submitVerification(param, userId, answers);
          attemptsMeta.textContent = `Attempts remaining: ${out.attempts_remaining} of 2`;
          views.renderVerifyOutcome(resultWrap, out, param, async (pin) => {
            try { await navigator.clipboard.writeText(pin); setStatus("Handover PIN copied to clipboard."); }
            catch { setStatus("Copy the 6-digit PIN from the box above."); }
          });
          setStatus(out.passed ? "Ownership verified. Handover PIN issued." : "Verification attempt recorded.");
          refreshUnreadBadge();
        }),
      );
    } else if (route === "handover" && param) {
      document.title = "Confirm handover — Lost & Found Detective";
      viewDyn.replaceChildren();
      heading = views.renderHandoverView(viewDyn, (pin, btn, resultWrap) =>
        runBusyAction(viewDyn, btn, "Confirming…", "Confirm handover", async () => {
          const confirmed = await api.confirmHandover(param, userId, pin);
          resultWrap.replaceChildren(
            views.el("h3", { text: "Item returned" }),
            views.el("p", { text: confirmed.message }),
            views.el("p", { className: "mono-meta", text: `${confirmed.safe_zone.name} · ${views.formatTime(confirmed.confirmed_at)}` }),
            views.el("a", { className: "btn btn-secondary", href: `#trace/${param}`, text: "Agent trace" }),
          );
          resultWrap.hidden = false;
          setStatus("Handover confirmed and item marked recovered.");
          refreshUnreadBadge();
        }),
      );
    } else if (route === "notifications") {
      document.title = "Notifications — Lost & Found Detective";
      const data = await api.listNotifications(userId);
      $("nav-notifications").textContent = data.unread_count > 0 ? `Notifications (${data.unread_count})` : "Notifications";
      viewDyn.replaceChildren();
      heading = views.renderNotificationsView(viewDyn, data.notifications, userId, async (notifId) => {
        await api.markNotificationRead(notifId, userId);
        navigate();
      });
    } else if (route === "trace" && param) {
      document.title = "Agent trace — Lost & Found Detective";
      const trace = await api.getMatchTrace(param);
      viewDyn.replaceChildren();
      heading = views.renderTraceView(viewDyn, trace);
    } else if (route === "privacy") {
      document.title = "Privacy & terms — Lost & Found Detective";
      viewDyn.replaceChildren();
      heading = renderPrivacyView(viewDyn);
    } else {
      document.title = "Page not found — Lost & Found Detective";
      viewDyn.replaceChildren();
      heading = renderNotFoundView(viewDyn);
    }
    if (heading) heading.focus();
  } catch (err) {
    viewDyn.replaceChildren(views.el("h2", { id: "heading-error", tabindex: "-1", text: "Unable to load view" }));
    showAlert(err);
    $("heading-error")?.focus();
  } finally {
    viewDyn.removeAttribute("aria-busy");
  }
}

function wireReportForm() {
  const syncNote = () => { $("private-note-group").hidden = !$("type-found").checked; };
  $("type-lost").addEventListener("change", syncNote);
  $("type-found").addEventListener("change", syncNote);
  syncNote();

  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  $("item-time").value = now.toISOString().slice(0, 16);

  $("item-desc").addEventListener("input", () => {
    $("desc-counter").textContent = `${$("item-desc").value.length} / 1500 characters`;
  });

  $("consent").addEventListener("change", () => {
    if ($("consent").checked) setFieldError("consent", "consent-error", "");
  });

  $("item-photo").addEventListener("change", () => {
    const file = $("item-photo").files?.[0];
    setFieldError("item-photo", "photo-error", "");
    clearPreview();
    if (!file) return;
    if (file.size > MAX_PHOTO_BYTES) {
      setFieldError("item-photo", "photo-error", "Photo is larger than 5 MB. Choose a smaller photo.");
      $("item-photo").value = "";
      return;
    }
    previewUrl = URL.createObjectURL(file);
    showPreviewImage(previewUrl, "Preview of item photo selected for upload");
  });

  $("load-demo-btn").addEventListener("click", () =>
    runBusyAction($("view-report"), $("load-demo-btn"), "Loading demo…", "Load demo data", async () => {
      setStatus("Loading demo items and running agents…");
      const res = await api.seedDemoData();
      setStatus(`${res.message} (${res.matches.length} matches ready for demo-claimant.)`);
      const sample = res.items.find((i) => i.reporter_id === "demo-claimant") || res.items[0];
      if (sample) views.renderReportResult($("report-result"), sample, res.matches, getUserId());
      refreshUnreadBadge();
    }),
  );

  $("report-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const validUserId = validateUserIdInput();
    if (!validUserId) { $("user-id-input").focus(); return; }
    const title = $("item-title").value.trim(), desc = $("item-desc").value.trim();
    const location = $("item-location").value.trim(), timeVal = $("item-time").value;
    const consentOk = $("consent").checked;

    setFieldError("item-title", "title-error", title.length >= 3 ? "" : "Title must be at least 3 characters.");
    setFieldError("item-desc", "desc-error", desc.length >= 10 ? "" : "Description must be at least 10 characters.");
    setFieldError("item-location", "location-error", location.length >= 3 ? "" : "Location must be at least 3 characters.");
    setFieldError("item-time", "time-error", timeVal ? "" : "Choose when the item was lost or found.");
    setFieldError("consent", "consent-error", consentOk ? "" : "Consent is required to process this report.");
    if (title.length < 3 || desc.length < 10 || location.length < 3 || !timeVal || !consentOk) {
      $("report-form").querySelector('[aria-invalid="true"]')?.focus();
      return;
    }

    const formData = new FormData($("report-form"));
    formData.set("reporter_id", validUserId);
    formData.set("event_timestamp", new Date(timeVal).toISOString());
    formData.set("consent", "true");
    if (!$("type-found").checked) formData.delete("private_note");

    setStatus("Agents are analysing your item…");
    await runBusyAction($("view-report"), $("report-submit-btn"), "Analysing item…", "Report item", async () => {
      const res = await api.createItem(formData, validUserId);
      if (res.item.has_image && res.item.image_url) {
        clearPreview();
        showPreviewImage(res.item.image_url, res.item.alt_text);
      }
      views.renderReportResult($("report-result"), res.item, res.matches, validUserId);
      const count = res.matches.length;
      setStatus(count ? `Item indexed. ${count} match${count === 1 ? "" : "es"} found.` : "Item indexed. No matches found yet.");
      refreshUnreadBadge();
      $("report-result").querySelector("h3")?.focus();
    });
  });
}

function init() {
  wireReportForm();
  document.querySelector(".skip-link")?.addEventListener("click", (e) => { e.preventDefault(); $("main")?.focus(); });
  $("user-id-input").addEventListener("change", () => {
    if (!validateUserIdInput()) return;
    refreshUnreadBadge();
    if (window.location.hash && window.location.hash !== "#report") navigate();
  });
  window.addEventListener("hashchange", () => navigate(true));
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") refreshUnreadBadge(); });
  pollTimer = window.setInterval(refreshUnreadBadge, 10000);
  window.addEventListener("beforeunload", () => { if (pollTimer) window.clearInterval(pollTimer); });
  navigate(Boolean(window.location.hash && window.location.hash !== "#report"));
  refreshUnreadBadge();
}

init();
