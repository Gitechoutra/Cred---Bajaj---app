import { Link } from "react-router";
import { ArrowRight, ChevronRight, Plus } from "lucide-react";
import { fmtINR } from "../../utils/format";
import { dueLabel } from "../../utils/loans";
import { Skeleton } from "../../components/ui";

const SHOWN = 4;
const inr = (v) => fmtINR(v, { decimals: Number(v) % 1 ? 2 : 0 });

/** Where a due is paid. A card bill opens the pay form for that card; loan EMIs are recorded, not paid, in Kredo. */
function target(x, cards) {
  if (x.type !== "CARD_BILL") return x.path;
  const c = (cards || []).find((k) => x.title === `${k.provider.name} card •••• ${k.last4}`);
  return c ? `/dashboard/bill-pay/credit_card?issuer=${encodeURIComponent(c.provider.code)}&last4=${c.last4}` : x.path;
}
const shortTitle = (x) => x.title.replace(/ card •••• \d{4}$/, "");

/** Urgency of one due: overdue, due within 5 days, or later. */
const urgency = (x) => (x.days_left < 0 ? "late" : x.days_left <= 5 ? "soon" : "later");
const TONE = { late: "bg-coral-300", soon: "bg-gold-300", later: "bg-mint-400/70" };
const LABEL = { late: "Overdue", soon: "Within 5 days", later: "Later" };

/** One thin bar split by how urgent the money is. Only dues with an amount count; the legend names each part. */
function UrgencyBar({ dues }) {
  const parts = ["late", "soon", "later"].map((k) => ({ k, v: dues.filter((x) => x.amount != null && urgency(x) === k).reduce((s, x) => s + Number(x.amount), 0) })).filter((p) => p.v > 0);
  const sum = parts.reduce((s, p) => s + p.v, 0);
  if (!sum || parts.length < 2) return null;
  return (
    <div className="mt-4">
      <div className="flex h-1.5 gap-[3px] rounded-full overflow-hidden" role="img"
        aria-label={parts.map((p) => `${LABEL[p.k]} ${inr(p.v)}`).join(", ")}>
        {parts.map((p) => <span key={p.k} className={`grow-x h-full rounded-full ${TONE[p.k]}`} style={{ width: `${(p.v / sum) * 100}%` }} />)}
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-xs text-white/65" aria-hidden>
        {parts.map((p) => <span key={p.k} className="inline-flex items-center gap-1.5"><span className={`w-2 h-2 rounded-full ${TONE[p.k]}`} />{LABEL[p.k]} <span className="text-white/90 font-semibold tabular">{inr(p.v)}</span></span>)}
      </div>
    </div>
  );
}

const GO = "btn-shine relative flex items-center justify-between gap-3 w-full min-h-[52px] px-4 sm:px-5 rounded-2xl bg-mint-600 text-ink-950 font-bold text-[15px] hover:bg-mint-400 active:translate-y-px transition-[background-color,translate] duration-200 focus-visible:outline-white";

/** Home: what you owe, on Kredo's forest statement panel (`d` is GET /dashboard). One button pays the soonest. */
export function DueSlip({ d, cards, failed }) {
  if (failed && !d) return null;
  if (!d) return <Skeleton className="h-72 !rounded-[var(--radius-card)] mb-10" />;
  const dues = d.dues, known = dues.filter((x) => x.amount != null), blank = dues.length - known.length;
  const total = known.reduce((s, x) => s + Number(x.amount), 0);
  const next = dues.find((x) => x.type !== "TRACKED_LOAN") || dues[0];
  const more = d.dues_total - Math.min(SHOWN, dues.length);
  const partial = d.dues_total > dues.length;
  return (
    <section data-atom aria-label="What you owe" className="statement relative mb-10 rounded-[var(--radius-card)] overflow-hidden text-white p-5 sm:p-6">
      <div className="relative">
        <div className="flex items-center justify-between gap-3">
          <p className="t-eyebrow !text-mint-300/90">{dues.length === 0 ? "Total due" : partial ? `Next ${dues.length} bills due` : "Total due"}</p>
          {d.overdue > 0 && <span className="inline-flex items-center h-6 px-2.5 rounded-full bg-coral-300/15 text-coral-200 text-xs font-semibold">{d.overdue} overdue</span>}
        </div>
        {dues.length === 0 ? (
          <>
            <p className="t-amount text-[34px] leading-tight mt-1">Nothing due</p>
            <p className="text-sm text-white/65 mt-1 max-w-sm">Add your card bills and billers to see everything you owe here.</p>
          </>
        ) : (
          <>
            <p className="t-amount text-[40px] sm:text-[46px] leading-[1.05] mt-1">{known.length ? inr(total) : "Amount not added"}</p>
            {blank > 0 && known.length > 0 && <p className="text-[13px] text-white/60 mt-1">{blank === 1 ? "1 bill has" : `${blank} bills have`} no amount yet</p>}
            <UrgencyBar dues={dues} />
            <ul className="mt-4 divide-y divide-white/10 border-y border-white/10">
              {dues.slice(0, SHOWN).map((x, i) => (
                <li key={x.path + x.title + i}>
                  <Link to={target(x, cards)} className="group flex items-center gap-3 min-h-[54px] py-1.5 -mx-2 px-2 rounded-xl hover:bg-white/[0.04] transition-colors focus-visible:outline-white">
                    <span aria-hidden className={`w-1.5 h-8 rounded-full shrink-0 ${TONE[urgency(x)]}`} />
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold text-[15px] truncate">{x.title.replace(/ card •••• (\d{4})$/, " •• $1")}</span>
                      <span className={`block text-[13px] ${x.days_left <= 1 ? "font-semibold text-coral-200" : "text-white/60"}`}>{dueLabel(x.days_left)}</span>
                    </span>
                    <span className="font-bold tabular whitespace-nowrap">{x.amount != null ? inr(x.amount) : "—"}</span>
                    <ChevronRight className="w-4 h-4 text-white/40 shrink-0" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
            {more > 0 && <Link to="/dashboard/insights" className="inline-flex items-center min-h-11 text-sm font-semibold text-mint-300 hover:underline underline-offset-4">See all {d.dues_total}</Link>}
          </>
        )}
        <div className="mt-4">
          {next ? (
            <Link to={target(next, cards)} data-magnetic className={GO}>
              <span className="min-w-0 truncate">{next.type === "TRACKED_LOAN" ? "Open" : "Pay"} {shortTitle(next)}</span>
              <span className="flex items-center gap-2 shrink-0 tabular">{next.amount != null && inr(next.amount)}<ArrowRight className="w-5 h-5" aria-hidden /></span>
            </Link>
          ) : <Link to="/dashboard/bill-pay" data-magnetic className={GO}>Add or pay a bill<Plus className="w-5 h-5" aria-hidden /></Link>}
        </div>
      </div>
    </section>
  );
}
