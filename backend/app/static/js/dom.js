/**
 * Safe DOM helpers, live-region announcements, toast integration, and busy state wrapper.
 */

import { el, icon, setButtonLoading, showToast } from "./components.js";

export { el, icon };

export const $ = (id) => document.getElementById(id);

export function formatTime(iso) {
  try {
    return new Date(iso).toLocaleString([], {
      dateStyle: "medium",
      timeStyle: "short",
    });
  } catch {
    return String(iso || "");
  }
}

export function makeViewHeader(id, titleText, { subtitle = "", actions = null } = {}) {
  const heading = el("h1", { id, className: "page-title", tabindex: "-1", text: titleText });
  const copyKids = [heading];
  if (subtitle) {
    copyKids.push(el("p", { className: "page-subtitle", text: subtitle }));
  }
  const copyWrap = el("div", { className: "view-header-copy" }, copyKids);
  const headerKids = [copyWrap];
  if (actions) {
    headerKids.push(el("div", { className: "view-header-actions" }, Array.isArray(actions) ? actions : [actions]));
  }
  const header = el("div", { className: "view-header" }, headerKids);
  return { heading, header };
}

export function setStatus(message, { silentToast = false } = {}) {
  const box = $("status-banner");
  if (box) box.textContent = message || "";
  if (message && !silentToast) {
    showToast(message);
  }
}

export function clearAlert() {
  const box = $("alert-banner");
  if (!box) return;
  box.replaceChildren();
  box.hidden = true;
}

export function showAlert(err, isApiError, onRetry = null) {
  const box = $("alert-banner");
  if (!box) return;
  box.replaceChildren();
  const isApi = isApiError(err);
  const title = isApi ? err.title : "Request error";
  const detail = isApi ? err.detail : String(err?.message || "Unexpected error.");
  const reqId = isApi && err.requestId ? ` (Request ID: ${err.requestId})` : "";

  const bodyKids = [
    el("p", { className: "alert-summary" }, [
      el("strong", { text: `${title}: ` }),
      el("span", { text: `${detail}${reqId}` }),
    ]),
  ];
  if (isApi && err.fieldErrors.length) {
    bodyKids.push(
      el("ul", {}, err.fieldErrors.map((fe) => el("li", { text: `${fe.field}: ${fe.message}` }))),
    );
  }
  if (onRetry) {
    const retryBtn = el("button", { className: "btn btn-secondary btn-sm", type: "button", text: "Retry" });
    retryBtn.addEventListener("click", onRetry);
    bodyKids.push(el("div", { className: "row-actions" }, [retryBtn]));
  }

  box.append(
    el("span", { className: "alert-icon", "aria-hidden": "true" }, [icon("alert")]),
    el("div", { className: "alert-body" }, bodyKids),
  );
  box.hidden = false;
}

export function setFieldError(inputId, errorId, message) {
  const input = $(inputId);
  const errNode = $(errorId);
  if (!input || !errNode) return;
  input.setAttribute("aria-invalid", message ? "true" : "false");
  errNode.textContent = message || "";
  errNode.hidden = !message;
}

export async function runBusyAction(viewEl, btn, busyText, idleText, fn, isApiError) {
  clearAlert();
  setButtonLoading(btn, true, busyText);
  if (viewEl) viewEl.setAttribute("aria-busy", "true");
  try {
    return await fn();
  } catch (err) {
    showAlert(err, isApiError);
    return null;
  } finally {
    setButtonLoading(btn, false, idleText);
    if (viewEl) viewEl.removeAttribute("aria-busy");
  }
}
