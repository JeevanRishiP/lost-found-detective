/**
 * Reusable accessible UI components: SVG sprite icons, badges, toasts, skeletons, empty states.
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const MAX_TOASTS = 3;
const TOAST_TTL_MS = 5000;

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

export function icon(name, className = "icon") {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", className);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  const use = document.createElementNS(SVG_NS, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

export function badge(text, variant = "neutral") {
  const cls = variant === "neutral" ? "status-tag" : `status-tag status-${variant}`;
  return el("span", { className: cls, text });
}

export function emptyState({ iconName = "brand", title, message, ctaText, ctaHref, onCta }) {
  const kids = [
    el("span", { className: "empty-icon", "aria-hidden": "true" }, [icon(iconName, "icon icon-lg")]),
  ];
  if (title) kids.push(el("h2", { className: "empty-title", text: title }));
  if (message) kids.push(el("p", { className: "empty-copy", text: message }));
  if (ctaText && ctaHref) {
    kids.push(el("a", { className: "btn btn-primary", href: ctaHref, text: ctaText }));
  } else if (ctaText && onCta) {
    const btn = el("button", { className: "btn btn-primary", type: "button", text: ctaText });
    btn.addEventListener("click", onCta);
    kids.push(btn);
  }
  return el("div", { className: "empty-state" }, kids);
}

export function skeletonList(rows = 3) {
  const items = [];
  for (let i = 0; i < rows; i += 1) {
    items.push(
      el("li", { className: "skeleton-row", "aria-hidden": "true" }, [
        el("div", { className: "skeleton-head" }, [
          el("span", { className: "skeleton-block skeleton-title" }),
          el("span", { className: "skeleton-block skeleton-badge" }),
        ]),
        el("span", { className: "skeleton-block skeleton-meta" }),
        el("span", { className: "skeleton-block skeleton-line" }),
      ]),
    );
  }
  return el("ul", { className: "skeleton-stack", "aria-hidden": "true" }, items);
}

export function showToast(message, { duration = TOAST_TTL_MS } = {}) {
  const region = document.getElementById("toast-region");
  if (!region || !message) return;

  while (region.children.length >= MAX_TOASTS) {
    region.firstElementChild?.remove();
  }

  let timerId = null;
  let remaining = duration;
  let startedAt = Date.now();

  const closeBtn = el(
    "button",
    {
      className: "toast-close",
      type: "button",
      "aria-label": "Dismiss notification",
    },
    [icon("close", "icon icon-sm")],
  );

  const toast = el("div", { className: "toast-item" }, [
    el("span", { className: "toast-icon", "aria-hidden": "true" }, [icon("check", "icon icon-sm")]),
    el("p", { className: "toast-text", text: message }),
    closeBtn,
  ]);

  const dismiss = () => {
    if (timerId) window.clearTimeout(timerId);
    toast.classList.add("is-leaving");
    window.setTimeout(() => toast.remove(), 180);
  };

  const scheduleDismiss = (ms) => {
    if (timerId) window.clearTimeout(timerId);
    startedAt = Date.now();
    timerId = window.setTimeout(dismiss, Math.max(200, ms));
  };

  const pauseTimer = () => {
    if (!timerId) return;
    window.clearTimeout(timerId);
    timerId = null;
    remaining = Math.max(400, remaining - (Date.now() - startedAt));
  };

  const resumeTimer = () => {
    if (timerId) return;
    scheduleDismiss(remaining);
  };

  closeBtn.addEventListener("click", dismiss);
  toast.addEventListener("mouseenter", pauseTimer);
  toast.addEventListener("mouseleave", resumeTimer);
  toast.addEventListener("focusin", pauseTimer);
  toast.addEventListener("focusout", resumeTimer);

  region.append(toast);
  scheduleDismiss(remaining);
}

export function setButtonLoading(btn, isLoading, labelText) {
  if (!btn) return;
  btn.disabled = isLoading;
  btn.classList.toggle("is-loading", isLoading);
  if (isLoading) {
    btn.replaceChildren(
      el("span", { className: "btn-spinner", "aria-hidden": "true" }),
      el("span", { text: labelText }),
    );
  } else {
    btn.textContent = labelText;
  }
}
