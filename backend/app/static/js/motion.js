/**
 * Motion utilities: OS & in-app reduced-motion aware View Transitions, Codrops-ported
 * heading reveal & card transitions, scroll reveal, and count-up.
 */

import { applyTextReveal } from "../vendor/codrops-text-reveal/text-reveal.js";
import { getEffectivePrefs, onPrefsChange } from "./a11y-prefs.js";

const motionListeners = new Set();

export function prefersReducedMotion() {
  return getEffectivePrefs().effectiveReduceMotion;
}

onPrefsChange(() => {
  const reduced = prefersReducedMotion();
  motionListeners.forEach((cb) => cb(reduced));
});

export function onReducedMotionChange(callback) {
  motionListeners.add(callback);
  return () => motionListeners.delete(callback);
}

export function revealHeading(headingEl) {
  applyTextReveal(headingEl, { reducedMotion: prefersReducedMotion() });
}

export function animateCards(elements, { maxStagger = 8 } = {}) {
  const list = Array.from(elements || []).filter(Boolean);
  if (!list.length || prefersReducedMotion()) return;
  list.forEach((node, idx) => {
    node.style.setProperty("--card-i", String(Math.min(idx, maxStagger)));
    node.classList.add("codrops-card-enter");
  });
}

export async function transitionView(swapDomFn) {
  if (prefersReducedMotion() || typeof document.startViewTransition !== "function") {
    const heading = swapDomFn();
    if (heading && heading.isConnected) heading.focus();
    return;
  }

  let heading = null;
  const transition = document.startViewTransition(() => {
    heading = swapDomFn();
  });

  try {
    await transition.updateCallbackDone;
  } catch {
    /* Ignore aborted transition on rapid navigation. */
  }

  if (heading && heading.isConnected) {
    heading.focus();
  }

  try {
    await transition.finished;
  } catch {
    /* Ignore aborted transition on rapid navigation. */
  }
}

export function reveal(elements, { stagger = 45, maxStagger = 8 } = {}) {
  const list = Array.from(elements || []).filter(Boolean);
  if (!list.length) return () => {};

  if (prefersReducedMotion() || typeof IntersectionObserver !== "function") {
    list.forEach((node) => {
      node.setAttribute("data-reveal", "shown");
      node.classList.add("is-revealed");
    });
    return () => {};
  }

  const timers = [];
  list.forEach((node) => {
    node.setAttribute("data-reveal", "ready");
    node.classList.remove("is-revealed");
  });

  const observer = new IntersectionObserver(
    (entries) => {
      let batchIndex = 0;
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const target = entry.target;
        observer.unobserve(target);
        const delay = Math.min(batchIndex, maxStagger) * stagger;
        batchIndex += 1;
        if (delay === 0) {
          target.setAttribute("data-reveal", "shown");
          target.classList.add("is-revealed");
        } else {
          const timerId = window.setTimeout(() => {
            target.setAttribute("data-reveal", "shown");
            target.classList.add("is-revealed");
          }, delay);
          timers.push(timerId);
        }
      });
    },
    { threshold: 0.06, rootMargin: "0px 0px -12px 0px" },
  );

  list.forEach((node) => observer.observe(node));

  return () => {
    observer.disconnect();
    timers.forEach((id) => window.clearTimeout(id));
  };
}

export function countUp(el, to, { duration = 340, suffix = "" } = {}) {
  const target = Math.max(0, Math.round(Number(to) || 0));
  if (!el) return () => {};

  if (prefersReducedMotion() || target === 0) {
    el.textContent = `${target}${suffix}`;
    return () => {};
  }

  let rafId = 0;
  const start = performance.now();
  el.textContent = `0${suffix}`;

  const step = (now) => {
    const progress = Math.min(1, (now - start) / duration);
    const eased = 1 - (1 - progress) ** 3;
    const current = Math.round(target * eased);
    el.textContent = `${current}${suffix}`;
    if (progress < 1) {
      rafId = window.requestAnimationFrame(step);
    } else {
      el.textContent = `${target}${suffix}`;
    }
  };

  rafId = window.requestAnimationFrame(step);
  return () => {
    if (rafId) window.cancelAnimationFrame(rafId);
  };
}
