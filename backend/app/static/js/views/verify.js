/**
 * Ownership verification glass <dialog> sheet and deep-link view.
 */

import * as api from "../api.js";
import * as dom from "../dom.js";
import { advanceGuidedToStep } from "../guided-case.js";
import { buildAttemptsIndicator, renderVerifyOutcome } from "./pin.js";

const { $, el, icon, makeViewHeader, runBusyAction, setStatus, showAlert } = dom;

export function buildVerifyBody(session, matchId, onSubmit, { prefix = "sheet", onNavigateAway } = {}) {
  const answeredCountEl = el("span", {
    className: "status-tag status-tint",
    text: `0 of ${session.questions.length} answered`,
  });
  let attemptsWrap = buildAttemptsIndicator(session.attempts_remaining);
  const metaBar = el("div", { className: "verify-meta-bar" }, [answeredCountEl, attemptsWrap]);

  const resultWrap = el("div", { className: "result-block", hidden: true });
  const form = el("form", { className: "form-stack", novalidate: true });

  const fields = session.questions.map((q, idx) => {
    const id = `verify-${prefix}-q-${idx + 1}`;
    const errId = `${id}-err`;
    const input = el("textarea", {
      id,
      rows: "2",
      maxlength: "300",
      required: true,
      "aria-describedby": errId,
    });
    const errNode = el("p", { id: errId, className: "field-error", hidden: true });
    input.addEventListener("input", () => {
      const answered = fields.filter((f) => f.input.value.trim().length > 0).length;
      answeredCountEl.textContent = `${answered} of ${fields.length} answered`;
      if (input.value.trim()) {
        input.setAttribute("aria-invalid", "false");
        errNode.hidden = true;
      }
    });
    form.append(
      el("div", { className: "field-group" }, [
        el("label", { for: id, text: `${idx + 1}. ${q.prompt} (required)` }),
        input,
        errNode,
      ]),
    );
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
    if (firstInvalid) {
      firstInvalid.focus();
      return;
    }
    await onSubmit(
      fields.map(({ q, input }) => ({ question_id: q.question_id, answer: input.value.trim() })),
      submitBtn,
      resultWrap,
      form,
      (remaining) => {
        const nextWrap = buildAttemptsIndicator(remaining);
        attemptsWrap.replaceWith(nextWrap);
        attemptsWrap = nextWrap;
      },
      onNavigateAway,
    );
  });

  return el("div", { className: "form-stack" }, [metaBar, form, resultWrap]);
}

async function submitVerifyAnswers(matchId, userId, answers, hostEl, btn, resultWrap, formEl, updateAttempts, onNavigateAway, onRefresh) {
  await runBusyAction(
    hostEl,
    btn,
    "Checking answers…",
    "Submit answers",
    async () => {
      const out = await api.submitVerification(matchId, userId, answers);
      updateAttempts(out.attempts_remaining);
      if (out.passed && formEl) {
        formEl.hidden = true;
        resultWrap.classList.add("is-prominent");
      }
      renderVerifyOutcome(resultWrap, out, matchId, {
        onNavigateAway,
        onCopyPin: async (pin) => {
          try {
            await navigator.clipboard.writeText(pin);
            setStatus("Handover PIN copied to clipboard.");
          } catch {
            setStatus("Copy the 6-digit PIN from the box above.");
          }
        },
      });
      setStatus(out.passed ? "Ownership verified. Handover PIN issued." : "Verification attempt recorded.");
      if (onRefresh) onRefresh();
    },
    (err) => err instanceof api.ApiError,
  );
}

export async function openVerifySheet(matchId, userId, triggerBtn, { onRefresh } = {}) {
  const dialog = $("verify-dialog");
  const content = $("verify-dialog-content");
  if (!dialog || !content) return;

  dialog.classList.add("verify-sheet");
  const closeBtn = el("button", { className: "icon-btn", type: "button", "aria-label": "Close verification sheet" }, [
    icon("close"),
  ]);
  const closeSheet = () => {
    if (dialog.open) dialog.close();
    triggerBtn?.focus();
  };
  closeBtn.addEventListener("click", closeSheet);

  const body = el("div", { className: "sheet-body" }, [
    el("p", { className: "field-help", text: "Loading ownership questions…" }),
  ]);
  content.replaceChildren(
    el("div", { className: "sheet-header" }, [
      el("h2", { id: "verify-dialog-title", className: "sheet-title", text: "Prove ownership" }),
      closeBtn,
    ]),
    body,
  );

  dialog.oncancel = (e) => {
    e.preventDefault();
    closeSheet();
  };
  dialog.onclick = (e) => {
    if (e.target === dialog) closeSheet();
  };

  dialog.showModal();
  closeBtn.focus();

  try {
    const session = await api.startVerification(matchId, userId);
    advanceGuidedToStep(3);
    const formBody = buildVerifyBody(
      session,
      matchId,
      (answers, btn, resultWrap, formEl, updateAttempts, onNavigateAway) =>
        submitVerifyAnswers(matchId, userId, answers, body, btn, resultWrap, formEl, updateAttempts, onNavigateAway, onRefresh),
      { prefix: "modal", onNavigateAway: closeSheet },
    );
    body.replaceChildren(formBody);
    body.querySelector("textarea")?.focus();
  } catch (err) {
    closeSheet();
    showAlert(err, (e) => e instanceof api.ApiError);
  }
}

export function renderVerifyView(container, session, matchId, userId, { onRefresh } = {}) {
  const openBtn = el("button", { className: "btn btn-primary", type: "button", text: "Open verification sheet" });
  openBtn.addEventListener("click", () => openVerifySheet(matchId, userId, openBtn, { onRefresh }));

  const { heading, header } = makeViewHeader("heading-verify", "Prove ownership", {
    subtitle: "Answer 3 blind questions based on hidden finder notes to unlock your handover PIN.",
    actions: [openBtn, el("a", { className: "btn btn-secondary", href: "#matches", text: "All matches" })],
  });

  const inlineCard = el("div", { className: "surface-card form-card" }, [
    buildVerifyBody(
      session,
      matchId,
      (answers, btn, resultWrap, formEl, updateAttempts) =>
        submitVerifyAnswers(matchId, userId, answers, container, btn, resultWrap, formEl, updateAttempts, null, onRefresh),
      { prefix: "page" },
    ),
  ]);
  container.append(header, inlineCard);
  return heading;
}
