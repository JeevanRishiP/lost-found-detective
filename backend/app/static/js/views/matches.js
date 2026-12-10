/**
 * Match views: Lost/Found side-by-side cards with thumbnails, yellow confidence pill + <meter>,
 * evidence chips, human rationale + server disclosure, and verify sheet trigger.
 */

import { badge, emptyState } from "../components.js";
import { el, formatTime, icon, makeViewHeader } from "../dom.js";
import {
  buildHumanRationale,
  buildMatchEvidence,
  categoryIcon,
  humanMatchStatus,
  statusVariant,
} from "../labels.js";
import { animateCards } from "../motion.js";
import { openVerifySheet } from "./verify.js";

function renderSidePanel(roleLabel, itemId, fallbackTitle, itemData) {
  const thumb = itemData?.has_image && itemData?.image_url
    ? el("img", { src: itemData.image_url, alt: itemData.alt_text || fallbackTitle, loading: "lazy" })
    : icon(categoryIcon(itemData?.category), "icon");

  const metaText = itemData
    ? `${itemData.location_label} · ${formatTime(itemData.event_timestamp)}`
    : "Report details";

  return el("div", { className: "match-side" }, [
    el("span", { className: "match-thumb" }, [thumb]),
    el("div", { className: "match-side-copy" }, [
      el("span", { className: "match-side-role", text: roleLabel }),
      el("a", { className: "match-side-title", href: `#items/${itemId}`, text: itemData?.title || fallbackTitle }),
      el("span", { className: "match-side-meta", text: metaText }),
    ]),
  ]);
}

export function renderMatchRow(match, userId, { itemMap = new Map(), onRefresh } = {}) {
  const lostItem = itemMap.get(match.lost_item_id) || null;
  const foundItem = itemMap.get(match.found_item_id) || null;
  const pct = Math.round((match.scores?.total || 0) * 100);

  const meter = el("meter", {
    className: "score-meter",
    min: "0",
    max: "1",
    low: "0.5",
    high: "0.7",
    optimum: "0.9",
    value: String(match.scores?.total ?? 0),
    "aria-label": match.aria_summary,
  });

  const actions = [
    el("a", { className: "btn btn-secondary btn-sm", href: `#trace/${match.id}`, text: "Agent trace" }),
  ];

  if (userId === match.lost_reporter_id && ["PENDING", "VERIFYING"].includes(match.status)) {
    const verifyBtn = el("button", { className: "btn btn-primary btn-sm", type: "button", text: "Prove it's mine" });
    verifyBtn.addEventListener("click", () => openVerifySheet(match.id, userId, verifyBtn, { onRefresh }));
    actions.unshift(verifyBtn);
  } else if (userId === match.found_reporter_id && match.status === "HANDOVER_SCHEDULED") {
    actions.unshift(
      el("a", { className: "btn btn-primary btn-sm", href: `#handover/${match.id}`, text: "Confirm handover" }),
    );
  }

  const chips = buildMatchEvidence(match.scores, lostItem, foundItem).map((c) =>
    el("span", { className: "evidence-chip" }, [
      icon(c.icon, "icon icon-sm"),
      el("span", { text: c.label }),
    ]),
  );

  const scorePctBreakdown = match.scores
    ? `Details ${Math.round(match.scores.attributes * 100)}% · Description ${Math.round(match.scores.semantic * 100)}% · Distance ${Math.round(match.scores.geo * 100)}% · Time ${Math.round(match.scores.time * 100)}%`
    : "";

  const disclosure = el("details", { className: "rationale-disclosure" }, [
    el("summary", { text: "Why this match?" }),
    el("p", { text: match.rationale }),
    scorePctBreakdown ? el("p", { className: "mono-meta", text: scorePctBreakdown }) : null,
  ]);

  return el("li", { className: "match-card", "aria-label": match.aria_summary }, [
    el("div", { className: "match-comparison" }, [
      renderSidePanel("Lost", match.lost_item_id, match.lost_title, lostItem),
      el("div", { className: "match-score-center" }, [
        el("span", { className: "score-pill-lg", text: `${pct}%` }),
        meter,
        badge(humanMatchStatus(match.status), statusVariant(match.status)),
      ]),
      renderSidePanel("Found", match.found_item_id, match.found_title, foundItem),
    ]),
    el("div", { className: "evidence-chips" }, chips),
    el("p", { className: "match-rationale-human", text: buildHumanRationale(match, lostItem, foundItem) }),
    disclosure,
    el("div", { className: "row-actions" }, actions),
  ]);
}

export function renderMatchesView(container, item, matches, userId, opts = {}) {
  const backLink = el("a", { className: "btn btn-secondary", href: `#items/${item.id}`, text: "Back to item" });
  const { heading, header } = makeViewHeader("heading-matches", `Matches for ${item.title}`, {
    subtitle: `${item.location_label} · ${matches.length} candidate${matches.length === 1 ? "" : "s"}`,
    actions: backLink,
  });
  container.append(header);
  if (!matches.length) {
    container.append(
      emptyState({
        iconName: "matches",
        title: "No matches yet",
        message: "MatcherAgent will alert you as soon as a matching report appears nearby.",
        ctaText: "Go to My items",
        ctaHref: "#items",
      }),
    );
    return heading;
  }
  const list = el("ul", { className: "list-stack" }, matches.map((m) => renderMatchRow(m, userId, opts)));
  container.append(list);
  animateCards(list.querySelectorAll(".match-card"));
  return heading;
}

export function renderMatchesHubView(container, matches, userId, opts = {}) {
  const { heading, header } = makeViewHeader("heading-matches-hub", "Matches", {
    subtitle: "Active candidate matches linked to your lost and found reports.",
    actions: el("a", { className: "btn btn-primary", href: "#report", text: "New report" }),
  });
  container.append(header);
  if (!matches.length) {
    container.append(
      emptyState({
        iconName: "matches",
        title: "No matches waiting",
        message: "Submit an item report or try the guided case on Home to explore matching.",
        ctaText: "Go to Home",
        ctaHref: "#home",
      }),
    );
    return heading;
  }
  const list = el("ul", { className: "list-stack" }, matches.map((m) => renderMatchRow(m, userId, opts)));
  container.append(list);
  animateCards(list.querySelectorAll(".match-card"));
  return heading;
}
