import { useState } from "react";
import { AlertTriangle, ChevronLeft, ChevronRight, Clock, Inbox, RotateCcw, Search, Send, XCircle } from "lucide-react";
import { Badge, Banner, Button, Card, EmptyState, Field, ModalShell, Skeleton, inputCls, useToast } from "../components/ui";
import { fmtDateTime, fmtINR } from "../utils/format";
import { Segmented } from "../pages/app/Segmented";
import { useStaff } from "./StaffAuth";
import { useStaffQuery } from "./StaffShared";
import { REFUND_LABEL } from "./admin/kit";

export const TICKET_STATUS = {
  OPEN: { label: "Needs reply", tone: "danger" },
  ASSIGNED: { label: "Assigned", tone: "warning" },
  ESCALATED: { label: "Escalated", tone: "danger" },
  IN_PROGRESS: { label: "In progress", tone: "warning" },
  WAITING_ON_CUSTOMER: { label: "Waiting on customer", tone: "neutral" },
  RESOLVED: { label: "Resolved", tone: "success" },
  CLOSED: { label: "Closed", tone: "neutral" },
};
const CATEGORY = { PAYMENT: "Payment", REFUND: "Refund", BILL: "Bills", CARD: "Cards", ACCOUNT: "Account", LOGIN: "Sign-in / OTP", REWARDS: "Rewards", COMPLAINT: "Complaint", OTHER: "Other" };
const BILL_STATE = { PAID: ["Paid", "success"], PROCESSING: ["Processing", "warning"], AWAITING_PAYMENT: ["Awaiting payment", "neutral"],
  FAILED: ["Failed", "danger"], CANCELLED: ["Cancelled", "neutral"] };

/** A bill payment row for staff. */
export function StaffPaymentRow({ p, onOpenCustomer }) {
  const [label, tone] = BILL_STATE[p.state] || [p.state, "neutral"];
  const what = `${p.category_name} · ${p.biller_name} ${p.account_label}`;
  const reason = p.failure_reason || p.fulfilment_message;
  return (
    <li className="px-5 py-3.5 border-b border-line last:border-0 flex flex-wrap items-center justify-between gap-3 text-sm">
      <span className="min-w-0 flex-1">
        <span className="block font-semibold text-fg tabular">{fmtINR(p.total)} <span className="font-normal text-muted">· {what}</span></span>
        <span className="block text-xs text-muted truncate">
          {fmtDateTime(p.created_at)} · <span className="font-mono">{p.receipt_number}</span>
          {p.customer && <> · {onOpenCustomer
            ? <button type="button" className="text-accent hover:underline" onClick={() => onOpenCustomer(p.customer.user_id)}>{p.customer.email}</button>
            : p.customer.email}</>}
        </span>
        {reason && <span className="block text-xs text-danger-fg">{reason}</span>}
        {p.refund_status && p.refund_status !== "NONE" && (
          <span className={`block text-xs ${p.refund_status === "FAILED" ? "text-danger-fg font-semibold" : "text-muted"}`}>
            {p.refund_status === "FAILED" ? "Refund failed — an admin can retry it under Refunds" : `${REFUND_LABEL[p.refund_status] || "Refund"}${p.refund_ref ? ` · ${p.refund_ref}` : ""}`}
          </span>
        )}
      </span>
      <Badge tone={tone}>{label}</Badge>
    </li>
  );
}

/** Failed, stuck and refunded payments (last 30 days). */
export function PaymentIssues({ onOpenCustomer }) {
  const { portal } = useStaff();
  const { loading, data, error, reload } = useStaffQuery(`/${portal}/payment-issues`);
  if (error) return <Banner tone="error">{error}</Banner>;
  if (loading && !data) return <Skeleton className="h-64" />;
  const sections = [
    ["stuck", "Stuck in progress", "Collected or pending for over 30 minutes without a final result. Check them in the payment gateway / the biller.", Clock],
    ["failed", "Failed payments", "Declined at the gateway, or refused by the biller (refunded).", XCircle],
    ["refunds", "Refunds", "Bill payments refunded because the biller declined them.", RotateCcw],
  ];
  return (
    <div className="space-y-6">
      <div className="flex justify-end"><Button size="sm" variant="secondary" onClick={reload}>Refresh</Button></div>
      {sections.map(([key, title, text, Icon]) => (
        <Card key={key} className="overflow-hidden">
          <div className="px-5 py-4 border-b border-line flex items-start gap-3">
            <Icon className="w-5 h-5 text-muted mt-0.5 shrink-0" aria-hidden />
            <div>
              <h2 className="font-bold text-fg">{title} <span className="text-muted font-medium tabular">· {data[key].length}</span></h2>
              <p className="text-sm text-muted">{text}</p>
            </div>
          </div>
          {data[key].length === 0 ? <p className="p-5 text-sm text-muted">Nothing here in the last {data.days} days.</p> : (
            <ul>{data[key].map((p) => <StaffPaymentRow key={`${p.kind}${p.payment_id}`} p={p} onOpenCustomer={onOpenCustomer} />)}</ul>
          )}
        </Card>
      ))}
    </div>
  );
}

function TicketDialog({ ticketId, onClose, onChanged, onOpenCustomer }) {
  const { portal, api } = useStaff();
  const toast = useToast();
  const { loading, data, error, reload } = useStaffQuery(`/${portal}/tickets/${ticketId}`);
  const [reply, setReply] = useState("");
  const [status, setStatus] = useState("WAITING_ON_CUSTOMER");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const t = data?.ticket;

  const send = async (e) => {
    e.preventDefault();
    if (reply.trim().length < 2) { setErr("Write a reply."); return; }
    setBusy("send"); setErr("");
    const r = await api(`/${portal}/tickets/${ticketId}/messages`, { method: "POST", body: { message: reply, status } });
    setBusy("");
    if (!r.ok) { setErr(r.errors?.message || r.message); return; }
    setReply(""); toast("success", "Reply sent. The customer is notified by email."); reload(); onChanged();
  };
  const patch = async (body) => {
    setBusy("patch");
    const r = await api(`/${portal}/tickets/${ticketId}`, { method: "PATCH", body });
    setBusy("");
    if (r.ok) { reload(); onChanged(); } else toast("error", r.message);
  };

  return (
    <ModalShell wide title={t ? t.subject : "Ticket"} subtitle={t ? `${t.reference} · ${CATEGORY[t.category]}${t.payment_ref ? ` · ${t.payment_ref}` : ""}` : ""} onClose={onClose}>
      {error && <Banner tone="error">{error}</Banner>}
      {loading && !t && <Skeleton className="h-64" />}
      {t && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].label}</Badge>
            {t.priority === "HIGH" && <Badge tone="danger" icon={AlertTriangle}>High priority</Badge>}
            {t.customer && (
              <button type="button" className="text-sm text-accent font-semibold hover:underline" onClick={() => onOpenCustomer(t.customer.user_id)}>
                {t.customer.full_name} · {t.customer.email}
              </button>
            )}
            <span className="ml-auto flex gap-1">
              <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => patch({ priority: t.priority === "HIGH" ? "NORMAL" : "HIGH" })}>
                {t.priority === "HIGH" ? "Normal priority" : "Mark high priority"}
              </Button>
              {t.status !== "CLOSED" && <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => patch({ status: "CLOSED" })}>Close</Button>}
              {t.status === "CLOSED" && <Button size="sm" variant="ghost" disabled={!!busy} onClick={() => patch({ status: "OPEN" })}>Reopen</Button>}
            </span>
          </div>
          <ol className="space-y-3 max-h-[45vh] overflow-y-auto pr-1">
            {t.messages.map((m) => {
              const staff = m.author_role !== "USER";
              return (
                <li key={m.id} className={`flex ${staff ? "justify-end" : "justify-start"}`}>
                  <div className={`max-w-[85%] rounded-2xl px-4 py-3 ${staff ? "bg-accent-soft border border-mint-600/30" : "bg-surface-2 border border-line"}`}>
                    <p className="text-xs font-semibold text-muted">{m.author_name} · {fmtDateTime(m.created_at)}</p>
                    <p className="text-sm text-fg mt-1 whitespace-pre-wrap break-words">{m.body}</p>
                  </div>
                </li>
              );
            })}
          </ol>
          {t.status !== "CLOSED" && (
            <form onSubmit={send} noValidate className="space-y-3">
              <Field label="Reply to the customer" error={err}>
                {(p) => <textarea {...p} rows={4} maxLength={2000} className={`${inputCls(err)} !h-auto py-3`} value={reply}
                  onChange={(e) => { setReply(e.target.value); setErr(""); }} />}
              </Field>
              <div className="flex flex-wrap items-center gap-2">
                <select aria-label="Status after replying" className={`${inputCls()} !h-10 !w-64 text-sm`} value={status} onChange={(e) => setStatus(e.target.value)}>
                  <option value="WAITING_ON_CUSTOMER">Then: waiting on customer</option>
                  <option value="IN_PROGRESS">Then: in progress</option>
                  <option value="RESOLVED">Then: resolved</option>
                </select>
                <Button type="submit" loading={busy === "send"}><Send className="w-4 h-4" aria-hidden />Send reply</Button>
              </div>
            </form>
          )}
        </div>
      )}
    </ModalShell>
  );
}

/** Ticket queue: filter, search, open a ticket to reply / change its status. */
export function TicketsPanel({ onOpenCustomer }) {
  const { portal } = useStaff();
  const [status, setStatus] = useState("ACTIVE");
  const [input, setInput] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(null);
  const { loading, data, error, reload } = useStaffQuery(`/${portal}/tickets?status=${status}&q=${encodeURIComponent(q)}&page=${page}&per_page=15`);
  const c = data?.counts;
  return (
    <>
      <Card className="overflow-hidden">
        <div className="p-4 sm:p-5 border-b border-line flex flex-col lg:flex-row gap-3 lg:items-center lg:justify-between">
          <Segmented id={`tickets-${portal}`} label="Ticket status" value={status} onChange={(s) => { setStatus(s); setPage(1); }} tabs={[
            { key: "ACTIVE", label: "Active", count: c ? c.open + c.in_progress + c.waiting_on_customer : undefined },
            { key: "OPEN", label: "Needs reply", count: c?.open },
            { key: "RESOLVED", label: "Resolved", count: c?.resolved },
            { key: "ALL", label: "All" },
          ]} />
          <form onSubmit={(e) => { e.preventDefault(); setQ(input.trim()); setPage(1); }} className="flex gap-2">
            <label className="relative flex-1 lg:w-64">
              <span className="sr-only">Search tickets</span>
              <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
              <input value={input} onChange={(e) => setInput(e.target.value)} placeholder="Reference, subject, email…"
                className="w-full h-10 pl-10 pr-3 rounded-[var(--radius-control)] border border-line-strong bg-surface text-fg placeholder:text-subtle text-sm" />
            </label>
            <Button type="submit" size="sm" className="!h-10">Search</Button>
          </form>
        </div>
        {error && <div className="p-5"><Banner tone="error">{error}</Banner></div>}
        {loading && !data ? <div className="p-5 space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
          : data && data.tickets.length === 0 ? <div className="p-6"><EmptyState icon={Inbox} title="No tickets" text="Customer requests from Help & support appear here." /></div>
          : data && (
            <>
              <ul>
                {data.tickets.map((t) => (
                  <li key={t.id}>
                    <button type="button" onClick={() => setOpen(t.id)}
                      className="w-full px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 text-left border-b border-line last:border-0 hover:bg-surface-2">
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold text-fg truncate">{t.priority === "HIGH" && <AlertTriangle className="inline w-3.5 h-3.5 text-danger mr-1 -mt-0.5" aria-label="High priority" />}{t.subject}</span>
                        <span className="block text-xs text-muted truncate">{t.reference} · {CATEGORY[t.category]} · {t.customer?.email} · {fmtDateTime(t.last_message_at)} · {t.message_count} message{t.message_count === 1 ? "" : "s"}</span>
                      </span>
                      <Badge tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].label}</Badge>
                    </button>
                  </li>
                ))}
              </ul>
              <div className="px-5 py-3 border-t border-line flex items-center justify-between text-sm text-muted">
                <span>{data.total} ticket{data.total === 1 ? "" : "s"}</span>
                <span className="flex items-center gap-1">
                  <button type="button" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}
                    className="w-8 h-8 rounded-lg flex items-center justify-center hover:bg-surface-2 disabled:opacity-40"><ChevronLeft className="w-4 h-4" /></button>
                  <span className="tabular">{data.page} / {Math.max(data.pages, 1)}</span>
                  <button type="button" aria-label="Next page" disabled={page >= data.pages} onClick={() => setPage((p) => p + 1)}
                    className="w-8 h-8 rounded-lg flex items-center justify-center hover:bg-surface-2 disabled:opacity-40"><ChevronRight className="w-4 h-4" /></button>
                </span>
              </div>
            </>
          )}
      </Card>
      {open && <TicketDialog ticketId={open} onClose={() => setOpen(null)} onChanged={reload}
        onOpenCustomer={(id) => { setOpen(null); onOpenCustomer(id); }} />}
    </>
  );
}
