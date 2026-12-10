/**
 * Human-readable labels, icons, status tones, and rationale formatting for backend enums.
 */

export const CATEGORY_LABELS = {
  OTHER: "Other / Auto-classify",
  ELECTRONICS: "Electronics",
  WALLET_ID: "Wallet or ID",
  KEYS: "Keys",
  BAG: "Bag or Backpack",
  JEWELRY_WATCH: "Jewelry or Watch",
  DOCUMENTS: "Documents or Books",
  CLOTHING_EYEWEAR: "Clothing or Eyewear",
};

export const CATEGORY_ICONS = {
  OTHER: "cat-other",
  ELECTRONICS: "cat-electronics",
  WALLET_ID: "cat-wallet",
  KEYS: "cat-keys",
  BAG: "cat-bag",
  JEWELRY_WATCH: "cat-jewelry",
  DOCUMENTS: "cat-documents",
  CLOTHING_EYEWEAR: "cat-clothing",
};

export const ITEM_TYPE_LABELS = {
  LOST: "Lost item",
  FOUND: "Found item",
};

export const ITEM_STATUS_LABELS = {
  OPEN: "Open",
  MATCHED: "Match found",
  VERIFIED: "Verified",
  RECOVERED: "Returned",
};

export const MATCH_STATUS_LABELS = {
  PENDING: "Ready to verify",
  VERIFYING: "Verification started",
  VERIFIED: "Verified",
  HANDOVER_SCHEDULED: "PIN issued",
  RECOVERED: "Returned",
  REJECTED: "Not matched",
};

export const NOTIFICATION_TYPE_LABELS = {
  ITEM_INDEXED: "Report saved",
  MATCH_FOUND: "Possible match",
  MATCH_WITHDRAWN: "Match withdrawn",
  VERIFICATION_PASSED: "Ownership verified",
  VERIFICATION_FAILED: "Verification unsuccessful",
  HANDOVER_READY: "Handover ready",
  ITEM_RECOVERED: "Item returned",
};

export const AGENT_LABELS = {
  IntakeAgent: "Intake Agent",
  MatcherAgent: "Matcher Agent",
  VerifierAgent: "Verifier Agent",
  CoordinatorAgent: "Coordinator Agent",
};

export const AGENT_ACTION_LABELS = {
  index_item: "Indexed item and stripped sensitive details",
  analyze_and_index: "Indexed item and stripped sensitive details",
  create_match: "Scored and linked a candidate match",
  scan_candidates: "Scanned opposite reports for candidate matches",
  generate_questions: "Prepared 3 blind ownership questions",
  verify_ownership: "Graded ownership verification answers",
  grade_answers: "Graded ownership verification answers",
  schedule_handover: "Assigned nearest safe zone and generated PIN",
  confirm_handover: "Confirmed 6-digit handover PIN",
};

export function humanizeNotificationMessage(text) {
  let out = String(text || "");
  Object.entries(CATEGORY_LABELS).forEach(([code, label]) => {
    out = out.replaceAll(code, label);
  });
  return out;
}

export const AGENT_STATUS_LABELS = {
  SUCCESS: "Completed",
  FALLBACK: "Fallback mode",
  FAILED: "Failed",
};

export function humanCategory(cat) {
  return CATEGORY_LABELS[cat] || "Other";
}

export function categoryIcon(cat) {
  return CATEGORY_ICONS[cat] || "cat-other";
}

export function humanItemType(type) {
  return ITEM_TYPE_LABELS[type] || "Item";
}

export function humanItemStatus(status) {
  return ITEM_STATUS_LABELS[status] || status;
}

export function humanMatchStatus(status) {
  return MATCH_STATUS_LABELS[status] || status;
}

export function humanNotificationType(type) {
  return NOTIFICATION_TYPE_LABELS[type] || "Update";
}

export function statusVariant(status) {
  if (["RECOVERED", "VERIFIED", "SUCCESS", "VERIFICATION_PASSED", "ITEM_RECOVERED"].includes(status)) {
    return "success";
  }
  if (["VERIFYING", "HANDOVER_SCHEDULED", "FALLBACK", "HANDOVER_READY", "MATCH_FOUND"].includes(status)) {
    return "warning";
  }
  if (["REJECTED", "FAILED", "VERIFICATION_FAILED", "MATCH_WITHDRAWN"].includes(status)) {
    return "danger";
  }
  if (status === "MATCHED") return "tint";
  return "neutral";
}

export function formatDistanceLabel(km) {
  const val = Number(km ?? 0);
  if (val < 0.25) return "Same place";
  if (val < 1.0) return `${Math.round(val * 1000)} m apart`;
  return `${val.toFixed(1)} km apart`;
}

export function formatTimeGapLabel(hours) {
  const absH = Math.abs(Number(hours ?? 0));
  if (absH < 0.5) return "Minutes apart";
  if (absH < 1.5) return "1 hour apart";
  if (absH < 24) return `${Math.round(absH)} hours apart`;
  const days = Math.round(absH / 24);
  return days === 1 ? "1 day apart" : `${days} days apart`;
}

function sameAttribute(a, b) {
  if (!a || !b) return false;
  const x = String(a).trim().toLowerCase();
  const y = String(b).trim().toLowerCase();
  return Boolean(x && y && x !== "unknown" && y !== "unknown" && x === y);
}

export function getMatchedAttributes(lostItem, foundItem) {
  const lostAttrs = lostItem?.attributes;
  const foundAttrs = foundItem?.attributes;
  if (!lostAttrs || !foundAttrs) return { sameBrand: false, sameColor: false, sameMaterial: false };
  return {
    sameBrand: sameAttribute(lostAttrs.brand, foundAttrs.brand),
    sameColor: sameAttribute(lostAttrs.primary_color, foundAttrs.primary_color),
    sameMaterial: sameAttribute(lostAttrs.material, foundAttrs.material),
  };
}

export function buildMatchEvidence(scores, lostItem = null, foundItem = null) {
  const chips = [];
  if (!scores) return chips;
  chips.push({ icon: "location", label: formatDistanceLabel(scores.distance_km) });
  chips.push({ icon: "clock", label: formatTimeGapLabel(scores.time_delta_hours) });
  const attrs = getMatchedAttributes(lostItem, foundItem);
  if (attrs.sameBrand) chips.push({ icon: "tag", label: "Same brand" });
  if (attrs.sameColor) chips.push({ icon: "check", label: "Same colour" });
  if (attrs.sameMaterial) chips.push({ icon: "tag", label: "Same material" });
  if (!attrs.sameBrand && !attrs.sameColor && (scores.attributes || 0) >= 0.75) {
    chips.push({ icon: "tag", label: "Matching details" });
  }
  return chips;
}

export function buildHumanRationale(match, lostItem = null, foundItem = null) {
  const s = match?.scores;
  if (!s) return match?.rationale || "";
  const pct = Math.round((s.total || 0) * 100);
  const strength =
    pct >= 85 ? "Very likely the same item" : pct >= 75 ? "Strong possible match" : "Possible match";
  const parts = [
    formatDistanceLabel(s.distance_km).toLowerCase(),
    `reported ${formatTimeGapLabel(s.time_delta_hours).toLowerCase()}`,
  ];
  const attrs = getMatchedAttributes(lostItem, foundItem);
  const attrParts = [];
  if (attrs.sameBrand) attrParts.push("brand");
  if (attrs.sameColor) attrParts.push("colour");
  if (attrs.sameMaterial) attrParts.push("material");
  if (attrParts.length) {
    parts.push(`matching ${attrParts.join(" and ")}`);
  } else if ((s.attributes || 0) >= 0.75) {
    parts.push("matching item details");
  }
  return `${strength} — ${parts.join(", ")}.`;
}
