import { useRef } from "react";
import { motion, useReducedMotion, useScroll, useTransform } from "motion/react";
import { EASE_CURVE } from "./curve";

/** A headline whose words rise out of their own line, one after another. `parts` = [text | { text, className }]. */
export function RisingWords({ parts, delay = 0 }) {
  const reduce = useReducedMotion();
  return parts.flatMap((p) => (p.text ?? p).split(" ").filter(Boolean).map((word) => ({ word, cls: p.className || "" }))).map(({ word, cls }, i) => (
    <span key={i}>
      <span className="inline-block overflow-hidden align-bottom pb-[0.14em] -mb-[0.14em]">
        <motion.span className={`inline-block origin-bottom-left ${cls}`} initial={reduce ? { opacity: 0 } : { y: "110%" }} animate={{ y: 0, opacity: 1 }}
          transition={{ duration: reduce ? 0.2 : 0.56, delay: reduce ? 0 : delay + Math.min(i * 0.05, 0.4), ease: EASE_CURVE }}>{word}</motion.span>
      </span>{" "}
    </span>
  ));
}

function Word({ p, range, children }) {
  const opacity = useTransform(p, range, [0.14, 1]);
  return <motion.span style={{ opacity }}>{children} </motion.span>;
}

/** Text that lights up word by word as it is scrolled towards the middle of the screen. */
export function ScrollWords({ text }) {
  const ref = useRef(null);
  const reduce = useReducedMotion();
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 0.95", "start 0.6"] });
  const words = text.split(" ");
  return (
    <span ref={ref} className="block">
      {reduce ? text : words.map((w, i) => <Word key={i} p={scrollYProgress} range={[i / (words.length + 2), (i + 3) / (words.length + 2)]}>{w}</Word>)}
    </span>
  );
}
