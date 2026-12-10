/**
 * Calm word-by-word heading reveal ported from codrops/TextBlockTransitions (MIT License).
 * Source: https://github.com/codrops/TextBlockTransitions
 * CSP-compliant: uses pure DOM nodes and CSSOM custom properties (--word-i), no GSAP,
 * keeps text immediately visible (opacity: 1) at t=0, and disables when reduced motion is active.
 */

export function applyTextReveal(headingEl, { reducedMotion = false } = {}) {
  if (!headingEl || reducedMotion) return;
  const raw = (headingEl.textContent || "").trim();
  if (!raw) return;

  const words = raw.split(/\s+/);
  const frag = document.createDocumentFragment();

  words.forEach((word, idx) => {
    const outer = document.createElement("span");
    outer.className = "codrops-word-clip";
    const inner = document.createElement("span");
    inner.className = "codrops-word";
    inner.textContent = word;
    inner.style.setProperty("--word-i", String(idx));
    outer.append(inner);
    frag.append(outer);
    if (idx < words.length - 1) {
      frag.append(document.createTextNode(" "));
    }
  });

  headingEl.replaceChildren(frag);
  headingEl.classList.add("codrops-title-reveal");
}
