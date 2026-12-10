/**
 * Verification outcome, staggered 6-digit PIN reveal, safe-zone card, and full-screen PIN dialog.
 */

import * as dom from "../dom.js";
import { recordGuidedPin } from "../guided-case.js";

const { $, el, icon, formatTime } = dom;

export function buildAttemptsIndicator(remaining, total = 2) {
  const pips = [];
  const used = Math.max(0, total - remaining);
  for (let i = 0; i < total; i += 1) {
    pips.push(el("span", { className: i < used ? "attempt-pip is-used" : "attempt-pip", "aria-hidden": "true" }));
  }
  return el("div", { className: "attempts-indicator" }, [
    el("span", { className: "attempt-pips", "aria-hidden": "true" }, pips),
    el("span", { text: `${remaining} of ${total} attempts remaining` }),
  ]);
}

function openFullscreenPin(pin, safeZone, triggerBtn) {
  const dialog = $("pin-fullscreen-dialog");
  const digitsEl = $("pin-fullscreen-digits");
  const zoneEl = $("pin-fullscreen-zone");
  const closeBtn = $("pin-fullscreen-close");
  if (!dialog || !digitsEl) return;

  digitsEl.textContent = pin;
  if (zoneEl) zoneEl.textContent = safeZone ? `${safeZone.name} — ${safeZone.address}` : "";

  const closeFull = () => {
    if (dialog.open) dialog.close();
    triggerBtn?.focus();
  };
  if (closeBtn) closeBtn.onclick = closeFull;
  dialog.oncancel = (e) => {
    e.preventDefault();
    closeFull();
  };
  dialog.onclick = (e) => {
    if (e.target === dialog) closeFull();
  };
  dialog.showModal();
  closeBtn?.focus();
}

export function renderVerifyOutcome(container, outcome, matchId, { onCopyPin, onNavigateAway } = {}) {
  if (outcome.passed) {
    recordGuidedPin(outcome.pin);
    const digits = String(outcome.pin || "").split("");
    const pinBoxes = el(
      "div",
      { className: "pin-digits", role: "group", "aria-label": `Handover PIN ${outcome.pin}` },
      digits.map((digit, idx) => {
        const box = el("span", { className: "pin-digit", text: digit });
        box.style.setProperty("--digit-idx", String(idx));
        return box;
      }),
    );

    const copyBtn = el("button", { className: "btn btn-primary btn-sm", type: "button" }, [
      icon("copy", "icon icon-sm"),
      el("span", { text: "Copy PIN" }),
    ]);
    copyBtn.addEventListener("click", async () => {
      if (onCopyPin) await onCopyPin(outcome.pin);
      const span = copyBtn.querySelector("span");
      if (span) span.textContent = "Copied";
      window.setTimeout(() => {
        const s = copyBtn.querySelector("span");
        if (s && s.isConnected) s.textContent = "Copy PIN";
      }, 2500);
    });

    const largerBtn = el("button", { className: "btn btn-secondary btn-sm", type: "button" }, [
      icon("maximize", "icon icon-sm"),
      el("span", { text: "Show larger" }),
    ]);
    largerBtn.addEventListener("click", () => openFullscreenPin(outcome.pin, outcome.safe_zone, largerBtn));

    const printBtn = el("button", { className: "btn btn-secondary btn-sm", type: "button", text: "Print PIN" });
    printBtn.addEventListener("click", () => window.print());

    const traceLink = el("a", { className: "btn btn-secondary btn-sm", href: `#trace/${matchId}`, text: "Agent trace" });
    if (onNavigateAway) traceLink.addEventListener("click", onNavigateAway);

    const mapUrl = `https://www.google.com/maps/search/?api=1&query=${outcome.safe_zone.lat},${outcome.safe_zone.lng}`;
    container.replaceChildren(
      el("h3", { text: `Ownership verified (${outcome.verdict_score}/100)` }),
      el("p", { text: "Show this 6-digit PIN to the finder at the safe zone. We will not display it again." }),
      el("div", { className: "pin-box" }, [
        el("span", { className: "mono-meta", text: "One-time Handover PIN" }),
        pinBoxes,
        el("div", { className: "row-actions" }, [copyBtn, largerBtn, printBtn]),
      ]),
      el("div", { className: "safe-zone-card" }, [
        el("div", { className: "preview-meta-item" }, [
          icon("location", "icon icon-sm"),
          el("strong", { text: outcome.safe_zone.name }),
        ]),
        el("p", { className: "field-help", text: outcome.safe_zone.address }),
        el("p", { className: "mono-meta", text: `Expires: ${formatTime(outcome.expires_at)}` }),
        el("div", { className: "row-actions" }, [
          el("a", {
            className: "inline-link",
            href: mapUrl,
            target: "_blank",
            rel: "noopener",
            text: "Open safe zone in Google Maps (opens in new tab)",
          }),
          traceLink,
        ]),
      ]),
    );
  } else {
    container.replaceChildren(
      el("h3", { text: `Verification did not pass (${outcome.verdict_score}/100)` }),
      el("p", { text: outcome.reason }),
      buildAttemptsIndicator(outcome.attempts_remaining),
    );
  }
  container.hidden = false;
}
