import { useEffect, useState } from "react";
import { Link } from "react-router";
import { animate, motion, useReducedMotion } from "motion/react";
import { ArrowUpRight, CalendarClock, CreditCard, Landmark } from "lucide-react";
import { fmtINR } from "../../utils/format";
import { Skeleton } from "../../components/ui";
import { useAuth } from "../../context/AuthContext";

const EASE = [0.22, 1, 0.36, 1];
const num = (v) => (v === null || v === undefined || v === "" ? null : Number(v));

/** Stagger container + item for section entrances. */
export const list = { hidden: {}, show: { transition: { staggerChildren: 0.07 } } };
export const item = {
  hidden: { opacity: 0, y: 14 },
  show: { opacity: 1, y: 0, transition: { duration: 0.45, ease: EASE } },
};

/** Animates a number from 0 to `value` once; null renders the formatter's placeholder. */
export function CountUp({ value, format = (n) => n, duration = 0.9 }) {
  const reduce = useReducedMotion();
  const target = num(value);
  const [n, setN] = useState(reduce || target === null ? target : 0);
  useEffect(() => {
    if (target === null || reduce) { setN(target); return; }
    const c = animate(0, target, { duration, ease: EASE, onUpdate: setN });
    return () => c.stop();
  }, [target, reduce, duration]);
  return <>{format(n)}</>;
}

/* ── Money transfer tiles ───────────────────────────────────────────────── */

const tileBase = "group relative overflow-hidden flex flex-col justify-between gap-4 h-full min-h-[150px] p-5 rounded-[var(--radius-card)]";

/** Transfer to self: credit card → own bank account (the /card-transfers service). Shows availability. */
export function TransferTile() {
  const { api } = useAuth();
  const [cfg, setCfg] = useState(null);
  useEffect(() => { api("/card-transfers/config").then((r) => setCfg(r.ok ? r.data : { available: false })); }, [api]);
  return (
    <motion.div variants={item} whileHover={{ y: -3 }} transition={{ type: "spring", stiffness: 300, damping: 22 }} className="h-full">
      <Link to="/dashboard/self-transfer" data-tilt className={`${tileBase} bg-surface border border-line shadow-[var(--shadow-card)] hover:border-mint-600/50 transition-colors`}>
        <div className="relative flex items-start justify-between">
          <span className="w-11 h-11 rounded-xl bg-accent-soft flex items-center justify-center">
            <Landmark className="w-5 h-5 text-accent" aria-hidden />
          </span>
          <ArrowUpRight className="w-4 h-4 text-subtle group-hover:text-accent transition-colors" aria-hidden />
        </div>
        <div className="relative min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">Transfer to self</p>
          <p className="text-lg font-extrabold tracking-tight text-fg mt-0.5 leading-tight">Card → your bank</p>
          {cfg === null ? <Skeleton className="h-4 w-36 mt-1" /> : (
            <p className={`text-xs mt-1 truncate ${cfg.available ? "text-muted" : "text-warning-fg font-semibold"}`}>
              {cfg.available ? "To your own verified bank account" : "Not available yet"}
            </p>
          )}
        </div>
      </Link>
    </motion.div>
  );
}

/** Cards: a fanned stack of the linked cards in their issuer colours; fans out on hover. */
export function CardsTile({ cards }) {
  const primary = cards?.find((c) => c.is_primary) || cards?.[0];
  const stack = (cards || []).slice(0, 3);
  // The most urgent unpaid card bill, if any.
  const due = (cards || []).filter((c) => c.bill && c.bill.status !== "PAID")
    .sort((a, b) => a.bill.due_date.localeCompare(b.bill.due_date))[0];
  // What is owed on each card (its open bill, from the server) and in total.
  const known = (cards || []).filter((c) => c.outstanding != null);
  const total = known.reduce((sum, c) => sum + Number(c.outstanding), 0);
  return (
    <motion.div variants={item} whileHover="hover" initial="rest" animate="rest" className="@container h-full">
      <motion.div variants={{ rest: { y: 0 }, hover: { y: -3 } }} transition={{ type: "spring", stiffness: 300, damping: 22 }} className="h-full">
        <Link to="/dashboard/cards" data-tilt className={`${tileBase} bg-surface border border-line shadow-[var(--shadow-card)] hover:border-mint-600/50 transition-colors`}>
          <div className="relative flex items-start justify-between">
            <span className="w-11 h-11 rounded-xl bg-accent-soft flex items-center justify-center">
              <CreditCard className="w-5 h-5 text-accent" aria-hidden />
            </span>
            <ArrowUpRight className="w-4 h-4 text-subtle group-hover:text-accent transition-colors" aria-hidden />
          </div>
          <span aria-hidden className="hidden @[300px]:block absolute right-5 bottom-5 w-[104px] h-[64px]">
            {stack.map((c, i) => (
              <motion.span key={c.card_id} className="absolute left-0 bottom-0 w-[84px] h-[54px] rounded-lg ring-1 ring-white/10 shadow-md"
                style={{ background: `linear-gradient(135deg, ${c.provider.brand_color || "#00614B"}, #0A0F0D)`, zIndex: stack.length - i }}
                variants={{ rest: { rotate: -3 + i * 4, x: i * 7, y: i * -3 }, hover: { rotate: -6 + i * 7, x: i * 10, y: i * -4 } }}
                transition={{ type: "spring", stiffness: 260, damping: 20 }}>
                <span className="absolute left-2.5 top-2.5 w-4 h-3 rounded-[3px] bg-[linear-gradient(135deg,#F2DFA8,#9C8650)]" />
                <span className="absolute left-2.5 bottom-1.5 text-[8px] font-mono text-white/80 tabular">•••• {c.last4}</span>
              </motion.span>
            ))}
            {cards?.length === 0 && <span className="absolute left-0 bottom-0 w-[84px] h-[54px] rounded-lg border-2 border-dashed border-line-strong" />}
          </span>
          <div className="relative min-w-0 @[300px]:pr-28">
            <p className="text-xs font-semibold uppercase tracking-[0.14em] text-muted">Cards</p>
            {cards === null ? <Skeleton className="h-7 w-28 mt-1" /> : (
              <>
                <p className="flex flex-wrap items-baseline gap-x-1.5 mt-0.5">
                  <span className="text-[28px] leading-none font-extrabold tabular tracking-tight text-fg"><CountUp value={cards.length} /></span>
                  <span className="text-sm text-muted">{cards.length === 1 ? "card linked" : "cards linked"}</span>
                </p>
                {known.length > 0 && (
                  <p className="text-sm mt-1.5 line-clamp-2" title={known.map((c) => `${c.provider.short_name} ${c.masked_number}: ${fmtINR(c.outstanding)}`).join(" · ")}>
                    <span className="font-bold text-fg tabular">{fmtINR(total, { decimals: 0 })}</span>
                    <span className="text-muted"> outstanding</span>
                    {cards.length > 1 && <span className="text-muted"> · {known.map((c) => `${c.provider.short_name} ${fmtINR(c.outstanding, { decimals: 0 })}`).join(" · ")}</span>}
                  </p>
                )}
                {due ? (
                  <p className={`text-xs mt-1 font-semibold ${due.bill.days_left < 0 ? "text-danger-fg" : due.bill.days_left <= 5 ? "text-warning-fg" : "text-muted"}`}>
                    {fmtINR(due.bill.remaining, { decimals: 0 })} due · {due.provider.short_name} · {
                      due.bill.days_left < 0 ? "overdue" : due.bill.days_left === 0 ? "today" : `in ${due.bill.days_left}d`}
                  </p>
                ) : (
                  <p className="text-xs text-muted mt-1">
                    {primary ? `Primary · ${primary.provider.short_name} ${primary.masked_number}` : "Link a card to track its bills"}
                  </p>
                )}
              </>
            )}
          </div>
        </Link>
      </motion.div>
    </motion.div>
  );
}

/* ── Loans ──────────────────────────────────────────────────────────────── */

const RING_TONE = { danger: "#EF4444", warning: "#F59E0B", neutral: "#00C594", success: "#00C594" };

/** Countdown ring over a 30-day cycle: fuller = closer to the due date. */
export function DueRing({ days, tone, size = 48 }) {
  const r = 20, c = 2 * Math.PI * r;
  if (days === null) {
    return (
      <span style={{ width: size, height: size }} className="shrink-0 flex items-center justify-center rounded-full border-2 border-dashed border-line-strong">
        <CalendarClock className="w-[18px] h-[18px] text-subtle" aria-hidden />
      </span>
    );
  }
  const fill = days < 0 ? 1 : Math.min(1, Math.max(0.04, (30 - Math.min(days, 30)) / 30));
  return (
    <span style={{ width: size, height: size }} className="relative shrink-0 block" aria-hidden>
      <svg viewBox="0 0 48 48" className="w-full h-full -rotate-90">
        <circle cx="24" cy="24" r={r} fill="none" stroke="var(--le-surface-2)" strokeWidth="4.5" />
        <motion.circle cx="24" cy="24" r={r} fill="none" stroke={RING_TONE[tone]} strokeWidth="4.5" strokeLinecap="round"
          strokeDasharray={c} initial={{ strokeDashoffset: c }} whileInView={{ strokeDashoffset: c * (1 - fill) }}
          viewport={{ once: true }} transition={{ duration: 1, ease: EASE, delay: 0.15 }} />
      </svg>
      <span className="absolute inset-0 flex flex-col items-center justify-center leading-none">
        <span className={`${size > 56 ? "text-xl" : "text-[13px]"} font-extrabold tabular text-fg`}>{Math.abs(days)}</span>
        <span className={`${size > 56 ? "text-xs" : "text-[8px]"} font-semibold uppercase text-muted mt-0.5`}>{days < 0 ? "late" : days === 1 ? "day" : "days"}</span>
      </span>
    </span>
  );
}
