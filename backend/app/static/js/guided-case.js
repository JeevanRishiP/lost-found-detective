/**
 * 6-step Guided Case walkthrough state and inline dismissible coach card.
 * Walks through: Report -> Matches -> Prove it's mine -> PIN -> Handover -> Agent trace.
 */

import * as api from "./api.js";
import * as dom from "./dom.js";
import { applyUserId } from "./shell.js";

const { $, el, setStatus } = dom;
const SESSION_KEY = "lfd_guided_case_v2";

let state = loadState();

function loadState() {
  try {
    const raw = window.sessionStorage.getItem(SESSION_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

function saveState() {
  try {
    if (state) window.sessionStorage.setItem(SESSION_KEY, JSON.stringify(state));
    else window.sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* Ignore storage issues. */
  }
}

export function isGuidedActive() {
  return Boolean(state && state.active);
}

export function recordGuidedPin(pin) {
  if (!state || !state.active) return;
  state.pin = pin;
  if (state.step < 4) state.step = 4;
  saveState();
  renderCoachCard();
}

export function advanceGuidedToStep(stepNum) {
  if (!state || !state.active) return;
  state.step = Math.max(1, Math.min(6, stepNum));
  saveState();
  renderCoachCard();
}

export function exitGuidedCase() {
  state = null;
  saveState();
  const box = $("guided-coach");
  if (box) {
    box.replaceChildren();
    box.hidden = true;
  }
  setStatus("Guided case closed.", { silentToast: true });
}

function getStepDescriptor(step) {
  const { lostItemId, matchId, pin, alreadyRecovered } = state;
  const steps = {
    1: {
      title: "Report indexed",
      body: alreadyRecovered
        ? "Demo items are already loaded and this sample case was already returned. Review the report flow here or jump to Agent trace."
        : "A sample lost report (Black Sony WH-1000XM5 Headphones) was indexed with personal data protected. Review the report layout or select Next to inspect its match.",
      actionLabel: "Open report form",
      route: "#report",
      user: "demo-claimant",
    },
    2: {
      title: "Review the match",
      body: "MatcherAgent scored candidate items using description, attribute, distance, and time signals. Inspect the match card and select Next to prove ownership.",
      actionLabel: "View matches",
      route: `#matches/${lostItemId}`,
      user: "demo-claimant",
    },
    3: {
      title: "Prove it's mine",
      body: "Answer 3 blind questions built from the finder's hidden note. Demo hint: mention the yellow smiley sticker inside the lid, initials A.C. on the zipper tag, and matte black Sony headphones.",
      actionLabel: "Open verification",
      route: `#verify/${matchId}`,
      user: "demo-claimant",
    },
    4: {
      title: "Save your handover PIN",
      body: pin
        ? `Your one-time 6-digit PIN is ${pin}. Selecting Next switches you to the Finder role so you can confirm the safe-zone handover.`
        : "After passing ownership verification, copy your 6-digit PIN and note the safe zone, then select Next to switch to Finder.",
      actionLabel: "View verification / PIN",
      route: `#verify/${matchId}`,
      user: "demo-claimant",
    },
    5: {
      title: "Confirm handover (as Finder)",
      body: pin
        ? `You are now acting as Finder (demo-finder). Enter PIN ${pin} in the form below to mark the item returned.`
        : "Acting as Finder (demo-finder), enter the Claimant's 6-digit PIN below to confirm physical handover.",
      actionLabel: "Open handover",
      route: `#handover/${matchId}`,
      user: "demo-finder",
    },
    6: {
      title: "Inspect the Agent trace",
      body: "Review the chronological audit trail across Intake, Matcher, Verifier, and Coordinator agents, then select Finish to return to Recovery desk.",
      actionLabel: "View Agent trace",
      route: `#trace/${matchId}`,
      user: "demo-claimant",
    },
  };
  return steps[step] || steps[1];
}

function goToStep(stepNum) {
  if (!state) return;
  state.step = Math.max(1, Math.min(6, stepNum));
  saveState();
  const target = getStepDescriptor(state.step);
  if (target.user) applyUserId(target.user, { silent: true });
  renderCoachCard();
  if (target.route && window.location.hash !== target.route) {
    window.location.hash = target.route;
  }
}

export function renderCoachCard() {
  const box = $("guided-coach");
  if (!box) return;
  if (!state || !state.active) {
    box.replaceChildren();
    box.hidden = true;
    return;
  }

  const info = getStepDescriptor(state.step);
  const backBtn = el("button", {
    className: "btn btn-secondary btn-sm",
    type: "button",
    text: "Back",
    disabled: state.step <= 1,
  });
  backBtn.addEventListener("click", () => goToStep(state.step - 1));

  const nextBtn = el("button", {
    className: "btn btn-primary btn-sm",
    type: "button",
    text: state.step >= 6 ? "Finish" : "Next",
  });
  nextBtn.addEventListener("click", () => {
    if (state.step >= 6) {
      exitGuidedCase();
      window.location.hash = "#home";
      return;
    }
    goToStep(state.step + 1);
  });

  const exitBtn = el("button", {
    className: "btn btn-subtle btn-sm",
    type: "button",
    "aria-label": "Exit guided case",
    text: "Exit",
  });
  exitBtn.addEventListener("click", exitGuidedCase);

  box.replaceChildren(
    el("div", { className: "coach-head" }, [
      el("span", { className: "coach-step-pill", text: `Step ${state.step} of 6 — ${info.title}` }),
      exitBtn,
    ]),
    el("p", { className: "coach-copy", text: info.body }),
    el("div", { className: "coach-actions" }, [
      el("a", { className: "inline-link", href: info.route, text: info.actionLabel }),
      el("div", { className: "coach-nav" }, [backBtn, nextBtn]),
    ]),
  );
  box.hidden = false;
}

async function createFallbackDemoPair() {
  const now = new Date();
  const foundTime = new Date(now.getTime() - 60 * 60 * 1000).toISOString();
  const lostTime = new Date(now.getTime() - 2 * 60 * 60 * 1000).toISOString();

  const foundForm = new FormData();
  foundForm.set("type", "FOUND");
  foundForm.set("reporter_id", "demo-finder");
  foundForm.set("title", "Black Sony WH-1000XM5 Headphones");
  foundForm.set(
    "description",
    "Found matte black Sony WH-1000XM5 wireless headphones in a gray fabric case on a desk in Main Library second floor.",
  );
  foundForm.set("category", "ELECTRONICS");
  foundForm.set("location_label", "Main Library");
  foundForm.set("event_timestamp", foundTime);
  foundForm.set("private_note", "Yellow smiley sticker inside the lid and initials A.C. on zipper tag");
  foundForm.set("consent", "true");
  await api.createItem(foundForm, "demo-finder");

  const lostForm = new FormData();
  lostForm.set("type", "LOST");
  lostForm.set("reporter_id", "demo-claimant");
  lostForm.set("title", "Lost Black Sony WH-1000XM5 Headphones");
  lostForm.set(
    "description",
    "Left my matte black Sony WH-1000XM5 wireless headphones in their gray case at a Main Library second floor desk.",
  );
  lostForm.set("category", "ELECTRONICS");
  lostForm.set("location_label", "Main Library");
  lostForm.set("event_timestamp", lostTime);
  lostForm.set("consent", "true");
  const lostRes = await api.createItem(lostForm, "demo-claimant");
  return { items: [lostRes.item], matches: lostRes.matches || [] };
}

export async function startGuidedCase() {
  setStatus("Setting up guided case…", { silentToast: true });
  let res = await api.seedDemoData();
  if (!res.matches?.length) {
    res = await createFallbackDemoPair();
  }
  const lostItem =
    res.items.find((i) => i.reporter_id === "demo-claimant" && i.title.includes("Headphones")) ||
    res.items.find((i) => i.reporter_id === "demo-claimant") ||
    res.items[0];
  const match =
    res.matches.find((m) => m.lost_item_id === lostItem?.id) || res.matches[0];

  if (!lostItem || !match) {
    setStatus("Demo items loaded, but no sample match was available.");
    return;
  }

  const isDone = match.status === "RECOVERED";
  state = {
    active: true,
    step: isDone ? 6 : 1,
    lostItemId: lostItem.id,
    matchId: match.id,
    pin: "",
    alreadyRecovered: isDone,
  };
  saveState();
  applyUserId("demo-claimant", { silent: true });
  renderCoachCard();
  setStatus(isDone ? "Guided case loaded at Step 6 of 6." : "Guided case started at Step 1 of 6.");
  window.location.hash = isDone ? `#trace/${match.id}` : "#report";
}
