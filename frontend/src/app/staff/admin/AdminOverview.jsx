import { Link } from "react-router";
import { motion } from "motion/react";
import { Activity, AlertTriangle, ArrowRight, CheckCircle2, Clock, CreditCard, Headset, IndianRupee, RefreshCw, RotateCcw, TrendingUp, UserPlus, Users } from "lucide-react";
import { Button, Skeleton } from "../../components/ui";
import { fmtINR, timeAgo, titleCase } from "../../utils/format";
import { AreaChart, BarList, ChartFrame, Legend, StackedBars, STATUS_COLOR, StatusBar } from "./charts";
import { ErrorState, Kpi, PageTitle, Panel, Tabs, useAdmin, useFilters } from "./kit";

const inr0 = (v) => fmtINR(v, { decimals: 0 });

function Funnel({ f }) {
  const steps = [["Registered", f.registered], ["Email verified", f.email_verified], ["Card linked", f.card_linked], ["Onboarded", f.onboarded], ["Paid a bill", f.paid]];
  const top = Math.max(f.registered, 1);
  return (
    <ol className="space-y-2.5">
      {steps.map(([l, v], i) => (
        <li key={l}>
          <div className="flex items-baseline justify-between text-sm">
            <span className="text-fg font-medium">{l}</span>
            <span className="tabular text-fg font-semibold">{v}<span className="text-muted font-normal text-xs ml-1.5">{i ? `${Math.round((v / top) * 100)}%` : ""}</span></span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-surface-2 overflow-hidden" aria-hidden>
            <motion.div initial={{ width: 0 }} animate={{ width: `${(v / top) * 100}%` }} transition={{ duration: 0.8, delay: i * 0.06 }}
              className="h-full rounded-full bg-gradient-to-r from-mint-700 to-mint-400" />
          </div>
        </li>
      ))}
    </ol>
  );
}

function Health({ a }) {
  const items = [
    { label: "Tickets needing a reply", value: a.tickets.needs_reply, to: "/admin/tickets?status=OPEN", icon: Headset, bad: a.tickets.needs_reply > 0 },
    { label: "Payments stuck > 30 min", value: a.issues.stuck, to: "/admin/payments?view=issues", icon: Clock, bad: a.issues.stuck > 0 },
    { label: "Failed payments (30 days)", value: a.issues.failed, to: "/admin/payments?status=FAILED", icon: AlertTriangle, bad: a.issues.failed > 0 },
    { label: "Refunds to do manually", value: a.issues.refund_failed, to: "/admin/payments?view=issues", icon: RotateCcw, bad: a.issues.refund_failed > 0 },
  ];
  return (
    <ul className="divide-y divide-line/70">
      {items.map(({ label, value, to, icon: Icon, bad }) => (
        <li key={label}>
          <Link to={to} className="flex items-center gap-3 py-3 group">
            <span className={`w-9 h-9 rounded-xl flex items-center justify-center border ${bad ? "border-danger/30 bg-danger-soft text-danger-fg" : "border-line bg-surface-2 text-success-fg"}`}>
              {bad ? <Icon className="w-4 h-4" aria-hidden /> : <CheckCircle2 className="w-4 h-4" aria-hidden />}
            </span>
            <span className="flex-1 text-sm text-fg">{label}</span>
            <span className={`text-sm font-bold tabular ${bad ? "text-danger-fg" : "text-muted"}`}>{value}</span>
            <ArrowRight className="w-4 h-4 text-subtle group-hover:text-fg transition-colors" aria-hidden />
          </Link>
        </li>
      ))}
    </ul>
  );
}

function RecentActivity() {
  const { data, error, loading, reload } = useAdmin("/admin/audit-logs?per_page=8");
  return (
    <Panel title="Recent activity" subtitle="Latest entries in the audit trail"
      actions={<Link to="/admin/audit" className="text-xs font-semibold text-accent hover:underline">View all</Link>} bodyClass="px-5 py-2">
      {error ? <div className="py-3"><ErrorState error={error} onRetry={reload} /></div> : loading && !data ? <div className="py-3 space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}</div>
        : !data.logs.length ? <p className="py-6 text-sm text-muted text-center">No activity yet.</p> : (
          <ul className="divide-y divide-line/70">
            {data.logs.map((l) => (
              <li key={l.id} className="flex items-start gap-3 py-2.5">
                <span aria-hidden className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${l.status !== "SUCCESS" ? "bg-danger" : l.actor_role && l.actor_role !== "USER" ? "bg-gold-300" : "bg-mint-500"}`} />
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-fg font-medium truncate">{titleCase(l.action)}</span>
                  <span className="block text-xs text-muted truncate">{l.actor_email || "System"}{l.actor_role && l.actor_role !== "USER" ? ` · ${titleCase(l.actor_role)}` : ""}</span>
                </span>
                <time className="text-xs text-subtle whitespace-nowrap" dateTime={l.created_on}>{timeAgo(l.created_on)}</time>
              </li>
            ))}
          </ul>
        )}
    </Panel>
  );
}

export function AdminOverview() {
  const [f, setF] = useFilters({ days: "30" });
  const { data: a, error, loading, reload } = useAdmin(`/admin/analytics?days=${f.days}`);
  const k = a?.kpis;
  const series = a?.series || [];
  return (
    <>
      <PageTitle eyebrow="Kredo Admin" title="Overview" text="Live figures from the Kredo database — payments, customers and support at a glance."
        actions={<>
          <Tabs id="days" label="Period" value={f.days} onChange={(d) => setF({ days: d })}
            tabs={[{ key: "7", label: "7 days" }, { key: "30", label: "30 days" }, { key: "90", label: "90 days" }]} />
          <Button size="sm" variant="secondary" onClick={reload} loading={loading && !!a}><RefreshCw className="w-3.5 h-3.5" aria-hidden />Refresh</Button>
        </>} />
      {error && <div className="mb-5"><ErrorState error={error} onRetry={reload} /></div>}

      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4">
        <Kpi label="Payment volume" icon={IndianRupee} loading={!a} value={k && inr0(k.volume.value)} delta={k?.volume.change}
          hint={k && `vs ${inr0(k.volume.previous)}`} />
        <Kpi label="Transactions" icon={Activity} tone="blue" loading={!a} value={k?.transactions.value} delta={k?.transactions.change}
          hint={k && `${a.kinds.BILL.count} bills · ${a.kinds.TRANSFER.count} transfers`} />
        <Kpi label="Success rate" icon={TrendingUp} tone="gold" loading={!a} value={k && (k.success_rate.value === null ? "—" : `${k.success_rate.value}%`)}
          delta={k?.success_rate.change} points hint="of finished payments" />
        <Kpi label="New customers" icon={UserPlus} loading={!a} value={k?.new_customers.value} delta={k?.new_customers.change}
          hint={a && `${a.customers.total} in total`} />
      </div>

      <div className="grid xl:grid-cols-3 gap-4 mt-4">
        <Panel className="xl:col-span-2" title="Payment volume" subtitle={a ? `Successful bill payments and transfers per day · ${a.from} to ${a.to} (India time)` : "Successful payments per day"}
          actions={k && <span className="text-sm font-bold text-fg tabular">{fmtINR(k.volume.value)}</span>}>
          {!a ? <Skeleton className="h-[230px]" /> : (
            <ChartFrame caption="Payment volume per day" rows={series}
              columns={[["date", "Date"], ["success_amount", "Volume (₹)", (v) => fmtINR(v)], ["success_count", "Payments"]]}>
              <AreaChart data={series} valueKey="success_amount" valueLabel="Volume" />
            </ChartFrame>
          )}
        </Panel>
        <Panel title="Payment status" subtitle={`All payments in the last ${f.days} days`}>
          {!a ? <Skeleton className="h-[230px]" /> : <StatusBar mix={a.status_mix} />}
          {a && <p className="text-xs text-muted mt-4">Average successful payment <span className="text-fg font-semibold tabular">{k.avg_value.value ? fmtINR(k.avg_value.value) : "—"}</span></p>}
        </Panel>
      </div>

      <div className="grid xl:grid-cols-3 gap-4 mt-4">
        <Panel className="xl:col-span-2" title="Transactions per day" subtitle="By outcome"
          actions={<Legend items={[["Successful", STATUS_COLOR.SUCCESS], ["Pending", STATUS_COLOR.PENDING], ["Failed", STATUS_COLOR.FAILED]]} />}>
          {!a ? <Skeleton className="h-[230px]" /> : (
            <ChartFrame caption="Transactions per day by outcome" rows={series}
              columns={[["date", "Date"], ["success_count", "Successful"], ["pending_count", "Pending"], ["failed_count", "Failed"]]}>
              <StackedBars data={series} keys={[["success_count", "Successful", STATUS_COLOR.SUCCESS], ["pending_count", "Pending", STATUS_COLOR.PENDING], ["failed_count", "Failed", STATUS_COLOR.FAILED]]} />
            </ChartFrame>
          )}
        </Panel>
        <Panel title="Needs attention" subtitle="Queues across Kredo" bodyClass="px-5 py-1">
          {!a ? <Skeleton className="h-48 my-4" /> : <Health a={a} />}
        </Panel>
      </div>

      <div className="grid xl:grid-cols-3 gap-4 mt-4">
        <Panel title="Customer growth" subtitle="Sign-ups per day"
          actions={a && <span className="text-sm font-bold text-fg tabular">+{k.new_customers.value}</span>}>
          {!a ? <Skeleton className="h-[200px]" /> : (
            <ChartFrame caption="Sign-ups per day" rows={series} columns={[["date", "Date"], ["signups", "Sign-ups"]]}>
              <StackedBars data={series} keys={[["signups", "Sign-ups", "#00C594"]]} height={200} />
            </ChartFrame>
          )}
        </Panel>
        <Panel title="Customer funnel" subtitle="All customers, all time">
          {!a ? <Skeleton className="h-[200px]" /> : <Funnel f={a.funnel} />}
          {a && (
            <div className="mt-4 grid grid-cols-3 gap-2 text-center">
              {[["Linked cards", a.linked_cards, CreditCard], ["Suspended", a.customers.suspended, Users], ["Closed", a.customers.deleted, Users]].map(([l, v, Icon]) => (
                <div key={l} className="rounded-xl border border-line bg-surface-2/50 py-2">
                  <Icon className="w-3.5 h-3.5 mx-auto text-muted" aria-hidden />
                  <p className="text-base font-bold text-fg tabular">{v}</p><p className="text-[11px] text-muted">{l}</p>
                </div>
              ))}
            </div>
          )}
        </Panel>
        <Panel title="Top bill categories" subtitle={`Successful payments, last ${f.days} days`}>
          {!a ? <Skeleton className="h-[200px]" /> : (
            <BarList items={a.categories.map((c) => ({ label: c.name, emoji: c.emoji, value: c.amount, display: fmtINR(c.amount, { decimals: 0 }), sub: `${c.count}` }))}
              empty="No successful bill payments in this period." />
          )}
        </Panel>
      </div>

      <div className="mt-4"><RecentActivity /></div>
    </>
  );
}
