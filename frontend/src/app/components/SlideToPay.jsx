import { useRef, useState } from "react";
import { animate, motion, useMotionValue, useTransform } from "motion/react";
import { ArrowRight, Loader2 } from "lucide-react";

const THUMB = 54, PAD = 5;

/** Slide (or tap, or press Enter) to continue to the MPIN. It only opens the MPIN step; nothing is charged by the
 *  gesture itself, so a tap is enough and keyboard or switch users aren't left out. */
export function SlideToPay({ label, onConfirm, disabled, loading }) {
  const track = useRef(null);
  const dragged = useRef(false);
  const [room, setRoom] = useState(0);
  const x = useMotionValue(0);
  const fill = useTransform(x, (v) => v + THUMB + PAD * 2);
  const fade = useTransform(x, [0, Math.max(room, 1) * 0.6], [1, 0]);
  const off = disabled || loading;
  const measure = () => { dragged.current = false; setRoom((track.current?.clientWidth || 0) - THUMB - PAD * 2); };
  const back = () => animate(x, 0, { type: "spring", stiffness: 420, damping: 42 });

  return (
    <button ref={track} type="button" data-cursor="drag" disabled={off} aria-busy={loading || undefined}
      onPointerDown={measure} onFocus={measure} onClick={() => { if (!dragged.current) onConfirm(); dragged.current = false; }}
      className="relative w-full h-16 rounded-[20px] bg-surface-2 border border-line overflow-hidden select-none touch-pan-y disabled:opacity-60 disabled:cursor-not-allowed">
      <motion.span aria-hidden style={{ width: fill }} className="absolute inset-y-0 left-0 bg-mint-600/15" />
      <motion.span style={{ opacity: fade }} className="block pl-16 pr-4 text-[15px] font-bold text-fg tabular">{label}</motion.span>
      <motion.span aria-hidden drag={off ? false : "x"} dragConstraints={{ left: 0, right: room }} dragElastic={0} dragMomentum={false}
        onDragStart={() => { dragged.current = true; }}
        onDragEnd={() => { const done = room > 0 && x.get() > room * 0.8; back(); setTimeout(() => { dragged.current = false; }, 0); if (done) onConfirm(); }}
        style={{ x, width: THUMB, height: THUMB, left: PAD, top: PAD - 1 }}
        className="absolute rounded-2xl bg-mint-600 text-on-primary flex items-center justify-center shadow-[inset_0_-3px_0_rgb(0_0_0/0.18)]">
        {loading ? <Loader2 className="w-5 h-5 animate-spin" /> : <ArrowRight className="w-5 h-5" />}
      </motion.span>
    </button>
  );
}
