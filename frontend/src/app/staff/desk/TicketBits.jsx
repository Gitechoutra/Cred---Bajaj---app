import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { Paperclip, StickyNote } from "lucide-react";
import { Button, ModalShell } from "../../components/ui";
import { fmtDateTime, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { Avatar } from "../admin/kit";
import {
  CATEGORY, deskPaths, fieldCls, FormRow, PRIORITIES, PRIORITY, PriorityTag, SlaTag, StaffName, StatusPill, useDesk, useDeskAction,
} from "./deskKit";

/** The ticket queue as a table (wide screens) and cards (phones). */
export function TicketTable({ tickets, meId, linkSuffix = "", dense = false }) {
  const { portal } = useStaff();
  const navigate = useNavigate();
  const base = deskPaths(portal).tickets;
  const open = (t) => navigate(`${base}/${t.id}${linkSuffix}`);
  return (
    <>
      <div className="hidden md:block overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line">
              <th scope="col" className="px-5 py-3 font-semibold">Ticket</th>
              <th scope="col" className="px-3 py-3 font-semibold">Customer</th>
              {!dense && <th scope="col" className="px-3 py-3 font-semibold">Category</th>}
              <th scope="col" className="px-3 py-3 font-semibold">Priority</th>
              <th scope="col" className="px-3 py-3 font-semibold">Status</th>
              <th scope="col" className="px-3 py-3 font-semibold">Agent</th>
              <th scope="col" className="px-3 py-3 font-semibold">SLA</th>
              <th scope="col" className="px-5 py-3 font-semibold text-right">Created</th>
            </tr>
          </thead>
          <tbody>
            {tickets.map((t) => (
              <tr key={t.id} onClick={() => open(t)} className={`border-b border-line/60 last:border-0 cursor-pointer hover:bg-surface-2/50 transition-colors ${t.priority === "CRITICAL" && !["RESOLVED", "CLOSED"].includes(t.status) ? "bg-danger/[0.04]" : ""}`}>
                <td className="px-5 py-3 max-w-[320px]">
                  <Link to={`${base}/${t.id}${linkSuffix}`} onClick={(e) => e.stopPropagation()} className="block font-semibold text-fg truncate hover:text-accent">{t.subject}</Link>
                  <span className="flex items-center gap-2 text-xs text-muted mt-0.5">
                    <span className="font-mono">{t.reference}</span>
                    {t.note_count > 0 && <span className="inline-flex items-center gap-0.5" title={`${t.note_count} internal notes`}><StickyNote className="w-3 h-3" aria-hidden />{t.note_count}</span>}
                    {t.attachment_count > 0 && <span className="inline-flex items-center gap-0.5" title={`${t.attachment_count} files`}><Paperclip className="w-3 h-3" aria-hidden />{t.attachment_count}</span>}
                    {t.source === "PAYMENT_FAILURE" && <span className="text-warning-fg">Auto · payment</span>}
                    {t.source === "COMPLAINT" && <span className="text-[#D8B4FE]">Complaint</span>}
                  </span>
                </td>
                <td className="px-3 py-3 max-w-[200px]">
                  <span className="block text-fg truncate">{t.customer?.full_name || "—"}</span>
                  <span className="block text-xs text-muted truncate">{t.customer?.email}</span>
                </td>
                {!dense && <td className="px-3 py-3 text-muted whitespace-nowrap">{CATEGORY[t.category] || t.category}</td>}
                <td className="px-3 py-3"><PriorityTag priority={t.priority} /></td>
                <td className="px-3 py-3"><StatusPill status={t.status} /></td>
                <td className="px-3 py-3 text-muted whitespace-nowrap max-w-[150px] truncate">
                  <StaffName s={t.assignee} me={meId} />
                  {t.assignee && t.status === "ASSIGNED" && <span className="block text-[11px] text-warning-fg">Not accepted yet</span>}
                </td>
                <td className="px-3 py-3"><SlaTag sla={t.sla} /></td>
                <td className="px-5 py-3 text-right text-xs text-muted whitespace-nowrap" title={fmtDateTime(t.created_at)}>{timeAgo(t.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="md:hidden divide-y divide-line/60">
        {tickets.map((t) => (
          <li key={t.id}>
            <Link to={`${base}/${t.id}${linkSuffix}`} className="block px-4 py-3.5 hover:bg-surface-2/50">
              <div className="flex items-start justify-between gap-2">
                <span className="min-w-0">
                  <span className="block font-semibold text-fg truncate">{t.subject}</span>
                  <span className="block text-xs text-muted truncate"><span className="font-mono">{t.reference}</span> · {t.customer?.full_name || t.customer?.email}</span>
                </span>
                <span className="text-[11px] text-subtle whitespace-nowrap">{timeAgo(t.created_at)}</span>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 mt-2">
                <PriorityTag priority={t.priority} /><StatusPill status={t.status} /><SlaTag sla={t.sla} />
              </div>
              <p className="text-xs text-muted mt-1.5 truncate">Agent: <StaffName s={t.assignee} me={meId} /></p>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

/** One-line ticket for side lists (dashboard alerts, customer view). */
export function TicketLine({ t, right }) {
  const { portal } = useStaff();
  return (
    <Link to={`${deskPaths(portal).tickets}/${t.id}`} className="flex items-center gap-3 px-4 py-3 hover:bg-surface-2/50 border-b border-line/60 last:border-0">
      <span aria-hidden className="w-1 self-stretch rounded-full shrink-0" style={{ background: PRIORITY[t.priority]?.bar }} />
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-fg truncate">{t.subject}</span>
        <span className="block text-xs text-muted truncate"><span className="font-mono">{t.reference}</span> · {t.customer?.full_name || t.customer?.email || "—"} · <StaffName s={t.assignee} /></span>
      </span>
      <span className="shrink-0 flex flex-col items-end gap-1">{right || <SlaTag sla={t.sla} />}</span>
    </Link>
  );
}

/** Customer picker: type a name, email, phone or customer ID. */
export function CustomerPicker({ value, onChange, error }) {
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const res = useDesk(term.length >= 2 ? `/desk/customers?q=${encodeURIComponent(term)}` : null);
  if (value) {
    return (
      <div className="flex items-center gap-3 rounded-xl border border-line-strong bg-surface-2/50 p-3">
        <Avatar name={value.full_name} email={value.email} size="sm" />
        <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-fg truncate">{value.full_name || "—"}</span>
          <span className="block text-xs text-muted truncate">{value.email} · {value.mobile_number || "no phone"}</span></span>
        <Button size="sm" variant="ghost" onClick={() => onChange(null)}>Change</Button>
      </div>
    );
  }
  return (
    <div>
      <div className="flex gap-2">
        <input id="nt-customer" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, email, phone or customer ID"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setTerm(q.trim()); } }}
          className={`${fieldCls(error)} h-11 flex-1 min-w-0`} />
        <Button size="sm" variant="secondary" className="h-11" onClick={() => setTerm(q.trim())} disabled={q.trim().length < 2}>Find</Button>
      </div>
      {term.length >= 2 && (
        <div className="mt-2 rounded-xl border border-line max-h-56 overflow-y-auto">
          {res.loading && !res.data ? <p className="px-3 py-3 text-sm text-muted">Searching…</p>
            : res.error ? <p className="px-3 py-3 text-sm text-danger-fg">{res.error}</p>
            : !res.data?.customers?.length ? <p className="px-3 py-3 text-sm text-muted">No customer matches “{term}”.</p>
            : res.data.customers.map((c) => (
              <button key={c.user_id} type="button" onClick={() => onChange(c)} className="w-full text-left flex items-center gap-3 px-3 py-2.5 hover:bg-surface-2 border-b border-line/60 last:border-0">
                <Avatar name={c.full_name} email={c.email} size="sm" />
                <span className="min-w-0"><span className="block text-sm font-semibold text-fg truncate">{c.full_name || "—"}</span>
                  <span className="block text-xs text-muted truncate">{c.email} · {c.mobile_number || "no phone"}{c.open_tickets ? ` · ${c.open_tickets} open` : ""}</span></span>
              </button>
            ))}
        </div>
      )}
    </div>
  );
}

/** Log a ticket on a customer's behalf (phone call, email, complaint). The customer sees the first message. */
export function NewTicketDialog({ onClose, customer: preset }) {
  const { portal } = useStaff();
  const act = useDeskAction();
  const navigate = useNavigate();
  const [customer, setCustomer] = useState(preset || null);
  const [f, setF] = useState({ subject: "", category: "PAYMENT", priority: "MEDIUM", payment_ref: "", message: "", complaint: false });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value })); setErrors((x) => ({ ...x, [k]: undefined })); };
  const submit = async (e) => {
    e.preventDefault();
    const err = {};
    if (!customer) err.customer = "Choose a customer.";
    if (f.subject.trim().length < 5) err.subject = "Write a short subject (at least 5 characters).";
    if (f.message.trim().length < 2) err.message = "Write the first message to the customer.";
    if (Object.keys(err).length) { setErrors(err); return; }
    setBusy(true);
    const r = await act("/tickets", { body: { customer: customer.user_id, subject: f.subject, category: f.complaint ? "COMPLAINT" : f.category,
      priority: f.priority, payment_ref: f.payment_ref || undefined, message: f.message, source: f.complaint ? "COMPLAINT" : "STAFF" },
    success: "Ticket created — the customer has been emailed.", quiet: true });
    setBusy(false);
    if (!r.ok) { setErrors({ ...(r.errors || {}), form: r.message }); return; }
    onClose();
    navigate(`${deskPaths(portal).tickets}/${r.data.ticket.id}`);
  };
  return (
    <ModalShell title="New ticket" subtitle="Log a request for a customer — from a call, an email or a complaint. You will own it." onClose={onClose} busy={busy} wide>
      <form onSubmit={submit} noValidate className="space-y-4">
        <FormRow label="Customer" id="nt-customer" error={errors.customer}><CustomerPicker value={customer} onChange={(c) => { setCustomer(c); setErrors((x) => ({ ...x, customer: undefined })); }} error={errors.customer} /></FormRow>
        <FormRow label="Subject" id="nt-subject" error={errors.subject}>
          <input id="nt-subject" value={f.subject} onChange={set("subject")} maxLength={120} className={`${fieldCls(errors.subject)} h-11`} placeholder="e.g. Electricity bill paid but not credited" />
        </FormRow>
        <div className="grid sm:grid-cols-3 gap-3">
          <FormRow label="Category" id="nt-cat" error={errors.category}>
            <select id="nt-cat" value={f.complaint ? "COMPLAINT" : f.category} disabled={f.complaint} onChange={set("category")} className={`${fieldCls()} h-11`}>
              {Object.entries(CATEGORY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </FormRow>
          <FormRow label="Priority" id="nt-pri" error={errors.priority}>
            <select id="nt-pri" value={f.priority} onChange={set("priority")} className={`${fieldCls()} h-11`}>
              {PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY[p].label}</option>)}
            </select>
          </FormRow>
          <FormRow label="Transaction ID (optional)" id="nt-ref" error={errors.payment_ref}>
            <input id="nt-ref" value={f.payment_ref} onChange={set("payment_ref")} maxLength={40} className={`${fieldCls()} h-11 font-mono`} placeholder="Receipt / txn ref" />
          </FormRow>
        </div>
        <label className="flex items-start gap-2.5 text-sm text-fg">
          <input type="checkbox" checked={f.complaint} onChange={set("complaint")} className="mt-0.5 w-4 h-4 accent-[#00C594]" />
          <span>This is a formal complaint <span className="block text-xs text-muted">Recorded with the Complaint category and source.</span></span>
        </label>
        <FormRow label="First message to the customer" id="nt-msg" error={errors.message} hint="The customer sees this in the app and gets it by email.">
          <textarea id="nt-msg" rows={4} maxLength={2000} value={f.message} onChange={set("message")} className={`${fieldCls(errors.message)} py-3`}
            placeholder="Summarise the request and what happens next" />
        </FormRow>
        {errors.form && <p className="text-sm text-danger-fg" role="alert">{errors.form}</p>}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" loading={busy}>Create ticket</Button>
        </div>
      </form>
    </ModalShell>
  );
}
