import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { CheckCircle2, SearchCheck, ShieldAlert, Wallet } from "lucide-react";
import { Button, ModalShell, Skeleton, useToast } from "../../components/ui";
import { fmtDateTime, fmtINR, timeAgo, titleCase } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { Empty, ErrorState, KV, PageTitle, Pager, Panel, Pill, SearchBox, Select, TableSkeleton, Tabs, TXN_STATUS, useFilters } from "../admin/kit";
import { deskPaths, ESCALATION_REASONS, fieldCls, FormRow, StatusPill, useDesk, useDeskAction } from "./deskKit";

const CASE = {
  INVESTIGATING: { label: "Investigating", dot: "bg-[#F59E0B]", cls: "text-warning-fg bg-warning-soft border-warning/30" },
  ESCALATED: { label: "Escalated", dot: "bg-[#C084FC]", cls: "text-[#D8B4FE] bg-[#C084FC]/10 border-[#C084FC]/30" },
  RESOLVED: { label: "Resolved", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
};
const METHOD = { card_transfer: "Card → bank transfer", upi_app: "UPI app" };
const REFUND = { NONE: null, REQUESTED: "Refund on its way", PARTIAL: "Partly refunded", REFUNDED: "Refunded", FAILED: "Refund failed" };

function CaseDialog({ row, onClose, onChanged }) {
  const { portal } = useStaff();
  const act = useDeskAction();
  const toast = useToast();
  const navigate = useNavigate();
  const { data, error, loading, reload } = useDesk(`/desk/payments/${row.kind}/${row.id}`);
  const [mode, setMode] = useState("note");
  const [f, setF] = useState({ note: "", resolution: "", level: "SENIOR", reason: "PAYMENT_UNRESOLVED", details: "" });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors({}); };

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    let r;
    if (mode === "escalate") {
      if (f.details.trim().length < 10) { setBusy(false); setErrors({ details: "Explain what was checked and what is needed (at least 10 characters)." }); return; }
      r = await act(`/desk/payments/${row.kind}/${row.id}/escalate`, { body: { level: f.level, reason: f.reason, details: f.details }, quiet: true });
    } else if (mode === "resolve") {
      if (f.resolution.trim().length < 5) { setBusy(false); setErrors({ resolution: "Describe how it was resolved (at least 5 characters)." }); return; }
      r = await act(`/desk/payments/${row.kind}/${row.id}/case`, { body: { status: "RESOLVED", resolution: f.resolution }, quiet: true });
    } else {
      if (f.note.trim().length < 3) { setBusy(false); setErrors({ note: "Write what you found or did." }); return; }
      r = await act(`/desk/payments/${row.kind}/${row.id}/case`, { body: { status: "INVESTIGATING", note: f.note }, quiet: true });
    }
    setBusy(false);
    if (!r.ok) { setErrors({ ...(r.errors || {}), form: r.message }); return; }
    toast("success", r.data.message);
    onChanged();
    if (mode === "escalate") { onClose(); navigate(`${deskPaths(portal).tickets}/${r.data.ticket.id}`); return; }
    setF((x) => ({ ...x, note: "", resolution: "" })); setMode("note"); reload();
  };

  const p = data?.payment;
  const c = data?.case;
  return (
    <ModalShell title={`Payment ${row.transaction_id}`} subtitle={`${row.title} · ${row.customer?.full_name || row.customer?.email || ""}`} onClose={onClose} busy={busy} wide>
      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <Skeleton className="h-72" /> : (
        <div className="space-y-5">
          <div className="grid sm:grid-cols-2 gap-x-6">
            <div>
              <KV k="Transaction ID" v={p.transaction_id} mono />
              <KV k="Amount" v={<span className="tabular">{fmtINR(p.total)} <span className="text-muted font-normal">({fmtINR(p.amount)} + fee {fmtINR(p.fee || 0)})</span></span>} />
              <KV k="Method" v={METHOD[p.method] || titleCase(p.method || "—")} />
              <KV k="Date" v={fmtDateTime(p.created_at)} />
            </div>
            <div>
              <KV k="Status" v={<Pill status={p.status} map={TXN_STATUS} />} />
              <KV k="Refund" v={REFUND[p.refund_status] || (p.refund_status ? titleCase(p.refund_status) : "—")} />
              <KV k="Customer" v={p.customer ? <Link className="text-accent hover:underline" to={`${deskPaths(portal).customers}/${p.customer.user_id}`}>{p.customer.full_name || p.customer.email}</Link> : "—"} />
              <KV k="Case" v={c ? <Pill status={c.status} map={CASE} /> : "Not opened"} />
            </div>
          </div>
          {p.reason && <div className="rounded-xl border border-danger/30 bg-danger/[0.06] px-4 py-3 text-sm"><p className="text-[11px] font-semibold uppercase tracking-wider text-danger-fg">Failure reason</p><p className="text-fg mt-0.5">{p.reason}</p></div>}

          {data.tickets.length > 0 && (
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-subtle mb-2">Linked tickets</p>
              <ul className="space-y-1.5">
                {data.tickets.map((t) => (
                  <li key={t.id}><Link to={`${deskPaths(portal).tickets}/${t.id}`} onClick={onClose} className="flex items-center justify-between gap-3 rounded-xl border border-line px-3 py-2 hover:bg-surface-2/60 text-sm">
                    <span className="min-w-0 truncate"><span className="font-mono text-xs text-muted mr-1.5">{t.reference}</span>{t.subject}</span><StatusPill status={t.status} />
                  </Link></li>
                ))}
              </ul>
            </div>
          )}

          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-subtle mb-2">Investigation</p>
            {!c?.notes?.length ? <p className="text-sm text-muted">No findings recorded yet.</p> : (
              <ol className="space-y-2">
                {c.notes.map((n, i) => (
                  <li key={i} className="rounded-xl border border-line bg-surface-2/40 px-3.5 py-2.5 text-sm">
                    <p className="text-fg whitespace-pre-wrap">{n.body}</p>
                    <p className="text-xs text-muted mt-1"><Pill status={n.status} map={CASE} /> <span className="ml-1">{n.author} · {fmtDateTime(n.created_at)}</span></p>
                  </li>
                ))}
              </ol>
            )}
            {c?.resolution && <p className="mt-2 text-sm text-success-fg"><CheckCircle2 className="inline w-4 h-4 -mt-0.5 mr-1" aria-hidden />Resolution: {c.resolution}</p>}
          </div>

          <form onSubmit={save} noValidate className="rounded-2xl border border-line p-4 space-y-3">
            <Tabs id="case" label="Action" value={mode} onChange={(m) => { setMode(m); setErrors({}); }} tabs={[
              { key: "note", label: "Add finding" }, { key: "resolve", label: "Resolve" }, { key: "escalate", label: "Escalate" },
            ]} />
            {mode === "note" && <FormRow label="What you checked or did" id="pc-note" error={errors.note}><textarea id="pc-note" rows={3} maxLength={2000} value={f.note} onChange={set("note")} className={`${fieldCls(errors.note)} py-3`} placeholder="e.g. The gateway shows the payment captured; biller rejected it — refund to be initiated" /></FormRow>}
            {mode === "resolve" && <FormRow label="Resolution" id="pc-res" error={errors.resolution} hint="Record the actual outcome (e.g. refund reference). This does not move money — it records what happened."><textarea id="pc-res" rows={3} maxLength={2000} value={f.resolution} onChange={set("resolution")} className={`${fieldCls(errors.resolution)} py-3`} /></FormRow>}
            {mode === "escalate" && (
              <>
                <div className="grid sm:grid-cols-2 gap-3">
                  <FormRow label="Escalate to" id="pe-level"><select id="pe-level" value={f.level} onChange={set("level")} className={`${fieldCls()} h-11`}><option value="SENIOR">Senior support</option><option value="ADMIN">Admin</option></select></FormRow>
                  <FormRow label="Reason" id="pe-reason"><select id="pe-reason" value={f.reason} onChange={set("reason")} className={`${fieldCls()} h-11`}>{ESCALATION_REASONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></FormRow>
                </div>
                <FormRow label="Details" id="pe-details" error={errors.details} hint="Opens (or reuses) a ticket for this payment and escalates it."><textarea id="pe-details" rows={3} maxLength={1500} value={f.details} onChange={set("details")} className={`${fieldCls(errors.details)} py-3`} /></FormRow>
              </>
            )}
            {errors.form && <p className="text-sm text-danger-fg" role="alert">{errors.form}</p>}
            <div className="flex justify-end"><Button type="submit" size="sm" loading={busy}>{mode === "escalate" ? <><ShieldAlert className="w-4 h-4" aria-hidden />Escalate</> : mode === "resolve" ? <><CheckCircle2 className="w-4 h-4" aria-hidden />Mark resolved</> : <><SearchCheck className="w-4 h-4" aria-hidden />Save finding</>}</Button></div>
          </form>
        </div>
      )}
    </ModalShell>
  );
}

export function DeskPayments() {
  const [f, setF, query] = useFilters({ type: "FAILED", case: "", q: "", days: "90", page: "1" });
  const { data, error, loading, reload } = useDesk(`/desk/payments?${query()}`);
  const [open, setOpen] = useState(null);
  return (
    <>
      <PageTitle eyebrow="Support desk" title="Payment issues"
        text="Failed, pending and disputed payments with the customer, amount, method and reason. Record what you found, resolve the case, or escalate it." />
      <Panel bodyClass="p-0">
        <div className="p-4 border-b border-line/70 space-y-3">
          <Tabs wrap id="pay" label="Payment problem" value={f.type} onChange={(t) => setF({ type: t })} tabs={[
            { key: "FAILED", label: "Failed", count: data?.counts.FAILED }, { key: "PENDING", label: "Pending", count: data?.counts.PENDING },
            { key: "DISPUTED", label: "Disputed", count: data?.counts.DISPUTED }, { key: "REFUNDS", label: "Refunds", count: data?.counts.REFUNDS },
          ]} />
          <div className="flex flex-wrap items-center gap-2">
            <SearchBox className="flex-1 min-w-[200px]" label="Search payments" value={f.q} onChange={(q) => setF({ q })} placeholder="Transaction ID, customer name or email" />
            <Select label="Case" value={f.case} onChange={(v) => setF({ case: v })} options={[["", "Any"], ["NONE", "No case yet"], ["OPEN", "Being investigated"], ["RESOLVED", "Resolved"]]} />
            <Select label="Period" value={f.days} onChange={(v) => setF({ days: v })} options={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"], ["365", "1 year"]]} />
          </div>
        </div>
        {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton rows={6} />
          : !data.payments.length ? <Empty icon={Wallet} title="No payments here" text={f.q || f.case ? "Try a different search or filter." : "Nothing in this category for the selected period."} />
          : (
            <>
              <div className={`overflow-x-auto ${loading ? "opacity-60" : ""}`}>
                <table className="w-full text-sm min-w-[860px]">
                  <thead>
                    <tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line">
                      <th scope="col" className="px-5 py-3 font-semibold">Transaction</th><th scope="col" className="px-3 py-3 font-semibold">Customer</th>
                      <th scope="col" className="px-3 py-3 font-semibold text-right">Amount</th><th scope="col" className="px-3 py-3 font-semibold">Method</th>
                      <th scope="col" className="px-3 py-3 font-semibold">Reason</th><th scope="col" className="px-3 py-3 font-semibold">Status</th>
                      <th scope="col" className="px-3 py-3 font-semibold">Case</th><th scope="col" className="px-5 py-3 font-semibold text-right">Date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.payments.map((r) => (
                      <tr key={`${r.kind}-${r.id}`} onClick={() => setOpen(r)} className="border-b border-line/60 last:border-0 cursor-pointer hover:bg-surface-2/50">
                        <td className="px-5 py-3 max-w-[240px]">
                          <button type="button" onClick={(e) => { e.stopPropagation(); setOpen(r); }} className="block text-left font-semibold text-fg truncate hover:text-accent max-w-full">{r.emoji} {r.title}</button>
                          <span className="block text-xs text-muted font-mono truncate">{r.transaction_id}</span>
                        </td>
                        <td className="px-3 py-3 max-w-[180px]"><span className="block text-fg truncate">{r.customer?.full_name || "—"}</span><span className="block text-xs text-muted truncate">{r.customer?.email}</span></td>
                        <td className="px-3 py-3 text-right font-semibold text-fg tabular whitespace-nowrap">{fmtINR(r.total)}</td>
                        <td className="px-3 py-3 text-muted whitespace-nowrap">{METHOD[r.method] || titleCase(r.method || "—")}</td>
                        <td className="px-3 py-3 text-muted max-w-[200px]"><span className="block truncate" title={r.reason || ""}>{r.reason || (REFUND[r.refund_status] ?? "—")}</span></td>
                        <td className="px-3 py-3"><Pill status={r.status} map={TXN_STATUS} />{r.tickets.length > 0 && <span className="block text-[11px] text-[#D8B4FE] mt-1">{r.tickets.length} ticket{r.tickets.length === 1 ? "" : "s"}</span>}</td>
                        <td className="px-3 py-3">{r.case ? <Pill status={r.case.status} map={CASE} /> : <span className="text-xs text-subtle">—</span>}</td>
                        <td className="px-5 py-3 text-right text-xs text-muted whitespace-nowrap" title={fmtDateTime(r.created_at)}>{timeAgo(r.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager page={f.page} pages={data.pages} total={data.total} noun="payment" onPage={(p) => setF({ page: p })} />
            </>
          )}
      </Panel>
      {open && <CaseDialog row={open} onClose={() => setOpen(null)} onChanged={() => reload()} />}
    </>
  );
}
