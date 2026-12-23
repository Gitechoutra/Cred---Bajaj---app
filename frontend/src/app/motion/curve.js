/** Kredo's easing and spring as motion/react wants them (tokens.js is the source; motion.css has the CSS form). */
export { EASE_CURVE, EASE_IN_OUT_CURVE } from "./tokens";
/** Critically damped: settles without overshooting (no bounce). */
export const SPRING = { type: "spring", stiffness: 420, damping: 44 };
