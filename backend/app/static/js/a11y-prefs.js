/**
 * Persistent Appearance & Accessibility preferences stored in localStorage
 * and applied via data-* attributes on <html>.
 */

const STORAGE_KEY = "lfd_prefs_v2";

const DEFAULT_PREFS = {
  theme: "system",
  textSize: "100",
  highContrast: false,
  reduceMotion: null,
  reduceTransparency: null,
  readableSpacing: false,
  underlineLinks: false,
  shortcutsEnabled: true,
};

const listeners = new Set();

function queryMedia(q) {
  return typeof window.matchMedia === "function" ? window.matchMedia(q) : null;
}

const darkQuery = queryMedia("(prefers-color-scheme: dark)");
const motionQuery = queryMedia("(prefers-reduced-motion: reduce)");
const transparencyQuery = queryMedia("(prefers-reduced-transparency: reduce)");
const contrastQuery = queryMedia("(prefers-contrast: more)");

function readStored() {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY);
    if (!raw) return { ...DEFAULT_PREFS };
    return { ...DEFAULT_PREFS, ...JSON.parse(raw) };
  } catch {
    return { ...DEFAULT_PREFS };
  }
}

let state = readStored();

export function getEffectivePrefs() {
  const osDark = Boolean(darkQuery?.matches);
  const osReduceMotion = Boolean(motionQuery?.matches);
  const osReduceTrans = Boolean(transparencyQuery?.matches);
  const osContrast = Boolean(contrastQuery?.matches);
  return {
    ...state,
    effectiveTheme: state.theme === "system" ? (osDark ? "dark" : "light") : state.theme,
    effectiveReduceMotion: state.reduceMotion === null ? osReduceMotion : Boolean(state.reduceMotion),
    effectiveReduceTransparency:
      state.reduceTransparency === null ? osReduceTrans : Boolean(state.reduceTransparency),
    effectiveHighContrast: Boolean(state.highContrast || osContrast),
  };
}

export function applyPrefs() {
  const root = document.documentElement;
  const eff = getEffectivePrefs();

  if (state.theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", state.theme);

  if (state.textSize && state.textSize !== "100") root.setAttribute("data-text-size", state.textSize);
  else root.removeAttribute("data-text-size");

  root.toggleAttribute("data-contrast-high", false);
  if (eff.effectiveHighContrast) root.setAttribute("data-contrast", "high");
  else root.removeAttribute("data-contrast");

  if (eff.effectiveReduceMotion) root.setAttribute("data-reduce-motion", "true");
  else root.removeAttribute("data-reduce-motion");

  if (eff.effectiveReduceTransparency) root.setAttribute("data-reduce-transparency", "true");
  else root.removeAttribute("data-reduce-transparency");

  if (state.readableSpacing) root.setAttribute("data-readable-spacing", "true");
  else root.removeAttribute("data-readable-spacing");

  if (state.underlineLinks) root.setAttribute("data-underline-links", "true");
  else root.removeAttribute("data-underline-links");

  listeners.forEach((cb) => cb(eff));
}

export function setPref(key, value) {
  state = { ...state, [key]: value };
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    /* Ignore storage quota or private-mode errors. */
  }
  applyPrefs();
}

export function resetPrefs() {
  state = { ...DEFAULT_PREFS };
  try {
    window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    /* Ignore storage errors. */
  }
  applyPrefs();
}

export function onPrefsChange(cb) {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

[darkQuery, motionQuery, transparencyQuery, contrastQuery].forEach((mq) => {
  if (mq && typeof mq.addEventListener === "function") {
    mq.addEventListener("change", applyPrefs);
  }
});
