import { prefersReduced } from "./reveal";
import { TILT_MAX_DEG } from "./tokens";

/* What answers the mouse: a gentle tilt on card visuals and the soft light that follows the pointer over a card.
   One listener and one animation-frame loop that stops when nothing is moving; no React renders. The system cursor is
   never replaced. Mouse only: touch, reduced motion and high-contrast modes get no pointer effects.

   Markup: data-tilt="strong" (a card visual: tilts up to TILT_MAX_DEG) · data-tilt / data-spot (light only; tiles lift
   in CSS). */

const clamp = (v, m) => Math.max(-m, Math.min(m, v));
const box = (el) => { const b = el.getBoundingClientRect(); return { x: b.left, y: b.top, w: b.width, h: b.height }; };
const clear = (el, ...vars) => vars.forEach((v) => el.style.removeProperty(v));

export function startPointer() {
  const usable = window.matchMedia("(hover: hover) and (pointer: fine)");
  const contrast = window.matchMedia("(forced-colors: active)");

  let x = 0, y = 0, target = null, raf = 0, dirty = false;
  let tilt = null, tiltBox = null, spot = null, spotBox = null;

  /** What is under the pointer now. */
  function resolve() {
    const t = target instanceof Element ? target : null;
    const k = t?.closest("[data-tilt='strong']") || null;
    const s = t?.closest("[data-tilt]") || null;          // plain cards ([data-spot]) no longer light up
    if (k !== tilt) {
      if (tilt) { delete tilt.dataset.tilting; clear(tilt, "--rx", "--ry", "--px", "--py"); }
      tilt = k; tiltBox = k && box(k);
      if (k) k.dataset.tilting = "";
    }
    if (s !== spot) {
      if (spot) delete spot.dataset.lit;
      spot = s; spotBox = s && box(s);
      if (s) s.dataset.lit = "";
    }
  }

  function frame() {
    raf = 0;
    if (dirty) { dirty = false; if (tilt) tiltBox = box(tilt); if (spot) spotBox = box(spot); }
    if (tilt && tiltBox.w) {
      const px = clamp(((x - tiltBox.x) / tiltBox.w - 0.5) * 2, 1), py = clamp(((y - tiltBox.y) / tiltBox.h - 0.5) * 2, 1);
      tilt.style.setProperty("--rx", `${(-py * TILT_MAX_DEG).toFixed(2)}deg`); tilt.style.setProperty("--ry", `${(px * TILT_MAX_DEG).toFixed(2)}deg`);
      tilt.style.setProperty("--px", px.toFixed(3)); tilt.style.setProperty("--py", py.toFixed(3));
    }
    if (spot && spotBox) {
      spot.style.setProperty("--mx", `${(x - spotBox.x).toFixed(0)}px`); spot.style.setProperty("--my", `${(y - spotBox.y).toFixed(0)}px`);
    }
  }
  const run = () => { if (!raf) raf = requestAnimationFrame(frame); };
  const off = () => { if (target) { target = null; resolve(); } };

  document.addEventListener("pointermove", (e) => {
    // Paused while a payment window is open (see paymentGuard.js), and never for touch or reduced motion.
    if (e.pointerType !== "mouse" || !usable.matches || contrast.matches || prefersReduced()
      || document.documentElement.classList.contains("pay-open")) { off(); return; }
    x = e.clientX; y = e.clientY;
    if (e.target !== target) { target = e.target; resolve(); }
    run();
  }, { passive: true });
  document.documentElement.addEventListener("mouseleave", off);

  // The page moved under a still pointer.
  const look = () => { if (target) { dirty = true; run(); } };
  window.addEventListener("scroll", look, { passive: true, capture: true });
  window.addEventListener("resize", look, { passive: true });
}
