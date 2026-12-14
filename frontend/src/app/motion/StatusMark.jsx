import { motion, useReducedMotion } from "motion/react";
import { EASE_CURVE } from "./curve";

const RAYS = Array.from({ length: 16 }, (_, i) => (i * 360) / 16);

/** The outcome of a payment or a setup step, drawn. `state` must be the confirmed state from the server:
 *  success · failed · cancelled · pending (still in progress). The celebration belongs to success only. */
export function StatusMark({ state, size = 96 }) {
  const reduce = useReducedMotion();
  const svg = { viewBox: "0 0 96 96", width: size, height: size, fill: "none", strokeLinecap: "round", strokeLinejoin: "round", "aria-hidden": true, className: "overflow-visible" };
  const draw = (delay, duration = 0.42) => ({ initial: reduce ? false : { pathLength: 0 }, animate: { pathLength: 1 }, transition: { duration, delay, ease: EASE_CURVE } });

  if (state === "success") {
    return (
      <svg {...svg} key="success">
        {!reduce && RAYS.map((a, i) => (
          <g key={a} transform={`rotate(${a} 48 48)`}>
            <motion.path d={i % 2 ? "M48 -2v-9" : "M48 -4v-15"} stroke={i % 2 ? "#D9BE7A" : "#00D9A3"} strokeWidth="2.5"
              initial={{ pathLength: 0, pathOffset: 0, opacity: 0 }} animate={{ pathLength: [0, 1, 0], pathOffset: [0, 0, 1], opacity: [0, 1, 0] }}
              transition={{ duration: 0.85, delay: 0.42 + (i % 4) * 0.03, ease: "easeOut" }} />
          </g>
        ))}
        {!reduce && [0, 0.18].map((d) => (
          <motion.circle key={d} cx="48" cy="48" r="46" stroke="#00D9A3" strokeWidth="1.5" initial={{ scale: 0.7, opacity: 0.6 }}
            animate={{ scale: 1.7, opacity: 0 }} transition={{ duration: 1.3, delay: 0.3 + d, ease: "easeOut" }} />
        ))}
        <motion.circle cx="48" cy="48" r="46" fill="var(--color-mint-600)" initial={reduce ? false : { scale: 0.2, opacity: 0 }} animate={{ scale: 1, opacity: 1 }}
          transition={{ type: "spring", stiffness: 260, damping: 20 }} />
        <motion.path d="M29 50l13 13 26-28" stroke="var(--le-on-primary)" strokeWidth="8" {...draw(0.26)} />
      </svg>
    );
  }
  if (state === "failed" || state === "cancelled") {
    return (
      <motion.svg {...svg} key={state} stroke={state === "failed" ? "var(--color-danger)" : "var(--le-muted)"} strokeWidth="6"
        animate={reduce || state === "cancelled" ? {} : { x: [0, -5, 5, -3, 0] }} transition={{ duration: 0.4, delay: 0.75 }}>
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
