/**
 * Hash router for Clear Glass SPA views: #home (default), #report, #items, #items/{id},
 * #matches, #matches/{id}, #verify/{id}, #handover/{id}, #trace/{id},
 * #notifications, #accessibility, #privacy, #help.
 */

import * as api from "./api.js";
import { skeletonList } from "./components.js";
import * as dom from "./dom.js";
import { advanceGuidedToStep, renderCoachCard } from "./guided-case.js";
import { transitionView } from "./motion.js";
import { getUserId, updateNavCurrent, updateTopbarContext } from "./shell.js";
import { renderAccessibilityView } from "./views/accessibility.js";
import { renderHandoverSuccess, renderHandoverView } from "./views/handover.js";
import { renderHomeView } from "./views/home.js";
import { renderHelpView, renderNotFoundView, renderPrivacyView } from "./views/info.js";
import { renderItemDetailView } from "./views/item_detail.js";
import { renderItemsView } from "./views/items.js";
import { renderMatchesHubView, renderMatchesView } from "./views/matches.js";
import { renderNotificationsView } from "./views/notifications.js";
import { renderTraceView } from "./views/trace.js";
import { renderVerifyView } from "./views/verify.js";

const { $, clearAlert, el, setStatus, showAlert, runBusyAction } = dom;
const isApiError = (err) => err instanceof api.ApiError;

let lastCreatedResult = null;
let activeNavToken = 0;

export function stashCreatedResult(res) {
  lastCreatedResult = res;
}

function parseHash() {
  const raw = (window.location.hash || "#home").slice(1);
  const [pathPart, queryPart] = raw.split("?");
  const segments = (pathPart || "home").split("/").filter(Boolean);
  return {
    route: segments[0] || "home",
    param: segments[1] || "",
    query: new URLSearchParams(queryPart || ""),
  };
}

export async function navigate(focusHeading = true, refreshUnreadBadge = () => {}) {
  const myToken = ++activeNavToken;
  clearAlert();
  const { route, param, query } = parseHash();
  if (route === "main") {
    $("main")?.focus();
    return;
  }

  const userId = getUserId();
  const viewReport = $("view-report");
  const viewDyn = $("view-dynamic");
  const refreshCurrent = () => {
    refreshUnreadBadge();
    navigate(false, refreshUnreadBadge);
  };

  if (route === "report") {
    await transitionView(() => {
      viewDyn.hidden = true;
      viewDyn.replaceChildren();
      viewReport.hidden = false;
      updateNavCurrent("report");
      updateTopbarContext("Report an item", "Report an item");
      document.title = "Report an item — Lost & Found Detective";
      renderCoachCard();
      return focusHeading ? $("heading-report") : null;
    });
    return;
  }

  viewReport.hidden = true;
  viewDyn.hidden = false;
  viewDyn.setAttribute("aria-busy", "true");
  viewDyn.replaceChildren(skeletonList(3));
  updateNavCurrent(route);

  try {
    let buildView = null;
    if (route === "home" || !route) {
      document.title = "Recovery desk — Lost & Found Detective";
      updateTopbarContext("Home", "Recovery desk");
      const [matchSummary, notifData] = await Promise.all([
        api.listMatchesForUser(userId),
        api.listNotifications(userId),
      ]);
      buildView = () =>
        renderHomeView(viewDyn, {
          items: matchSummary.items,
          matches: matchSummary.matches,
          notifications: notifData.notifications,
        });
    } else if (route === "items" && param) {
      document.title = "Item details — Lost & Found Detective";
      updateTopbarContext("My items / Detail", "Item details");
      let item;
      let matches;
      if (lastCreatedResult && lastCreatedResult.item?.id === param) {
        item = lastCreatedResult.item;
        matches = lastCreatedResult.matches || [];
        lastCreatedResult = null;
      } else {
        [item, matches] = await Promise.all([api.getItem(param), api.getItemMatches(param)]);
      }
      const itemMap = await api.hydrateMatches(matches);
      itemMap.set(item.id, item);
      buildView = () =>
        renderItemDetailView(viewDyn, item, matches, userId, { itemMap, onRefresh: refreshCurrent });
    } else if (route === "items") {
      document.title = "My items — Lost & Found Detective";
      updateTopbarContext("My items", "My items");
      const items = await api.listMyItems(userId);
      const statusFilter = query.get("status") || "";
      buildView = () =>
        renderItemsView(
          viewDyn,
          items,
          userId,
          async () => {
            await api.listMyItems(userId, true);
            navigate(true, refreshUnreadBadge);
          },
          async (item, confirmBtn, cancelBtn, confirmPanel, deleteTrigger) => {
            clearAlert();
            confirmBtn.disabled = true;
            cancelBtn.disabled = true;
            confirmBtn.textContent = "Deleting…";
            try {
              await api.deleteItem(item.id, userId);
              setStatus(`Deleted '${item.title}'.`);
              refreshUnreadBadge();
              await navigate(true, refreshUnreadBadge);
            } catch (err) {
              showAlert(err, isApiError);
              confirmBtn.disabled = false;
              cancelBtn.disabled = false;
              confirmBtn.textContent = "Confirm delete";
              confirmPanel.hidden = true;
              deleteTrigger.focus();
            }
          },
          statusFilter,
        );
    } else if (route === "matches" && param) {
      document.title = "Matches — Lost & Found Detective";
      updateTopbarContext("Matches", "Matches");
      const [item, matches] = await Promise.all([api.getItem(param), api.getItemMatches(param)]);
      const itemMap = await api.hydrateMatches(matches);
      itemMap.set(item.id, item);
      advanceGuidedToStep(2);
      buildView = () =>
        renderMatchesView(viewDyn, item, matches, userId, { itemMap, onRefresh: refreshCurrent });
    } else if (route === "matches") {
      document.title = "Matches — Lost & Found Detective";
      updateTopbarContext("Matches", "Matches");
      const { matches } = await api.listMatchesForUser(userId);
      const itemMap = await api.hydrateMatches(matches);
      buildView = () =>
        renderMatchesHubView(viewDyn, matches, userId, { itemMap, onRefresh: refreshCurrent });
    } else if (route === "verify" && param) {
      document.title = "Prove ownership — Lost & Found Detective";
      updateTopbarContext("Matches / Verify", "Prove ownership");
      const session = await api.startVerification(param, userId);
      advanceGuidedToStep(3);
      buildView = () => renderVerifyView(viewDyn, session, param, userId, { onRefresh: refreshUnreadBadge });
    } else if (route === "handover" && param) {
      document.title = "Confirm handover — Lost & Found Detective";
      updateTopbarContext("Matches / Handover", "Confirm handover");
      advanceGuidedToStep(5);
      buildView = () =>
        renderHandoverView(viewDyn, (pin, btn, resultWrap) =>
          runBusyAction(
            viewDyn,
            btn,
            "Confirming…",
            "Confirm handover",
            async () => {
              const confirmed = await api.confirmHandover(param, userId, pin);
              renderHandoverSuccess(resultWrap, confirmed, param);
              setStatus("Handover confirmed and item marked recovered.");
              refreshUnreadBadge();
            },
            isApiError,
          ),
        );
    } else if (route === "notifications") {
      document.title = "Notifications — Lost & Found Detective";
      updateTopbarContext("Notifications", "Notifications");
      const data = await api.listNotifications(userId);
      buildView = () =>
        renderNotificationsView(
          viewDyn,
          data.notifications,
          userId,
          async (notifId) => {
            await api.markNotificationRead(notifId, userId);
            refreshUnreadBadge();
            navigate(true, refreshUnreadBadge);
          },
          async (unreadList, btn) => {
            await runBusyAction(
              viewDyn,
              btn,
              "Marking read…",
              "Mark all as read",
              async () => {
                await Promise.all(unreadList.map((n) => api.markNotificationRead(n.id, userId)));
                setStatus("All notifications marked as read.");
                refreshUnreadBadge();
                navigate(true, refreshUnreadBadge);
              },
              isApiError,
            );
          },
        );
    } else if (route === "trace" && param) {
      document.title = "Agent trace — Lost & Found Detective";
      updateTopbarContext("Matches / Agent trace", "Agent trace");
      const trace = await api.getMatchTrace(param);
      advanceGuidedToStep(6);
      buildView = () => renderTraceView(viewDyn, trace);
    } else if (route === "accessibility") {
      document.title = "Accessibility — Lost & Found Detective";
      updateTopbarContext("Accessibility", "Accessibility");
      buildView = () => renderAccessibilityView(viewDyn);
    } else if (route === "privacy") {
      document.title = "Privacy & terms — Lost & Found Detective";
      updateTopbarContext("Privacy & terms", "Privacy & terms");
      buildView = () => renderPrivacyView(viewDyn);
    } else if (route === "help") {
      document.title = "Help — Lost & Found Detective";
      updateTopbarContext("Help", "Help & demo tools");
      buildView = () => renderHelpView(viewDyn, { refreshUnreadBadge });
    } else {
      document.title = "Page not found — Lost & Found Detective";
      updateTopbarContext("Not found", "Page not found");
      buildView = () => renderNotFoundView(viewDyn);
    }

    if (myToken !== activeNavToken) return;
    await transitionView(() => {
      if (myToken !== activeNavToken) return null;
      viewDyn.replaceChildren();
      const heading = buildView();
      renderCoachCard();
      return focusHeading ? heading : null;
    });
  } catch (err) {
    if (myToken !== activeNavToken) return;
    viewDyn.replaceChildren(
      el("h1", { id: "heading-error", className: "page-title", tabindex: "-1", text: "Unable to load view" }),
    );
    showAlert(err, isApiError, () => navigate(true, refreshUnreadBadge));
    $("heading-error")?.focus();
  } finally {
    if (myToken === activeNavToken) viewDyn.removeAttribute("aria-busy");
  }
}
