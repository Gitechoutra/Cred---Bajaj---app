import { Link, useNavigate, useParams } from "react-router";
import { AlertTriangle, ArrowLeft, Copy, Download, ExternalLink, Receipt } from "lucide-react";
import { Button, Skeleton, useToast } from "../../components/ui";
import { fmtDateTime, fmtINR, titleCase } from "../../utils/format";
import { gatewayName } from "../../utils/bills";
import { useStaff } from "../StaffAuth";
import { PaymentIssues } from "../StaffDesk";
import {
  DateRange, Empty, ErrorState, KV, PageTitle, Pager, Panel, Pill, REFUND_LABEL, SearchBox, TableSkeleton, Tabs, TXN_STATUS,
  downloadCsv, useAdmin, useFilters, useLocalFilters,
} from "./kit";
import { RefundPanel } from "./AdminOperations";

const KIND = { BILL: "Bill payment", TRANSFER: "Card → bank", SCAN: "Scan & pay" };

/** Searchable, filterable list of every transaction. With `customer`, it is scoped to one customer and keeps
 *  its filters in component state; otherwise the filters live in the URL. */
export function TransactionTable({ customer }) {
  const navigate = useNavigate();
  const { api } = useStaff();
  const toast = useToast();
  const defaults = { kind: "ALL", status: "", q: "", from: "", to: "", page: "1" };
  const url = useFilters(defaults);
  const local = useLocalFilters(defaults);
  const [f, setF, query] = customer ? local : url;
  const path = `/admin/transactions?${query({ per_page: 20, ...(customer ? { customer } : {}) })}`;
  const { data, error, loading, reload } = useAdmin(path);
  const c = data?.counts;
  const exportCsv = async () => {
    const rows = [];
    for (let p = 1; p <= 10; p += 1) {                       // up to 500 rows of the current filters
      const r = await api(`/admin/transactions?${query({ per_page: 50, page: p, ...(customer ? { customer } : {}) })}`);
      if (!r.ok) { toast("error", r.message); return; }
      rows.push(...r.data.transactions);
      if (p >= r.data.pages) break;
    }
    downloadCsv(`kredo-transactions-${new Date().toISOString().slice(0, 10)}.csv`, [
      ["transaction_id", "Transaction ID"], ["kind", "Type"], ["status", "Status"], ["total", "Amount (INR)"], ["fee", "Fee"],
      ["title", "Paid to"], ["subtitle", "Details"], [(r) => r.customer?.email, "Customer"], ["created_at", "Created (UTC)"], ["reason", "Reason"],
    ], rows);
  };
  return (
    <Panel bodyClass="p-0">
      <div className="p-4 sm:p-5 border-b border-line/70 flex flex-col gap-3">
        <div className="flex flex-col xl:flex-row gap-3 xl:items-center xl:justify-between">
          <Tabs id={`txs-${customer || "all"}`} label="Status" value={f.status} onChange={(s) => setF({ status: s })} tabs={[
            { key: "", label: "All", count: c?.ALL }, { key: "SUCCESS", label: "Successful", count: c?.SUCCESS },
            { key: "PENDING", label: "Pending", count: c?.PENDING }, { key: "FAILED", label: "Failed", count: c?.FAILED },
            { key: "CANCELLED", label: "Cancelled", count: c?.CANCELLED },
          ]} />
          <div className="flex gap-2 items-center">
            <SearchBox className="flex-1 xl:w-80" label="Search transactions" value={f.q} onChange={(q) => setF({ q })} placeholder="Transaction ID, biller, customer email…" />
            <Button size="sm" variant="secondary" className="!h-10" onClick={exportCsv} disabled={!data?.total}><Download className="w-4 h-4" aria-hidden />Export CSV</Button>
          </div>
        </div>
        <div className="flex flex-col xl:flex-row gap-3 xl:items-center xl:justify-between">
          <Tabs id={`txk-${customer || "all"}`} label="Type" value={f.kind} onChange={(k) => setF({ kind: k })} tabs={[
            { key: "ALL", label: "All types" }, { key: "BILL", label: "Bills" }, { key: "TRANSFER", label: "Card → bank" }, { key: "SCAN", label: "Scan & pay" },
          ]} />
          <DateRange from={f.from} to={f.to} onChange={(d) => setF(d)} />
        </div>
        {data && (
          <p className="text-xs text-muted">
            <span className="text-fg font-semibold tabular">{data.total}</span> matching · successful volume <span className="text-fg font-semibold tabular">{fmtINR(data.success_volume)}</span>
            {f.kind !== "BILL" && f.kind !== "TRANSFER" && c?.HANDED_OFF > 0 && <> · {c.HANDED_OFF} scan-and-pay hand-offs (outcome happens in the customer's UPI app)</>}
          </p>
        )}
      </div>
      {error ? <div className="p-5"><ErrorState error={error} onRetry={reload} /></div>
        : loading && !data ? <TableSkeleton />
        : !data.transactions.length ? <Empty icon={Receipt} title="No transactions match" text="Try another status, type, date range or search." />
        : (
          <>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line/70">
                    <th scope="col" className="px-5 py-3 font-semibold">Transaction</th>
                    {!customer && <th scope="col" className="px-5 py-3 font-semibold hidden md:table-cell">Customer</th>}
                    <th scope="col" className="px-5 py-3 font-semibold hidden lg:table-cell">Type</th>
                    <th scope="col" className="px-5 py-3 font-semibold text-right">Amount</th>
                    <th scope="col" className="px-5 py-3 font-semibold">Status</th>
                    <th scope="col" className="px-5 py-3 font-semibold hidden sm:table-cell">Date</th>
                  </tr>
                </thead>
                <tbody className={loading ? "opacity-60 transition-opacity" : ""}>
                  {data.transactions.map((t) => {
                    const go = () => navigate(`/admin/payments/${t.kind.toLowerCase()}/${t.id}`);
                    return (
                      <tr key={`${t.kind}${t.id}`} tabIndex={0} onClick={go} onKeyDown={(e) => { if (e.key === "Enter") go(); }}
                        className="border-b border-line/60 last:border-0 hover:bg-surface-2/60 focus:bg-surface-2/60 cursor-pointer outline-none">
                        <td className="px-5 py-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <span aria-hidden className="w-9 h-9 rounded-xl bg-surface-2 border border-line flex items-center justify-center text-lg shrink-0">{t.emoji || "💳"}</span>
                            <span className="min-w-0">
                              <span className="block font-semibold text-fg truncate max-w-[260px]">{t.title}</span>
                              <span className="block text-xs text-muted truncate max-w-[260px]">{t.subtitle}</span>
                              <span className="block text-[11px] text-subtle font-mono truncate">{t.transaction_id}</span>
                            </span>
                          </div>
                        </td>
                        {!customer && <td className="px-5 py-3 hidden md:table-cell"><span className="block text-fg truncate max-w-[200px]">{t.customer?.full_name || "—"}</span><span className="block text-xs text-muted truncate max-w-[200px]">{t.customer?.email}</span></td>}
                        <td className="px-5 py-3 hidden lg:table-cell text-muted whitespace-nowrap">{KIND[t.kind]}</td>
                        <td className="px-5 py-3 text-right font-semibold tabular text-fg whitespace-nowrap">{t.total === null ? "—" : fmtINR(t.total)}</td>
                        <td className="px-5 py-3"><div className="flex flex-col items-start gap-1"><Pill status={t.status} />
                          {t.refund_status && t.refund_status !== "NONE" && <span className={`text-[11px] ${t.refund_status === "FAILED" ? "text-danger-fg font-semibold" : "text-muted"}`}>{REFUND_LABEL[t.refund_status] || titleCase(t.refund_status)}</span>}</div></td>
                        <td className="px-5 py-3 hidden sm:table-cell text-muted whitespace-nowrap">{fmtDateTime(t.created_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager page={f.page} pages={data.pages} total={data.total} noun="transaction" onPage={(p) => setF({ page: p })} />
          </>
        )}
    </Panel>
  );
}

export function AdminPayments() {
  const navigate = useNavigate();
  const [f, setF] = useFilters({ view: "all" });
  const ov = useAdmin("/admin/payments/overview");
  const b = ov.data?.bills.last_7_days;
  return (
    <>
      <PageTitle eyebrow="Payments" title="Transactions" text="Every bill payment, card-to-bank transfer and scan-and-pay hand-off, with search, filters and full details."
        actions={<Tabs id="pview" label="View" value={f.view} onChange={(v) => setF({ view: v })}
          tabs={[{ key: "all", label: "All transactions" }, { key: "issues", label: "Needs attention", count: ov.data ? ov.data.issues.stuck + ov.data.issues.failed : undefined }]} />} />
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
        {[["Paid · 7 days", b && `${b.paid.count} · ${fmtINR(b.paid.total, { decimals: 0 })}`],
          ["Failed · 7 days", b && `${b.failed.count}`], ["Processing · 7 days", b && `${b.processing.count}`],
          ["Stuck > 30 min", ov.data && `${ov.data.issues.stuck}`]].map(([l, v]) => (
          <div key={l} className="rounded-2xl border border-line bg-surface px-4 py-3 shadow-[var(--shadow-card)]">
            <p className="text-[11px] uppercase tracking-wider text-muted font-semibold">{l}</p>
            {v === undefined || v === null ? <Skeleton className="h-6 w-20 mt-1" /> : <p className="text-lg font-bold text-fg tabular mt-0.5">{v}</p>}
          </div>
        ))}
      </div>
      {ov.data?.issues.refund_failed > 0 && (
        <div className="mb-4 flex items-start gap-3 rounded-2xl border border-danger/30 bg-danger-soft px-4 py-3 text-sm text-danger-fg">
          <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" aria-hidden />
          {ov.data.issues.refund_failed} refund{ov.data.issues.refund_failed === 1 ? "" : "s"} failed. <Link to="/admin/operations?status=FAILED" className="font-semibold underline">Retry here</Link>.
        </div>
      )}
      {f.view === "issues" ? <PaymentIssues onOpenCustomer={(id) => navigate(`/admin/customers/${id}`)} /> : <TransactionTable />}
    </>
  );
}

/* ── one transaction ────────────────────────────────────────────────────── */

function Copyable({ v }) {
  const toast = useToast();
  if (!v) return "—";
  return (
    <button type="button" onClick={() => navigator.clipboard?.writeText(v).then(() => toast("success", "Copied."))}
      className="inline-flex items-center gap-1.5 font-mono text-xs hover:text-accent" title="Copy">{v}<Copy className="w-3 h-3" aria-hidden /></button>
  );
}

function Timeline({ events }) {
  if (!events.length) return <p className="text-sm text-muted">No audit events recorded for this transaction.</p>;
  return (
    <ol className="relative border-l border-line ml-2 space-y-4">
      {events.map((e, i) => (
        <li key={i} className="ml-4">
          <span aria-hidden className={`absolute -left-[5px] mt-1.5 w-2.5 h-2.5 rounded-full ${e.status === "SUCCESS" ? "bg-mint-500" : "bg-danger"}`} />
          <p className="text-sm font-semibold text-fg">{titleCase(e.action)}</p>
          <p className="text-xs text-muted">{fmtDateTime(e.created_on)}{e.details ? ` · ${Object.entries(e.details).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ")}` : ""}</p>
        </li>
      ))}
    </ol>
  );
}

/** The price as charged. Tax, charges and discounts show only when there are any. */
function PriceRows({ p }) {
  const row = (k, v) => Number(v) > 0 && <KV k={k} v={fmtINR(v)} />;
  return <><KV k="Amount" v={fmtINR(p.amount)} /><KV k="Platform fee" v={fmtINR(p.fee)} />{row("Provider charge", p.provider_charge)}{row("Tax on fee", p.tax)}
    {Number(p.discount) > 0 && <KV k="Discount" v={`− ${fmtINR(p.discount)}`} />}<KV k="Total charged" v={fmtINR(p.total)} /></>;
}

export function AdminPayment() {
  const { kind, txnId } = useParams();
  const { data, error, loading, reload } = useAdmin(`/admin/transactions/${String(kind).toUpperCase()}/${txnId}`);
  const back = <Link to="/admin/payments" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg mb-4"><ArrowLeft className="w-4 h-4" aria-hidden />Transactions</Link>;
  if (error) return <>{back}<ErrorState error={error} onRetry={reload} /></>;
  if (loading && !data) return <>{back}<Skeleton className="h-40 mb-4" /><Skeleton className="h-80" /></>;
  const p = data.payment || data.transfer || data.scan;
  const customer = p.customer;
  const r = p.recipient;
  const amount = data.kind === "SCAN" ? p.amount : p.total;
  return (
    <>
      {back}
      <div className="rounded-[24px] border border-line bg-gradient-to-br from-surface via-surface to-mint-950/40 p-5 sm:p-6 shadow-[var(--shadow-card)] mb-5">
        <div className="flex flex-col md:flex-row md:items-center gap-4 justify-between">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-gold-fg">{KIND[data.kind]}</p>
            <p className="text-3xl font-extrabold text-fg tabular mt-1">{amount === null || amount === undefined ? "Amount not set" : fmtINR(amount)}</p>
            <p className="text-sm text-muted mt-1 truncate">{data.kind === "BILL" ? `${p.emoji || ""} ${p.category_name} · ${p.biller_name}` : data.kind === "TRANSFER" ? (p.bill.name || "Card to own bank account") : `${p.payee_name || p.payee_vpa}`}</p>
          </div>
          <div className="flex flex-col items-start md:items-end gap-2">
            <Pill status={data.status} />
            <span className="text-xs text-muted">ID <Copyable v={p.transaction_id || p.id} /></span>
          </div>
        </div>
        {data.kind === "BILL" && p.provider_mode === "test" && <p className="text-xs text-warning-fg mt-3">{gatewayName(p.provider)} test mode — no real money moved.</p>}
        {data.kind === "SCAN" && <p className="text-xs text-muted mt-3">The customer was handed to their UPI app to pay; Kredo does not see the UPI outcome or move this money.</p>}
      </div>

      <div className="grid lg:grid-cols-3 gap-4">
        <Panel className="lg:col-span-2" title="Transaction details">
          {data.kind === "BILL" && (<>
            <KV k="Transaction ID" v={<Copyable v={p.transaction_id} />} />
            <KV k="Bill" v={`${p.category_name} · ${p.biller_name}`} />
            <KV k="Account" v={p.account_label} />
            {r?.type === "BANK" && <><KV k="Paid to" v={r.name} /><KV k="Account holder" v={r.account_holder} /><KV k="Bank · account" v={`${r.bank_name || "—"} · ${r.account_number || "—"}`} /><KV k="IFSC" v={r.ifsc} mono /></>}
            {r?.type === "UPI" && <KV k="Paid to (UPI)" v={`${r.name || ""} ${r.upi}`} />}
            {p.plan_description && <KV k="Plan" v={p.plan_description} />}
            <PriceRows p={p} />
            <KV k="Chosen card" v={p.card?.label} />
            <KV k="Paid with" v={p.payment_method ? `${titleCase(p.payment_method)}${p.card_used ? ` ${p.card_used}` : ""}` : null} />
            <KV k={`Collection (${gatewayName(p.provider)})`} v={titleCase(p.status)} />
            <KV k="Biller confirmation" v={titleCase(p.fulfilment_status)} />
            {p.fulfilment_message && <KV k="Biller message" v={p.fulfilment_message} />}
            {p.failure_reason && <KV k="Failure reason" v={<span className="text-danger-fg">{p.failure_reason}</span>} />}
            <KV k="Refund" v={p.refund_status === "NONE" ? "None" : `${REFUND_LABEL[p.refund_status] || titleCase(p.refund_status)}${p.refund_ref ? ` · ${p.refund_ref}` : ""}`} />
            <KV k={`${gatewayName(p.provider)} order`} v={<Copyable v={p.provider_order_id} />} />
            <KV k={`${gatewayName(p.provider)} payment`} v={<Copyable v={p.provider_payment_id} />} />
            <KV k="Biller reference" v={<Copyable v={p.fulfilment_ref} />} />
            <KV k="Created" v={fmtDateTime(p.created_at)} />
            <KV k="Completed" v={p.completed_at ? fmtDateTime(p.completed_at) : null} />
            <KV k="Paid to biller" v={p.fulfilled_at ? fmtDateTime(p.fulfilled_at) : null} />
          </>)}
          {data.kind === "TRANSFER" && (<>
            <KV k="Transaction ID" v={<Copyable v={p.transaction_id} />} />
            <KV k="From card" v={`${p.card.provider_name || ""} ${p.card.masked_number}`} />
            <KV k="To bank account" v={`${p.bank_account.bank_name || ""} ${p.bank_account.masked_number} · ${p.bank_account.ifsc}`} />
            <KV k="For" v={p.bill.name} />
            <PriceRows p={p} />
            <KV k="Provider" v={`${p.provider} · ${p.provider_mode}`} />
            <KV k="Provider reference" v={<Copyable v={p.provider_ref} />} />
            <KV k="Bank reference (UTR)" v={<Copyable v={p.bank_ref} />} />
            <KV k="Verified via" v={p.verified_via ? titleCase(p.verified_via) : null} />
            {p.failure_reason && <KV k="Failure reason" v={<span className="text-danger-fg">{p.failure_reason}</span>} />}
            <KV k="Created" v={fmtDateTime(p.created_at)} />
            <KV k="Completed" v={p.completed_at ? fmtDateTime(p.completed_at) : null} />
          </>)}
          {data.kind === "SCAN" && (<>
            <KV k="Reference" v={<Copyable v={p.id} />} />
            <KV k="Payee" v={p.payee_name} />
            <KV k="UPI ID" v={p.payee_vpa} mono />
            <KV k="Merchant" v={p.is_merchant ? "Yes" : "No"} />
            <KV k="Amount" v={p.amount ? fmtINR(p.amount) : "Entered in the UPI app"} />
            <KV k="Note" v={p.note} />
            <KV k="Handed off" v={fmtDateTime(p.created_at)} />
          </>)}
        </Panel>
        <div className="space-y-4">
          <Panel title="Customer">
            {customer ? (
              <>
                <p className="font-semibold text-fg">{customer.full_name}</p>
                <p className="text-sm text-muted break-all">{customer.email}</p>
                <div className="flex flex-wrap gap-2 mt-3">
                  <Link to={`/admin/customers/${customer.user_id}`} className="inline-flex items-center gap-1.5 h-9 px-3 rounded-xl border border-line-strong text-sm font-semibold text-fg hover:bg-surface-2">
                    <ExternalLink className="w-3.5 h-3.5" aria-hidden />Open profile</Link>
                  <Link to={`/admin/tickets?status=ALL&q=${encodeURIComponent(p.transaction_id || p.id)}`} className="inline-flex items-center gap-1.5 h-9 px-3 rounded-xl border border-line-strong text-sm font-semibold text-fg hover:bg-surface-2">
                    Related tickets</Link>
                </div>
              </>
            ) : <p className="text-sm text-muted">Unknown customer.</p>}
          </Panel>
          <Panel title="Timeline" subtitle="From the audit trail"><Timeline events={data.events} /></Panel>
          {data.kind === "BILL" && <RefundPanel payment={p} onChanged={reload} />}
        </div>
      </div>
    </>
  );
}
