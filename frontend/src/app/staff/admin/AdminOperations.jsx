import { useState } from "react";
import { Link } from "react-router";
import { BookOpen, CheckCircle2, RefreshCw, Undo2, Webhook } from "lucide-react";
import { Badge, Banner, Button } from "../../components/ui";
import { fmtDateTime, fmtINR } from "../../utils/format";
import { DateRange, Empty, ErrorState, PageTitle, Pager, Panel, Pill, TableSkeleton, Tabs, useAdmin, useFilters } from "./kit";
import { FormDialog, STATE, Table, useAction } from "./platformKit";

/** Refunds, reconciliation, gateway notifications and the ledger. */
export function AdminOperations() {
  const [f, setF] = useFilters({ tab: "refunds", status: "", page: "1", from: "", to: "" });
  return (
    <>
      <PageTitle eyebrow="Money" title="Refunds & reconciliation" text="Money going back to customers, and checks that every payment matches the gateway." />
      <div className="mb-4"><Tabs id="ops" label="Section" wrap value={f.tab} onChange={(tab) => setF({ tab, status: "", from: "", to: "" })} tabs={[
        { key: "refunds", label: "Refunds" }, { key: "recon", label: "Reconciliation" }, { key: "ledger", label: "Ledger" }, { key: "webhooks", label: "Gateway notifications" }]} /></div>
      {f.tab === "recon" ? <Reconciliation /> : f.tab === "ledger" ? <Ledger f={f} setF={setF} /> : f.tab === "webhooks" ? <Webhooks f={f} setF={setF} /> : <RefundList f={f} setF={setF} />}
    </>
  );
}

function RefundList({ f, setF }) {
  const { data, error, reload } = useAdmin(`/admin/refunds?page=${f.page}${f.status ? `&status=${f.status}` : ""}`);
  const [run, busy] = useAction();
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <TableSkeleton />;
  const s = data.summary;
  const act = async (r, what) => {
    const x = await run(`/refunds/${r.id}/${what}`, { key: r.id + what, done: what === "retry" ? "Refund sent to the payment gateway again." : undefined });
    if (x.ok || x.status === 503) reload();
  };
  return (
    <Panel bodyClass="p-0" actions={<Tabs id="rf" label="Refund status" value={f.status} onChange={(status) => setF({ status })} tabs={[
      { key: "", label: "All" }, { key: "PENDING", label: "On the way", count: s.PENDING.count }, { key: "SUCCESS", label: "Refunded", count: s.SUCCESS.count }, { key: "FAILED", label: "Failed", count: s.FAILED.count }]} />}>
      {!data.refunds.length ? <Empty icon={Undo2} title="No refunds" text="Start a refund from a payment's page." /> : (
        <>
          <Table rows={data.refunds} rowKey={(r) => r.id} cols={[
            ["Payment", (r) => <><Link to={`/admin/payments/bill/${r.payment_id}`} className="font-semibold hover:text-accent">{r.biller_name}</Link><span className="block font-mono text-[11px] text-subtle">{r.transaction_id}</span></>],
            ["Customer", (r) => r.customer ? <Link to={`/admin/customers/${r.customer.user_id}`} className="hover:text-accent">{r.customer.full_name}</Link> : "—", "hidden md:table-cell"],
            ["Amount", (r) => <><b className="tabular">{fmtINR(r.amount)}</b><span className="block text-xs text-muted">of {fmtINR(r.payment_total)}</span></>],
            ["Why", (r) => <><span className="text-muted">{r.reason}</span><span className="block text-xs text-subtle">{r.automatic ? "Automatic" : r.initiated_by} · {fmtDateTime(r.created_at)}</span>{r.error && <span className="block text-xs text-danger-fg">{r.error}</span>}</>, "max-w-xs"],
            ["Status", (r) => <Pill status={r.status} map={STATE} />],
            ["", (r) => r.status !== "SUCCESS" && <span className="flex justify-end gap-1">
              {r.status === "PENDING" && <Button size="sm" variant="ghost" loading={busy === `${r.id}check`} onClick={() => act(r, "check")}>Check</Button>}
              {r.status === "FAILED" && <Button size="sm" variant="secondary" loading={busy === `${r.id}retry`} onClick={() => act(r, "retry")}>Retry</Button>}</span>],
          ]} />
          <Pager page={f.page} pages={data.pages} total={data.total} noun="refund" onPage={(page) => setF({ page })} />
        </>)}
    </Panel>
  );
}

function Reconciliation() {
  const { data, error, reload } = useAdmin("/admin/reconciliation");
  const [run, busy] = useAction();
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <TableSkeleton />;
  const go = async () => { const r = await run("/reconciliation/run", { done: "Reconciliation finished." }); if (r.ok) reload(); };
  return (
    <div className="space-y-4">
      <Panel title="Needs attention" actions={<Button size="sm" onClick={go} loading={!!busy}><RefreshCw className="w-4 h-4" aria-hidden />Run now</Button>} subtitle="Runs by itself every 15 minutes.">
        {!data.attention.length ? <p className="flex items-center gap-2 text-sm text-success-fg"><CheckCircle2 className="w-4 h-4" aria-hidden />Everything matches.</p> : (
          <ul className="space-y-2">{data.attention.map((m, i) => (
            <li key={i} className="flex flex-wrap items-baseline gap-x-3 rounded-xl border border-warning/30 bg-warning-soft px-3 py-2 text-sm"><Link to={`/admin/payments?q=${encodeURIComponent(m.ref)}`} className="font-mono text-xs text-fg hover:text-accent">{m.ref}</Link><span className="text-fg">{m.problem}</span></li>))}</ul>)}
      </Panel>
      <Panel title="Recent runs" bodyClass="p-0">
        {!data.runs.length ? <Empty icon={RefreshCw} title="No runs yet" /> : <Table rows={data.runs} rowKey={(r) => r.id} cols={[
          ["Started", (r) => fmtDateTime(r.started_at)], ["By", (r) => <span className="text-muted">{r.started_by}</span>], ["Checked", (r) => r.checked], ["Updated", (r) => r.updated],
          ["Errors", (r) => <span className={r.errors ? "text-danger-fg font-semibold" : ""}>{r.errors}</span>], ["Mismatches", (r) => r.mismatches.length]]} />}
      </Panel>
    </div>
  );
}

function Ledger({ f, setF }) {
  const { data, error, reload } = useAdmin(`/admin/ledger?from=${f.from}&to=${f.to}`);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  return (
    <Panel bodyClass="p-0" title="Ledger" subtitle="Every debit has a matching credit. Entries can't be edited or deleted." actions={<DateRange from={f.from} to={f.to} onChange={setF} />}>
      {!data ? <TableSkeleton /> : !data.accounts.length ? <Empty icon={BookOpen} title="No entries" text="Entries appear when payments are settled." /> : (
        <>
          <Table rows={data.accounts} rowKey={(r) => r.account} cols={[["Account", (r) => <b>{r.label}</b>], ["Entries", (r) => r.entries], ["Debit", (r) => <span className="tabular">{fmtINR(r.debit)}</span>], ["Credit", (r) => <span className="tabular">{fmtINR(r.credit)}</span>],
            ["Balance", (r) => <span className="tabular font-semibold">{fmtINR(r.balance)} <span className="text-xs text-muted font-normal">{r.side === "DEBIT" ? "Dr" : "Cr"}</span></span>]]} />
          <div className="px-5 py-3 border-t border-line flex flex-wrap items-center justify-between gap-3 text-sm"><span className="text-muted tabular">Total debit {fmtINR(data.total_debit)} · credit {fmtINR(data.total_credit)}</span><Badge tone={data.balanced ? "success" : "danger"}>{data.balanced ? "Balanced" : "Does not balance"}</Badge></div>
        </>)}
    </Panel>
  );
}

function Webhooks({ f, setF }) {
  const { data, error, reload } = useAdmin(`/admin/webhooks?page=${f.page}`);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  return (
    <Panel bodyClass="p-0" title="Gateway notifications" subtitle="Each is verified, and acted on once however often it is delivered.">
      {!data ? <TableSkeleton /> : !data.events.length ? <Empty icon={Webhook} title="None received yet" /> : (
        <>
          <Table rows={data.events} rowKey={(r) => r.id} cols={[["Received", (r) => fmtDateTime(r.received_at)], ["Event", (r) => <>{r.event}<span className="block text-xs text-muted">{r.provider}</span></>], ["Order", (r) => <span className="font-mono text-xs break-all">{r.order_ref}</span>], ["Deliveries", (r) => r.deliveries], ["Status", (r) => <Pill status={r.status} map={STATE} />]]} />
          <Pager page={f.page} pages={data.pages} total={data.total} noun="notification" onPage={(page) => setF({ page })} />
        </>)}
    </Panel>
  );
}

/** On a payment's page: what was charged, refunds so far, and starting one. */
export function RefundPanel({ payment, onChanged }) {
  const { data, error, reload } = useAdmin(`/admin/payments/${payment.payment_id}/refundable`);
  const [open, setOpen] = useState(false);
  const [run] = useAction();
  if (error) return <Panel title="Refunds"><ErrorState error={error} onRetry={reload} /></Panel>;
  if (!data) return null;
  const left = Number(data.refundable);
  return (
    <Panel title="Refunds">
      {data.refunds.length > 0 && <ul className="space-y-2 mb-3">{data.refunds.map((r) => (
        <li key={r.id} className="text-sm"><span className="flex items-center justify-between gap-2"><b className="text-fg tabular">{fmtINR(r.amount)}</b><Pill status={r.status} map={STATE} /></span>
          <span className="block text-xs text-muted">{r.reason} · {fmtDateTime(r.created_at)}</span>{r.error && <span className="block text-xs text-danger-fg">{r.error}</span>}</li>))}</ul>}
      {data.refunds.some((r) => r.status === "FAILED") ? <Banner tone="error">A refund failed. <Link to="/admin/operations?status=FAILED" className="font-semibold underline">Retry it</Link> rather than starting another, so the customer isn't refunded twice.</Banner>
        : left > 0 ? <><p className="text-sm text-muted">Up to <b className="text-fg tabular">{fmtINR(left)}</b> can be refunded to the customer's original payment method.</p><Button size="sm" variant="secondary" className="mt-3" onClick={() => setOpen(true)}><Undo2 className="w-4 h-4" aria-hidden />Refund</Button></>
        : !data.refunds.length && <p className="text-sm text-muted">Nothing to refund: no money was collected.</p>}
      {open && (
        <FormDialog wide={false} title="Refund this payment" subtitle={payment.fulfilment_status === "SUCCESS" ? "The biller has already been paid, so Kredo bears this refund." : payment.transaction_id} saveLabel="Refund" initial={{ amount: String(left), reason: "" }} onClose={() => setOpen(false)}
          save={(v) => run(`/payments/${payment.payment_id}/refund`, { body: v, done: "Refund started." })} onSaved={() => { setOpen(false); reload(); onChanged(); }}
          fields={[{ key: "amount", label: "Amount (₹)", type: "number", full: true, hint: `At most ${fmtINR(left)}. This can't be undone.` }, { key: "reason", label: "Reason", full: true, max: 200 }]} />
      )}
    </Panel>
  );
}
