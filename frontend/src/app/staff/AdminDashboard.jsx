import { useState } from "react";
import { ChevronLeft, ChevronRight, ScrollText } from "lucide-react";
import { Badge, Banner, Button, Card, EmptyState, Skeleton, useToast } from "../components/ui";
import { fmtDateTime, fmtINR, titleCase } from "../utils/format";
import { Segmented } from "../pages/app/Segmented";
import { useStaff } from "./StaffAuth";
import { CustomerDialog, CustomerSearch, Stat, StatusBadge, useStaffQuery } from "./StaffShared";
import { PaymentIssues, TicketsPanel } from "./StaffDesk";

function Overview({ onOpen }) {
  const { loading, data, error } = useStaffQuery("/admin/overview");
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading && !data) return <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>;
  const { customers: c, payments: p } = data;
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Stat label="Customers" value={c.total} hint={`${c.new_last_7_days} new in the last 7 days`} />
        <Stat label="Fully onboarded" value={c.onboarded} hint={`${c.email_verified} with a verified email`} />
        <Stat label="Linked cards" value={data.linked_cards} />
        <Stat label="Suspended" value={c.suspended} tone={c.suspended ? "danger" : undefined} />
      </div>
      <div className="grid sm:grid-cols-3 gap-4">
        <Stat label="Successful payments" value={p.success.count} hint={`${fmtINR(p.success.total)} collected`} />
        <Stat label="Failed payments" value={p.failed.count} tone={p.failed.count ? "danger" : undefined} />
        <Stat label="In progress" value={p.open.count} tone={p.open.count ? "warning" : undefined} />
      </div>
      <Card className="overflow-hidden">
        <div className="px-5 py-4 border-b border-line"><h2 className="font-bold text-fg">Recent sign-ups</h2></div>
        {data.recent_signups.length === 0 ? <p className="p-5 text-sm text-muted">No customers yet.</p> : (
          <ul>
            {data.recent_signups.map((u) => (
              <li key={u.user_id}>
                <button type="button" onClick={() => onOpen(u.user_id)}
                  className="w-full px-5 py-3.5 flex items-center justify-between gap-3 text-left border-b border-line last:border-0 hover:bg-surface-2">
                  <span className="min-w-0">
                    <span className="block font-semibold text-fg truncate">{u.full_name}</span>
                    <span className="block text-xs text-muted truncate">{u.email} · {fmtDateTime(u.created_on)}</span>
                  </span>
                  <StatusBadge user={u} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

/** EMI and bill payment totals, issues and the ticket queue at a glance. */
function PaymentsOverview() {
  const { loading, data, error } = useStaffQuery("/admin/payments/overview");
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading && !data) return <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>;
  const e = data.emi.last_7_days, b = data.bills.last_7_days;
  return (
    <div className="space-y-4">
      <h2 className="text-sm font-bold text-muted uppercase tracking-wider">Last 7 days</h2>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Stat label="EMI payments" value={e.success.count} hint={`${fmtINR(e.success.total)} collected · ${e.failed.count} failed`} />
        <Stat label="Bills paid" value={b.paid.count} hint={`${fmtINR(b.paid.total)} · ${b.failed.count} failed`} />
        <Stat label="Stuck payments" value={data.issues.stuck} tone={data.issues.stuck ? "warning" : undefined} hint="In progress over 30 minutes" />
        <Stat label="Tickets needing a reply" value={data.tickets.needs_reply} tone={data.tickets.needs_reply ? "danger" : undefined}
          hint={`${data.tickets.waiting_on_customer} waiting on customers`} />
      </div>
      {data.issues.refund_failed > 0 && (
        <Banner tone="error" title={`${data.issues.refund_failed} refund${data.issues.refund_failed === 1 ? "" : "s"} could not be created`}>
          Refund these manually in the Cashfree dashboard — see Refunds below.
        </Banner>
      )}
    </div>
  );
}

function AuditLog() {
  const [page, setPage] = useState(1);
  const { loading, data, error } = useStaffQuery(`/admin/audit-logs?page=${page}&per_page=20`);
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading && !data) return <div className="space-y-3">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-12" />)}</div>;
  if (!data.logs.length) return <EmptyState icon={ScrollText} title="No activity yet" text="Security and payment events will appear here." />;
  return (
    <Card className="overflow-hidden">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-xs uppercase tracking-wider text-muted border-b border-line">
              <th className="px-5 py-3 font-semibold">Event</th>
              <th className="px-5 py-3 font-semibold">By</th>
              <th className="px-5 py-3 font-semibold hidden md:table-cell">IP</th>
              <th className="px-5 py-3 font-semibold">When</th>
            </tr>
          </thead>
          <tbody>
            {data.logs.map((l) => (
              <tr key={l.id} className="border-b border-line last:border-0 align-top">
                <td className="px-5 py-3">
                  <span className="flex items-center gap-2 font-semibold text-fg">
                    {titleCase(l.action)} {l.status !== "SUCCESS" && <Badge tone="danger">{titleCase(l.status)}</Badge>}
                  </span>
                  {l.details && <span className="block text-xs text-muted font-mono break-all mt-0.5">{JSON.stringify(l.details)}</span>}
                </td>
                <td className="px-5 py-3 text-muted">
                  <span className="block break-all">{l.actor_email || "—"}</span>
                  {l.actor_role && l.actor_role !== "USER" && <span className="text-xs font-semibold text-accent">{titleCase(l.actor_role)}</span>}
                </td>
                <td className="px-5 py-3 text-muted font-mono text-xs hidden md:table-cell">{l.ip_address || "—"}</td>
                <td className="px-5 py-3 text-muted whitespace-nowrap">{fmtDateTime(l.created_on)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="px-5 py-3 border-t border-line flex items-center justify-between text-sm text-muted">
        <span>{data.total} events</span>
        <span className="flex items-center gap-1">
          <button type="button" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}
            className="w-8 h-8 rounded-lg flex items-center justify-center hover:bg-surface-2 disabled:opacity-40"><ChevronLeft className="w-4 h-4" /></button>
          <span className="tabular">{data.page} / {Math.max(data.pages, 1)}</span>
          <button type="button" aria-label="Next page" disabled={page >= data.pages} onClick={() => setPage((p) => p + 1)}
            className="w-8 h-8 rounded-lg flex items-center justify-center hover:bg-surface-2 disabled:opacity-40"><ChevronRight className="w-4 h-4" /></button>
        </span>
      </div>
    </Card>
  );
}

/** Admin-only control: suspend (signs the customer out everywhere) or reactivate. */
function StatusControl({ user, reload, onChanged }) {
  if (user.status === "DELETED") return <p className="pt-2 border-t border-line text-sm text-muted">The customer closed this account; it cannot be reactivated.</p>;
  return <StatusToggle user={user} reload={reload} onChanged={onChanged} />;
}

function StatusToggle({ user, reload, onChanged }) {
  const { api } = useStaff();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const suspended = user.status === "SUSPENDED";
  const change = async () => {
    const next = suspended ? "ACTIVE" : "SUSPENDED";
    if (!suspended && !window.confirm(`Suspend ${user.full_name}? They will be signed out of every device and cannot sign in until reactivated.`)) return;
    setBusy(true);
    const r = await api(`/admin/users/${user.user_id}/status`, { method: "PATCH", body: { status: next } });
    setBusy(false);
    if (r.ok) { toast("success", suspended ? "Customer reactivated." : "Customer suspended."); reload(); onChanged(); }
    else toast("error", r.message);
  };
  return (
    <div className="pt-2 border-t border-line flex items-center justify-between gap-3">
      <p className="text-sm text-muted">{suspended ? "This customer cannot sign in." : "Suspending signs this customer out everywhere."}</p>
      <Button variant={suspended ? "primary" : "danger"} onClick={change} loading={busy}>
        {suspended ? "Reactivate" : "Suspend"}
      </Button>
    </div>
  );
}

export function AdminDashboard() {
  const { user } = useStaff();
  const [tab, setTab] = useState("overview");
  const [open, setOpen] = useState(null);
  const [version, setVersion] = useState(0);
  return (
    <>
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-6">
        <div>
          <h1 className="text-[26px] sm:text-3xl font-extrabold tracking-tight text-fg">Admin console</h1>
          <p className="text-muted mt-1">Signed in as {user.full_name}. Manage customers and review account activity.</p>
        </div>
        <Segmented id="admin" label="Admin sections" value={tab} onChange={setTab} tabs={[
          { key: "overview", label: "Overview" }, { key: "payments", label: "Payments" }, { key: "tickets", label: "Tickets" },
          { key: "customers", label: "Customers" }, { key: "audit", label: "Audit log" },
        ]} />
      </div>
      <div key={version}>
        {tab === "overview" && <Overview onOpen={setOpen} />}
        {tab === "payments" && <><PaymentsOverview /><div className="mt-6"><PaymentIssues onOpenCustomer={setOpen} /></div></>}
        {tab === "tickets" && <TicketsPanel onOpenCustomer={setOpen} />}
        {tab === "customers" && <CustomerSearch onOpen={setOpen} />}
        {tab === "audit" && <AuditLog />}
      </div>
      {open && (
        <CustomerDialog userId={open} onClose={() => setOpen(null)}
          actions={(u, reload) => <StatusControl user={u} reload={reload} onChanged={() => setVersion((v) => v + 1)} />} />
      )}
    </>
  );
}
