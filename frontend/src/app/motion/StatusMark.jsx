import { motion, useReducedMotion } from "motion/react";
import { EASE_CURVE } from "./curve";

/** The outcome of a payment or a setup step, drawn. `state` must be the confirmed state from the server:
 *  success · failed · cancelled · pending (still in progress). Calm in every state: a drawn ring and mark, no bursts. */
export function StatusMark({ state, size = 96 }) {
  const reduce = useReducedMotion();
  const svg = { viewBox: "0 0 96 96", width: size, height: size, fill: "none", strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true, className: "overflow-visible" };
  const draw = (delay, duration = 0.42) => ({ initial: reduce ? false : { pathLength: 0 }, animate: { pathLength: 1 }, transition: { duration, delay, ease: EASE_CURVE } });

  if (state === "success") {
    // Ring, then fill, then tick: all settled in about 0.75s, so the details can follow within 1.2s.
    return (
      <svg {...svg} key="success">
        <g transform="rotate(-90 48 48)"><motion.circle cx="48" cy="48" r="45" stroke="var(--color-mint-600)" strokeWidth="3" {...draw(0, 0.36)} /></g>
        <motion.circle cx="48" cy="48" r="46" fill="var(--color-mint-600)" initial={reduce ? false : { scale: 0.86, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
          transition={{ duration: 0.32, delay: 0.24, ease: EASE_CURVE }} />
        <motion.path d="M29 50l13 13 26-28" stroke="var(--le-on-primary)" strokeWidth="8" {...draw(0.42, 0.32)} />
      </svg>
    );
  }
  if (state === "failed" || state === "cancelled") {
    return (
      <motion.svg {...svg} key={state} stroke={state === "failed" ? "var(--color-danger)" : "var(--le-muted)"} strokeWidth="6">
        <g transform="rotate(-90 48 48)"><motion.circle cx="48" cy="48" r="43" {...draw(0, 0.55)} /></g>
        <motion.path d="M34 34l28 28" {...draw(0.42, 0.25)} />
        <motion.path d="M62 34L34 62" {...draw(0.54, 0.25)} />
      </motion.svg>
    );
  }
  return (
    <svg {...svg} key="pending" strokeWidth="6">
      <circle cx="48" cy="48" r="43" stroke="var(--le-line)" />
      <g className="status-orbit"><circle cx="48" cy="48" r="43" stroke="var(--color-warning)" pathLength="100" strokeDasharray="26 74" /></g>
      <path d="M48 28v21l13 8" stroke="var(--color-warning)" />
    </svg>
  );
}
