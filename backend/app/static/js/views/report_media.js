/**
 * Report photo dropzone, touch camera capture, and Web Speech API dictation helpers.
 */

import * as dom from "../dom.js";

const { $, el, icon, setFieldError, setStatus } = dom;
const MAX_PHOTO_BYTES = 5 * 1024 * 1024;
const ALLOWED_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

let previewUrl = null;
let chosenFile = null;

export function getSelectedPhotoFile() {
  return chosenFile;
}

export function clearPhotoSelection({ onPreviewUpdate, returnFocus = false } = {}) {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  chosenFile = null;
  const input = $("item-photo");
  if (input) input.value = "";
  const wrap = $("photo-preview-wrap");
  if (wrap) {
    wrap.replaceChildren();
    wrap.hidden = true;
  }
  setFieldError("item-photo", "photo-error", "");
  if (onPreviewUpdate) onPreviewUpdate(null);
  if (returnFocus) $("photo-browse-btn")?.focus();
}

function acceptFile(file, onPreviewUpdate) {
  setFieldError("item-photo", "photo-error", "");
  if (!file) {
    clearPhotoSelection({ onPreviewUpdate });
    return;
  }
  if (!ALLOWED_TYPES.has(file.type)) {
    clearPhotoSelection({ onPreviewUpdate });
    setFieldError("item-photo", "photo-error", "Please choose a JPEG, PNG, or WEBP image.");
    return;
  }
  if (file.size > MAX_PHOTO_BYTES) {
    clearPhotoSelection({ onPreviewUpdate });
    setFieldError("item-photo", "photo-error", "Photo is larger than 5 MB. Choose a smaller photo.");
    return;
  }

  if (previewUrl) URL.revokeObjectURL(previewUrl);
  chosenFile = file;
  previewUrl = URL.createObjectURL(file);

  const removeBtn = el("button", { className: "btn btn-danger btn-sm", type: "button", text: "Remove photo" });
  removeBtn.addEventListener("click", () => clearPhotoSelection({ onPreviewUpdate, returnFocus: true }));

  const wrap = $("photo-preview-wrap");
  wrap.replaceChildren(
    el("img", { className: "item-thumb", src: previewUrl, alt: `Selected photo preview: ${file.name}` }),
    el("div", { className: "activity-copy" }, [
      el("span", { className: "activity-title", text: file.name }),
      el("span", { className: "activity-meta", text: `${Math.max(1, Math.round(file.size / 1024))} KB` }),
    ]),
    removeBtn,
  );
  wrap.hidden = false;
  if (onPreviewUpdate) onPreviewUpdate(previewUrl);
}

export function wirePhotoDropzone(onPreviewUpdate) {
  const input = $("item-photo");
  const dropzone = $("photo-dropzone");
  const browseBtn = $("photo-browse-btn");
  const cameraBtn = $("photo-camera-btn");
  if (!input || !dropzone) return;

  browseBtn?.addEventListener("click", () => input.click());
  input.addEventListener("change", () => acceptFile(input.files?.[0] || null, onPreviewUpdate));

  ["dragenter", "dragover"].forEach((evName) => {
    dropzone.addEventListener(evName, (e) => {
      e.preventDefault();
      dropzone.classList.add("is-dragover");
    });
  });

  ["dragleave", "drop"].forEach((evName) => {
    dropzone.addEventListener(evName, (e) => {
      e.preventDefault();
      dropzone.classList.remove("is-dragover");
    });
  });

  dropzone.addEventListener("drop", (e) => {
    const file = e.dataTransfer?.files?.[0] || null;
    if (file) acceptFile(file, onPreviewUpdate);
  });

  const isTouchDevice =
    "ontouchstart" in window ||
    navigator.maxTouchPoints > 0 ||
    Boolean(window.matchMedia?.("(pointer: coarse)")?.matches);

  if (isTouchDevice && cameraBtn) {
    cameraBtn.hidden = false;
    cameraBtn.addEventListener("click", () => {
      const cam = el("input", {
        type: "file",
        accept: "image/jpeg,image/png,image/webp",
        capture: "environment",
      });
      cam.addEventListener("change", () => acceptFile(cam.files?.[0] || null, onPreviewUpdate));
      cam.click();
    });
  }
}

export function wireDictation(descField, onTranscript) {
  const btn = $("dictate-desc-btn");
  const label = $("dictate-desc-label");
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!btn || !descField || !Recognition) return;

  btn.hidden = false;
  let activeRec = null;
  let listening = false;

  const stop = () => {
    listening = false;
    if (label) label.textContent = "Dictate";
    btn.setAttribute("aria-pressed", "false");
    if (activeRec) {
      try { activeRec.stop(); } catch { /* Ignore already-stopped recognition. */ }
      activeRec = null;
    }
  };

  btn.addEventListener("click", () => {
    if (listening) {
      stop();
      setStatus("Dictation stopped.", { silentToast: true });
      return;
    }
    const rec = new Recognition();
    rec.lang = "en-US";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    activeRec = rec;
    listening = true;
    if (label) label.textContent = "Stop dictation";
    btn.setAttribute("aria-pressed", "true");
    setStatus("Listening for item description…", { silentToast: true });

    rec.addEventListener("result", (ev) => {
      const spoken = ev.results?.[0]?.[0]?.transcript?.trim();
      if (!spoken) return;
      const sep = descField.value.trim() ? " " : "";
      descField.value = `${descField.value.trimEnd()}${sep}${spoken}`.slice(0, 1500);
      if (onTranscript) onTranscript();
    });
    rec.addEventListener("error", () => stop());
    rec.addEventListener("end", () => stop());
    try {
      rec.start();
    } catch {
      stop();
    }
  });
}
