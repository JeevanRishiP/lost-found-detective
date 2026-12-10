/**
 * Safe DOM builders, live-region alerts, field error helpers, and busy-action wrapper.
 */

export const $ = (id) => document.getElementById(id);

export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [key, val] of Object.entries(attrs)) {
    if (val === undefined || val === null || val === false) continue;
    if (key === "text") node.textContent = String(val);
    else if (key === "className") node.className = String(val);
    else if (val === true) node.setAttribute(key, "");
    else node.setAttribute(key, String(val));
  }
  for (const child of children) {
    if (child !== null && child !== undefined) {
      node.append(typeof child === "string" ? document.createTextNode(child) : child);
    }
  }
  return node;
}

export function formatTime(iso) {
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return String(iso || "");
  }
}

export function makeViewHeader(id, titleText, rightNode) {
  const heading = el("h2", { id, tabindex: "-1", text: titleText });
  const header = el("div", { className: "view-header" }, rightNode ? [heading, rightNode] : [heading]);
  return { heading, header };
}

export function setStatus(message) {
  const box = $("status-banner");
  box.textContent = message || "";
  box.hidden = !message;
}

export function clearAlert() {
  const box = $("alert-banner");
  box.replaceChildren();
  box.hidden = true;
}

export function showAlert(err, isApiError) {
  const box = $("alert-banner");
  box.replaceChildren();
  const isApi = isApiError(err);
  const title = isApi ? err.title : "Request error";
  const detail = isApi ? err.detail : String(err?.message || "Unexpected error.");
  const reqId = isApi && err.requestId ? ` (Request ID: ${err.requestId})` : "";
  box.append(el("strong", { text: `${title}: ` }), el("span", { text: `${detail}${reqId}` }));
  if (isApi && err.fieldErrors.length) {
    box.append(el("ul", {}, err.fieldErrors.map((fe) => el("li", { text: `${fe.field}: ${fe.message}` }))));
  }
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
  btn.disabled = true;
  btn.textContent = busyText;
  viewEl.setAttribute("aria-busy", "true");
  try {
    await fn();
  } catch (err) {
    showAlert(err, isApiError);
  } finally {
    btn.disabled = false;
    btn.textContent = idleText;
    viewEl.removeAttribute("aria-busy");
  }
}
