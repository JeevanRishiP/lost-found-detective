/**
 * Notifications view (#notifications): Today / Earlier groups, unread dot + New label,
 * compact icon Mark as read button, and Mark all as read action.
 */

import { badge, emptyState } from "../components.js";
import { el, formatTime, icon, makeViewHeader } from "../dom.js";
import { humanNotificationType, humanizeNotificationMessage, statusVariant } from "../labels.js";

function isSameCalendarDay(iso, refDate) {
  const d = new Date(iso);
  return (
    d.getFullYear() === refDate.getFullYear() &&
    d.getMonth() === refDate.getMonth() &&
    d.getDate() === refDate.getDate()
  );
}

function renderNotificationRow(n, onMarkRead) {
  const links = [];
  if (n.item_id) {
    links.push(el("a", { className: "inline-link", href: `#matches/${n.item_id}`, text: "View matches" }));
  }
  if (n.match_id) {
    links.push(el("a", { className: "inline-link", href: `#trace/${n.match_id}`, text: "Agent trace" }));
  }

  const titleLineKids = [];
  if (!n.read) {
    titleLineKids.push(el("span", { className: "notif-unread-dot", "aria-hidden": "true" }));
  }
  titleLineKids.push(el("h3", { className: "row-title", text: n.title }));
  if (!n.read) {
    titleLineKids.push(badge("New", statusVariant(n.type)));
  }

  const rowKids = [
    el("div", { className: "notif-row-main" }, [
      el("div", { className: "notif-title-line" }, titleLineKids),
      el("p", { text: humanizeNotificationMessage(n.message) }),
      el("p", {
        className: "mono-meta",
        text: `${humanNotificationType(n.type)} · ${formatTime(n.created_at)}`,
      }),
      links.length ? el("div", { className: "row-actions" }, links) : null,
    ]),
  ];

  if (!n.read) {
    const readBtn = el(
      "button",
      {
        className: "icon-btn notif-mark-btn",
        type: "button",
        "aria-label": `Mark '${n.title}' as read`,
        title: "Mark as read",
      },
      [icon("check", "icon icon-sm")],
    );
    readBtn.addEventListener("click", () => onMarkRead(n.id));
    rowKids.push(readBtn);
  }

  return el("li", { className: n.read ? "surface-card notif-row" : "surface-card notif-row is-unread" }, rowKids);
}

export function renderNotificationsView(container, notifications, userId, onMarkRead, onMarkAllRead) {
  const unread = notifications.filter((n) => !n.read);
  let headerAction = null;
  if (unread.length && onMarkAllRead) {
    const markAllBtn = el("button", { className: "btn btn-secondary", type: "button", text: "Mark all as read" });
    markAllBtn.addEventListener("click", () => onMarkAllRead(unread, markAllBtn));
    headerAction = markAllBtn;
  }

  const { heading, header } = makeViewHeader("heading-notifications", "Notifications", {
    subtitle: `Alerts for ${userId}`,
    actions: headerAction,
  });
  container.append(header);

  if (!notifications.length) {
    container.append(
      emptyState({
        iconName: "bell",
        title: "All caught up",
        message: `No notifications for ${userId} yet.`,
        ctaText: "Go to Recovery desk",
        ctaHref: "#home",
      }),
    );
    return heading;
  }

  const now = new Date();
  const todayList = notifications.filter((n) => isSameCalendarDay(n.created_at, now));
  const earlierList = notifications.filter((n) => !isSameCalendarDay(n.created_at, now));

  const renderGroup = (label, list) => {
    if (!list.length) return null;
    return el("section", { className: "notif-group", "aria-label": `${label} notifications` }, [
      el("h2", { className: "notif-group-heading", text: label }),
      el("ul", { className: "list-stack" }, list.map((n) => renderNotificationRow(n, onMarkRead))),
    ]);
  };

  const groups = [renderGroup("Today", todayList), renderGroup("Earlier", earlierList)].filter(Boolean);
  container.append(...groups);
  return heading;
}
