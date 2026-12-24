import { Link } from "react-router";
import { BarChart3, CreditCard, Landmark } from "lucide-react";
import { fmtINR } from "../../utils/format";
import { Skeleton } from "../../components/ui";
import { KredoCoin } from "./KredoCoin";

const inr = (v) => fmtINR(v, { decimals: 0 });

/** This month against last month, as two thin bars on one scale. Shown only when there is something to compare. */
function Versus({ now, before }) {
  const a = Number(now) || 0, b = Number(before) || 0, top = Math.max(a, b);
  if (!top || !b) return null;
  return (
    <div className="mt-2.5 space-y-1" role="img" aria-label={`This month ${inr(a)}, last month ${inr(b)}`}>
      <span className="block h-1 rounded-full bg-mint-600 grow-x" style={{ width: `${(a / top) * 100}%` }} />
      <span className="block h-1 rounded-full bg-line-strong grow-x" style={{ width: `${(b / top) * 100}%` }} />
    </div>
  );
}

/** Home: totals across cards, loans, spending and rewards (`d` is GET /dashboard). */
export function HomeMoney({ d, failed }) {
  if (failed && !d) return null;                       // the rest of Home still works
  const c = d?.cards, l = d?.loans;
  const tiles = d && [
    { to: "/dashboard/cards", icon: CreditCard, label: "Card outstanding", value: c.outstanding === null ? null : inr(c.outstanding),
      sub: c.available_credit !== null ? `${inr(c.available_credit)} available credit` : c.count ? "Add credit limits to see what's available" : "Link a card" },
    { to: "/dashboard/loans", icon: Landmark, label: "Loans & EMIs", value: l.count ? inr(l.outstanding) : null,
      sub: l.count ? (l.overdue ? `${l.overdue} overdue` : `${inr(l.monthly_emi)} a month`) : "Add a loan or EMI", alert: l.overdue > 0 },
    { to: "/dashboard/insights", icon: BarChart3, label: "Spent this month", value: inr(d.spend.month),
      sub: Number(d.spend.previous) > 0 ? `${inr(d.spend.previous)} last month` : d.credit_score ? `Credit score ${d.credit_score.score}` : "See insights",
      extra: <Versus now={d.spend.month} before={d.spend.previous} /> },
    { to: "/dashboard/rewards", icon: KredoCoin, plain: true, label: "Kredo Coins", value: Number(d.rewards.points).toLocaleString("en-IN"),
      sub: d.rewards.this_month > 0 ? `+${Number(d.rewards.this_month).toLocaleString("en-IN")} earned this month`
        : d.rewards.offers ? `${d.rewards.offers} offer${d.rewards.offers === 1 ? "" : "s"} for you` : "Earn 1 coin per ₹100 of bills" },
  ];
  return (
    <section aria-labelledby="ym-h" className="mb-10">
      <h2 id="ym-h" className="t-section mb-4">Your money</h2>
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-2 gap-3 sm:gap-4">
        {!tiles ? [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-36" />) : tiles.map((t) => (
          <Link key={t.to} to={t.to} data-tilt className="min-w-0 flex flex-col p-4 sm:p-5 rounded-[var(--radius-card)] bg-surface border border-line shadow-[var(--shadow-card)] transition-colors">
            <span className="flex items-center justify-between gap-2">
              <span className="t-meta font-medium">{t.label}</span>
              {t.plain ? <t.icon className="w-8 h-8 shrink-0" />
                : <span className="w-8 h-8 rounded-lg bg-accent-soft flex items-center justify-center shrink-0"><t.icon className="w-4 h-4 text-accent" aria-hidden /></span>}
            </span>
            {t.value === null
              ? <p className="text-[15px] font-semibold text-subtle mt-3">Not added</p>
              : <p className="t-amount text-xl sm:text-[22px] text-fg truncate mt-2">{t.value}</p>}
            {t.extra}
            <p className={`text-xs mt-auto pt-2 ${t.alert ? "text-danger-fg font-semibold" : "text-muted"}`}>{t.sub}</p>
          </Link>
        ))}
      </div>
    </section>
  );
}
