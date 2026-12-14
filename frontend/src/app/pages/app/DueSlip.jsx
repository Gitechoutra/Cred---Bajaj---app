import { Link } from "react-router";
import { motion } from "motion/react";
import { ArrowRight, ChevronRight, Plus } from "lucide-react";
import { fmtINR } from "../../utils/format";
import { dueLabel } from "../../utils/loans";
import { Skeleton } from "../../components/ui";
import { CountUp } from "./HomeWidgets";

const SHOWN = 4;
const inr = (v) => fmtINR(v, { decimals: Number(v) % 1 ? 2 : 0 });

/** Where a due is paid. A card bill opens the pay form for that card; loan EMIs are recorded, not paid, in Kredo. */
function target(x, cards) {
  if (x.type !== "CARD_BILL") return x.path;
  const c = (cards || []).find((k) => x.title === `${k.provider.name} card •••• ${k.last4}`);
  return c ? `/dashboard/bill-pay/credit_card?issuer=${encodeURIComponent(c.provider.code)}&last4=${c.last4}` : x.path;
}
const shortTitle = (x) => x.title.replace(/ card •••• \d{4}$/, "");

function Pocket({ children }) {
  return (
    <div className="relative -mx-3 -mt-4 rounded-t-xl rounded-b-[26px] p-3.5 border border-[#30473b] bg-[linear-gradient(#1c2e25,#132019)] shadow-[0_-10px_18px_-8px_rgb(0_0_0/0.45)]">
      <span aria-hidden className="pointer-events-none absolute inset-[5px] rounded-t-lg rounded-b-[21px] border border-dashed border-[#3d574a]" />
      {children}
    </div>
  );
}
const GO = "btn-shine relative flex items-center justify-between gap-3 w-full min-h-[54px] px-4 sm:px-5 rounded-2xl bg-[#00D9A3] text-[#04120c] font-extrabold text-[16px] shadow-[inset_0_-3px_0_#00a67d] active:translate-y-0.5 active:shadow-none transition-transform focus-visible:outline-white";

/** Home: what you owe, on a paper slip in a dark wallet (`d` is GET /dashboard). One button pays the soonest. */
export function DueSlip({ d, cards, failed }) {
  if (failed && !d) return null;
  if (!d) return <Skeleton className="h-72 !rounded-[26px] mb-10" />;
  const dues = d.dues, known = dues.filter((x) => x.amount != null), blank = dues.length - known.length;
  const total = known.reduce((s, x) => s + Number(x.amount), 0);
  const next = dues.find((x) => x.type !== "TRACKED_LOAN") || dues[0];
  const more = d.dues_total - Math.min(SHOWN, dues.length);
  const partial = d.dues_total > dues.length;
  return (
    <section data-atom aria-label="What you owe" className="mb-10 px-3 max-w-xl">
      <motion.div initial={{ y: 56 }} animate={{ y: 0 }} transition={{ duration: 0.7, ease: [0.2, 0.9, 0.2, 1] }}
        className="rounded-t-[16px] bg-[#f0ede2] text-[#15201a] px-4 sm:px-5 pt-5 pb-8">
        {dues.length === 0 ? (
          <>
            <p className="text-sm text-[#5d665f]">Total due</p>
            <p className="text-[34px] leading-tight font-black tracking-[-0.03em]">Nothing due</p>
            <p className="text-sm text-[#5d665f] mt-1">Add your card bills and billers to see everything you owe here.</p>
          </>
        ) : (
          <>
            <p className="text-sm text-[#5d665f]">{partial ? `Next ${dues.length} bills due` : "Total due"}{d.overdue > 0 && <span className="font-bold text-[#b23a08]"> · {d.overdue} overdue</span>}</p>
            <p className="text-[44px] leading-[1.05] font-black tracking-[-0.04em] tabular">{known.length ? <CountUp value={total} format={(v) => inr(Number(v) === total ? total : Math.round(v))} /> : "Amount not added"}</p>
            {blank > 0 && known.length > 0 && <p className="text-[13px] text-[#5d665f] mt-1">{blank === 1 ? "1 bill has" : `${blank} bills have`} no amount yet</p>}
            <ul className="mt-3.5">
              {dues.slice(0, SHOWN).map((x, i) => (
                <li key={x.path + x.title + i} className="border-t border-dashed border-[#bdb8a5]">
                  <Link to={target(x, cards)} className="flex items-center gap-3 min-h-[54px] py-1.5 focus-visible:outline-[#15201a]">
                    <span className="min-w-0 flex-1">
                      <span className="block font-semibold text-[15px] truncate">{x.title.replace(/ card •••• (\d{4})$/, " •• $1")}</span>
                      <span className={`block text-[13px] ${x.days_left <= 1 ? "font-bold text-[#b23a08]" : "text-[#5d665f]"}`}>{dueLabel(x.days_left)}</span>
                    </span>
                    <span className="font-extrabold tabular whitespace-nowrap">{x.amount != null ? inr(x.amount) : "—"}</span>
                    <ChevronRight className="w-4 h-4 text-[#5d665f] shrink-0" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
            {more > 0 && <Link to="/dashboard/insights" className="inline-flex items-center min-h-11 text-sm font-bold underline underline-offset-4">See all {d.dues_total}</Link>}
          </>
        )}
      </motion.div>
      <Pocket>
        {next ? (
          <Link to={target(next, cards)} data-magnetic className={GO}>
            <span className="min-w-0 truncate">{next.type === "TRACKED_LOAN" ? "Open" : "Pay"} {shortTitle(next)}</span>
            <span className="flex items-center gap-2 shrink-0 tabular">{next.amount != null && inr(next.amount)}<ArrowRight className="w-5 h-5" aria-hidden /></span>
          </Link>
        ) : <Link to="/dashboard/bill-pay" data-magnetic className={GO}>Add or pay a bill<Plus className="w-5 h-5" aria-hidden /></Link>}
      </Pocket>
    </section>
  );
}
