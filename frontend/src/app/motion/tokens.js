/* Kredo's motion tokens — the one place durations, curves and distances are set. motion.css carries the same values as
   CSS variables (--dur-*, --ease-out-soft, --ease-in-out); keep the two in step. */

/** Durations in ms: feedback · small change · change · entrance · long entrance. */
export const DUR = { xs: 120, sm: 200, md: 320, lg: 560, xl: 800 };

/** Main easing (most movement) and the in-out curve (things that travel and stop). */
export const EASE = "cubic-bezier(0.22, 1, 0.36, 1)";
export const EASE_IN_OUT = "cubic-bezier(0.65, 0, 0.35, 1)";
export const EASE_CURVE = [0.22, 1, 0.36, 1];
export const EASE_IN_OUT_CURVE = [0.65, 0, 0.35, 1];

/** Lists: 60ms between items, never more than 400ms in all. */
export const STAGGER = 60;
export const STAGGER_MAX = 400;
export const staggerDelay = (i, step = STAGGER) => Math.min(i * step, STAGGER_MAX);

/** Entrances rise this far; exits run about 30% faster than entrances. */
export const RISE = 20;
export const exitDuration = (enter) => Math.round(enter * 0.7);

/** Card visuals tilt at most this much (desktop mouse only). Decorative parallax moves at most 40px. */
export const TILT_MAX_DEG = 3;
export const PARALLAX_MAX = 40;
