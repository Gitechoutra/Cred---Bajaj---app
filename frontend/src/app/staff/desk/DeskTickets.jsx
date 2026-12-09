import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { ArrowLeft, Download, Filter, Inbox, Plus, RefreshCw } from "lucide-react";
import { Button } from "../../components/ui";
import { fmtDateTime } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { downloadCsv, Empty, ErrorState, PageTitle, Pager, Panel, SearchBox, Select, TableSkeleton, Tabs, useFilters } from "../admin/kit";
import { CATEGORY, deskPaths, LEVEL, PRIORITIES, PRIORITY, SOURCE, STATUS, useDesk, useDeskSession } from "./deskKit";
import { NewTicketDialog, TicketTable } from "./TicketBits";
import { TicketWorkspace } from "./TicketWorkspace";

const DEFAULTS = { status: "ACTIVE", assignee: "", priority: "", category: "", source: "", sla: "", sort: "urgency", q: "", page: "1" };

function Queue() {
  const { me } = useDeskSession();
  const [f, setF, query] = useFilters(DEFAULTS);
  const { data, error, loading, reload } = useDesk(`/tickets?${query({ per_page: 20 })}`);
  const staff = useDesk(me && me.level !== "AGENT" ? "/assignees" : null);
  const [creating, setCreating] = useState(false);
  const [more, setMore] = useState(!!(f.category || f.source));
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) reload(); }, 30000);   // new tickets appear without a refresh
    return () => clearInterval(t);
  }, [reload]);
  const c = data?.counts;
  const active = Object.entries(f).filter(([k, v]) => !["status", "sort", "page", "q"].includes(k) && v).length;

  const exportCsv = () => downloadCsv(`kredo-tickets-${new Date().toISOString().slice(0, 10)}.csv`, [
    ["reference", "Ticket"], ["subject", "Subject"], [(t) => t.customer?.full_name, "Customer"], [(t) => t.customer?.email, "Email"],
    [(t) => CATEGORY[t.category], "Category"], [(t) => PRIORITY[t.priority]?.label, "Priority"], [(t) => STATUS[t.status]?.label, "Status"],
    [(t) => t.assignee?.full_name || "Unassigned", "Agent"], [(t) => t.sla?.overall, "SLA"], [(t) => fmtDateTime(t.created_at), "Created"],
  ], data?.tickets || []);

  return (
    <>
      <PageTitle eyebrow="Support desk" title="Tickets"
        text={me?.level === "AGENT" ? "Your tickets and the unassigned queue. Accept a ticket to own it." : "Every ticket on the desk — filter, sort, assign and work them."}
        actions={<>
          <Button size="sm" variant="secondary" onClick={reload} loading={loading && !!data}><RefreshCw className="w-3.5 h-3.5" aria-hidden />Refresh</Button>
          <Button size="sm" variant="secondary" onClick={exportCsv} disabled={!data?.tickets?.length}><Download className="w-3.5 h-3.5" aria-hidden />Export CSV</Button>
          <Button size="sm" onClick={() => setCreating(true)}><Plus className="w-4 h-4" aria-hidden />New ticket</Button>
        </>} />
      <Panel bodyClass="p-0">
        <div className="p-4 border-b border-line/70 space-y-3">
          <Tabs wrap id="tk-status" label="Ticket status" value={f.status} onChange={(s) => setF({ status: s })} tabs={[
            { key: "ACTIVE", label: "Active", count: c?.active }, { key: "NEEDS_REPLY", label: "Needs reply", count: c?.needs_reply },
            { key: "OPEN", label: "Open", count: c?.open }, { key: "ASSIGNED", label: "Assigned", count: c?.assigned },
            { key: "IN_PROGRESS", label: "In progress", count: c?.in_progress }, { key: "WAITING_ON_CUSTOMER", label: "Waiting", count: c?.waiting_on_customer },
            { key: "ESCALATED", label: "Escalated", count: c?.escalated }, { key: "RESOLVED", label: "Resolved", count: c?.resolved },
            { key: "CLOSED", label: "Closed", count: c?.closed }, { key: "ALL", label: "All", count: c?.all },
          ]} />
          <div className="flex flex-wrap gap-2 items-center">
            <SearchBox className="flex-1 min-w-[200px]" label="Search tickets" value={f.q} onChange={(q) => setF({ q })} placeholder="Ticket ID, subject, customer, email, phone, txn ID" />
            <Select label="Agent" value={f.assignee} onChange={(v) => setF({ assignee: v })} options={[
              ["", "Anyone"], ["me", `Me${data ? ` (${data.mine})` : ""}`], ["unassigned", `Unassigned${data ? ` (${data.unassigned})` : ""}`],
              ...(staff.data?.staff || []).filter((s) => !s.is_me).map((s) => [s.user_id, `${s.full_name} · ${LEVEL[s.level]}`]),
            ]} />
            <Select label="Priority" value={f.priority} onChange={(v) => setF({ priority: v })} options={[["", "Any"], ...PRIORITIES.map((p) => [p, PRIORITY[p].label])]} />
            <Select label="SLA" value={f.sla} onChange={(v) => setF({ sla: v })} options={[["", "Any"], ["BREACHED", "Overdue"], ["AT_RISK", "Due soon"], ["ON_TRACK", "On track"]]} />
            <Select label="Sort" value={f.sort} onChange={(v) => setF({ sort: v })} options={[["urgency", "Most urgent"], ["due", "Deadline"], ["newest", "Newest"], ["oldest", "Oldest"], ["updated", "Last activity"]]} />
            <Button size="sm" variant="ghost" onClick={() => setMore((m) => !m)} aria-expanded={more} className="h-10"><Filter className="w-3.5 h-3.5" aria-hidden />More{active ? ` (${active})` : ""}</Button>
          </div>
          {more && (
            <div className="flex flex-wrap gap-2 items-center">
              <Select label="Category" value={f.category} onChange={(v) => setF({ category: v })} options={[["", "Any"], ...Object.entries(CATEGORY)]} />
              <Select label="Source" value={f.source} onChange={(v) => setF({ source: v })} options={[["", "Any"], ...Object.entries(SOURCE)]} />
              {active > 0 && <Button size="sm" variant="link" onClick={() => setF({ assignee: "", priority: "", category: "", source: "", sla: "" })}>Clear filters</Button>}
            </div>
          )}
        </div>
        {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton rows={8} />
          : !data.tickets.length ? <Empty icon={Inbox} title="No tickets match" text={f.q || active ? "Try a different search or clear the filters." : "Customer requests, complaints and failed-payment tickets appear here."} />
          : (
            <div className={loading ? "opacity-60 transition-opacity" : ""}>
              <TicketTable tickets={data.tickets} meId={me?.user_id} linkSuffix={`?${query()}`} />
              <Pager page={f.page} pages={data.pages} total={data.total} noun="ticket" onPage={(p) => setF({ page: p })} />
            </div>
          )}
      </Panel>
      {creating && <NewTicketDialog onClose={() => setCreating(false)} />}
    </>
  );
}

export function DeskTickets() {
  const { ticketId } = useParams();
  const { portal } = useStaff();
  const [, , query] = useFilters(DEFAULTS);
  if (!ticketId) return <Queue />;
  return (
    <>
      <Link to={`${deskPaths(portal).tickets}?${query({ page: "" })}`} className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg mb-4">
        <ArrowLeft className="w-4 h-4" aria-hidden />Back to tickets
      </Link>
      <TicketWorkspace key={ticketId} id={ticketId} />
    </>
  );
}
