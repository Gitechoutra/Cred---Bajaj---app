import { prefersReduced } from "./reveal";

/* Everything that answers the mouse: the cursor, magnetic buttons, card tilt and the light that follows the pointer.
   One listener and one animation-frame loop that stops when nothing is moving; no React renders. Mouse only: touch,
   reduced motion and high-contrast modes keep the system's own behaviour.

   Markup: data-magnetic · data-tilt (or data-tilt="strong") · data-spot · data-cursor="drag". */

const CLICKABLE = "a[href], button, [role='button'], [role='tab'], [role='menuitem'], [role='switch'], summary, label[for], tr[tabindex], tr.cursor-pointer, input[type='checkbox'], input[type='radio']";
const NATIVE = "input:not([type='checkbox']):not([type='radio']), textarea, select, iframe, [contenteditable='true']";
const clamp = (v, m) => Math.max(-m, Math.min(m, v));
const box = (el) => { const b = el.getBoundingClientRect(); return { x: b.left, y: b.top, w: b.width, h: b.height, cx: b.left + b.width / 2, cy: b.top + b.height / 2 }; };
const clear = (el, ...vars) => vars.forEach((v) => el.style.removeProperty(v));
const make = (cls) => { const el = document.createElement("div"); el.className = cls; el.setAttribute("aria-hidden", "true"); return el; };

export function startPointer() {
  const usable = window.matchMedia("(hover: hover) and (pointer: fine)");
  const contrast = window.matchMedia("(forced-colors: active)");
  const html = document.documentElement;
  const dot = make("kc-dot"), ring = make("kc-ring");
  ring.appendChild(make("kc-face"));

  let x = 0, y = 0, rx = 0, ry = 0, target = null, raf = 0, on = false, dirty = false;
  let mag = null, magBox = null, tilt = null, tiltBox = null, spot = null, state = "";

  const setState = (s) => { if (s !== state) { state = s; ring.dataset.state = s; } };

  /** What is under the pointer now, and so what the cursor should be. */
  function resolve() {
    const t = target instanceof Element ? target : null;
    const at = (sel) => t?.closest(sel) || null;
    const m = at("[data-magnetic]:not(:disabled)"), k = at("[data-tilt]"), s = at("[data-tilt], [data-spot]");
    if (m !== mag) {
      if (mag) clear(mag, "--mag-x", "--mag-y");
      mag = m; magBox = m && box(m);
    }
    if (k !== tilt) {
      if (tilt) { delete tilt.dataset.tilting; clear(tilt, "--rx", "--ry", "--px", "--py"); }
      tilt = k; tiltBox = k && box(k);
      if (k) k.dataset.tilting = "";
    }
    if (s !== spot) {
      if (spot) delete spot.dataset.lit;
      spot = s;
      if (s) s.dataset.lit = "";
    }
    const desk = !!at(".admin-theme");                          // staff consoles keep the system pointer: people work there all day
    html.classList.toggle("kc-hide", on && !desk);
    ring.classList.toggle("kc-quiet", desk);
    dot.classList.toggle("kc-off", desk);
    if (at(NATIVE)) setState("native");
    else if (at(":disabled, [aria-disabled='true']")) setState("off");
    else if (at("[data-cursor='drag']")) setState("drag");
    else if (mag && !desk && magBox.w < 460 && magBox.h < 76) setState("button");
    else if (at(CLICKABLE)) setState(tilt ? "card" : "link");
    else setState(tilt ? "card" : "idle");
    if (state === "button") {
      ring.style.width = `${magBox.w + 12}px`; ring.style.height = `${magBox.h + 12}px`;
      ring.style.borderRadius = `${(parseFloat(getComputedStyle(mag).borderTopLeftRadius) || 14) + 6}px`;
    } else clear(ring, "width", "height", "border-radius");
  }

  function frame() {
    raf = 0;
    if (dirty) { dirty = false; if (mag) { clear(mag, "--mag-x", "--mag-y"); magBox = box(mag); } if (tilt) tiltBox = box(tilt); }
    let tx = x, ty = y;
    if (mag && magBox) {
      const dx = clamp((x - magBox.cx) * 0.16, 9), dy = clamp((y - magBox.cy) * 0.24, 6);
      mag.style.setProperty("--mag-x", `${dx.toFixed(2)}px`); mag.style.setProperty("--mag-y", `${dy.toFixed(2)}px`);
      if (state === "button") { tx = magBox.cx + dx; ty = magBox.cy + dy; }
    }
    if (tilt && tiltBox.w) {
      const px = clamp(((x - tiltBox.x) / tiltBox.w - 0.5) * 2, 1), py = clamp(((y - tiltBox.y) / tiltBox.h - 0.5) * 2, 1);
      const max = tilt.dataset.tilt === "strong" ? 11 : Math.min(7, 1600 / Math.max(tiltBox.w, 200));   // wide blocks turn less
      tilt.style.setProperty("--rx", `${(-py * max).toFixed(2)}deg`); tilt.style.setProperty("--ry", `${(px * max).toFixed(2)}deg`);
      tilt.style.setProperty("--px", px.toFixed(3)); tilt.style.setProperty("--py", py.toFixed(3));
    }
    if (spot) {
      const b = spot === tilt ? tiltBox : box(spot);
      spot.style.setProperty("--mx", `${(x - b.x).toFixed(0)}px`); spot.style.setProperty("--my", `${(y - b.y).toFixed(0)}px`);
    }
    if (!on) return;
    dot.style.transform = `translate3d(${x}px, ${y}px, 0)`;
    const k = state === "button" ? 0.3 : 0.2;
    rx += (tx - rx) * k; ry += (ty - ry) * k;
    ring.style.transform = `translate3d(${rx.toFixed(2)}px, ${ry.toFixed(2)}px, 0)`;
    if (Math.abs(tx - rx) + Math.abs(ty - ry) > 0.2) run();
  }
  const run = () => { if (!raf) raf = requestAnimationFrame(frame); };

  function stop() {
    on = false; target = null; resolve();
    html.classList.remove("kc-on", "kc-hide");
  }

  document.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse" || !usable.matches || contrast.matches || prefersReduced()) { if (on) stop(); return; }
    x = e.clientX; y = e.clientY;
    if (!on) {
      if (!dot.isConnected) document.body.append(ring, dot);
      on = true; rx = x; ry = y; target = null;
      html.classList.add("kc-on");
    }
    if (e.target !== target) { target = e.target; resolve(); }
    run();
  }, { passive: true });
  html.addEventListener("mouseleave", () => { if (on) stop(); });
  document.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse") ring.classList.add("kc-down"); else if (on) stop(); }, { passive: true });
  document.addEventListener("pointerup", () => ring.classList.remove("kc-down"), { passive: true });
  document.addEventListener("pointercancel", () => ring.classList.remove("kc-down"), { passive: true });

  // The page moved, or changed, under a still pointer.
  let settle = 0;
  const look = () => {
    if (!on) return;
    dirty = true; run();
    clearTimeout(settle);
    settle = setTimeout(() => {
      const t = document.elementFromPoint(x, y);
      if (on && t && t !== target) { target = t; resolve(); run(); }
    }, 90);
  };
  window.addEventListener("scroll", look, { passive: true, capture: true });
  window.addEventListener("resize", look, { passive: true });
  document.addEventListener("click", look, { passive: true });
}
