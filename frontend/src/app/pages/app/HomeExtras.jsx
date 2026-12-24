import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ArrowRight, ChevronLeft, ChevronRight, CreditCard, Gift, Plus, ReceiptText, ScanLine } from "lucide-react";
import { CardPreview } from "../../components/CardPreview";
import { Skeleton } from "../../components/ui";
import { KredoCoin } from "./KredoCoin";
import { fmtINR } from "../../utils/format";

/** Where one card's bill is paid (the existing card bill form, with this card chosen). */
export const payCardPath = (c) => `/dashboard/bill-pay/credit_card?issuer=${encodeURIComponent(c.provider.code)}&last4=${c.last4}`;

/** "X days left" / "Due today" / "Overdue" for a due date `days` away. */
export function dueBadge(days) {
  if (days == null) return null;
  if (days < 0) return { text: `Overdue by ${-days} day${days === -1 ? "" : "s"}`, tone: "danger" };
  if (days === 0) return { text: "Due today", tone: "danger" };
  return { text: `${days} day${days === 1 ? "" : "s"} left`, tone: days <= 5 ? "warning" : "neutral" };
}
const BADGE = { danger: "bg-danger-soft text-danger-fg", warning: "bg-warning-soft text-warning-fg", neutral: "bg-surface-2 text-muted" };
export function DueBadge({ days }) {
  const b = dueBadge(days);
  return b ? <span className={`inline-flex items-center h-6 px-2 rounded-full text-xs font-semibold ${BADGE[b.tone]}`}>{b.text}</span> : null;
}

/** Member since and the Kredo Coins balance (from GET /dashboard). */
export function MemberLine({ createdOn, rewards }) {
  const since = createdOn ? new Date(createdOn).toLocaleDateString("en-IN", { month: "short", year: "numeric" }) : null;
  return (
    <div className="flex flex-wrap items-center gap-2 mt-1.5">
      {since && <span className="text-xs text-muted">Member since {since}</span>}
      {rewards === undefined ? <Skeleton className="h-6 w-28 rounded-full" /> : rewards?.enabled && (
        <Link to="/dashboard/rewards" aria-label={`${rewards.points} Kredo Coins. Open rewards`}
          className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border border-line bg-surface text-xs font-semibold text-fg
            hover:border-mint-600/40 transition-colors">
          <KredoCoin className="w-4 h-4" />
          <span className="tabular">{Number(rewards.points).toLocaleString("en-IN")}</span> Kredo Coins
        </Link>
      )}
    </div>
  );
}

/** Pay now and the three quick actions. `payNow` is where the most urgent due is paid. */
export function QuickActions({ payNow }) {
  const items = [
    { to: "/dashboard/scanner", label: "Scan & pay", icon: ScanLine },
    { to: "/dashboard/bill-pay", label: "Pay bills", icon: ReceiptText },
    { to: "/dashboard/rewards", label: "Rewards", icon: Gift },
  ];
  return (
    <section aria-label="Quick actions" className="mb-8">
      <ul className="grid grid-cols-4 gap-2 sm:gap-3">
        <li>
          <Link to={payNow} data-magnetic className="h-full min-h-[84px] sm:min-h-[64px] flex flex-col sm:flex-row items-center justify-center sm:justify-start gap-1.5 sm:gap-3 sm:px-4 rounded-2xl bg-mint-600 text-on-primary
            text-xs sm:text-sm font-bold hover:bg-mint-700 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mint-500/50 focus-visible:ring-offset-2">
            <span className="w-9 h-9 rounded-xl bg-white/25 flex items-center justify-center shrink-0" aria-hidden><CreditCard className="w-[18px] h-[18px]" /></span>Pay now
          </Link>
        </li>
        {items.map((a) => (
          <li key={a.to}>
            <Link to={a.to} className="lift h-full min-h-[84px] sm:min-h-[64px] flex flex-col sm:flex-row items-center justify-center sm:justify-start gap-1.5 sm:gap-3 sm:px-4 rounded-2xl border border-line bg-surface
              text-xs sm:text-sm font-semibold text-fg hover:border-line-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mint-500/50">
              <span className="w-9 h-9 rounded-xl bg-accent-soft text-accent flex items-center justify-center shrink-0" aria-hidden><a.icon className="w-[18px] h-[18px]" /></span>
              {a.label}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** "Your cards": a swipeable row that snaps card by card, with dots, arrows on wider screens and View all. */
export function CardsCarousel({ cards, holder }) {
  const track = useRef(null);
  const [at, setAt] = useState(0);
  const list = cards || [];

  // The dot follows whichever card is mostly in view.
  useEffect(() => {
    const el = track.current;
    if (!el || list.length < 2) return undefined;
    const io = new IntersectionObserver((entries) => {
      entries.forEach((e) => { if (e.isIntersecting) setAt(Number(e.target.dataset.index)); });
    }, { root: el, threshold: 0.6 });
    [...el.children].forEach((c) => io.observe(c));
    return () => io.disconnect();
  }, [list.length]);

  const go = (i) => {
    const el = track.current?.children[Math.max(0, Math.min(list.length - 1, i))];
    el?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "nearest", inline: "start" });
  };

  return (
    <section aria-labelledby="yc-h" className="mb-10">
      <div className="flex items-center justify-between gap-3 mb-4">
        <h2 id="yc-h" className="t-section">Your cards</h2>
        <div className="flex items-center gap-2">
          {list.length > 1 && (
            <span className="hidden sm:flex gap-1">
              <button type="button" onClick={() => go(at - 1)} disabled={at === 0} aria-label="Previous card"
                className="w-11 h-11 rounded-full border border-line bg-surface flex items-center justify-center text-muted hover:text-fg disabled:opacity-40">
                <ChevronLeft className="w-4 h-4" aria-hidden /></button>
              <button type="button" onClick={() => go(at + 1)} disabled={at === list.length - 1} aria-label="Next card"
                className="w-11 h-11 rounded-full border border-line bg-surface flex items-center justify-center text-muted hover:text-fg disabled:opacity-40">
                <ChevronRight className="w-4 h-4" aria-hidden /></button>
            </span>
          )}
          <Link to="/dashboard/cards" className="text-sm font-semibold text-accent hover:underline underline-offset-4 inline-flex items-center gap-1 min-h-[44px]">
            View all <ArrowRight className="w-3.5 h-3.5" aria-hidden />
          </Link>
        </div>
      </div>
      {cards === null ? <Skeleton className="h-[200px] max-w-[360px] rounded-[22px]" /> : list.length === 0 ? (
        <Link to="/dashboard/cards" className="flex items-center gap-3 p-5 rounded-[var(--radius-card)] border-2 border-dashed border-line-strong text-sm font-semibold text-fg hover:border-mint-600/50">
          <Plus className="w-5 h-5 text-accent" aria-hidden /> Add your first credit card
        </Link>
      ) : (
        <>
          <ul ref={track} aria-label="Your cards" tabIndex={0}
            className="flex gap-4 overflow-x-auto snap-x snap-mandatory scroll-smooth pb-2 -mx-4 px-4 sm:mx-0 sm:px-0 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden
              focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mint-500/50 rounded-[22px]">
            {list.map((c, i) => (
              <li key={c.card_id} data-index={i} className="snap-start shrink-0 w-[86%] xs:w-[340px]" aria-label={`Card ${i + 1} of ${list.length}`}>
                <Link to={`/dashboard/cards/${c.card_id}`} className="block rounded-[22px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mint-500/60">
                  <CardPreview last4={c.last4} network={c.network} name={holder} issuer={c.provider.name} brand={c.provider.brand_color} className="!max-w-none" />
                </Link>
                <div className="flex items-center justify-between gap-2 mt-3 px-1">
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-fg truncate">{c.nickname || c.provider.short_name} {c.masked_number}</span>
                    <span className="block text-xs text-muted">
                      {c.bill && c.bill.status !== "PAID" ? <>{fmtINR(c.bill.remaining)} due</> : c.is_primary ? "Primary card" : "No bill due"}
                    </span>
                  </span>
                  {c.bill && c.bill.status !== "PAID" && <DueBadge days={c.bill.days_left} />}
                </div>
              </li>
            ))}
          </ul>
          {list.length > 1 && (
            <div className="flex justify-center gap-1.5 mt-2" role="tablist" aria-label="Choose a card">
              {list.map((c, i) => (
                <button key={c.card_id} type="button" role="tab" aria-selected={i === at} aria-label={`Card ${i + 1}`} onClick={() => go(i)}
                  className="p-2 -m-1 flex items-center justify-center min-w-[24px] min-h-[24px]">
                  <span className={`block h-1.5 rounded-full transition-[width,background-color] duration-200 ${i === at ? "w-5 bg-mint-600" : "w-1.5 bg-line-strong"}`} />
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </section>
  );
}
