import { Fragment, useState } from "react";
import { Link } from "react-router";
import { ChevronDown, Download, ScrollText } from "lucide-react";
import { Button, useToast } from "../../components/ui";
import { fmtDateTime, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { DateRange, downloadCsv, Empty, ErrorState, Pager, Panel, PageTitle, Pill, SearchBox, Select, TableSkeleton, Tabs, useAdmin, useFilters, useLocalFilters } from "./kit";

const RESULT = {
  SUCCESS: { label: "Success", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
  FAILED: { label: "Failed", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" },
};
const ROLE = { ADMIN: "Admin", SUPPORT: "Support", USER: "Customer" };
const pretty = (a) => String(a || "").toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

function Actor({ r }) {
  if (!r.actor_id) return <span className="text-muted">System</span>;
  const label = r.actor_name || r.actor_email;
  return (
    <span className="min-w-0 block">
      {r.actor_role === "USER"
        ? <Link to={`/admin/customers/${r.actor_id}`} className="font-semibold text-fg hover:text-accent hover:underline truncate block">{label}</Link>
        : <span className="font-semibold text-fg truncate block">{label}</span>}
      <span className="text-[11px] text-muted">{ROLE[r.actor_role] || r.actor_role}</span>
    </span>
  );
}

/** Audit table. `fixed` = filters that can't be changed (e.g. one customer); filters live in the URL unless `embedded`. */
export function AuditTable({ fixed = {}, title = "Audit trail", subtitle, embedded = !!fixed.user }) {
  const { api } = useStaff();
  const toast = useToast();
  const defaults = { actor: "", action: "", status: "", q: "", from: "", to: "", page: "1" };
  const url = useFilters(defaults);
  const local = useLocalFilters(defaults);
  const [f, setF, query] = embedded ? local : url;
  const { data, error, loading, reload } = useAdmin(`/admin/audit-logs?${query({ ...fixed, per_page: 25 })}`);
  const actions = useAdmin("/admin/audit-logs/actions");
  const [open, setOpen] = useState(null);
  const [exporting, setExporting] = useState(false);

  const exportCsv = async () => {
    setExporting(true);
    const r = await api(`/admin/audit-logs/export?${query({ ...fixed, page: "" })}`);
    setExporting(false);
    if (!r.ok) { toast("error", r.message); return; }
    downloadCsv(`kredo-audit-${new Date().toISOString().slice(0, 10)}.csv`, [
      ["created_on", "Time (UTC)"], ["action", "Action"], ["status", "Result"], ["actor_email", "Actor"], ["actor_role", "Role"],
      ["entity_type", "Entity"], ["entity_id", "Entity ID"], ["ip_address", "IP"], ["details", "Details"],
    ], r.data.logs);
    toast("success", `Exported ${r.data.total} entr${r.data.total === 1 ? "y" : "ies"}.`);
  };

  return (
    <Panel title={title} subtitle={subtitle} bodyClass="p-0" actions={
      <Button size="sm" variant="secondary" loading={exporting} disabled={!data?.total} onClick={exportCsv}><Download className="w-3.5 h-3.5" aria-hidden />Export CSV</Button>
    }>
      <div className="p-4 border-b border-line/70 space-y-3">
        <div className="flex flex-wrap gap-2 items-center">
          {!fixed.user && <Tabs id={`au-actor-${embedded}`} label="Who" value={f.actor} onChange={(a) => setF({ actor: a })} tabs={[
            { key: "", label: "Everyone" }, { key: "STAFF", label: "Staff" }, { key: "CUSTOMER", label: "Customers" }, { key: "SYSTEM", label: "System" },
          ]} />}
          <Select label="Result" value={f.status} onChange={(s) => setF({ status: s })} options={[["", "Any"], ["SUCCESS", "Success"], ["FAILED", "Failed"]]} />
          <Select label="Action" value={f.action} onChange={(a) => setF({ action: a })}
            options={[["", "All actions"], ...((actions.data?.actions || []).map((a) => [a.action, `${pretty(a.action)} (${a.count})`]))]} />
        </div>
        <div className="flex flex-wrap gap-2 items-center">
          <SearchBox className="flex-1 min-w-[200px]" label={`Search audit ${embedded ? "activity" : "log"}`} value={f.q} onChange={(q) => setF({ q })} placeholder="Action, entity ID, email or IP" />
          <DateRange from={f.from} to={f.to} onChange={(d) => setF(d)} />
        </div>
      </div>
      {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
        : loading && !data ? <TableSkeleton />
        : !data.logs.length ? <Empty icon={ScrollText} title="No matching activity" text="Try a wider date range or clear the filters." />
        : (
          <>
            <div className={`overflow-x-auto ${loading ? "opacity-60" : ""}`}>
              <table className="w-full text-sm min-w-[760px]">
                <thead><tr className="text-left text-[11px] uppercase tracking-wider text-muted border-b border-line">
                  <th scope="col" className="px-5 py-3 font-semibold">When</th><th scope="col" className="px-3 py-3 font-semibold">Action</th>
                  <th scope="col" className="px-3 py-3 font-semibold">Actor</th><th scope="col" className="px-3 py-3 font-semibold">Entity</th>
                  <th scope="col" className="px-3 py-3 font-semibold">Result</th><th scope="col" className="px-5 py-3"><span className="sr-only">Details</span></th>
                </tr></thead>
                <tbody>
                  {data.logs.map((r) => {
                    const isOpen = open === r.id;
                    return (
                      <Fragment key={r.id}>
                        <tr className="border-b border-line/60 hover:bg-surface-2/50 align-top">
                          <td className="px-5 py-3 whitespace-nowrap"><span className="block text-fg">{timeAgo(r.created_on)}</span><span className="text-[11px] text-muted">{fmtDateTime(r.created_on)}</span></td>
                          <td className="px-3 py-3"><span className="font-semibold text-fg">{pretty(r.action)}</span><span className="block text-[11px] font-mono text-subtle">{r.action}</span></td>
                          <td className="px-3 py-3 max-w-[220px]"><Actor r={r} /></td>
                          <td className="px-3 py-3 text-muted">{r.entity_type ? <>{pretty(r.entity_type)}<span className="block text-[11px] font-mono text-subtle break-all">{r.entity_id}</span></> : "—"}</td>
                          <td className="px-3 py-3"><Pill status={r.status === "SUCCESS" ? "SUCCESS" : "FAILED"} map={RESULT}>{r.status === "SUCCESS" ? "Success" : pretty(r.status)}</Pill></td>
                          <td className="px-5 py-3 text-right">
                            <button type="button" aria-expanded={isOpen} aria-controls={`au-${r.id}`} onClick={() => setOpen(isOpen ? null : r.id)}
                              className="inline-flex items-center gap-1 h-8 px-2.5 rounded-lg text-xs font-semibold text-muted hover:text-fg hover:bg-surface-2">
                              Details<ChevronDown className={`w-3.5 h-3.5 transition-transform ${isOpen ? "rotate-180" : ""}`} aria-hidden />
                            </button>
                          </td>
                        </tr>
                        {isOpen && (
                          <tr id={`au-${r.id}`} className="border-b border-line/60 bg-surface-2/40">
                            <td colSpan={6} className="px-5 py-4">
                              <dl className="grid sm:grid-cols-3 gap-3 text-xs mb-3">
                                <div><dt className="text-muted">IP address</dt><dd className="text-fg font-mono">{r.ip_address || "—"}</dd></div>
                                <div className="sm:col-span-2"><dt className="text-muted">Device</dt><dd className="text-fg break-all">{r.user_agent || "—"}</dd></div>
                              </dl>
                              <p className="text-xs text-muted mb-1">Details</p>
                              <pre className="text-xs text-fg bg-surface border border-line rounded-xl p-3 overflow-x-auto max-h-64 whitespace-pre-wrap break-all">{r.details ? JSON.stringify(r.details, null, 2) : "No extra details recorded."}</pre>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager page={f.page} pages={data.pages} total={data.total} noun="event" onPage={(p) => setF({ page: p })} />
          </>
        )}
    </Panel>
  );
}

export function AdminAudit() {
  return (
    <>
      <PageTitle eyebrow="Compliance" title="Audit logs" text="Every sign-in, payment, profile change and staff action, newest first. Entries can't be edited or deleted." />
      <AuditTable title="Activity history" subtitle="Filter by who did it, what happened and when. Export what you see as CSV." />
    </>
  );
}
