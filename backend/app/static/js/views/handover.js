/**
 * Handover confirmation view (#handover/{matchId}): single wide numeric input + draw-in check SVG.
 */

import { el, formatTime, makeViewHeader } from "../dom.js";

const SVG_NS = "http://www.w3.org/2000/svg";

function buildAnimatedCheckSvg() {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("class", "draw-check-svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");

  const circle = document.createElementNS(SVG_NS, "circle");
  circle.setAttribute("class", "draw-check-circle");
  circle.setAttribute("cx", "12");
  circle.setAttribute("cy", "12");
  circle.setAttribute("r", "10");
  circle.setAttribute("fill", "none");
  circle.setAttribute("stroke", "currentColor");
  circle.setAttribute("stroke-width", "2");

  const path = document.createElementNS(SVG_NS, "path");
  path.setAttribute("class", "draw-check-path");
  path.setAttribute("d", "M7.5 12.5l3 3 6-6.5");
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "currentColor");
  path.setAttribute("stroke-width", "2.2");
  path.setAttribute("stroke-linecap", "round");
  path.setAttribute("stroke-linejoin", "round");

  svg.append(circle, path);
  return svg;
}

export function renderHandoverSuccess(resultWrap, confirmed, matchId) {
  resultWrap.replaceChildren(
    el("div", { className: "handover-success" }, [
      buildAnimatedCheckSvg(),
      el("h2", { text: "Item returned" }),
      el("p", { text: confirmed.message }),
      el("p", {
        className: "mono-meta",
        text: `${confirmed.safe_zone.name} · ${formatTime(confirmed.confirmed_at)}`,
      }),
      el("a", { className: "btn btn-secondary", href: `#trace/${matchId}`, text: "Agent trace" }),
    ]),
  );
  resultWrap.hidden = false;
}

export function renderHandoverView(container, onConfirm) {
  const { heading, header } = makeViewHeader("heading-handover", "Confirm handover", {
    subtitle: "Ask the owner for their 6-digit PIN when meeting at the safe zone.",
  });
  const resultWrap = el("div", { className: "result-block", hidden: true });
  const pinInput = el("input", {
    id: "handover-pin-input",
    className: "handover-pin-input",
    type: "text",
    inputmode: "numeric",
    autocomplete: "one-time-code",
    pattern: "[0-9]{6}",
    maxlength: "6",
    placeholder: "000000",
    required: true,
    "aria-describedby": "pin-help pin-error",
  });
  const pinErr = el("p", { id: "pin-error", className: "field-error", hidden: true });
  const btn = el("button", { className: "btn btn-primary", type: "submit", text: "Confirm handover" });

  const form = el("form", { className: "form-stack form-card", novalidate: true }, [
    el("div", { className: "field-group" }, [
      el("label", { for: "handover-pin-input", text: "Claimant 6-digit PIN (required)" }),
      pinInput,
      el("p", {
        id: "pin-help",
        className: "field-help",
        text: "Enter all 6 digits shown on the owner's verification screen.",
      }),
      pinErr,
    ]),
    el("div", { className: "form-actions" }, [btn]),
  ]);

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const pin = pinInput.value.trim();
    const ok = /^\d{6}$/.test(pin);
    pinInput.setAttribute("aria-invalid", ok ? "false" : "true");
    pinErr.textContent = ok ? "" : "Enter the exact 6-digit PIN from the Claimant.";
    pinErr.hidden = ok;
    if (ok) await onConfirm(pin, btn, resultWrap);
    else pinInput.focus();
  });

  container.append(header, form, resultWrap);
  return heading;
}
