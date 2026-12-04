import { useState } from "react";
import { Banner, Card, Skeleton } from "../components/ui";
import { fmtDateTime, fmtINR } from "../utils/format";
import { Segmented } from "../pages/app/Segmented";
import { useStaff } from "./StaffAuth";
import { CustomerDialog, CustomerSearch, PaymentBadge, Stat, useStaffQuery } from "./StaffShared";
import { PaymentIssues, TicketsPanel } from "./StaffDesk";

function Overview() {
  const { loading, data, error } = useStaffQuery("/support/overview");
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading && !data) return <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>;
  const { customers: c, payments_last_7_days: p } = data;
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <Stat label="Customers" value={c.total} hint={`${c.new_last_7_days} new this week`} />
        <Stat label="Email not verified" value={c.unverified} tone={c.unverified ? "warning" : undefined} hint="May need help finishing sign-up" />
        <Stat label="Failed payments (7d)" value={p.failed.count} tone={p.failed.count ? "danger" : undefined} />
        <Stat label="Payments in progress (7d)" value={p.open.count} tone={p.open.count ? "warning" : undefined} />
      </div>
      <Card className="overflow-hidden">
        <div className="px-5 py-4 border-b border-line">
          <h2 className="font-bold text-fg">Recent failed payments</h2>
          <p className="text-sm text-muted">Customers who may contact you about a declined EMI payment.</p>
        </div>
        {data.recent_failed_payments.length === 0 ? <p className="p-5 text-sm text-muted">No failed payments in the last 7 days.</p> : (
          <ul>
            {data.recent_failed_payments.map((x) => (
              <li key={x.payment_id} className="px-5 py-3.5 border-b border-line last:border-0 flex items-center justify-between gap-3 text-sm">
                <span className="min-w-0">
                  <span className="block font-semibold text-fg tabular">{fmtINR(x.total)} <span className="font-normal text-muted">· {x.customer_email}</span></span>
                  <span className="block text-xs text-muted truncate">{x.loan_label} · {fmtDateTime(x.created_at)} · {x.receipt_number}</span>
                  {x.failure_reason && <span className="block text-xs text-danger-fg">{x.failure_reason}</span>}
                </span>
                <PaymentBadge status={x.status} />
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

export function SupportDashboard() {
  const { user } = useStaff();
  const [tab, setTab] = useState("overview");
  const [open, setOpen] = useState(null);
  return (
    <>
      <div className="flex flex-col sm:flex-row sm:items-end sm:justify-between gap-4 mb-6">
        <div>
          <h1 className="text-[26px] sm:text-3xl font-extrabold tracking-tight text-fg">Support desk</h1>
          <p className="text-muted mt-1">Signed in as {user.full_name}. Answer requests, check payment issues and look up customers.</p>
        </div>
        <Segmented id="support" label="Support sections" value={tab} onChange={setTab} tabs={[
          { key: "overview", label: "Needs attention" }, { key: "tickets", label: "Tickets" },
          { key: "issues", label: "Payment issues" }, { key: "customers", label: "Find a customer" },
        ]} />
      </div>
      {tab === "overview" && <Overview />}
      {tab === "tickets" && <TicketsPanel onOpenCustomer={setOpen} />}
      {tab === "issues" && <PaymentIssues onOpenCustomer={setOpen} />}
      {tab === "customers" && <CustomerSearch onOpen={setOpen} />}
      {open && <CustomerDialog userId={open} onClose={() => setOpen(null)} />}
    </>
  );
}
