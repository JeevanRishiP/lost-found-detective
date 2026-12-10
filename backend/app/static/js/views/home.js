/**
 * Home ("Recovery desk") view: hero actions, live API stat tiles, 4-step workflow,
 * and recent activity feed.
 */

import { badge, emptyState } from "../components.js";
import { el, formatTime, icon, makeViewHeader, runBusyAction } from "../dom.js";
import { startGuidedCase } from "../guided-case.js";
import {
  categoryIcon,
  humanItemStatus,
  humanItemType,
  humanNotificationType,
  statusVariant,
} from "../labels.js";
import { countUp, reveal, revealHeading } from "../motion.js";

const AGENT_STEPS = [
  {
    icon: "intake",
    name: "Intake",
    desc: "Redacts emails, phones, and IDs, strips photo GPS data, and indexes key attributes.",
  },
  {
    icon: "matcher",
    name: "Matcher",
    desc: "Finds likely pairs using category, description similarity, distance, and report timing.",
  },
  {
    icon: "verifier",
    name: "Verifier",
    desc: "Asks 3 blind ownership questions from hidden finder notes before revealing a claim.",
  },
  {
    icon: "coordinator",
    name: "Coordinator",
    desc: "Chooses a nearby public safe zone and checks the one-time 6-digit handover PIN.",
  },
];

let countedThisLoad = false;

function buildStatTile(label, value, href, actionText) {
  const valueNode = el("span", { className: "stat-value", text: String(value) });
  const tile = el("a", { className: "stat-tile surface-card", href }, [
    el("span", { className: "stat-label", text: label }),
    valueNode,
    el("span", { className: "stat-foot" }, [
      el("span", { text: actionText }),
      icon("chevron-right", "icon icon-sm"),
    ]),
  ]);
  return { tile, valueNode };
}

function buildRecentActivity(items, notifications) {
  const events = [];

  items.forEach((item) => {
    events.push({
      ts: new Date(item.created_at).getTime() || 0,
      timeText: formatTime(item.created_at),
      iconName: categoryIcon(item.category),
      title: item.title,
      meta: `${humanItemType(item.type)} · ${item.location_label}`,
      statusLabel: humanItemStatus(item.status),
      variant: statusVariant(item.status),
      href: `#items/${item.id}`,
    });
  });

  notifications.forEach((notif) => {
    events.push({
      ts: new Date(notif.created_at).getTime() || 0,
      timeText: formatTime(notif.created_at),
      iconName: "bell",
      title: notif.title,
      meta: humanNotificationType(notif.type),
      statusLabel: notif.read ? "Read" : "New",
      variant: notif.read ? "neutral" : "tint",
      href: notif.item_id ? `#matches/${notif.item_id}` : "#notifications",
    });
  });

  events.sort((a, b) => b.ts - a.ts);
  return events.slice(0, 5);
}

export function renderHomeView(container, { items, matches, notifications }) {
  const reportCta = el("a", { className: "btn btn-primary btn-lg", href: "#report" }, [
    icon("plus", "icon icon-sm"),
    el("span", { text: "New report" }),
  ]);
  const guidedBtn = el("button", {
    id: "start-guided-btn",
    className: "btn btn-secondary btn-lg",
    type: "button",
  }, [
    icon("compass", "icon icon-sm"),
    el("span", { text: "Try a guided case" }),
  ]);

  guidedBtn.addEventListener("click", () =>
    runBusyAction(
      container,
      guidedBtn,
      "Preparing case…",
      "Try a guided case",
      () => startGuidedCase(),
      (err) => err?.name === "ApiError",
    ),
  );

  const { heading, header } = makeViewHeader("heading-home", "Recovery desk", {
    subtitle: "Report an item, review matches, and arrange a safe return.",
    actions: [reportCta, guidedBtn],
  });

  const openReports = items.filter((i) => i.status === "OPEN" || i.status === "MATCHED").length;
  const matchesWaiting = matches.filter((m) => !["RECOVERED", "REJECTED"].includes(m.status)).length;
  const returnedCount = items.filter((i) => i.status === "RECOVERED").length;

  const stat1 = buildStatTile("Open reports", openReports, "#items?status=OPEN", "Review reports");
  const stat2 = buildStatTile("Matches waiting", matchesWaiting, "#matches", "Inspect matches");
  const stat3 = buildStatTile("Returned", returnedCount, "#items?status=RECOVERED", "View recovered");

  const statsGrid = el("section", { className: "stats-grid", "aria-label": "Recovery summary" }, [
    stat1.tile,
    stat2.tile,
    stat3.tile,
  ]);

  if (!countedThisLoad) {
    countedThisLoad = true;
    countUp(stat1.valueNode, openReports);
    countUp(stat2.valueNode, matchesWaiting);
    countUp(stat3.valueNode, returnedCount);
  }

  const stepsList = el(
    "ol",
    { className: "steps-grid" },
    AGENT_STEPS.map((step) =>
      el("li", { className: "agent-step-card surface-card" }, [
        el("span", { className: "agent-step-icon", "aria-hidden": "true" }, [icon(step.icon)]),
        el("h3", { className: "agent-step-name", text: step.name }),
        el("p", { className: "agent-step-copy", text: step.desc }),
      ]),
    ),
  );

  const howSection = el("section", { className: "section-block", "aria-labelledby": "home-how-heading" }, [
    el("div", { className: "section-head-row" }, [
      el("h2", { id: "home-how-heading", text: "How it works" }),
      el("a", { className: "inline-link", href: "#help", text: "Read full guide" }),
    ]),
    stepsList,
  ]);

  const recent = buildRecentActivity(items, notifications);
  const activityBody = recent.length
    ? el(
        "ul",
        { className: "activity-list" },
        recent.map((ev) =>
          el("li", { className: "activity-row surface-card" }, [
            el("div", { className: "activity-main" }, [
              el("span", { className: "activity-icon", "aria-hidden": "true" }, [icon(ev.iconName)]),
              el("div", { className: "activity-copy" }, [
                el("a", { className: "activity-title", href: ev.href, text: ev.title }),
                el("span", { className: "activity-meta", text: `${ev.meta} · ${ev.timeText}` }),
              ]),
            ]),
            badge(ev.statusLabel, ev.variant),
          ]),
        ),
      )
    : emptyState({
        iconName: "brand",
        title: "No activity yet",
        message: "Submit a lost or found item, or start a guided case to see how matching works.",
        ctaText: "New report",
        ctaHref: "#report",
      });

  const activitySection = el(
    "section",
    { className: "section-block", "aria-labelledby": "home-activity-heading" },
    [
      el("div", { className: "section-head-row" }, [
        el("h2", { id: "home-activity-heading", text: "Recent activity" }),
        el("a", { className: "inline-link", href: "#items", text: "All items" }),
      ]),
      activityBody,
    ],
  );

  const stack = el("div", { className: "home-stack" }, [header, statsGrid, howSection, activitySection]);
  container.append(stack);
  revealHeading(heading);
  reveal(stack.querySelectorAll(".stat-tile, .agent-step-card, .activity-row"));
  return heading;
}
