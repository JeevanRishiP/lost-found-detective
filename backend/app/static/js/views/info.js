/**
 * Informational views: Privacy & terms, Help (with secondary Load demo data),
 * Accessibility panel entry, and Not found.
 */

import * as api from "../api.js";
import { el, makeViewHeader, runBusyAction, setStatus } from "../dom.js";
import { startGuidedCase } from "../guided-case.js";
import { openShortcutsDialog } from "../shortcuts.js";

const PRIVACY_SECTIONS = [
  {
    title: "What we collect and why",
    body: "When you submit a report, we collect the item title, description, optional private verification note, optional photo, location label, geocoded coordinates, timestamp, and your chosen user ID. This data is used solely to match lost and found reports, verify ownership, and coordinate physical return. No account, password, or tracking cookie is required.",
  },
  {
    title: "How we protect it",
    body: "Uploaded photos have EXIF and GPS metadata removed and are re-encoded before storage. Email addresses, phone numbers, payment card numbers, Aadhaar numbers, and PAN IDs are redacted automatically before AI processing or storage. Hidden owner details stay off public responses, and handover PINs are stored only as salted HMAC-SHA256 hashes and shown once.",
  },
  {
    title: "Your rights",
    body: "You can delete your item any time from My items, unless an ownership check or scheduled handover is currently active. Deleting an item removes its item record, stored embedding, and sanitized photo, and withdraws pending matches. Your report data remains stored until you delete it.",
  },
  {
    title: "Terms",
    body: "Please report truthfully and do not upload illegal or offensive content. Meet only at the suggested public safe zone when returning an item. Each match allows up to 2 verification attempts, and handover PINs expire after 48 hours.",
  },
];

export function renderNotFoundView(container) {
  const { heading, header } = makeViewHeader("heading-not-found", "Page not found", {
    subtitle: "The page you requested does not exist or may have been moved.",
  });
  container.append(
    header,
    el("div", { className: "row-actions" }, [
      el("a", { className: "btn btn-primary", href: "#home", text: "Go to Recovery desk" }),
      el("a", { className: "btn btn-secondary", href: "#report", text: "Report an item" }),
    ]),
  );
  return heading;
}

export function renderPrivacyView(container) {
  const { heading, header } = makeViewHeader("heading-privacy", "Privacy & terms", {
    subtitle: "Designed around India's DPDP Act principles of purpose limitation, data minimization, and user erasure.",
  });
  const sections = PRIVACY_SECTIONS.map((sec) =>
    el("section", { className: "surface-card privacy-section" }, [
      el("h2", { text: sec.title }),
      el("p", { text: sec.body }),
    ]),
  );
  const backLink = el("a", { className: "btn btn-primary", href: "#report", text: "Report an item" });
  container.append(header, ...sections, el("div", { className: "row-actions" }, [backLink]));
  return heading;
}

export function renderHelpView(container, { refreshUnreadBadge }) {
  const { heading, header } = makeViewHeader("heading-help", "Help & demo tools", {
    subtitle: "Learn how blind ownership verification works or load sample items to test the full flow.",
  });

  const guidedBtn = el("button", { className: "btn btn-primary", type: "button", text: "Try a guided case" });
  guidedBtn.addEventListener("click", () =>
    runBusyAction(container, guidedBtn, "Preparing case…", "Try a guided case", startGuidedCase, (e) => e instanceof api.ApiError),
  );

  const seedBtn = el("button", { id: "help-seed-btn", className: "btn btn-secondary", type: "button", text: "Load demo data" });
  seedBtn.addEventListener("click", () =>
    runBusyAction(
      container,
      seedBtn,
      "Loading demo…",
      "Load demo data",
      async () => {
        const res = await api.seedDemoData();
        setStatus(`${res.message} (${res.matches.length} matches ready.)`);
        refreshUnreadBadge();
      },
      (e) => e instanceof api.ApiError,
    ),
  );

  const demoCard = el("section", { className: "surface-card privacy-section" }, [
    el("h2", { text: "Demo data & guided walkthrough" }),
    el("p", {
      text: "Start the 6-step guided case for a step-by-step tour, or seed the 4 sample items directly for manual testing between demo-claimant and demo-finder.",
    }),
    el("div", { className: "row-actions" }, [guidedBtn, seedBtn]),
  ]);

  const shortcutsBtn = el("button", {
    className: "btn btn-secondary",
    type: "button",
    text: "Keyboard shortcuts (?)",
  });
  shortcutsBtn.addEventListener("click", () => openShortcutsDialog(shortcutsBtn));

  const a11yCard = el("section", { className: "surface-card privacy-section" }, [
    el("h2", { text: "Accessibility options" }),
    el("p", {
      text: "Adjust text size up to 200%, enable high contrast, reduce motion or transparency, or increase reading spacing.",
    }),
    el("div", { className: "row-actions" }, [
      el("a", { className: "btn btn-secondary", href: "#accessibility", text: "Open Accessibility settings" }),
      shortcutsBtn,
    ]),
  ]);

  container.append(header, demoCard, a11yCard);
  return heading;
}
