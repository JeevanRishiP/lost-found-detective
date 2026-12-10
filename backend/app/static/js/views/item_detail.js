/**
 * Item detail + candidate matches view (#items/{id}).
 */

import { badge, emptyState } from "../components.js";
import { el, formatTime, icon, makeViewHeader } from "../dom.js";
import {
  categoryIcon,
  humanCategory,
  humanItemStatus,
  humanItemType,
  statusVariant,
} from "../labels.js";
import { renderMatchRow } from "./matches.js";

export function renderItemDetailView(container, item, matches, userId, { itemMap = new Map(), onRefresh } = {}) {
  const { heading, header } = makeViewHeader("heading-item-detail", item.title, {
    subtitle: `${humanItemType(item.type)} · ${humanCategory(item.category)} · ${item.location_label}`,
    actions: el("a", { className: "btn btn-secondary", href: "#items", text: "Back to My items" }),
  });

  const stageOrder = ["OPEN", "MATCHED", "VERIFIED", "RECOVERED"];
  const activeIdx = Math.max(0, stageOrder.indexOf(item.status));
  const stageLabels = ["Indexed", "Matched", "Verified", "Returned"];
  const timeline = el(
    "ol",
    { className: "progress-steps", "aria-label": "Item status timeline" },
    stageLabels.map((label, idx) => {
      const attrs = { className: "progress-step", text: label };
      if (idx < activeIdx || (item.status === "RECOVERED" && idx === 3)) attrs["data-state"] = "done";
      if (idx === activeIdx) attrs["aria-current"] = "step";
      return el("li", attrs);
    }),
  );

  const mediaNode = item.has_image && item.image_url
    ? el("img", { src: item.image_url, alt: item.alt_text })
    : icon(categoryIcon(item.category), "icon icon-lg");

  const metaBadges = [badge(humanItemStatus(item.status), statusVariant(item.status))];
  if (item.pii_redacted_count > 0) {
    metaBadges.push(
      badge(`Privacy: ${item.pii_redacted_count} detail${item.pii_redacted_count === 1 ? "" : "s"} hidden`, "tint"),
    );
  }

  const card = el("section", { className: "surface-card item-detail-card", "aria-label": "Item details" }, [
    el("div", { className: "item-detail-media" }, [mediaNode]),
    el("div", { className: "item-detail-body" }, [
      el("div", { className: "row-actions" }, metaBadges),
      el("p", { text: item.public_summary }),
      el("p", { className: "mono-meta", text: `${item.location_label} · ${formatTime(item.event_timestamp)}` }),
    ]),
  ]);

  const matchHeading = el("h2", { text: `Possible matches (${matches.length})` });
  const matchBlock = matches.length
    ? el("ul", { className: "list-stack" }, matches.map((m) => renderMatchRow(m, userId, { itemMap, onRefresh })))
    : emptyState({
        iconName: "matches",
        title: "No matches above threshold yet",
        message: "We will notify you automatically when a matching opposite report is indexed.",
        ctaText: "Back to Recovery desk",
        ctaHref: "#home",
      });

  container.append(header, timeline, card, matchHeading, matchBlock);
  return heading;
}
