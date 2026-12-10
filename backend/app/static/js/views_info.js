/**
 * Informational views (404 not-found and privacy notice) built with safe DOM APIs.
 */

import { el } from "./dom.js";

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
