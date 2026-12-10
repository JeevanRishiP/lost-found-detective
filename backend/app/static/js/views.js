/**
 * Pure DOM view builders for Lost & Found Detective using safe nodes and textContent.
 */

import { el, formatTime, makeViewHeader } from "./dom.js";

export { el, formatTime };

export function renderMatchRow(match, userId) {
  const pct = Math.round((match.scores?.total || 0) * 100);
  const meter = el("meter", {
    className: "score-meter",
    min: "0",
    max: "1",
    low: "0.5",
    high: "0.7",
    optimum: "0.9",
    value: String(match.scores?.total ?? 0),
    "aria-label": match.aria_summary,
  });

  const actions = [el("a", { className: "btn btn-secondary", href: `#trace/${match.id}`, text: "Agent trace" })];
  if (userId === match.lost_reporter_id && ["PENDING", "VERIFYING"].includes(match.status)) {
    actions.unshift(el("a", { className: "btn btn-primary", href: `#verify/${match.id}`, text: "Prove it's mine" }));
  } else if (userId === match.found_reporter_id && match.status === "HANDOVER_SCHEDULED") {
    actions.unshift(el("a", { className: "btn btn-primary", href: `#handover/${match.id}`, text: "Confirm handover" }));
  }

  return el("li", { className: "list-row", "aria-label": match.aria_summary }, [
    el("div", { className: "row-head" }, [
      el("h3", { className: "row-title", text: `${match.found_title} ↔ ${match.lost_title}` }),
      el("span", { className: "status-tag", text: match.status }),
    ]),
    el("div", { className: "score-row" }, [meter, el("span", { className: "score-pct", text: `${pct}%` })]),
    el("p", {
      className: "mono-meta",
      text: `${match.scores.distance_km.toFixed(1)} km apart · ${match.scores.time_delta_hours.toFixed(1)} h gap`,
    }),
    el("p", { text: match.rationale }),
    el("div", { className: "row-actions" }, actions),
  ]);
}

export function renderReportResult(container, item, matches, userId) {
  const heading = el("h3", { tabindex: "-1", text: `Indexed: ${item.title}` });
  const kids = [
    heading,
    el("p", { className: "mono-meta", text: `${item.type} · ${item.category} · ${item.location_label} · ${item.status}` }),
    el("p", { text: item.public_summary }),
  ];
  if (item.has_image && item.image_url) {
    kids.push(el("img", { className: "item-thumb", src: item.image_url, alt: item.alt_text }));
  }
  if (matches?.length) {
    kids.push(el("h3", { text: `Matches found (${matches.length})` }));
    kids.push(el("ul", { className: "list-stack" }, matches.map((m) => renderMatchRow(m, userId))));
  } else {
    kids.push(el("p", { className: "field-help", text: "No matches above threshold yet. Check My items or Notifications later." }));
  }
  kids.push(el("p", {}, [el("a", { className: "inline-link", href: "#items", text: "Go to My items" })]));
  container.replaceChildren(...kids);
  container.hidden = false;
}

function buildItemRow(item, userId, onDelete) {
  const kids = [
    el("div", { className: "row-head" }, [
      el("h3", { className: "row-title", text: item.title }),
      el("span", { className: "status-tag", text: `${item.type} · ${item.status}` }),
    ]),
    el("p", { className: "mono-meta", text: `${item.location_label} · ${formatTime(item.event_timestamp)}` }),
    el("p", { text: item.public_summary }),
  ];
  if (item.has_image && item.image_url) {
    kids.push(el("img", { className: "item-thumb", src: item.image_url, alt: item.alt_text }));
  }

  const actions = [el("a", { className: "btn btn-secondary", href: `#matches/${item.id}`, text: "View matches" })];
  let confirmPanel = null;
  if (item.reporter_id === userId && onDelete) {
    const deleteTrigger = el("button", { className: "btn btn-danger", type: "button", text: "Delete item" });
    const cancelBtn = el("button", { className: "btn btn-secondary", type: "button", text: "Cancel" });
    const confirmBtn = el("button", { className: "btn btn-danger", type: "button", text: "Delete" });
    confirmPanel = el("div", { className: "confirm-panel", hidden: true }, [
      el("p", { text: `Delete '${item.title}'? This cannot be undone.` }),
      el("div", { className: "row-actions" }, [cancelBtn, confirmBtn]),
    ]);
    deleteTrigger.addEventListener("click", () => {
      confirmPanel.hidden = false;
      cancelBtn.focus();
    });
    cancelBtn.addEventListener("click", () => {
      confirmPanel.hidden = true;
      deleteTrigger.focus();
    });
    confirmBtn.addEventListener("click", () =>
      onDelete(item, confirmBtn, cancelBtn, confirmPanel, deleteTrigger),
    );
    actions.push(deleteTrigger);
  }
  kids.push(el("div", { className: "row-actions" }, actions));
  if (confirmPanel) kids.push(confirmPanel);
  return el("li", { className: "list-row" }, kids);
}

export function renderItemsView(container, items, userId, onRefresh, onDelete) {
  const refreshBtn = el("button", { className: "btn btn-secondary", type: "button", text: "Refresh" });
  refreshBtn.addEventListener("click", onRefresh);
  const { heading, header } = makeViewHeader("heading-items", "My items", refreshBtn);
  container.append(header);

  if (!items.length) {
    container.append(
      el("p", { text: "No items found for this ID yet. Report a lost or found item, or click Load demo data on the Report view." }),
      el("a", { className: "btn btn-primary", href: "#report", text: "Report an item" }),
    );
    return heading;
  }

  const list = el("ul", { className: "list-stack" }, items.map((item) => buildItemRow(item, userId, onDelete)));
  container.append(list);
  return heading;
}

export function renderMatchesView(container, item, matches, userId) {
  const backLink = el("a", { className: "btn btn-secondary", href: "#items", text: "Back to My items" });
  const { heading, header } = makeViewHeader("heading-matches", `Matches for ${item.title}`, backLink);
  container.append(header);
  if (!matches.length) {
    container.append(el("p", { text: "No candidate matches have been linked to this item yet." }));
    return heading;
  }
  container.append(el("ul", { className: "list-stack" }, matches.map((m) => renderMatchRow(m, userId))));
  return heading;
}

export function renderVerifyView(container, session, onSubmit) {
  const attemptsMeta = el("span", { className: "mono-meta", text: `Attempts remaining: ${session.attempts_remaining} of 2` });
  const { heading, header } = makeViewHeader("heading-verify", "Prove ownership", attemptsMeta);
  const resultWrap = el("div", { className: "result-block", hidden: true });
  const form = el("form", { className: "form-stack", novalidate: true });

  const fields = session.questions.map((q, idx) => {
    const id = `verify-q-${idx + 1}`;
    const errId = `${id}-err`;
    const input = el("textarea", { id, rows: "2", maxlength: "300", required: true, "aria-describedby": errId });
    const errNode = el("p", { id: errId, className: "field-error", hidden: true });
    form.append(el("div", { className: "field-group" }, [el("label", { for: id, text: `${q.prompt} (required)` }), input, errNode]));
    return { q, input, errNode };
  });

  const submitBtn = el("button", { className: "btn btn-primary", type: "submit", text: "Submit answers" });
  form.append(el("div", { className: "form-actions" }, [submitBtn]));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    let firstInvalid = null;
    fields.forEach(({ input, errNode }) => {
      const ok = input.value.trim().length > 0;
      input.setAttribute("aria-invalid", ok ? "false" : "true");
      errNode.textContent = ok ? "" : "Enter your answer before submitting.";
      errNode.hidden = ok;
      if (!ok && !firstInvalid) firstInvalid = input;
    });
    if (firstInvalid) { firstInvalid.focus(); return; }
    await onSubmit(fields.map(({ q, input }) => ({ question_id: q.question_id, answer: input.value.trim() })), submitBtn, resultWrap, attemptsMeta);
  });

  container.append(header, form, resultWrap);
  return heading;
}

export function renderVerifyOutcome(container, outcome, matchId, onCopyPin) {
  if (outcome.passed) {
    const copyBtn = el("button", { className: "btn btn-secondary", type: "button", text: "Copy PIN" });
    copyBtn.addEventListener("click", () => onCopyPin(outcome.pin));
    const mapUrl = `https://www.google.com/maps/search/?api=1&query=${outcome.safe_zone.lat},${outcome.safe_zone.lng}`;
    container.replaceChildren(
      el("h3", { text: `Ownership verified (${outcome.verdict_score}/100)` }),
      el("p", { text: "Show this PIN to the finder at handover. We will not show it again." }),
      el("div", { className: "pin-box" }, [
        el("span", { className: "mono-meta", text: "Handover PIN" }),
        el("p", { className: "pin-value", text: outcome.pin }),
        copyBtn,
      ]),
      el("p", { text: `Safe zone: ${outcome.safe_zone.name} — ${outcome.safe_zone.address}` }),
      el("p", { className: "mono-meta", text: `Expires: ${formatTime(outcome.expires_at)}` }),
      el("div", { className: "row-actions" }, [
        el("a", { className: "inline-link", href: mapUrl, target: "_blank", rel: "noopener", text: "Open safe zone in Google Maps (opens in new tab)" }),
        el("a", { className: "btn btn-secondary", href: `#trace/${matchId}`, text: "Agent trace" }),
      ]),
    );
  } else {
    container.replaceChildren(
      el("h3", { text: `Verification did not pass (${outcome.verdict_score}/100)` }),
      el("p", { text: outcome.reason }),
      el("p", { className: "mono-meta", text: `Attempts remaining: ${outcome.attempts_remaining}` }),
    );
  }
  container.hidden = false;
}

export function renderHandoverView(container, onConfirm) {
  const { heading, header } = makeViewHeader("heading-handover", "Confirm handover");
  const resultWrap = el("div", { className: "result-block", hidden: true });
  const pinInput = el("input", {
    id: "handover-pin-input",
    type: "text",
    inputmode: "numeric",
    autocomplete: "one-time-code",
    pattern: "[0-9]{6}",
    maxlength: "6",
    required: true,
    "aria-describedby": "pin-help pin-error",
  });
  const pinErr = el("p", { id: "pin-error", className: "field-error", hidden: true });
  const btn = el("button", { className: "btn btn-primary", type: "submit", text: "Confirm handover" });
  const form = el("form", { className: "form-stack", novalidate: true }, [
    el("div", { className: "field-group" }, [
      el("label", { for: "handover-pin-input", text: "Claimant 6-digit PIN (required)" }),
      pinInput,
      el("p", { id: "pin-help", className: "field-help", text: "Ask the Claimant for their 6-digit PIN at the safe zone." }),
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

export function renderNotificationsView(container, notifications, userId, onMarkRead) {
  const { heading, header } = makeViewHeader("heading-notifications", "Notifications");
  container.append(header);
  if (!notifications.length) {
    container.append(el("p", { text: `No notifications for ${userId} yet.` }));
    return heading;
  }
  const list = el("ul", { className: "list-stack" }, notifications.map((n) => {
    const actions = [];
    if (!n.read) {
      const readBtn = el("button", { className: "btn btn-secondary", type: "button", text: "Mark as read" });
      readBtn.addEventListener("click", () => onMarkRead(n.id));
      actions.push(readBtn);
    }
    if (n.item_id) actions.push(el("a", { className: "inline-link", href: `#matches/${n.item_id}`, text: "View matches" }));
    if (n.match_id) actions.push(el("a", { className: "inline-link", href: `#trace/${n.match_id}`, text: "Agent trace" }));
    return el("li", { className: "list-row" }, [
      el("div", { className: "row-head" }, [
        el("h3", { className: "row-title", text: n.title }),
        el("span", { className: "status-tag", text: n.read ? "Read" : "New" }),
      ]),
      el("p", { text: n.message }),
      el("p", { className: "mono-meta", text: `${n.type} · ${formatTime(n.created_at)}` }),
      el("div", { className: "row-actions" }, actions),
    ]);
  }));
  container.append(list);
  return heading;
}

export function renderTraceView(container, trace) {
  const { heading, header } = makeViewHeader("heading-trace", "Agent trace", el("span", { className: "status-tag", text: trace.match_status }));
  const stepMap = { PENDING: 1, VERIFYING: 2, VERIFIED: 3, HANDOVER_SCHEDULED: 3, RECOVERED: 3, REJECTED: 2 };
  const activeIdx = stepMap[trace.match_status] ?? 1;
  const labels = ["01 Indexed", "02 Matched", "03 Verified", "04 Returned"];
  const progress = el("ol", { className: "progress-steps", "aria-label": "Recovery progress" }, labels.map((label, idx) => {
    const isRejected = trace.match_status === "REJECTED" && idx === 2;
    const attrs = { className: "progress-step", text: isRejected ? `${label} (Rejected)` : label };
    if (idx < activeIdx || (trace.match_status === "RECOVERED" && idx === 3)) attrs["data-state"] = "done";
    if (isRejected) attrs["data-state"] = "rejected";
    if (idx === activeIdx) attrs["aria-current"] = "step";
    return el("li", attrs);
  }));
  const events = el("ol", { className: "trace-list" }, trace.events.map((ev) => {
    const statusCls = ev.status === "FAILED" ? "status-tag status-danger" : ev.status === "SUCCESS" ? "status-tag status-success" : "status-tag";
    return el("li", { className: "list-row" }, [
      el("div", { className: "row-head" }, [
        el("strong", { text: `${ev.agent} — ${ev.action}` }),
        el("span", { className: statusCls, text: ev.status }),
      ]),
      el("p", { text: ev.summary }),
      el("p", { className: "mono-meta", text: `${ev.latency_ms} ms · ${formatTime(ev.created_at)}` }),
    ]);
  }));
  container.append(header, progress, events);
  return heading;
}
