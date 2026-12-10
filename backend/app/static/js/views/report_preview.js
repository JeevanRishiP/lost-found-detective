/**
 * Sticky public preview card and "Agents at work" progress helpers for the Report flow.
 */

import * as dom from "../dom.js";
import { categoryIcon, humanCategory } from "../labels.js";

const { $, el, icon, formatTime } = dom;

export function updateReportPreview(previewPhotoSrc) {
  const isFound = Boolean($("type-found")?.checked);
  const typePill = $("preview-type-pill");
  const lockRow = $("preview-lock-row");
  const lockText = $("preview-lock-text");
  const categoryVal = $("item-category")?.value || "OTHER";
  const titleVal = ($("item-title")?.value || "").trim();
  const descVal = ($("item-desc")?.value || "").trim();
  const locVal = ($("item-location")?.value || "").trim();
  const timeVal = $("item-time")?.value || "";
  const noteVal = ($("item-private-note")?.value || "").trim();

  if (typePill) typePill.textContent = isFound ? "Found item" : "Lost item";
  if (lockRow) lockRow.hidden = !isFound;
  if (lockText) {
    lockText.textContent = noteVal
      ? "Hidden detail saved — only used to check the owner"
      : "Hidden detail — only used to check the owner";
  }

  $("preview-category").textContent = humanCategory(categoryVal);
  $("preview-title").textContent = titleVal || "Your item title appears here";
  $("preview-desc").textContent =
    descVal || "Add a description to help match attributes like colour, brand, and condition.";
  $("preview-location").textContent = locVal || "Location pending";
  $("preview-time").textContent = timeVal ? formatTime(new Date(timeVal).toISOString()) : "Just now";

  const mediaBox = $("preview-media");
  if (!mediaBox) return;
  if (previewPhotoSrc) {
    mediaBox.replaceChildren(el("img", { src: previewPhotoSrc, alt: "Uploaded item preview" }));
  } else {
    mediaBox.replaceChildren(
      el("span", { className: "preview-placeholder-icon", "aria-hidden": "true" }, [
        icon(categoryIcon(categoryVal), "icon icon-lg"),
      ]),
      el("span", { className: "preview-placeholder-text", text: "No photo added" }),
    );
  }
}

export function showAgentsWorking(visible) {
  const box = $("agents-progress");
  if (!box) return;
  if (!visible) {
    box.replaceChildren();
    box.hidden = true;
    return;
  }
  box.replaceChildren(
    el("h2", { className: "form-card-title", text: "Agents at work" }),
    el("div", { className: "agents-progress-row" }, [
      el("span", { className: "btn-spinner", "aria-hidden": "true" }),
      el("span", {
        text: "IntakeAgent is redacting personal info, stripping photo GPS, and indexing attributes…",
      }),
    ]),
    el("div", { className: "agents-progress-row" }, [
      icon("matcher", "icon icon-sm"),
      el("span", { text: "MatcherAgent will scan opposite reports right after indexing." }),
    ]),
  );
  box.hidden = false;
}
