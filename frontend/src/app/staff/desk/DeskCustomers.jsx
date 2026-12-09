import { useState } from "react";
import { Link, useParams } from "react-router";
import { AlertTriangle, ArrowLeft, Banknote, CheckCircle2, CircleSlash, CreditCard, Inbox, Lock, Plus, ShieldCheck, UserSearch, XCircle } from "lucide-react";
import { Banner, Button, Skeleton } from "../../components/ui";
import { fmtDate, fmtDateTime, fmtINR, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { Avatar, Empty, ErrorState, KV, PageTitle, Pager, Panel, Pill, SearchBox, TableSkeleton, Tabs, TXN_STATUS, useFilters } from "../admin/kit";
import { deskPaths, useDesk } from "./deskKit";
import { NewTicketDialog, TicketTable } from "./TicketBits";

const ACCOUNT = {
  ACTIVE: { label: "Active", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
  SUSPENDED: { label: "Suspended", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" },
  DELETED: { label: "Deleted", dot: "bg-neutral-500", cls: "text-subtle bg-surface-2 border-line" },
};
const KYC = { VERIFIED: ["Verified", "text-success-fg"], PARTIAL: ["Partly verified", "text-warning-fg"], NOT_STARTED: ["Not started", "text-danger-fg"] };

/* ── lookup ─────────────────────────────────────────────────────────────── */

function Lookup() {
  const { portal } = useStaff();
  const [f, setF, query] = useFilters({ q: "", page: "1" });
  const { data, error, loading, reload } = useDesk(`/desk/customers?${query()}`);
  return (
    <>
      <PageTitle eyebrow="Support desk" title="Customer assistance" text="Find a customer by name, email, phone or customer ID to see their account, payments, cards, bills and tickets in one place." />
      <Panel bodyClass="p-0">
        <div className="p-4 border-b border-line/70">
          <SearchBox label="Find a customer" value={f.q} onChange={(q) => setF({ q })} placeholder="Name, email, phone number or customer ID" />
        </div>
        {error ? <div className="p-4"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton rows={6} />
          : !data.customers.length ? <Empty icon={UserSearch} title="No customers found" text={f.q ? `Nothing matches “${f.q}”. Check the spelling or try the phone number.` : "Customers appear here once they sign up."} />
          : (
            <>
              <ul className={loading ? "opacity-60" : ""}>
                {data.customers.map((c) => (
                  <li key={c.user_id}>
                    <Link to={`${deskPaths(portal).customers}/${c.user_id}`} className="flex items-center gap-3 px-5 py-3.5 border-b border-line/60 hover:bg-surface-2/50">
                      <Avatar name={c.full_name} email={c.email} size="sm" />
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold text-fg truncate">{c.full_name || "—"}</span>
                        <span className="block text-xs text-muted truncate">{c.email} · {c.mobile_number || "no phone"}</span>
                      </span>
                      <span className="hidden sm:flex flex-col items-end gap-1 shrink-0">
                        <Pill status={c.status} map={ACCOUNT} />
                        <span className="text-[11px] text-subtle">joined {fmtDate(c.created_on)}</span>
                      </span>
                      {c.open_tickets > 0 && <span className="shrink-0 text-[11px] font-bold rounded-lg px-2 h-6 inline-flex items-center bg-warning/15 text-warning-fg">{c.open_tickets} open</span>}
                    </Link>
                  </li>
                ))}
              </ul>
              <Pager page={f.page} pages={data.pages} total={data.total} noun="customer" onPage={(p) => setF({ page: p })} />
            </>
          )}
      </Panel>
    </>
  );
}

/* ── one customer ───────────────────────────────────────────────────────── */

function Transactions({ txns }) {
  const { portal } = useStaff();
  const [view, setView] = useState("ALL");
  const rows = txns.filter((r) => view === "ALL" || (view === "DISPUTED" ? r.disputed : r.status === view));
  const count = (k) => txns.filter((r) => (k === "DISPUTED" ? r.disputed : r.status === k)).length;
  return (
    <Panel title="Transactions" subtitle="Bill payments, card-to-bank transfers and UPI scans" bodyClass="p-0"
      actions={<Tabs id="ctx" label="Transactions" value={view} onChange={setView} tabs={[
        { key: "ALL", label: "All", count: txns.length }, { key: "FAILED", label: "Failed", count: count("FAILED") },
        { key: "PENDING", label: "Pending", count: count("PENDING") }, { key: "DISPUTED", label: "Disputed", count: count("DISPUTED") },
      ]} />}>
      {!rows.length ? <Empty icon={Banknote} title="No transactions" /> : (
        <ul>
          {rows.map((r) => (
            <li key={`${r.kind}-${r.id}`} className="px-5 py-3 border-b border-line/60 last:border-0 flex flex-wrap items-center gap-3">
              <span aria-hidden className="w-9 h-9 rounded-xl bg-surface-2 border border-line flex items-center justify-center text-base shrink-0">{r.emoji || "💳"}</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-fg truncate">{r.title}</span>
                <span className="block text-xs text-muted truncate">{r.subtitle} · <span className="font-mono">{r.transaction_id}</span> · {fmtDateTime(r.created_at)}</span>
                {r.reason && <span className="block text-xs text-danger-fg truncate">{r.reason}</span>}
              </span>
              <span className="flex flex-col items-end gap-1 shrink-0">
                <span className="text-sm font-bold text-fg tabular">{fmtINR(r.total)}</span>
                <span className="flex gap-1.5 flex-wrap justify-end">
                  <Pill status={r.status} map={TXN_STATUS} />
                  {r.disputed && <span className="h-6 px-2 rounded-full border border-[#C084FC]/40 bg-[#C084FC]/10 text-[#D8B4FE] text-[11px] font-semibold inline-flex items-center">Disputed</span>}
                  {r.case && <span className={`h-6 px-2 rounded-full border text-[11px] font-semibold inline-flex items-center ${r.case.status === "RESOLVED" ? "border-mint-600/30 text-success-fg" : "border-warning/40 text-warning-fg"}`}>Case: {r.case.status.toLowerCase()}</span>}
                </span>
              </span>
              {(r.kind === "BILL" || r.kind === "TRANSFER") && ["FAILED", "PENDING"].includes(r.status) && (
                <Link to={`${deskPaths(portal).payments}?type=${r.disputed ? "DISPUTED" : r.status}&q=${encodeURIComponent(r.transaction_id)}`} className="text-xs font-semibold text-accent hover:underline w-full sm:w-auto text-right">Investigate</Link>
              )}
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function CustomerView({ id }) {
  const { portal } = useStaff();
  const { data, error, loading, reload } = useDesk(`/desk/customers/${id}`);
  const [tab, setTab] = useState("overview");
  const [creating, setCreating] = useState(false);
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (loading && !data) return <div className="space-y-4"><Skeleton className="h-32" /><Skeleton className="h-80" /></div>;
  const c = data.customer;
  const openTickets = c.tickets.filter((t) => !["RESOLVED", "CLOSED"].includes(t.status)).length;
  return (
    <>
      <Panel className="mb-4">
        <div className="flex flex-wrap items-start gap-4">
          <Avatar name={c.full_name} email={c.email} size="lg" />
          <div className="min-w-0 flex-1">
            <h1 className="text-xl sm:text-2xl font-extrabold text-fg break-words">{c.full_name || "—"}</h1>
            <p className="text-sm text-muted break-all">{c.email} · {c.mobile_number || "no phone"}</p>
            <div className="flex flex-wrap items-center gap-2 mt-2">
              <Pill status={c.status} map={ACCOUNT} />
              <span className={`text-xs font-semibold ${KYC[c.kyc.status][1]}`}><ShieldCheck className="inline w-3.5 h-3.5 -mt-0.5 mr-1" aria-hidden />Verification: {KYC[c.kyc.status][0]}</span>
              <span className="text-xs text-muted">Customer since {fmtDate(c.created_on)} · last sign-in {c.last_login ? timeAgo(c.last_login) : "never"}</span>
            </div>
          </div>
          <Button size="sm" onClick={() => setCreating(true)} disabled={c.status === "DELETED"}><Plus className="w-4 h-4" aria-hidden />New ticket</Button>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-4">
          {[["Failed payments", c.problems.failed, "text-danger-fg"], ["Pending payments", c.problems.pending, "text-warning-fg"], ["Disputed", c.problems.disputed, "text-[#D8B4FE]"], ["Open tickets", openTickets, "text-fg"]].map(([l, v, cls]) => (
            <div key={l} className="rounded-xl border border-line bg-surface-2/40 px-3 py-2.5">
              <p className="text-[11px] text-muted">{l}</p><p className={`text-lg font-bold tabular ${v ? cls : "text-fg"}`}>{v}</p>
            </div>
          ))}
        </div>
        {c.status === "SUSPENDED" && <div className="mt-4"><Banner tone="warn">This account is suspended. The customer cannot sign in until Admin reactivates it.</Banner></div>}
      </Panel>

      <div className="mb-4"><Tabs wrap id="cust" label="Customer sections" value={tab} onChange={setTab} tabs={[
        { key: "overview", label: "Profile & verification" }, { key: "txns", label: "Transactions", count: c.transactions.length },
        { key: "cards", label: "Cards & bills", count: c.cards.length }, { key: "loans", label: "Loans & EMIs" },
        { key: "tickets", label: "Tickets", count: c.tickets.length }, { key: "notes", label: "Notes", count: c.notes.length },
      ]} /></div>

      {tab === "overview" && (
        <div className="grid lg:grid-cols-2 gap-4 items-start">
          <Panel title="Account">
            <KV k="Customer ID" v={c.user_id} mono />
            <KV k="Email" v={`${c.email}${c.email_verified ? " · verified" : " · not verified"}`} />
            <KV k="Phone" v={c.mobile_number ? `${c.mobile_number}${c.mobile_verified ? " · verified" : " · not verified"}` : "—"} />
            <KV k="MPIN" v={c.has_mpin ? "Set" : "Not set"} />
            <KV k="Biometric sign-in" v={c.biometric_enabled ? "On" : "Off"} />
            <KV k="Signed-in devices" v={c.active_sessions} />
            <KV k="Onboarding" v={c.onboarding?.complete ? "Complete" : `In progress${c.onboarding?.next_step ? ` · next: ${String(c.onboarding.next_step).replace(/_/g, " ")}` : ""}`} />
          </Panel>
          <Panel title="Verification (KYC)" subtitle={c.kyc.note}>
            <ul className="space-y-2">
              {c.kyc.checks.map((k) => (
                <li key={k.key} className="flex items-center justify-between gap-3 rounded-xl border border-line px-3 py-2.5 text-sm">
                  <span className="text-fg">{k.label}</span>
                  {k.done ? <span className="inline-flex items-center gap-1 text-success-fg font-semibold"><CheckCircle2 className="w-4 h-4" aria-hidden />Done</span>
                    : <span className="inline-flex items-center gap-1 text-muted"><XCircle className="w-4 h-4" aria-hidden />Not done</span>}
                </li>
              ))}
            </ul>
          </Panel>
          <Panel title="Bank accounts" bodyClass="p-0">
            {!c.bank_accounts.length ? <Empty icon={Banknote} title="No bank accounts" /> : c.bank_accounts.map((b) => (
              <div key={b.id} className="px-5 py-3 border-b border-line/60 last:border-0 flex items-center justify-between gap-3 text-sm">
                <span className="min-w-0"><span className="block font-semibold text-fg truncate">{b.bank_name || "Bank"} {b.masked_number}</span><span className="block text-xs text-muted truncate">{b.holder_name} · {b.ifsc}</span></span>
                <span className={`text-xs font-semibold ${b.status === "VERIFIED" ? "text-success-fg" : "text-warning-fg"}`}>{b.status.replace(/_/g, " ").toLowerCase()}</span>
              </div>
            ))}
          </Panel>
        </div>
      )}
      {tab === "txns" && <Transactions txns={c.transactions} />}
      {tab === "cards" && (
        <div className="grid lg:grid-cols-2 gap-4 items-start">
          <Panel title="Linked cards" bodyClass="p-0">
            {!c.cards.length ? <Empty icon={CreditCard} title="No cards linked" /> : c.cards.map((k) => (
              <div key={k.card_id} className="px-5 py-3 border-b border-line/60 last:border-0 text-sm flex items-center justify-between gap-3">
                <span className="min-w-0"><span className="block font-semibold text-fg truncate">{k.provider?.short_name || k.provider?.name} {k.masked_number}{k.is_primary ? " · primary" : ""}</span>
                  <span className="block text-xs text-muted truncate">{k.verification_label} · verified {fmtDate(k.verified_at)}</span></span>
                <span className="text-right shrink-0"><span className="block text-xs text-muted">Outstanding</span><span className="font-bold text-fg tabular">{k.outstanding !== null ? fmtINR(k.outstanding) : "—"}</span></span>
              </div>
            ))}
          </Panel>
          <Panel title="Card bills" bodyClass="p-0">
            {!c.card_bills.length ? <Empty icon={CreditCard} title="No card bills" /> : c.card_bills.map((b) => (
              <div key={b.id} className="px-5 py-3 border-b border-line/60 last:border-0 text-sm flex items-center justify-between gap-3">
                <span className="min-w-0"><span className="block font-semibold text-fg">Due {fmtDate(b.due_date)}</span><span className="block text-xs text-muted">Total {fmtINR(b.total_due)} · minimum {fmtINR(b.minimum_due)} · paid {fmtINR(b.paid_amount)}</span></span>
                <span className={`text-xs font-semibold shrink-0 ${b.status === "PAID" ? "text-success-fg" : b.due_state === "OVERDUE" ? "text-danger-fg" : "text-warning-fg"}`}>{b.status === "PAID" ? "Paid" : `${fmtINR(b.remaining)} left`}</span>
              </div>
            ))}
          </Panel>
        </div>
      )}
      {tab === "loans" && <Panel><Empty icon={CircleSlash} title="No loans or EMIs" text={c.loans.note} /></Panel>}
      {tab === "tickets" && (
        <Panel title="Support history" bodyClass="p-0" actions={<Button size="sm" variant="secondary" onClick={() => setCreating(true)}><Plus className="w-3.5 h-3.5" aria-hidden />New ticket</Button>}>
          {!c.tickets.length ? <Empty icon={Inbox} title="No tickets" text="This customer has never contacted support." /> : <TicketTable tickets={c.tickets} dense />}
        </Panel>
      )}
      {tab === "notes" && (
        <Panel title="Internal notes" subtitle="Notes staff added on this customer's tickets — never shown to the customer" bodyClass="p-0">
          {!c.notes.length ? <Empty icon={Lock} title="No notes yet" text="Add an internal note from any of the customer's tickets." /> : (
            <ul>
              {c.notes.map((n) => (
                <li key={n.id} className="px-5 py-3.5 border-b border-line/60 last:border-0">
                  <p className="text-sm text-fg whitespace-pre-wrap">{n.body}</p>
                  <p className="text-xs text-muted mt-1">{n.author || "—"} · <Link to={`${deskPaths(portal).tickets}/${n.ticket_id}`} className="font-mono text-accent hover:underline">{n.ticket}</Link> · {fmtDateTime(n.created_at)}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}
      {creating && <NewTicketDialog customer={c} onClose={() => setCreating(false)} />}
      {c.problems.failed > 0 && tab === "overview" && (
        <div className="mt-4"><Banner tone="warn" icon={AlertTriangle} action={<Button size="sm" variant="secondary" onClick={() => setTab("txns")}>Review</Button>}>
          {c.problems.failed} failed payment{c.problems.failed === 1 ? "" : "s"} on this account.</Banner></div>
      )}
    </>
  );
}

export function DeskCustomers() {
  const { userId } = useParams();
  const { portal } = useStaff();
  if (!userId) return <Lookup />;
  return (
    <>
      <Link to={deskPaths(portal).customers} className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg mb-4"><ArrowLeft className="w-4 h-4" aria-hidden />Customer lookup</Link>
      <CustomerView key={userId} id={userId} />
    </>
  );
}
