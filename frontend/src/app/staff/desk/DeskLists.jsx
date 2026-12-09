import { Link, useNavigate } from "react-router";
import { Bell, CheckCheck, History, ShieldAlert, ShieldCheck } from "lucide-react";
import { Button } from "../../components/ui";
import { fmtDateTime, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { DateRange, Empty, ErrorState, PageTitle, Pager, Panel, SearchBox, Select, TableSkeleton, Tabs, useFilters } from "../admin/kit";
import { ActivityLine } from "./DeskDashboard";
import { deskPaths, EVENT, LEVEL, NOTIFICATION, PriorityTag, SlaTag, StatusPill, useDesk, useDeskAction, useDeskSession } from "./deskKit";

/* ── Escalations ─────────────────────────────────────────────────────────── */

export function DeskEscalations() {
  const { portal } = useStaff();
  const { me } = useDeskSession();
  const [f, setF, query] = useFilters({ status: "OPEN", level: "", mine: "", page: "1" });
  const { data, error, loading, reload } = useDesk(`/escalations?${query()}`);
  const senior = data?.can_handle;
  return (
    <>
      <PageTitle eyebrow="Support desk" title="Escalations"
        text={senior ? "Tickets raised to senior support or Admin. Open one to take it over, return it with guidance, or resolve it." : "Tickets you escalated, and what senior support or Admin decided."} />
      <Panel bodyClass="p-0">
        <div className="p-4 border-b border-line/70 flex flex-wrap items-center gap-2">
          <Tabs id="esc" label="Escalation status" value={f.status} onChange={(s) => setF({ status: s })} tabs={[
            { key: "OPEN", label: "Open", count: data && senior ? data.counts.open : undefined }, { key: "RESOLVED", label: "Reviewed", count: data && senior ? data.counts.resolved : undefined }, { key: "ALL", label: "All" },
          ]} />
          <Select label="Level" value={f.level} onChange={(v) => setF({ level: v })} options={[["", "Any"], ["SENIOR", "Senior support"], ["ADMIN", "Admin"]]} />
          {senior && <Select label="Raised by" value={f.mine} onChange={(v) => setF({ mine: v })} options={[["", "Anyone"], ["1", "Me"]]} />}
        </div>
        {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton rows={5} />
          : !data.escalations.length ? <Empty icon={ShieldCheck} title={f.status === "OPEN" ? "No open escalations" : "Nothing here"} text="Escalated tickets appear here with the reason and the agent's details." />
          : (
            <>
              <ul className={loading ? "opacity-60" : ""}>
                {data.escalations.map((e) => (
                  <li key={e.id} className="border-b border-line/60 last:border-0">
                    <Link to={`${deskPaths(portal).tickets}/${e.ticket.id}`} className="block px-5 py-4 hover:bg-surface-2/50">
                      <div className="flex flex-wrap items-start justify-between gap-3">
                        <div className="min-w-0 flex-1">
                          <p className="flex flex-wrap items-center gap-2">
                            <span className={`inline-flex items-center gap-1 h-6 px-2 rounded-md border text-[11px] font-bold ${e.level === "ADMIN" ? "text-gold-150 border-gold-300/40 bg-gold-300/10" : "text-[#D8B4FE] border-[#C084FC]/40 bg-[#C084FC]/10"}`}>
                              <ShieldAlert className="w-3 h-3" aria-hidden />{e.level === "ADMIN" ? "Admin" : "Senior"}
                            </span>
                            <span className="font-semibold text-fg">{e.reason_label}</span>
                            {e.automatic && <span className="text-[11px] text-subtle">automatic</span>}
                          </p>
                          <p className="text-sm text-fg mt-1.5 truncate"><span className="font-mono text-xs text-muted mr-1.5">{e.ticket.reference}</span>{e.ticket.subject}</p>
                          <p className="text-sm text-muted mt-1 line-clamp-2">{e.details}</p>
                          {e.resolution && <p className="text-sm text-success-fg mt-1.5">→ {e.resolution} <span className="text-subtle">· {e.handled_by?.full_name} · {timeAgo(e.resolved_at)}</span></p>}
                        </div>
                        <div className="flex flex-col items-end gap-1.5 shrink-0">
                          <span className="flex gap-1.5"><PriorityTag priority={e.ticket.priority} /><StatusPill status={e.ticket.status} /></span>
                          <SlaTag sla={e.ticket.sla} />
                          <span className="text-[11px] text-subtle">by {e.raised_by?.full_name || "system"}{e.raised_by?.user_id === me?.user_id ? " (you)" : ""} · {timeAgo(e.raised_at)}</span>
                        </div>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
              <Pager page={f.page} pages={data.pages} total={data.total} noun="escalation" onPage={(p) => setF({ page: p })} />
            </>
          )}
      </Panel>
    </>
  );
}

/* ── Notifications ───────────────────────────────────────────────────────── */

export function DeskNotifications() {
  const { portal } = useStaff();
  const { reloadBell } = useDeskSession();
  const act = useDeskAction();
  const navigate = useNavigate();
  const [f, setF, query] = useFilters({ unread: "", kind: "", page: "1" });
  const { data, error, loading, reload } = useDesk(`/notifications?${query()}`);
  const markAll = async () => { const r = await act("/notifications/read", { body: { all: true }, success: "All notifications marked read." }); if (r.ok) { reload(); reloadBell(); } };
  const open = async (n) => {
    if (!n.read) { await act("/notifications/read", { body: { ids: [n.id] }, quiet: true }); reloadBell(); }
    if (n.link) navigate(n.link.replace(/^\/(admin|support)/, `/${portal}`)); else reload();
  };
  return (
    <>
      <PageTitle eyebrow="Support desk" title="Notifications" text="New and reassigned tickets, customer replies, escalations, critical tickets and SLA breaches."
        actions={data?.unread > 0 && <Button size="sm" variant="secondary" onClick={markAll}><CheckCheck className="w-4 h-4" aria-hidden />Mark all read</Button>} />
      <Panel bodyClass="p-0">
        <div className="p-4 border-b border-line/70 flex flex-wrap items-center gap-2">
          <Tabs id="nt" label="Show" value={f.unread} onChange={(v) => setF({ unread: v })} tabs={[{ key: "", label: "All" }, { key: "1", label: "Unread", count: data?.unread }]} />
          <Select label="Type" value={f.kind} onChange={(v) => setF({ kind: v })} options={[["", "Any"], ...Object.entries(NOTIFICATION)]} />
        </div>
        {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton rows={6} />
          : !data.notifications.length ? <Empty icon={Bell} title={f.unread ? "No unread notifications" : "No notifications yet"} text="You'll be notified here when something needs you." />
          : (
            <>
              <ul className={loading ? "opacity-60" : ""}>
                {data.notifications.map((n) => (
                  <li key={n.id}>
                    <button type="button" onClick={() => open(n)} className={`w-full text-left px-5 py-3.5 flex gap-3 border-b border-line/60 hover:bg-surface-2/50 ${n.read ? "" : "bg-mint-500/[0.04]"}`}>
                      <span aria-hidden className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${n.read ? "bg-line-strong" : /CRITICAL|SLA/.test(n.kind) ? "bg-danger" : "bg-mint-400"}`} />
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-baseline justify-between gap-x-3">
                          <span className={`text-sm ${n.read ? "text-fg" : "text-fg font-semibold"}`}>{n.title}</span>
                          <span className="text-[11px] text-subtle whitespace-nowrap" title={fmtDateTime(n.created_at)}>{timeAgo(n.created_at)}</span>
                        </span>
                        <span className="block text-[11px] font-semibold uppercase tracking-wider text-subtle mt-0.5">{NOTIFICATION[n.kind] || n.kind}{n.read ? "" : " · unread"}</span>
                        {n.body && <span className="block text-sm text-muted mt-0.5 line-clamp-2">{n.body}</span>}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              <Pager page={f.page} pages={data.pages} total={data.total} noun="notification" onPage={(p) => setF({ page: p })} />
            </>
          )}
      </Panel>
    </>
  );
}

/* ── Activity (ticket audit trail) ───────────────────────────────────────── */

export function DeskActivity() {
  const { me } = useDeskSession();
  const [f, setF, query] = useFilters({ kind: "", actor: "", q: "", from: "", to: "", page: "1" });
  const { data, error, loading, reload } = useDesk(`/desk/activity?${query()}`);
  const staff = useDesk(me && me.level !== "AGENT" ? "/assignees" : null);
  return (
    <>
      <PageTitle eyebrow="Support desk" title="Activity log"
        text="Every ticket change — created, assigned, accepted, replied, noted, escalated, SLA breaches — with who did it and when. Account-level actions are in Admin → Audit logs." />
      <Panel bodyClass="p-0">
        <div className="p-4 border-b border-line/70 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <SearchBox className="flex-1 min-w-[200px]" label="Search activity" value={f.q} onChange={(q) => setF({ q })} placeholder="Ticket ID or subject" />
            <Select label="Action" value={f.kind} onChange={(v) => setF({ kind: v })} options={[["", "Any"], ...(data?.kinds || []).map((k) => [k, EVENT[k] || k])]} />
            <Select label="By" value={f.actor} onChange={(v) => setF({ actor: v })} options={[["", "Anyone"], ["me", "Me"], ["system", "System"],
              ...(staff.data?.staff || []).filter((s) => !s.is_me).map((s) => [s.user_id, `${s.full_name} · ${LEVEL[s.level]}`])]} />
          </div>
          <DateRange from={f.from} to={f.to} onChange={(r) => setF(r)} />
        </div>
        {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton rows={8} />
          : !data.events.length ? <Empty icon={History} title="No activity" text="Try a wider date range or clear the filters." />
          : (
            <>
              <ul className={`px-5 divide-y divide-line/50 ${loading ? "opacity-60" : ""}`}>{data.events.map((e) => <ActivityLine key={e.id} e={e} />)}</ul>
              <Pager page={f.page} pages={data.pages} total={data.total} noun="event" onPage={(p) => setF({ page: p })} />
            </>
          )}
      </Panel>
    </>
  );
}
