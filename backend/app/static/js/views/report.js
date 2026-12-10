/**
 * Report view controller: inline blur validation, error summary, session memory,
 * and item submission.
 */

import * as api from "../api.js";
import * as dom from "../dom.js";
import {
  clearPhotoSelection,
  getSelectedPhotoFile,
  wireDictation,
  wirePhotoDropzone,
} from "./report_media.js";
import { showAgentsWorking, updateReportPreview } from "./report_preview.js";

const { $, el, setFieldError, setStatus, runBusyAction } = dom;
const SESSION_LOC_KEY = "lfd_last_location";

let previewPhotoSrc = null;

function setDefaultTimestamp() {
  const input = $("item-time");
  if (!input || input.value) return;
  const now = new Date();
  now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
  input.value = now.toISOString().slice(0, 16);
}

function restoreSessionLocation() {
  const locInput = $("item-location");
  if (!locInput || locInput.value) return;
  try {
    const saved = window.sessionStorage.getItem(SESSION_LOC_KEY);
    if (saved) locInput.value = saved;
  } catch {
    /* Ignore storage errors. */
  }
}

function updateDescriptionCounter(prevState) {
  const len = $("item-desc")?.value.length || 0;
  const counter = $("desc-counter");
  const live = $("desc-counter-live");
  if (counter) counter.textContent = `${len} / 1500 characters`;
  if (!live) return;
  if (len >= 1500 && prevState.lastMilestone !== 100) {
    prevState.lastMilestone = 100;
    live.textContent = "100% of description limit reached (1500 of 1500 characters).";
  } else if (len >= 1200 && len < 1500 && prevState.lastMilestone < 80) {
    prevState.lastMilestone = 80;
    live.textContent = "80% of description limit reached (1200 of 1500 characters).";
  } else if (len < 1200) {
    prevState.lastMilestone = 0;
  }
}

function validateSingleField(id) {
  const title = ($("item-title")?.value || "").trim();
  const desc = ($("item-desc")?.value || "").trim();
  const loc = ($("item-location")?.value || "").trim();
  const timeVal = $("item-time")?.value || "";
  const consentOk = Boolean($("consent")?.checked);

  const checks = {
    "item-title": [title.length >= 3, "title-error", "Title must be at least 3 characters."],
    "item-desc": [desc.length >= 10, "desc-error", "Description must be at least 10 characters."],
    "item-location": [loc.length >= 3, "location-error", "Location must be at least 3 characters."],
    "item-time": [Boolean(timeVal), "time-error", "Choose when the item was lost or found."],
    consent: [consentOk, "consent-error", "Consent is required to process this report."],
  };
  const rule = checks[id];
  if (!rule) return "";
  const msg = rule[0] ? "" : rule[2];
  setFieldError(id, rule[1], msg);
  return msg;
}

function renderErrorSummary(errors) {
  const summary = $("report-error-summary");
  const list = $("report-error-list");
  if (!summary || !list) return;
  if (!errors.length) {
    list.replaceChildren();
    summary.hidden = true;
    return;
  }
  list.replaceChildren(
    ...errors.map(({ id, msg }) => {
      const link = el("a", { href: `#${id}`, text: msg });
      link.addEventListener("click", (e) => {
        e.preventDefault();
        const target = $(id);
        target?.scrollIntoView({ behavior: "smooth", block: "center" });
        target?.focus();
      });
      return el("li", {}, [link]);
    }),
  );
  summary.hidden = false;
  $(errors[0].id)?.focus();
}

export function wireReportForm({ validateUserIdInput, refreshUnreadBadge, onItemCreated }) {
  const milestoneState = { lastMilestone: 0 };
  const refreshPreview = () => updateReportPreview(previewPhotoSrc);
  const syncNote = () => {
    $("private-note-group").hidden = !$("type-found").checked;
    refreshPreview();
  };

  $("type-lost")?.addEventListener("change", syncNote);
  $("type-found")?.addEventListener("change", syncNote);
  setDefaultTimestamp();
  restoreSessionLocation();
  syncNote();

  ["item-title", "item-category", "item-location", "item-time", "item-private-note"].forEach((id) => {
    $(id)?.addEventListener("input", refreshPreview);
    $(id)?.addEventListener("change", refreshPreview);
  });

  $("item-desc")?.addEventListener("input", () => {
    updateDescriptionCounter(milestoneState);
    refreshPreview();
  });

  ["item-title", "item-desc", "item-location", "item-time"].forEach((id) => {
    $(id)?.addEventListener("blur", () => validateSingleField(id));
  });

  $("consent")?.addEventListener("change", () => validateSingleField("consent"));

  wirePhotoDropzone((src) => {
    previewPhotoSrc = src;
    refreshPreview();
  });

  wireDictation($("item-desc"), () => {
    updateDescriptionCounter(milestoneState);
    refreshPreview();
  });

  refreshPreview();

  $("report-form")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const validUserId = validateUserIdInput();
    if (!validUserId) {
      $("custom-id-btn")?.click();
      return;
    }

    const checks = ["item-title", "item-desc", "item-location", "item-time", "consent"]
      .map((id) => ({ id, msg: validateSingleField(id) }))
      .filter((entry) => entry.msg);

    if (checks.length) {
      renderErrorSummary(checks);
      return;
    }
    renderErrorSummary([]);

    const formData = new FormData($("report-form"));
    formData.set("reporter_id", validUserId);
    formData.set("event_timestamp", new Date($("item-time").value).toISOString());
    formData.set("consent", "true");
    if (!$("type-found").checked) formData.delete("private_note");
    const chosen = getSelectedPhotoFile();
    if (chosen) formData.set("image", chosen, chosen.name);

    try {
      window.sessionStorage.setItem(SESSION_LOC_KEY, $("item-location").value.trim());
    } catch {
      /* Ignore storage errors. */
    }

    showAgentsWorking(true);
    setStatus("Agents are analysing your item…", { silentToast: true });

    await runBusyAction(
      $("view-report"),
      $("report-submit-btn"),
      "Submitting report…",
      "Submit report",
      async () => {
        try {
          const res = await api.createItem(formData, validUserId);
          clearPhotoSelection({
            onPreviewUpdate: (src) => {
              previewPhotoSrc = src;
            },
          });
          $("item-title").value = "";
          $("item-desc").value = "";
          $("item-private-note").value = "";
          $("consent").checked = false;
          updateDescriptionCounter(milestoneState);
          refreshPreview();

          const count = res.matches.length;
          setStatus(
            count
              ? `Item saved. ${count} possible match${count === 1 ? "" : "es"}.`
              : "Item saved. No matches yet.",
          );
          refreshUnreadBadge();
          if (onItemCreated) onItemCreated(res);
          window.location.hash = `#items/${res.item.id}`;
        } finally {
          showAgentsWorking(false);
        }
      },
      (err) => err instanceof api.ApiError,
    );
  });
}
