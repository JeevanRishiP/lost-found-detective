/**
 * My items list (#items) with client-side search, segmented filter, accessible More menu,
 * and in-page delete confirmation.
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

function wireMoreMenu(triggerBtn, menuEl) {
  const items = Array.from(menuEl.querySelectorAll('[role="menuitem"]'));
  const setOpen = (open, focusTarget = null) => {
    menuEl.hidden = !open;
    triggerBtn.setAttribute("aria-expanded", open ? "true" : "false");
    if (focusTarget) focusTarget.focus();
  };

  triggerBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    const nextOpen = menuEl.hidden;
    setOpen(nextOpen, nextOpen ? items[0] : null);
  });

  triggerBtn.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true, e.key === "ArrowUp" ? items[items.length - 1] : items[0]);
    }
  });

  menuEl.addEventListener("keydown", (e) => {
    const idx = items.indexOf(document.activeElement);
    if (e.key === "Escape") {
      e.preventDefault();
      setOpen(false, triggerBtn);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      items[(idx + 1) % items.length]?.focus();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      items[(idx - 1 + items.length) % items.length]?.focus();
    } else if (e.key === "Home") {
      e.preventDefault();
      items[0]?.focus();
    } else if (e.key === "End") {
      e.preventDefault();
      items[items.length - 1]?.focus();
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  });

  const onDocClick = (e) => {
    if (!menuEl.isConnected) {
      document.removeEventListener("click", onDocClick);
      return;
    }
    if (!menuEl.hidden && !menuEl.contains(e.target) && e.target !== triggerBtn) {
      setOpen(false);
    }
  };
  document.addEventListener("click", onDocClick);
}

function buildItemRow(item, userId, onDelete) {
  const thumbNode = item.has_image && item.image_url
    ? el("img", { src: item.image_url, alt: item.alt_text, loading: "lazy" })
    : icon(categoryIcon(item.category), "icon");

  const menuId = `item-menu-${item.id}`;
  const moreBtn = el("button", {
    className: "icon-btn",
    type: "button",
    "aria-haspopup": "menu",
    "aria-expanded": "false",
    "aria-controls": menuId,
    "aria-label": `More actions for ${item.title}`,
  }, [icon("more")]);

  const matchesMenuItem = el("button", { className: "more-menu-item", type: "button", role: "menuitem" }, [
    icon("matches", "icon icon-sm"),
    el("span", { text: "View matches" }),
  ]);
  matchesMenuItem.addEventListener("click", () => {
    window.location.hash = `#matches/${item.id}`;
  });

  const menuItems = [matchesMenuItem];
  let confirmPanel = null;
  if (item.reporter_id === userId && onDelete) {
    const cancelBtn = el("button", { className: "btn btn-secondary btn-sm", type: "button", text: "Cancel" });
    const confirmBtn = el("button", { className: "btn btn-danger btn-sm", type: "button", text: "Confirm delete" });
    confirmPanel = el("div", { className: "confirm-panel", hidden: true }, [
      el("p", { text: `Delete '${item.title}'? This removes the report and photo permanently.` }),
      el("div", { className: "row-actions" }, [cancelBtn, confirmBtn]),
    ]);

    const deleteMenuItem = el("button", { className: "more-menu-item is-danger", type: "button", role: "menuitem" }, [
      icon("trash", "icon icon-sm"),
      el("span", { text: "Delete item" }),
    ]);
    deleteMenuItem.addEventListener("click", () => {
      menuEl.hidden = true;
      moreBtn.setAttribute("aria-expanded", "false");
      confirmPanel.hidden = false;
      cancelBtn.focus();
    });
    cancelBtn.addEventListener("click", () => {
      confirmPanel.hidden = true;
      moreBtn.focus();
    });
    confirmBtn.addEventListener("click", () => onDelete(item, confirmBtn, cancelBtn, confirmPanel, moreBtn));
    menuItems.push(deleteMenuItem);
  }

  const menuEl = el("div", { id: menuId, className: "more-menu-list", role: "menu", hidden: true }, menuItems);
  wireMoreMenu(moreBtn, menuEl);

  const rowKids = [
    el("div", { className: "item-compact-main" }, [
      el("div", { className: "item-compact-left" }, [
        el("span", { className: "item-compact-thumb" }, [thumbNode]),
        el("div", { className: "activity-copy" }, [
          el("a", { className: "activity-title", href: `#items/${item.id}`, text: item.title }),
          el("span", {
            className: "activity-meta",
            text: `${humanItemType(item.type)} · ${humanCategory(item.category)} · ${item.location_label} · ${formatTime(item.event_timestamp)}`,
          }),
        ]),
      ]),
      el("div", { className: "row-actions" }, [
        badge(humanItemStatus(item.status), statusVariant(item.status)),
        el("a", { className: "btn btn-primary btn-sm", href: `#items/${item.id}`, text: "View" }),
        el("div", { className: "more-menu-wrap" }, [moreBtn, menuEl]),
      ]),
    ]),
  ];
  if (confirmPanel) rowKids.push(confirmPanel);
  return el("li", { className: "surface-card item-compact-row" }, rowKids);
}

export function renderItemsView(container, items, userId, onRefresh, onDelete, initialFilter = "") {
  const refreshBtn = el("button", { className: "btn btn-secondary", type: "button" }, [
    icon("refresh", "icon icon-sm"),
    el("span", { text: "Refresh" }),
  ]);
  refreshBtn.addEventListener("click", onRefresh);

  const { heading, header } = makeViewHeader("heading-items", "My items", {
    subtitle: `Reports filed under ${userId}`,
    actions: [el("a", { className: "btn btn-primary", href: "#report", text: "New report" }), refreshBtn],
  });
  container.append(header);

  let activeFilter = ["LOST", "FOUND", "RECOVERED", "OPEN"].includes(initialFilter) ? initialFilter : "ALL";
  let searchTerm = "";

  const searchInput = el("input", {
    id: "items-search",
    type: "search",
    placeholder: "Search by title or location…",
  });
  const searchWrap = el("div", { className: "search-field-wrap" }, [
    el("label", { for: "items-search", className: "sr-only", text: "Search my items by title or location" }),
    icon("search", "icon icon-sm select-leading"),
    searchInput,
  ]);

  const filters = [
    { key: "ALL", label: "All" },
    { key: "LOST", label: "Lost" },
    { key: "FOUND", label: "Found" },
    { key: "RECOVERED", label: "Returned" },
  ];
  const filterBtns = filters.map((f) => {
    const btn = el("button", {
      className: "filter-pill-btn",
      type: "button",
      "aria-pressed": activeFilter === f.key ? "true" : "false",
      text: f.label,
    });
    btn.addEventListener("click", () => {
      activeFilter = f.key;
      filterBtns.forEach((b, i) => b.setAttribute("aria-pressed", filters[i].key === activeFilter ? "true" : "false"));
      updateList();
    });
    return btn;
  });

  const toolbar = el("div", { className: "items-toolbar" }, [
    searchWrap,
    el("div", { className: "filter-pills", role: "group", "aria-label": "Filter items" }, filterBtns),
  ]);

  const listWrap = el("div", { className: "form-stack" });

  function updateList() {
    const q = searchTerm.trim().toLowerCase();
    const visible = items.filter((item) => {
      if (activeFilter === "LOST" && item.type !== "LOST") return false;
      if (activeFilter === "FOUND" && item.type !== "FOUND") return false;
      if (activeFilter === "RECOVERED" && item.status !== "RECOVERED") return false;
      if (activeFilter === "OPEN" && !["OPEN", "MATCHED"].includes(item.status)) return false;
      if (!q) return true;
      return item.title.toLowerCase().includes(q) || item.location_label.toLowerCase().includes(q);
    });

    if (!visible.length) {
      listWrap.replaceChildren(
        emptyState({
          iconName: "items",
          title: items.length ? "No matching items" : "No items reported yet",
          message: items.length
            ? "Try a different search term or filter."
            : "Create a report or try the guided case from the Home desk.",
          ctaText: items.length ? "Clear filters" : "New report",
          ctaHref: items.length ? undefined : "#report",
          onCta: items.length
            ? () => {
                searchTerm = "";
                searchInput.value = "";
                activeFilter = "ALL";
                filterBtns.forEach((b, i) => b.setAttribute("aria-pressed", i === 0 ? "true" : "false"));
                updateList();
              }
            : undefined,
        }),
      );
      return;
    }
    listWrap.replaceChildren(
      el("ul", { className: "list-stack" }, visible.map((item) => buildItemRow(item, userId, onDelete))),
    );
  }

  searchInput.addEventListener("input", () => {
    searchTerm = searchInput.value;
    updateList();
  });

  updateList();
  container.append(toolbar, listWrap);
  return heading;
}
