import { useEffect, useState } from "react";
import { Link } from "react-router";
import {
  AlertOctagon, AlertTriangle, ArrowRight, CheckCircle2, CircleDashed, Headset, Inbox, Plus, RefreshCw, ShieldAlert, Timer, UserCheck, Users, Wallet,
} from "lucide-react";
import { Button, Skeleton } from "../../components/ui";
import { fmtINR, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { Empty, ErrorState, Kpi, PageTitle, Panel, Tabs } from "../admin/kit";
import { deskPaths, EVENT, fmtMins, LEVEL, LIFECYCLE, PRIORITIES, PRIORITY, STATUS, useDesk, useDeskSession } from "./deskKit";
import { NewTicketDialog, TicketLine } from "./TicketBits";

const greet = () => { const h = new Date().getHours(); return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening"; };

/** Horizontal bars with their own colours and labelled counts (identity never by colour alone). */
function Bars({ rows }) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <ul className="space-y-3">
      {rows.map((r) => (
        <li key={r.key}>
          <Link to={r.to} className="group block">
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="flex items-center gap-2 text-fg font-medium"><span aria-hidden className="w-2.5 h-2.5 rounded-sm" style={{ background: r.color }} />{r.label}</span>
              <span className="text-fg font-semibold tabular group-hover:text-accent">{r.value}</span>
            </div>
            <div className="mt-1.5 h-2 rounded-full bg-surface-2 overflow-hidden" aria-hidden>
              <div className="grow-x h-full rounded-full transition-[width] duration-700" style={{ width: `${r.value ? Math.max((r.value / max) * 100, 3) : 0}%`, background: r.color }} />
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}

const STATUS_COLOR = { OPEN: "#EF4444", ASSIGNED: "#60A5FA", IN_PROGRESS: "#F59E0B", WAITING_ON_CUSTOMER: "#A3ADAB", ESCALATED: "#C084FC", RESOLVED: "#00C594", CLOSED: "#5B6563" };

function Workload({ agents, meId }) {
  if (!agents.length) return <Empty icon={Users} title="No agents yet" text="Support accounts appear here with their workload." />;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm min-w-[720px]">
        <thead>
          <tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line">
            <th scope="col" className="px-5 py-3 font-semibold">Agent</th>
            <th scope="col" className="px-3 py-3 font-semibold">Workload</th>
            <th scope="col" className="px-3 py-3 font-semibold text-right">To accept</th>
            <th scope="col" className="px-3 py-3 font-semibold text-right">Overdue</th>
            <th scope="col" className="px-3 py-3 font-semibold text-right">Resolved 30d</th>
            <th scope="col" className="px-3 py-3 font-semibold text-right">1st response</th>
            <th scope="col" className="px-3 py-3 font-semibold text-right">Resolution</th>
            <th scope="col" className="px-5 py-3 font-semibold text-right">SLA met</th>
          </tr>
        </thead>
        <tbody>
          {agents.map((a) => {
            const pct = Math.min(100, Math.round((a.active / Math.max(a.capacity, 1)) * 100));
            return (
              <tr key={a.user_id} className="border-b border-line/60 last:border-0">
                <td className="px-5 py-3">
                  <span className="flex items-center gap-2 font-semibold text-fg">
                    <span aria-hidden className={`w-2 h-2 rounded-full ${a.available ? "bg-mint-400" : "bg-neutral-500"}`} />
                    {a.full_name}{a.user_id === meId ? " (you)" : ""}
                  </span>
                  <span className="block text-xs text-muted">{LEVEL[a.level]} · {a.available ? "Available" : "Away"}</span>
                </td>
                <td className="px-3 py-3 w-[180px]">
                  <span className="text-xs text-muted tabular">{a.active} / {a.capacity}</span>
                  <div className="mt-1 h-1.5 rounded-full bg-surface-2 overflow-hidden" role="img" aria-label={`${a.active} of ${a.capacity} tickets`}>
                    <div className={`grow-x h-full rounded-full transition-[width] duration-700 ${pct >= 90 ? "bg-danger" : pct >= 70 ? "bg-warning" : "bg-mint-500"}`} style={{ width: `${pct}%` }} />
                  </div>
                </td>
                <td className={`px-3 py-3 text-right tabular ${a.awaiting_accept ? "text-warning-fg font-semibold" : "text-muted"}`}>{a.awaiting_accept}</td>
                <td className={`px-3 py-3 text-right tabular ${a.breached_active ? "text-danger-fg font-semibold" : "text-muted"}`}>{a.breached_active}</td>
                <td className="px-3 py-3 text-right tabular text-fg">{a.resolved_30d}</td>
                <td className="px-3 py-3 text-right tabular text-muted">{fmtMins(a.avg_first_response_min)}</td>
                <td className="px-3 py-3 text-right tabular text-muted">{fmtMins(a.avg_resolution_min)}</td>
                <td className="px-5 py-3 text-right tabular text-fg">{a.sla_met_pct === null ? "—" : `${a.sla_met_pct}%`}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function ActivityLine({ e }) {
  const { portal } = useStaff();
  const d = e.details || {};
  const extra = e.kind === "STATUS_CHANGED" ? `${STATUS[d.from]?.label || d.from} → ${STATUS[d.to]?.label || d.to}`
    : e.kind === "PRIORITY_CHANGED" ? `${PRIORITY[d.from]?.label || d.from} → ${PRIORITY[d.to]?.label || d.to}`
    : ["ASSIGNED", "REASSIGNED"].includes(e.kind) ? `to ${d.to}` : e.kind === "ESCALATED" ? `to ${d.level === "ADMIN" ? "Admin" : "Senior support"}`
    : e.kind === "ESCALATION_RESOLVED" ? (d.outcome || "").toLowerCase().replace("_", " ") : "";
  return (
    <li className="flex gap-3 py-2.5">
      <span aria-hidden className="mt-1.5 w-2 h-2 rounded-full bg-mint-500/70 shrink-0 ring-4 ring-mint-500/10" />
      <span className="min-w-0 text-sm">
        <span className="text-fg"><b className="font-semibold">{e.actor?.full_name || "System"}</b> · {EVENT[e.kind] || e.kind}{extra && <span className="text-muted"> {extra}</span>}</span>
        <span className="block text-xs text-muted truncate">
          {e.ticket && <Link to={`${deskPaths(portal).tickets}/${e.ticket.id}`} className="font-mono text-accent hover:underline">{e.ticket.reference}</Link>}
          {e.ticket && " · "}{timeAgo(e.created_at)}
        </span>
      </span>
    </li>
  );
}

export function DeskDashboard() {
  const { user, portal } = useStaff();
  const { me } = useDeskSession();
  const p = deskPaths(portal);
  const { data, error, loading, reload } = useDesk("/desk/dashboard");
  const [alertTab, setAlertTab] = useState("breached");
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) reload(); }, 45000);
    return () => clearInterval(t);
  }, [reload]);
  useEffect(() => {
    if (!data) return;
    const first = ["breached", "critical", "at_risk", "unassigned"].find((k) => data.alerts[k].length);
    if (first && !data.alerts[alertTab].length) setAlertTab(first);
  }, [data]);   // eslint-disable-line react-hooks/exhaustive-deps

  const t = data?.tickets;
  const q = (s) => `${p.tickets}?${s}`;
  const senior = me?.level === "SENIOR" || me?.level === "ADMIN";
  return (
    <>
      <PageTitle eyebrow={portal === "admin" ? "Support desk" : LEVEL[me?.level] || "Support desk"} title={`${greet()}, ${(user.full_name || "").split(" ")[0] || "there"}`}
        text={senior ? "Live view of every ticket, SLA deadline and agent on the desk." : "Your queue, the unassigned pool and the deadlines that need you next."}
        actions={<>
          <Button size="sm" variant="secondary" onClick={reload} loading={loading && !!data}><RefreshCw className="w-3.5 h-3.5" aria-hidden />Refresh</Button>
          <Button size="sm" onClick={() => setCreating(true)}><Plus className="w-4 h-4" aria-hidden />New ticket</Button>
        </>} />
      {error && !data ? <ErrorState error={error} onRetry={reload} /> : (
        <div className="space-y-5">
          {data && (data.tickets.breached > 0 || data.alerts.critical.length > 0) && (
            <div className="rounded-2xl border border-danger/40 bg-danger/10 px-4 py-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm" role="alert">
              <AlertOctagon className="w-5 h-5 text-danger shrink-0" aria-hidden />
              <span className="font-semibold text-fg flex-1 min-w-[200px]">
                {data.tickets.breached > 0 && `${data.tickets.breached} ticket${data.tickets.breached === 1 ? " is" : "s are"} past the SLA deadline`}
                {data.tickets.breached > 0 && data.alerts.critical.length > 0 && " · "}
                {data.alerts.critical.length > 0 && `${data.alerts.critical.length} critical open`}
              </span>
              <Link to={q("sla=BREACHED")} className="font-semibold text-danger-fg hover:underline inline-flex items-center gap-1">Review overdue<ArrowRight className="w-3.5 h-3.5" aria-hidden /></Link>
            </div>
          )}

          <div className="grid grid-cols-2 lg:grid-cols-3 2xl:grid-cols-6 gap-3 sm:gap-4">
            <Link to={q("status=UNRESOLVED")} className="block"><Kpi loading={!data} label="Unresolved" value={t?.unresolved} hint={t && `${t.created_7d} new in 7 days`} icon={Inbox} /></Link>
            <Link to={q("assignee=me")} className="block"><Kpi loading={!data} label="Assigned to me" value={t?.mine} hint="active" icon={UserCheck} tone="blue" /></Link>
            <Link to={q("assignee=unassigned")} className="block"><Kpi loading={!data} label="Unassigned" value={t?.unassigned} hint="waiting for an owner" icon={CircleDashed} tone="gold" /></Link>
            <Link to={q("sla=BREACHED")} className="block"><Kpi loading={!data} label="SLA overdue" value={t?.breached} hint={t && `${t.at_risk} due soon`} icon={Timer} tone="red" /></Link>
            <Link to={p.escalations} className="block"><Kpi loading={!data} label="Escalations" value={t?.escalations_open} hint="open" icon={ShieldAlert} tone="gold" /></Link>
            <Link to={q("status=RESOLVED")} className="block"><Kpi loading={!data} label="Resolved" value={t?.resolved_7d} hint="last 7 days" icon={CheckCircle2} /></Link>
          </div>

          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
            <Link to={p.customers} className="block"><Kpi loading={!data} label="Customers" value={data?.customers.total} hint={data && `${data.customers.new_7d} joined in 7 days`} icon={Users} tone="blue" /></Link>
            <Link to={`${p.payments}?type=FAILED`} className="block"><Kpi loading={!data} label="Failed payments · 7d" value={data?.payments["7d"].failed} hint={data && fmtINR(data.payments["7d"].failed_amount)} icon={AlertTriangle} tone="red" /></Link>
            <Link to={`${p.payments}?type=PENDING`} className="block"><Kpi loading={!data} label="Pending payments · 7d" value={data?.payments["7d"].pending} hint={data && fmtINR(data.payments["7d"].pending_amount)} icon={Wallet} tone="gold" /></Link>
            <Link to={`${p.payments}?type=DISPUTED`} className="block"><Kpi loading={!data} label="Disputed payments" value={data?.payments.disputed} hint="with an active ticket" icon={Headset} /></Link>
          </div>

          <div className="grid xl:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)] gap-4 items-start">
            <Panel title="SLA & queue alerts" subtitle="Tickets that need someone now" bodyClass="p-0"
              actions={<Tabs id="alerts" label="Alert type" value={alertTab} onChange={setAlertTab} tabs={[
                { key: "breached", label: "Overdue", count: data?.alerts.breached.length }, { key: "at_risk", label: "Due soon", count: data?.alerts.at_risk.length },
                { key: "unassigned", label: "Unassigned", count: data?.alerts.unassigned.length }, { key: "critical", label: "Critical", count: data?.alerts.critical.length },
              ]} />}>
              {!data ? <div className="p-4 space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>
                : !data.alerts[alertTab].length ? <Empty icon={CheckCircle2} title="Nothing here" text={{ breached: "No ticket is past its deadline.", at_risk: "No deadline is close.", unassigned: "Every active ticket has an owner.", critical: "No critical tickets are open." }[alertTab]} />
                : <div>{data.alerts[alertTab].map((x) => <TicketLine key={x.id} t={x} />)}
                    <Link to={q({ breached: "sla=BREACHED", at_risk: "sla=AT_RISK", unassigned: "assignee=unassigned", critical: "priority=CRITICAL" }[alertTab])}
                      className="flex items-center justify-center gap-1 py-3 text-sm font-semibold text-accent hover:bg-surface-2/50">See all<ArrowRight className="w-3.5 h-3.5" aria-hidden /></Link></div>}
            </Panel>
            <div className="grid sm:grid-cols-2 xl:grid-cols-1 gap-4">
              <Panel title="Active tickets by priority">
                {!data ? <Skeleton className="h-32" /> : <Bars rows={PRIORITIES.map((k) => ({ key: k, label: PRIORITY[k].label, value: data.by_priority[k] || 0, color: PRIORITY[k].bar, to: q(`priority=${k}`) }))} />}
              </Panel>
              <Panel title="Tickets by status">
                {!data ? <Skeleton className="h-32" /> : <Bars rows={LIFECYCLE.map((k) => ({ key: k, label: STATUS[k].label, value: data.by_status[k] || 0, color: STATUS_COLOR[k], to: q(`status=${k}`) }))} />}
              </Panel>
            </div>
          </div>

          <Panel title={senior ? "Agent performance & workload" : "My performance"} subtitle="Active tickets against capacity · averages over resolved tickets in the last 30 days" bodyClass="p-0"
            actions={portal === "admin" && <Link to={p.team} className="text-sm font-semibold text-accent hover:underline">Manage team</Link>}>
            {!data ? <div className="p-5"><Skeleton className="h-28" /></div> : <Workload agents={data.agents} meId={me?.user_id} />}
          </Panel>

          <div className="grid lg:grid-cols-2 gap-4 items-start">
            <Panel title="Recent tickets" bodyClass="p-0" actions={<Link to={q("status=ALL&sort=newest")} className="text-sm font-semibold text-accent hover:underline">All tickets</Link>}>
              {!data ? <div className="p-4"><Skeleton className="h-40" /></div> : !data.recent_tickets.length ? <Empty icon={Inbox} title="No tickets yet" />
                : data.recent_tickets.map((x) => <TicketLine key={x.id} t={x} right={<span className="text-[11px] text-subtle">{timeAgo(x.created_at)}</span>} />)}
            </Panel>
            <Panel title="Recent activity" actions={<Link to={p.activity} className="text-sm font-semibold text-accent hover:underline">Full log</Link>}>
              {!data ? <Skeleton className="h-40" /> : !data.recent_activity.length ? <p className="text-sm text-muted py-6 text-center">No activity yet.</p>
                : <ul className="divide-y divide-line/50 -my-2.5">{data.recent_activity.map((e) => <ActivityLine key={e.id} e={e} />)}</ul>}
            </Panel>
          </div>
        </div>
      )}
      {creating && <NewTicketDialog onClose={() => setCreating(false)} />}
    </>
  );
}
