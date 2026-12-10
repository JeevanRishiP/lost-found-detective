/**
 * Agent trace view (#trace/{matchId}): summary tiles, stepper, and grouped vertical timeline.
 */

import { badge } from "../components.js";
import { el, formatTime, icon, makeViewHeader } from "../dom.js";
import {
  AGENT_ACTION_LABELS,
  AGENT_LABELS,
  AGENT_STATUS_LABELS,
  humanMatchStatus,
  statusVariant,
} from "../labels.js";

const AGENT_ICON_MAP = {
  IntakeAgent: "intake",
  MatcherAgent: "matcher",
  VerifierAgent: "verifier",
  CoordinatorAgent: "coordinator",
};

function groupEventsByAgent(events) {
  const groups = [];
  events.forEach((ev) => {
    const prev = groups[groups.length - 1];
    if (prev && prev.agent === ev.agent) {
      prev.events.push(ev);
    } else {
      groups.push({ agent: ev.agent, events: [ev] });
    }
  });
  return groups;
}

function formatTotalLatency(ms) {
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)} s`;
  return `${ms} ms`;
}

export function renderTraceView(container, trace) {
  const currentStepLabel = humanMatchStatus(trace.match_status);
  const { heading, header } = makeViewHeader("heading-trace", "Agent trace", {
    subtitle: "Chronological decisions made across the four recovery agents.",
    actions: badge(currentStepLabel, statusVariant(trace.match_status)),
  });

  const uniqueAgents = new Set(trace.events.map((ev) => ev.agent)).size;
  const totalMs = trace.events.reduce((acc, ev) => acc + (Number(ev.latency_ms) || 0), 0);

  const summaryTiles = el("section", { className: "trace-summary-grid", "aria-label": "Trace summary" }, [
    el("div", { className: "surface-card trace-summary-tile" }, [
      el("span", { className: "stat-label", text: "Agents involved" }),
      el("strong", { className: "stat-value", text: String(uniqueAgents) }),
    ]),
    el("div", { className: "surface-card trace-summary-tile" }, [
      el("span", { className: "stat-label", text: "Total processing time" }),
      el("strong", { className: "stat-value mono-inline", text: formatTotalLatency(totalMs) }),
    ]),
    el("div", { className: "surface-card trace-summary-tile" }, [
      el("span", { className: "stat-label", text: "Current step" }),
      el("strong", { className: "row-title", text: currentStepLabel }),
    ]),
  ]);

  const stepMap = {
    PENDING: 1,
    VERIFYING: 2,
    VERIFIED: 3,
    HANDOVER_SCHEDULED: 3,
    RECOVERED: 3,
    REJECTED: 2,
  };
  const activeIdx = stepMap[trace.match_status] ?? 1;
  const labels = ["01 Indexed", "02 Matched", "03 Verified", "04 Returned"];
  const progress = el(
    "ol",
    { className: "progress-steps", "aria-label": "Recovery progress" },
    labels.map((label, idx) => {
      const isRejected = trace.match_status === "REJECTED" && idx === 2;
      const attrs = { className: "progress-step", text: isRejected ? `${label} (Not matched)` : label };
      if (idx < activeIdx || (trace.match_status === "RECOVERED" && idx === 3)) attrs["data-state"] = "done";
      if (isRejected) attrs["data-state"] = "rejected";
      if (idx === activeIdx) attrs["aria-current"] = "step";
      return el("li", attrs);
    }),
  );

  const grouped = groupEventsByAgent(trace.events);
  const timeline = el(
    "ol",
    { className: "trace-groups" },
    grouped.map((group) => {
      const agentLabel = AGENT_LABELS[group.agent] || group.agent;
      const agentIcon = AGENT_ICON_MAP[group.agent] || "brand";
      const subEvents = el(
        "ol",
        { className: "trace-events-sublist" },
        group.events.map((ev) => {
          const statusIconName = ev.status === "FAILED" ? "alert" : ev.status === "SUCCESS" ? "check" : "clock";
          return el("li", { className: "trace-event-item" }, [
            el("div", { className: "row-head" }, [
              el("strong", { text: AGENT_ACTION_LABELS[ev.action] || ev.action }),
              el("span", { className: `status-tag status-${statusVariant(ev.status)}` }, [
                icon(statusIconName, "icon icon-sm"),
                el("span", { text: AGENT_STATUS_LABELS[ev.status] || ev.status }),
              ]),
            ]),
            el("p", { text: ev.summary }),
            el("p", { className: "mono-meta", text: `${ev.latency_ms} ms · ${formatTime(ev.created_at)}` }),
          ]);
        }),
      );

      return el("li", { className: "surface-card trace-agent-group" }, [
        el("div", { className: "trace-agent-head" }, [
          el("span", { className: "agent-step-icon", "aria-hidden": "true" }, [icon(agentIcon)]),
          el("h2", { className: "row-title", text: agentLabel }),
        ]),
        subEvents,
      ]);
    }),
  );

  container.append(header, summaryTiles, progress, timeline);
  return heading;
}
