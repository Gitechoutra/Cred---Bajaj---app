import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  ArrowLeft, Ban, BadgeCheck, CheckCircle2, CircleDashed, CreditCard, Fingerprint, Headset, Landmark, Mail, ShieldCheck, Smartphone, UserCheck, Users,
} from "lucide-react";
import { Badge, Button, Field, ModalShell, Skeleton, inputCls, useToast } from "../../components/ui";
import { fmtDateTime, fmtINR, timeAgo, titleCase } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { TICKET_STATUS } from "../StaffDesk";
import { TransactionTable } from "./AdminPayments";
import { AuditTable } from "./AdminAudit";
import { PointsButton } from "./AdminGrowth";
import { Avatar, Empty, ErrorState, KV, PageTitle, Pager, Panel, Pill, SearchBox, Select, TableSkeleton, Tabs, useAdmin, useFilters } from "./kit";

const CUSTOMER_STATUS = {
  ACTIVE: { label: "Active", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
  SUSPENDED: { label: "Suspended", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" },
  DELETED: { label: "Closed by customer", dot: "bg-neutral-500", cls: "text-muted bg-surface-2 border-line-strong" },
};

function Stage({ u }) {
  if (u.status !== "ACTIVE") return null;
  if (!u.email_verified) return <span className="text-xs text-warning-fg">Email not verified</span>;
  if (!u.onboarded) return <span className="text-xs text-muted">Setting up</span>;
  return <span className="text-xs text-success-fg">Onboarded</span>;
}

export function AdminCustomers() {
  const navigate = useNavigate();
  const [f, setF, query] = useFilters({ status: "", stage: "", cards: "", sort: "newest", q: "", page: "1" });
  const { data, error, loading, reload } = useAdmin(`/admin/customers?${query({ per_page: 20 })}`);
  const c = data?.counts;
  return (
    <>
      <PageTitle eyebrow="Customers" title="Customer accounts" text="Profiles, verification and onboarding, linked cards and money movement — with suspend and reactivate." />
      <Panel bodyClass="p-0">
        <div className="p-4 sm:p-5 border-b border-line/70 flex flex-col gap-3">
          <div className="flex flex-col xl:flex-row gap-3 xl:items-center xl:justify-between">
            <Tabs id="cust-status" label="Account status" value={f.status} onChange={(s) => setF({ status: s })} tabs={[
              { key: "", label: "All", count: c?.ALL }, { key: "ACTIVE", label: "Active", count: c?.ACTIVE },
              { key: "SUSPENDED", label: "Suspended", count: c?.SUSPENDED }, { key: "DELETED", label: "Closed", count: c?.DELETED },
            ]} />
            <SearchBox className="xl:w-80" label="Search customers" value={f.q} onChange={(q) => setF({ q })} placeholder="Name, email or mobile" />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Select label="Onboarding" value={f.stage} onChange={(v) => setF({ stage: v })}
              options={[["", "Any stage"], ["ONBOARDED", "Onboarded"], ["SETTING_UP", "Setting up"], ["EMAIL_UNVERIFIED", "Email not verified"]]} />
            <Select label="Cards" value={f.cards} onChange={(v) => setF({ cards: v })} options={[["", "Any"], ["WITH", "Has a linked card"], ["WITHOUT", "No linked card"]]} />
            <Select label="Sort" value={f.sort} onChange={(v) => setF({ sort: v })}
              options={[["newest", "Newest first"], ["oldest", "Oldest first"], ["last_login", "Recently active"], ["name", "Name A–Z"]]} />
            {(f.stage || f.cards || f.q || f.status) && <Button size="sm" variant="ghost" onClick={() => setF({ stage: "", cards: "", q: "", status: "" })}>Clear filters</Button>}
          </div>
        </div>
        {error ? <div className="p-5"><ErrorState error={error} onRetry={reload} /></div>
          : loading && !data ? <TableSkeleton />
          : !data.customers.length ? <Empty icon={Users} title="No customers match" text={f.q ? `Nothing matches “${f.q}” with these filters.` : "No customer accounts with these filters."} />
          : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line/70">
                      <th scope="col" className="px-5 py-3 font-semibold">Customer</th>
                      <th scope="col" className="px-5 py-3 font-semibold hidden md:table-cell">Mobile</th>
                      <th scope="col" className="px-5 py-3 font-semibold">Status</th>
                      <th scope="col" className="px-5 py-3 font-semibold hidden lg:table-cell text-right">Cards</th>
                      <th scope="col" className="px-5 py-3 font-semibold hidden lg:table-cell text-right">Bills paid</th>
                      <th scope="col" className="px-5 py-3 font-semibold hidden sm:table-cell">Joined</th>
                      <th scope="col" className="px-5 py-3 font-semibold hidden xl:table-cell">Last active</th>
                    </tr>
                  </thead>
                  <tbody className={loading ? "opacity-60 transition-opacity" : ""}>
                    {data.customers.map((u) => (
                      <tr key={u.user_id} tabIndex={0} onClick={() => navigate(`/admin/customers/${u.user_id}`)}
                        onKeyDown={(e) => { if (e.key === "Enter") navigate(`/admin/customers/${u.user_id}`); }}
                        className="border-b border-line/60 last:border-0 hover:bg-surface-2/60 focus:bg-surface-2/60 cursor-pointer outline-none">
                        <td className="px-5 py-3">
                          <div className="flex items-center gap-3 min-w-0">
                            <Avatar name={u.full_name} email={u.email} size="sm" />
                            <span className="min-w-0">
                              <span className="block font-semibold text-fg truncate">{u.full_name || "—"}</span>
                              <span className="block text-xs text-muted truncate">{u.email || "—"}</span>
                            </span>
                          </div>
                        </td>
                        <td className="px-5 py-3 hidden md:table-cell text-muted tabular whitespace-nowrap">{u.mobile_number || "—"}</td>
                        <td className="px-5 py-3"><div className="flex flex-col items-start gap-1"><Pill status={u.status} map={CUSTOMER_STATUS} /><Stage u={u} /></div></td>
                        <td className="px-5 py-3 hidden lg:table-cell text-right tabular text-fg">{u.cards}</td>
                        <td className="px-5 py-3 hidden lg:table-cell text-right tabular text-fg">{fmtINR(u.paid_total, { decimals: 0 })}</td>
                        <td className="px-5 py-3 hidden sm:table-cell text-muted whitespace-nowrap">{fmtDateTime(u.created_on)}</td>
                        <td className="px-5 py-3 hidden xl:table-cell text-muted whitespace-nowrap">{u.last_login ? timeAgo(u.last_login) : "Never"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pager page={f.page} pages={data.pages} total={data.total} noun="customer" onPage={(p) => setF({ page: p })} />
            </>
          )}
      </Panel>
    </>
  );
}

/* ── profile ────────────────────────────────────────────────────────────── */

function StatusDialog({ u, onClose, onDone }) {
  const { api } = useStaff();
  const toast = useToast();
  const suspend = u.status === "ACTIVE";
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const submit = async (e) => {
    e.preventDefault();
    if (suspend && reason.trim().length < 3) { setErr("Add a short reason for the audit trail."); return; }
    setBusy(true);
    const r = await api(`/admin/users/${u.user_id}/status`, { method: "PATCH", body: { status: suspend ? "SUSPENDED" : "ACTIVE", reason: reason.trim() } });
    setBusy(false);
    if (!r.ok) { setErr(r.message); return; }
    toast("success", suspend ? "Customer suspended and signed out everywhere." : "Customer reactivated.");
    onDone();
  };
  return (
    <ModalShell title={suspend ? `Suspend ${u.full_name}?` : `Reactivate ${u.full_name}?`} onClose={onClose} busy={busy}
      subtitle={suspend ? "They are signed out of every device and cannot sign in until reactivated. Their data is kept." : "They can sign in and use Kredo again."}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <Field label="Reason (saved in the audit trail)" error={err} optional={!suspend}>
          {(p) => <textarea {...p} rows={3} maxLength={200} className={`${inputCls(err)} !h-auto py-3`} value={reason}
            onChange={(e) => { setReason(e.target.value); setErr(""); }} placeholder={suspend ? "e.g. Suspected account takeover — customer called support" : "Optional"} />}
        </Field>
        <div className="flex gap-2 justify-end">
          <Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" variant={suspend ? "danger" : "primary"} loading={busy}>{suspend ? "Suspend account" : "Reactivate account"}</Button>
        </div>
      </form>
    </ModalShell>
  );
}

const VERIFY_ICON = { email: Mail, mobile: Smartphone, card: CreditCard, bank: Landmark, mpin: ShieldCheck, biometric: Fingerprint };

export function AdminCustomer() {
  const { userId } = useParams();
  const [tab, setTab] = useState("profile");
  const [dialog, setDialog] = useState(false);
  const { data, error, loading, reload } = useAdmin(`/admin/customers/${userId}`);
  const u = data?.user;
  if (error) return <><BackLink /><ErrorState error={error} onRetry={reload} /></>;
  if (loading && !u) return <><BackLink /><Skeleton className="h-40 mb-4" /><Skeleton className="h-80" /></>;
  const s = u.stats;
  return (
    <>
      <BackLink />
      <div className="rounded-[24px] border border-line bg-gradient-to-br from-surface via-surface to-mint-950/40 p-5 sm:p-6 shadow-[var(--shadow-card)] mb-5">
        <div className="flex flex-col md:flex-row md:items-center gap-4">
          <Avatar name={u.full_name} email={u.email} size="lg" />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-2xl font-extrabold tracking-tight text-fg">{u.full_name || "Customer"}</h1>
              <Pill status={u.status} map={CUSTOMER_STATUS} />
              {u.onboarding.complete && <Badge tone="success" icon={BadgeCheck}>Onboarded</Badge>}
            </div>
            <p className="text-sm text-muted mt-1 break-all">{u.email} · {u.mobile_number || "no mobile"} · joined {fmtDateTime(u.created_on)}</p>
            <p className="text-xs text-subtle mt-0.5">Last sign-in {u.last_login ? fmtDateTime(u.last_login) : "never"} · {u.active_sessions} signed-in device{u.active_sessions === 1 ? "" : "s"} · ID <span className="font-mono">{u.user_id}</span></p>
          </div>
          {u.status !== "DELETED" && (
            <div className="flex flex-wrap items-center gap-2">
              <PointsButton customer={u} />
              <Button variant={u.status === "ACTIVE" ? "danger" : "primary"} onClick={() => setDialog(true)}>
                {u.status === "ACTIVE" ? <><Ban className="w-4 h-4" aria-hidden />Suspend</> : <><UserCheck className="w-4 h-4" aria-hidden />Reactivate</>}
              </Button>
            </div>
          )}
        </div>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-5">
          {[["Lifetime value", fmtINR(s.lifetime_value, { decimals: 0 })], ["Bills paid", `${s.bills_paid} · ${fmtINR(s.bills_amount, { decimals: 0 })}`],
            ["Transfers", `${s.transfers} · ${fmtINR(s.transfers_amount, { decimals: 0 })}`], ["Failed bills · tickets", `${s.bills_failed} · ${s.tickets}`]].map(([l, v]) => (
            <div key={l} className="rounded-2xl border border-line bg-surface-2/50 px-4 py-3">
              <p className="text-[11px] uppercase tracking-wider text-muted font-semibold">{l}</p>
              <p className="text-base font-bold text-fg tabular mt-0.5">{v}</p>
            </div>
          ))}
        </div>
      </div>

      <div className="mb-4">
        <Tabs id="cust" label="Customer sections" value={tab} onChange={setTab} tabs={[
          { key: "profile", label: "Profile & KYC" }, { key: "cards", label: "Cards & banks", count: u.cards.length },
          { key: "transactions", label: "Transactions" }, { key: "tickets", label: "Tickets", count: u.tickets.length }, { key: "activity", label: "Activity" },
        ]} />
      </div>

      {tab === "profile" && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Panel title="Verification & KYC" subtitle="What Kredo has verified for this customer">
            <ul className="space-y-2">
              {u.verification.map((v) => {
                const Icon = VERIFY_ICON[v.key] || CircleDashed;
                return (
                  <li key={v.key} className="flex items-center gap-3 rounded-xl border border-line bg-surface-2/40 px-3.5 py-2.5">
                    <Icon className="w-4 h-4 text-muted shrink-0" aria-hidden />
                    <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-fg">{v.label}</span><span className="block text-xs text-muted">{v.how}</span></span>
                    {v.done ? <span className="inline-flex items-center gap-1 text-xs font-semibold text-success-fg"><CheckCircle2 className="w-4 h-4" aria-hidden />Verified</span>
                      : <span className="inline-flex items-center gap-1 text-xs font-semibold text-subtle"><CircleDashed className="w-4 h-4" aria-hidden />Not yet</span>}
                  </li>
                );
              })}
            </ul>
            <p className="text-xs text-subtle mt-3">Kredo does not collect identity documents; verification is by one-time codes, card-issuer OTP and bank name match.</p>
          </Panel>
          <Panel title="Onboarding & account">
            <ol className="flex items-center gap-2 mb-4" aria-label="Onboarding steps">
              {u.onboarding_steps.map((st, i) => (
                <li key={st.key} className="flex-1">
                  <div className={`h-1.5 rounded-full ${st.state === "DONE" ? "bg-mint-500" : st.state === "CURRENT" ? "bg-gold-300" : "bg-surface-2"}`} />
                  <p className="text-xs mt-1.5 text-muted">{i + 1}. {titleCase(st.key)} · <span className={st.state === "DONE" ? "text-success-fg" : "text-fg"}>{titleCase(st.state)}</span></p>
                </li>
              ))}
            </ol>
            <KV k="Onboarding" v={u.onboarding.complete ? `Complete · ${fmtDateTime(u.onboarding.onboarded_at)}` : `Next step: ${titleCase(u.onboarding.next_step)}`} />
            <KV k="Email" v={`${u.email || "—"} · ${u.email_verified ? "verified" : "not verified"}`} />
            <KV k="Mobile" v={u.mobile_number ? `${u.mobile_number} · ${u.mobile_verified ? "verified" : "not verified"}` : "—"} />
            <KV k="MPIN" v={u.has_mpin ? "Set" : "Not set"} />
            <KV k="Biometric sign-in" v={u.biometric_enabled ? "On" : "Off"} />
            <KV k="Signed-in devices" v={u.active_sessions} />
            <KV k="Scan & pay hand-offs" v={s.scans} />
          </Panel>
        </div>
      )}

      {tab === "cards" && (
        <div className="grid lg:grid-cols-2 gap-4">
          <Panel title="Linked credit cards" subtitle="Only the last 4 digits are stored">
            {!u.cards.length ? <Empty icon={CreditCard} title="No cards linked" /> : (
              <ul className="space-y-2.5">
                {u.cards.map((c) => (
                  <li key={c.card_id} className="relative overflow-hidden rounded-2xl border border-line p-4" style={{ background: `linear-gradient(135deg, ${c.provider.brand_color || "#14211D"}33, transparent 70%)` }}>
                    <div className="flex items-center justify-between gap-3">
                      <span className="min-w-0">
                        <span className="block text-sm font-bold text-fg">{c.provider.name}</span>
                        <span className="block text-xs text-muted">{c.provider.card_product_name || "Credit card"} · {c.verification_label}</span>
                      </span>
                      <span className="font-mono text-sm text-fg">{c.masked_number}</span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 mt-3 text-xs text-muted">
                      {c.is_primary && <Badge tone="success">Primary</Badge>}
                      <span>Linked {fmtDateTime(c.verified_at)}</span>
                      {c.outstanding && <span>· Outstanding {fmtINR(c.outstanding)}</span>}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title="Bank accounts" subtitle="Own accounts for card-to-bank transfers">
            {!u.bank_accounts.length ? <Empty icon={Landmark} title="No bank accounts" /> : (
              <ul className="space-y-2.5">
                {u.bank_accounts.map((b) => (
                  <li key={b.id} className="rounded-2xl border border-line p-4">
                    <div className="flex items-center justify-between gap-3">
                      <span className="min-w-0"><span className="block text-sm font-bold text-fg">{b.bank_name || "Bank account"}</span>
                        <span className="block text-xs text-muted">{b.holder_name} · {b.ifsc}</span></span>
                      <span className="font-mono text-sm text-fg">{b.masked_number}</span>
                    </div>
                    <div className="mt-2"><Badge tone={b.status === "VERIFIED" ? "success" : "danger"}>{titleCase(b.status)}</Badge></div>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      )}

      {tab === "transactions" && <TransactionTable customer={u.user_id} />}

      {tab === "tickets" && (
        <Panel title="Support tickets" bodyClass="p-0">
          {!u.tickets.length ? <Empty icon={Headset} title="No support requests" /> : (
            <ul>
              {u.tickets.map((t) => (
                <li key={t.id}>
                  <Link to={`/admin/tickets/${t.id}`} className="flex items-center justify-between gap-3 px-5 py-3.5 border-b border-line/60 last:border-0 hover:bg-surface-2/60">
                    <span className="min-w-0"><span className="block font-semibold text-fg truncate">{t.subject}</span>
                      <span className="block text-xs text-muted">{t.reference} · {fmtDateTime(t.last_message_at)}</span></span>
                    <Badge tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].label}</Badge>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}

      {tab === "activity" && <AuditTable fixed={{ user: u.user_id }} title="Account activity" subtitle="Everything this customer did, newest first" />}

      {dialog && <StatusDialog u={u} onClose={() => setDialog(false)} onDone={() => { setDialog(false); reload(); }} />}
    </>
  );
}

function BackLink() {
  return (
    <Link to="/admin/customers" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg mb-4">
      <ArrowLeft className="w-4 h-4" aria-hidden />Customers
    </Link>
  );
}
