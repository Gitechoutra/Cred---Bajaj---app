import { useEffect, useRef } from "react";
import { prefersReduced } from "./reveal";

const PATTERN = /\d[\d,]*(?:\.\d+)?/;

/** A formatted figure ("₹12,340", "84%", "1,200 pts") that counts up when first seen, and from the old value to the new
 *  one when it changes. Not for amounts being paid: those never move. */
export function Num({ children, className }) {
  const ref = useRef(null);
  const last = useRef(0);
  const text = children === null || children === undefined ? "" : String(children);
  useEffect(() => {
    const el = ref.current, m = text.match(PATTERN);
    if (!m || text.includes("₹")) return undefined;          // money is shown as it is, never counted up
    const to = Number(m[0].replace(/,/g, "")), from = last.current;
    last.current = to;
    if (prefersReduced() || from === to) return undefined;
    const decimals = (m[0].split(".")[1] || "").length, grouped = m[0].includes(",");
    const pre = text.slice(0, m.index), post = text.slice(m.index + m[0].length);
    const digits = { minimumFractionDigits: decimals, maximumFractionDigits: decimals };
    let raf = 0, t0 = 0;
    // Only the text node's value changes, so React's own node stays in place.
    const show = (v) => { if (el.firstChild) el.firstChild.nodeValue = v; };
    const tick = (t) => {
      t0 = t0 || t;
      const p = Math.min(1, (t - t0) / 900), v = from + (to - from) * (1 - (1 - p) ** 4);
      show(p === 1 ? text : `${pre}${grouped ? v.toLocaleString("en-IN", digits) : v.toFixed(decimals)}${post}`);
      if (p < 1) raf = requestAnimationFrame(tick);
    };
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { io.disconnect(); raf = requestAnimationFrame(tick); } });
    io.observe(el);
    return () => { io.disconnect(); if (raf) { cancelAnimationFrame(raf); show(ref.current ? ref.current.dataset.value : text); } };
  }, [text]);
  return <span ref={ref} data-value={text} className={className}>{text}</span>;
}
