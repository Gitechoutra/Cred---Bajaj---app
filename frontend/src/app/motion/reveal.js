/* Page choreography. One observer for the whole app: anything inside [data-motion-root] enters in reading order, content
   below the fold waits for the scroll, and content that replaces a skeleton settles in as the data arrives.

   It only uses Web Animations with no lasting fill, so nothing is ever left hidden or transformed afterwards (a leftover
   transform would re-anchor fixed dialogs). Each element plays once. Opt out with data-motion="off". */

import { DUR, EASE, RISE, STAGGER, STAGGER_MAX, exitDuration } from "./tokens";
import { paymentOpen } from "./paymentGuard";

export { EASE };
export const prefersReduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const ROOT = "[data-motion-root]";
const SKIP = "[data-motion='off'], [data-modal], .sr-only, [hidden]";
const ATOM = "[data-atom], [data-spot], [data-tilt], a, button, h1, h2, h3, p, form, li, label, input, img, svg, [role='tablist'], [role='alert']";
const REACTION = 1500;                       // a change this soon after a click or Enter is the answer to it
const seen = new WeakSet();
const waiting = new WeakMap();               // element → its paused animation, until it is scrolled to
let io, lastAct = -Infinity;

const hasText = (el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim());

/** The elements worth animating inside `node`: grids and lists give up their children, a boxed card stays whole. */
function collect(node, out = [], depth = 0) {
  if (!(node instanceof HTMLElement) || out.length > 48 || node.matches(SKIP)) return out;
  const r = node.getBoundingClientRect();
  if (r.height < 2 || r.width < 2) return out;
  if (node.tagName === "TABLE") { out.push(...[...node.querySelectorAll("tbody > tr")].slice(0, 24)); return out; }
  const cs = getComputedStyle(node);
  if (cs.position === "fixed") return out;
  const kids = [...node.children].filter((k) => k instanceof HTMLElement);
  const boxed = depth > 0 && r.height < window.innerHeight * 0.9 && (cs.borderTopWidth !== "0px" || cs.backgroundColor !== "rgba(0, 0, 0, 0)");
  const opens = kids.length > 0 && depth < 7 && !boxed && !node.matches(ATOM) && !hasText(node)
    && (depth === 0 || kids.length === 1 || cs.display.includes("grid") || node.matches("ul, ol")
      || r.height > window.innerHeight * 0.45 || node.querySelector("table"));
  if (opens) kids.forEach((k) => collect(k, out, depth + 1)); else out.push(node);
  return out;
}

/** Reading-order stagger, capped so a whole list is in place within 400ms of the first item. */
const delay = (i, soft) => Math.min(i * (soft ? 30 : STAGGER), soft ? 240 : STAGGER_MAX);

function animate(el, i, soft) {
  if (seen.has(el) || el.style.opacity || el.style.transform) return null;       // the motion library already drives it
  seen.add(el);
  const still = getComputedStyle(el).translate !== "none" || el.tagName === "TR";
  const from = still ? { opacity: 0 }
    : soft ? { opacity: 0, translate: "0 10px" }
    : el.tagName === "H1" ? { opacity: 0, translate: "0 0.6em", clipPath: "inset(0 0 100% 0)" }
    : { opacity: 0, translate: `0 ${RISE}px` };
  const to = { opacity: 1, ...(!still && { translate: "0 0" }), ...(from.clipPath && { clipPath: "inset(-10% 0 -25% 0)" }) };
  const a = el.animate([from, to], { duration: soft ? DUR.md : DUR.lg, easing: EASE, delay: delay(i, soft), fill: "backwards" });
  a.id = "reveal";
  return a;
}

/** Reduced motion: the page's first blocks only fade in briefly, with no movement. */
function fadeOnly(nodes) {
  nodes.forEach((n) => {
    if (!(n instanceof HTMLElement) || seen.has(n)) return;
    seen.add(n);
    n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: DUR.sm, easing: "linear", fill: "backwards" }).id = "reveal";
  });
}

/** Charts and meters inside a block start drawing when the block is first seen. */
const redraw = (el) => el.querySelectorAll(".grow-x, .grow-y, .draw-line, .fade-area")
  .forEach((c) => c.getAnimations().forEach((a) => { a.currentTime = 0; }));

/** `quiet`: content arriving in a page that is already there, so a figure or a line of text only settles in. */
function reveal(nodes, quiet = false) {
  if (paymentOpen()) return;
  if (prefersReduced()) { fadeOnly(nodes); return; }
  let i = 0;
  // Read every position first, then start the animations, so the page is laid out once.
  const els = nodes.flatMap((n) => collect(n)).map((el) => [el, el.getBoundingClientRect()])
    .map(([el, r]) => [el, r.top < window.innerHeight, quiet && r.height < 72]);
  els.forEach(([el, visible, small]) => {
    const a = animate(el, i, small);
    if (!a) return;
    if (visible) { i += 1; return; }
    a.pause();
    waiting.set(el, a);
    io.observe(el);
  });
}

function onScreen(entries) {
  let i = 0;
  entries.sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top || a.boundingClientRect.left - b.boundingClientRect.left)
    .forEach((e) => {
      const a = waiting.get(e.target);
      const passed = !e.isIntersecting && e.boundingClientRect.bottom < 0;       // jumped over: just show it
      if (!a || (!e.isIntersecting && !passed)) return;
      waiting.delete(e.target);
      io.unobserve(e.target);
      if (passed) { a.cancel(); return; }
      a.effect.updateTiming({ delay: delay(i++, false) });
      a.currentTime = 0;
      a.play();
      redraw(e.target);
    });
}

/** Content a click just produced: tabs, expanded sections, new rows, form steps. */
function react(nodes) {
  if (paymentOpen() || prefersReduced() || performance.now() - lastAct > REACTION) return;
  let i = 0;
  nodes.slice(0, 24).forEach((n) => {
    if (n.matches(SKIP) || n.closest("button, a, label, svg, [role='tab'], [aria-live]") || n.offsetHeight < 20) return;
    if (animate(n, i, true)) i += 1;
  });
}

const isSkeleton = (n) => n instanceof HTMLElement && (n.matches("[data-skeleton]") || !!n.querySelector("[data-skeleton]"));
const outermost = (set) => [...set].filter((n) => { for (let p = n.parentElement; p; p = p.parentElement) if (set.has(p)) return false; return true; });

function onMutations(records) {
  const pages = new Set(), loaded = new Set(), added = new Set();
  const swapped = records.some((r) => [...r.removedNodes].some(isSkeleton));
  for (const r of records) {
    for (const n of r.addedNodes) {
      if (!(n instanceof HTMLElement) || !n.isConnected) continue;
      if (n.matches(ROOT)) { pages.add(n); continue; }
      const inner = n.querySelectorAll(ROOT);
      if (inner.length) { inner.forEach((x) => pages.add(x)); continue; }
      if (n.matches("[data-modal]") || !n.closest(`${ROOT}, [data-modal]`)) continue;
      if (r.target instanceof Element && r.target.matches(ROOT)) pages.add(n);   // a new page inside a shared frame
      else if (!isSkeleton(n)) (swapped ? loaded : added).add(n);
    }
  }
  if (pages.size) reveal(outermost(pages));
  if (loaded.size) reveal(outermost(loaded), true);
  if (added.size) react(outermost(added));
}

export function startReveal() {
  // A block starts once about 15% of the screen height has scrolled past its top edge.
  io = new IntersectionObserver(onScreen, { rootMargin: "0px 0px -15% 0px" });
  new MutationObserver(onMutations).observe(document.body, { childList: true, subtree: true });
  const act = () => { lastAct = performance.now(); };
  window.addEventListener("click", act, true);
  window.addEventListener("keydown", (e) => { if (e.key === "Enter") act(); }, true);
  window.addEventListener("beforeprint", () => document.getAnimations().forEach((a) => { if (a.id === "reveal") a.cancel(); }));
  // Pictures fade in as they arrive.
  document.addEventListener("load", (e) => {
    if (e.target instanceof HTMLImageElement && e.target.loading === "lazy" && !prefersReduced()) e.target.animate([{ opacity: 0 }, { opacity: 1 }], 280);
  }, true);
}

/** Lets an element that React is removing leave gracefully: an inert copy plays the exit and is then discarded, so the
 *  app itself never waits for an animation. Call it from a layout-effect cleanup, while the node is still in the page. */
export function leave(node, frames = [{ opacity: 1 }, { opacity: 0 }], panelFrames) {
  if (!node?.isConnected || prefersReduced() || paymentOpen() || !node.animate) return;
  const host = node.closest(".admin-theme") || document.body;
  const ghost = node.cloneNode(true);
  ghost.inert = true;
  ghost.setAttribute("aria-hidden", "true");
  ghost.style.pointerEvents = "none";
  ghost.classList.add("ghost");
  [ghost, ...ghost.querySelectorAll("*")].forEach((el) => ["id", "role", "name", "aria-live", "aria-modal"].forEach((k) => el.removeAttribute(k)));
  ghost.querySelectorAll("input[type=password]").forEach((el) => { el.value = ""; });
  host.appendChild(ghost);
  const opts = { duration: exitDuration(DUR.md) - 30, easing: "cubic-bezier(0.4, 0, 1, 1)", fill: "forwards" };
  const a = ghost.animate(frames, opts);
  if (panelFrames) ghost.firstElementChild?.animate(panelFrames, opts);
  const done = () => ghost.remove();
  a.onfinish = done;
  setTimeout(done, 600);
}
