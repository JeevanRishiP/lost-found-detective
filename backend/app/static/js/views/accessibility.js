/**
 * Accessibility settings panel (#accessibility) implementing WCAG 2.2 AA controls
 * persisted in localStorage and a concise WCAG 2.2 AA accessibility statement.
 */

import { getEffectivePrefs, resetPrefs, setPref } from "../a11y-prefs.js";
import { el, icon, makeViewHeader, setStatus } from "../dom.js";
import { openShortcutsDialog } from "../shortcuts.js";

function makeRadioGroup(legendText, name, options, currentVal, onChange) {
  const radios = options.map((opt) => {
    const input = el("input", {
      id: `a11y-${name}-${opt.value}`,
      type: "radio",
      name,
      value: opt.value,
      checked: String(currentVal) === String(opt.value),
    });
    input.addEventListener("change", () => {
      if (input.checked) onChange(opt.value);
    });
    return el("label", { className: "pill-radio", for: input.id }, [
      input,
      el("span", { text: opt.label }),
    ]);
  });

  return el("fieldset", { className: "a11y-fieldset" }, [
    el("legend", { text: legendText }),
    el("div", { className: "pill-radio-group" }, radios),
  ]);
}

function makeSwitchRow(id, title, desc, checked, onChange) {
  const input = el("input", {
    id,
    type: "checkbox",
    role: "switch",
    checked,
  });
  input.addEventListener("change", () => onChange(input.checked));
  return el("label", { className: "switch-row", for: id }, [
    el("span", { className: "switch-copy" }, [
      el("span", { className: "switch-title", text: title }),
      el("span", { className: "field-help", text: desc }),
    ]),
    el("span", { className: "switch-control" }, [
      input,
      el("span", { className: "switch-track", "aria-hidden": "true" }),
    ]),
  ]);
}

function triStateValue(val) {
  if (val === true) return "on";
  if (val === false) return "off";
  return "system";
}

function parseTriState(val) {
  if (val === "on") return true;
  if (val === "off") return false;
  return null;
}

export function renderAccessibilityView(container) {
  const prefs = getEffectivePrefs();

  const resetBtn = el("button", { className: "btn btn-secondary", type: "button", text: "Reset to defaults" });
  resetBtn.addEventListener("click", () => {
    resetPrefs();
    setStatus("Accessibility preferences reset to system defaults.");
    container.replaceChildren();
    renderAccessibilityView(container);
    container.querySelector("h1")?.focus();
  });

  const { heading, header } = makeViewHeader("heading-accessibility", "Accessibility", {
    subtitle: "Customize text size, contrast, motion, transparency, reading spacing, and shortcuts. Saved automatically.",
    actions: resetBtn,
  });

  const textCard = el("section", { className: "surface-card a11y-card", "aria-labelledby": "a11y-sec-display" }, [
    el("h2", { id: "a11y-sec-display", text: "Text & Display" }),
    makeRadioGroup(
      "Text size",
      "text_size",
      [
        { value: "100", label: "100%" },
        { value: "125", label: "125%" },
        { value: "150", label: "150%" },
        { value: "200", label: "200%" },
      ],
      prefs.textSize,
      (val) => {
        setPref("textSize", val);
        setStatus(`Text size set to ${val}%.`);
      },
    ),
    makeSwitchRow(
      "a11y-high-contrast",
      "High contrast",
      "Increases contrast to 7:1+, strengthens borders to 2 px, and turns off glass transparency.",
      prefs.highContrast,
      (checked) => {
        setPref("highContrast", checked);
        setStatus(checked ? "High contrast enabled." : "High contrast disabled.");
      },
    ),
    makeSwitchRow(
      "a11y-underline-links",
      "Underline all links",
      "Keeps navigation, card, and inline links visibly underlined at all times.",
      prefs.underlineLinks,
      (checked) => {
        setPref("underlineLinks", checked);
        setStatus(checked ? "Link underlines enabled." : "Link underlines reset.");
      },
    ),
  ]);

  const motionCard = el("section", { className: "surface-card a11y-card", "aria-labelledby": "a11y-sec-motion" }, [
    el("h2", { id: "a11y-sec-motion", text: "Motion, Transparency & Reading" }),
    makeRadioGroup(
      "Reduce motion",
      "reduce_motion",
      [
        { value: "system", label: "System" },
        { value: "on", label: "On" },
        { value: "off", label: "Off" },
      ],
      triStateValue(prefs.reduceMotion),
      (val) => {
        setPref("reduceMotion", parseTriState(val));
        setStatus(`Reduce motion set to ${val}.`);
      },
    ),
    makeRadioGroup(
      "Reduce transparency",
      "reduce_transparency",
      [
        { value: "system", label: "System" },
        { value: "on", label: "On" },
        { value: "off", label: "Off" },
      ],
      triStateValue(prefs.reduceTransparency),
      (val) => {
        setPref("reduceTransparency", parseTriState(val));
        setStatus(`Reduce transparency set to ${val}.`);
      },
    ),
    makeSwitchRow(
      "a11y-readable-spacing",
      "Readable spacing",
      "Expands line height (1.8), letter spacing (0.05em), word spacing (0.12em), and paragraph gaps.",
      prefs.readableSpacing,
      (checked) => {
        setPref("readableSpacing", checked);
        setStatus(checked ? "Readable spacing enabled." : "Standard spacing restored.");
      },
    ),
  ]);

  const shortcutsBtn = el("button", {
    className: "btn btn-secondary btn-sm",
    type: "button",
  }, [
    icon("keyboard", "icon icon-sm"),
    el("span", { text: "View keyboard shortcuts (?)" }),
  ]);
  shortcutsBtn.addEventListener("click", () => openShortcutsDialog(shortcutsBtn));

  const keyboardCard = el("section", { className: "surface-card a11y-card", "aria-labelledby": "a11y-sec-kbd" }, [
    el("h2", { id: "a11y-sec-kbd", text: "Keyboard Navigation" }),
    makeSwitchRow(
      "a11y-shortcuts",
      "Keyboard shortcuts",
      "Allow Alt/Option + letter navigation shortcuts and '?' help dialog (WCAG 2.1.4).",
      prefs.shortcutsEnabled,
      (checked) => {
        setPref("shortcutsEnabled", checked);
        setStatus(checked ? "Keyboard shortcuts enabled." : "Keyboard shortcuts disabled.");
      },
    ),
    el("div", { className: "row-actions" }, [shortcutsBtn]),
  ]);

  const statementCard = el("section", { className: "surface-card a11y-card", "aria-labelledby": "a11y-sec-stmt" }, [
    el("h2", { id: "a11y-sec-stmt", text: "Accessibility Statement" }),
    el("p", {
      text: "Standard targeted: WCAG 2.2 Level AA (aligned with EN 301 549 web clauses and India's GIGW 3.0 guidelines).",
    }),
    el("p", {
      text: "Available features: full keyboard navigation, screen-reader live regions, focus restoration on sheets and menus, OS & manual theme/contrast/motion/transparency controls, 200% reflowable text scaling, readable text spacing, and optional Web Speech dictation.",
    }),
    el("p", {
      text: "Known limitations: Voice dictation requires browser SpeechRecognition support, and safe-zone map links open an external Google Maps tab.",
    }),
    el("a", {
      className: "inline-link",
      href: "https://github.com/JeevanRishiP/lost-found-detective/issues",
      target: "_blank",
      rel: "noopener",
      text: "Report an accessibility problem on GitHub (opens in new tab)",
    }),
  ]);

  container.append(
    header,
    el("div", { className: "a11y-grid" }, [textCard, motionCard, keyboardCard]),
    statementCard,
  );
  return heading;
}
