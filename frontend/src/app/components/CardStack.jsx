import { motion, useReducedMotion } from "motion/react";
import { CardPreview } from "./CardPreview";

const STRIP = 52, BEHIND = 3;

/** The customer's cards as a wallet stack. Tapping a card behind brings it to the front; tapping the front card
 *  shows the next one, so every card is reachable however many there are. */
export function CardStack({ cards, frontId, onFront, holder }) {
  const reduce = useReducedMotion();
  const n = cards.length;
  const front = Math.max(0, cards.findIndex((c) => c.card_id === frontId));
  const peeks = Math.min(BEHIND, n - 1);
  const pick = (i) => onFront(cards[i === front ? (front + 1) % n : i].card_id);
  return (
    <div className="relative w-full max-w-[380px]">
      <div aria-hidden style={{ paddingTop: peeks * STRIP }}><div className="aspect-[1.586]" /></div>
      {cards.map((c, i) => {
        const depth = (i - front + n) % n;                       // 0 = front
        const shown = depth <= BEHIND;
        return (
          <motion.button key={c.card_id} type="button" onClick={() => pick(i)} disabled={n === 1} tabIndex={shown ? 0 : -1} aria-hidden={!shown || undefined}
            aria-pressed={depth === 0} aria-label={`${c.nickname || c.provider.name} card ending ${c.last4}${depth ? ", show" : ", in front"}`}
            initial={reduce ? false : { y: 40, opacity: 0 }}
            animate={{ y: (peeks - Math.min(depth, peeks)) * STRIP, scale: 1 - Math.min(depth, BEHIND) * 0.045, opacity: shown ? 1 : 0 }}
            transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 260, damping: 28 }}
            style={{ zIndex: n - depth, transformOrigin: "top center", pointerEvents: shown ? "auto" : "none" }}
            className="absolute top-0 inset-x-0 text-left rounded-[22px] disabled:cursor-default">
            <CardPreview last4={c.last4} name={c.holder_name || holder} network={c.network} brand={c.provider.brand_color} className="!max-w-none"
              issuer={c.nickname || c.provider.card_product_name || c.provider.name} peek={depth > 0}
              expiry={c.expiry_month ? `${String(c.expiry_month).padStart(2, "0")}/${String(c.expiry_year).slice(-2)}` : undefined} />
          </motion.button>
        );
      })}
    </div>
  );
}
