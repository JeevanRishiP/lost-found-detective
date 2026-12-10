/**
 * Global keyboard shortcuts (Alt/Option combos + '?' help sheet) with WCAG 2.1.4 disable toggle.
 */

import { getEffectivePrefs, setPref } from "./a11y-prefs.js";
import { $, el, icon, setStatus } from "./dom.js";

export const SHORTCUT_LIST = [
  { keys: "Alt + H", action: "Go to Home (Recovery desk)", hash: "#home", code: "KeyH" },
  { keys: "Alt + N", action: "New report", hash: "#report", code: "KeyN" },
  { keys: "Alt + I", action: "Go to My items", hash: "#items", code: "KeyI" },
  { keys: "Alt + M", action: "Go to Matches", hash: "#matches", code: "KeyM" },
  { keys: "Alt + A", action: "Go to Notifications", hash: "#notifications", code: "KeyA" },
  { keys: "Alt + S", action: "Open Accessibility settings", hash: "#accessibility", code: "KeyS" },
  { keys: "? or Alt + /", action: "Open this shortcuts list", hash: null, code: "Slash" },
];

function isTypingTarget(target) {
  if (!target) return false;
  const tag = (target.tagName || "").toUpperCase();
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
}

export function openShortcutsDialog(triggerBtn = null) {
  const dialog = $("shortcuts-dialog");
  const content = $("shortcuts-dialog-content");
  if (!dialog || !content) return;

  const returnEl = triggerBtn || document.activeElement;
  const closeBtn = el("button", { className: "icon-btn", type: "button", "aria-label": "Close keyboard shortcuts" }, [
    icon("close"),
  ]);

  const closeDialog = () => {
    if (dialog.open) dialog.close();
    if (returnEl && typeof returnEl.focus === "function" && returnEl.isConnected) {
      returnEl.focus();
    }
  };
  closeBtn.addEventListener("click", closeDialog);

  const eff = getEffectivePrefs();
  const toggleBtn = el("button", {
    className: "btn btn-secondary btn-sm",
    type: "button",
    text: eff.shortcutsEnabled ? "Disable all shortcuts" : "Enable keyboard shortcuts",
  });
  toggleBtn.addEventListener("click", () => {
    const next = !getEffectivePrefs().shortcutsEnabled;
    setPref("shortcutsEnabled", next);
    toggleBtn.textContent = next ? "Disable all shortcuts" : "Enable keyboard shortcuts";
    setStatus(next ? "Keyboard shortcuts enabled." : "Keyboard shortcuts turned off.");
  });

  const rows = SHORTCUT_LIST.map((item) =>
    el("li", { className: "shortcut-row" }, [
      el("span", { text: item.action }),
      el("kbd", { text: item.keys }),
    ]),
  );

  content.replaceChildren(
    el("div", { className: "sheet-header" }, [
      el("h2", { id: "shortcuts-dialog-title", className: "sheet-title", text: "Keyboard shortcuts" }),
      closeBtn,
    ]),
    el("div", { className: "sheet-body form-stack" }, [
      el("p", {
        className: "field-help",
        text: "Navigation shortcuts use Alt (or Option on macOS) so single letters never conflict while typing.",
      }),
      el("ul", { className: "shortcuts-list" }, rows),
      el("div", { className: "row-actions" }, [
        toggleBtn,
        el("a", {
          className: "inline-link",
          href: "#accessibility",
          text: "Accessibility settings",
          onclick: undefined,
        }),
      ]),
    ]),
  );

  content.querySelector('a[href="#accessibility"]')?.addEventListener("click", closeDialog);
  dialog.oncancel = (e) => {
    e.preventDefault();
    closeDialog();
  };
  dialog.onclick = (e) => {
    if (e.target === dialog) closeDialog();
  };

  dialog.showModal();
  closeBtn.focus();
}

export function initShortcuts() {
  document.addEventListener("keydown", (e) => {
    const prefs = getEffectivePrefs();
    if (!prefs.shortcutsEnabled) return;
    if (document.querySelector("dialog[open]")) return;

    if (e.key === "?" && !e.ctrlKey && !e.metaKey && !e.altKey && !isTypingTarget(e.target)) {
      e.preventDefault();
      openShortcutsDialog();
      return;
    }

    if (e.altKey && !e.ctrlKey && !e.metaKey) {
      const match = SHORTCUT_LIST.find((s) => s.code === e.code);
      if (!match) return;
      e.preventDefault();
      if (match.hash) {
        window.location.hash = match.hash;
      } else {
        openShortcutsDialog();
      }
    }
  });
}
