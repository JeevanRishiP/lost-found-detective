/**
 * Informational views (404 not-found and privacy notice) built with safe DOM APIs.
 */

import { el, makeViewHeader } from "./dom.js";

export function renderNotFoundView(container) {
  const heading = el("h2", { id: "heading-not-found", tabindex: "-1", text: "Page not found" });
  const link = el("a", { className: "btn btn-primary", href: "#report", text: "Go to Report an item" });
  container.append(
    el("div", { className: "view-header" }, [heading]),
    el("p", { text: "The view you requested does not exist." }),
    el("div", { className: "row-actions" }, [link]),
  );
  return heading;
}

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

export function renderPrivacyView(container) {
  const { heading, header } = makeViewHeader("heading-privacy", "Privacy & terms");
  const intro = el("p", {
    text: "Designed around India's DPDP Act principles of purpose limitation, data minimization, and user erasure.",
  });
  const sections = PRIVACY_SECTIONS.map((sec) =>
    el("section", { className: "privacy-section" }, [
      el("h3", { text: sec.title }),
      el("p", { text: sec.body }),
    ]),
  );
  const backLink = el("a", { className: "btn btn-primary", href: "#report", text: "Go to Report an item" });
  container.append(header, intro, ...sections, el("div", { className: "row-actions" }, [backLink]));
  return heading;
}
