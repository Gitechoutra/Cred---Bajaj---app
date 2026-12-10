import { useEffect, useState } from "react";
import { Link } from "react-router";
import { ArrowRight, BarChart3, CreditCard, Gift, Landmark } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtINR } from "../../utils/format";
import { Card, Skeleton } from "../../components/ui";
import { DueList } from "./NotificationsPage";

const inr = (v) => fmtINR(v, { decimals: 0 });

/** Home: totals across cards, loans, spending and rewards, and what is due next (GET /dashboard). */
export function HomeMoney({ version }) {
  const { api } = useAuth();
  const [d, setD] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { api("/dashboard").then((r) => { setFailed(!r.ok); if (r.ok) setD(r.data); }); }, [api, version]);
  if (failed && !d) return null;                       // the rest of Home still works
  const c = d?.cards, l = d?.loans;
  const tiles = d && [
    { to: "/dashboard/cards", icon: CreditCard, label: "Card outstanding", value: c.outstanding === null ? "—" : inr(c.outstanding),
      sub: c.available_credit !== null ? `${inr(c.available_credit)} available credit` : c.count ? "Add credit limits to see what's available" : "Link a card" },
    { to: "/dashboard/loans", icon: Landmark, label: "Loans & EMIs", value: l.count ? inr(l.outstanding) : "—",
      sub: l.count ? (l.overdue ? `${l.overdue} overdue` : `${inr(l.monthly_emi)} a month`) : "Add a loan or EMI", alert: l.overdue > 0 },
    { to: "/dashboard/insights", icon: BarChart3, label: "Spent this month", value: inr(d.spend.month),
      sub: Number(d.spend.previous) > 0 ? `${inr(d.spend.previous)} last month` : d.credit_score ? `Credit score ${d.credit_score.score}` : "See insights" },
    { to: "/dashboard/rewards", icon: Gift, label: "Rewards", value: `${Number(d.rewards.points).toLocaleString("en-IN")} pts`,
      sub: d.rewards.offers ? `${d.rewards.offers} offer${d.rewards.offers === 1 ? "" : "s"} for you` : "Points and invites" },
  ];
  return (
    <section aria-labelledby="ym-h" className="mb-10">
      <h2 id="ym-h" className="text-lg font-bold text-fg mb-4">Your money</h2>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        {!tiles ? [0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-32" />) : tiles.map((t) => (
          <Link key={t.to} to={t.to} className="min-w-0 p-4 rounded-[var(--radius-card)] bg-surface border border-line shadow-[var(--shadow-card)] hover:border-mint-600/50 transition-colors">
            <span className="w-9 h-9 rounded-xl bg-accent-soft flex items-center justify-center"><t.icon className="w-[18px] h-[18px] text-accent" aria-hidden /></span>
            <p className="text-xs text-muted mt-3">{t.label}</p>
            <p className="text-lg sm:text-xl font-extrabold text-fg tabular tracking-tight truncate">{t.value}</p>
            <p className={`text-xs mt-0.5 ${t.alert ? "text-danger-fg font-semibold" : "text-muted"}`}>{t.sub}</p>
          </Link>
        ))}
      </div>
      {d?.dues.length > 0 && (
        <Card className="p-5 sm:p-6 mt-4">
          <div className="flex items-center justify-between gap-3 mb-1">
            <h3 className="text-lg font-bold text-fg">Coming up</h3>
            {d.dues_total > 4 && <Link to="/dashboard/insights" className="text-sm font-semibold text-accent hover:underline underline-offset-4 inline-flex items-center gap-1">All {d.dues_total} <ArrowRight className="w-3.5 h-3.5" aria-hidden /></Link>}
          </div>
          <DueList dues={d.dues.slice(0, 4)} />
        </Card>
      )}
    </section>
  );
}
