import { useCallback, useEffect, useState } from "react";
import { Navigate, Outlet } from "react-router";
import { ChevronLeft, ChevronRight, Headset, LogOut, Search, ShieldCheck } from "lucide-react";
import { Logo, LogoMark } from "../components/Logo";
import { Badge, Banner, Button, Card, EmptyState, ModalShell, Skeleton } from "../components/ui";
import { fmtDateTime, fmtINR, PAYMENT_STATUS } from "../utils/format";
import { useStaff } from "./StaffAuth";
import { StaffPaymentRow, TICKET_STATUS } from "./StaffDesk";

/** Route guard + chrome for a staff portal. */
export function StaffLayout() {
  const { portal, meta, status, user, logout } = useStaff();
  if (status === "loading") {
    return <div className="min-h-dvh flex items-center justify-center bg-page"><LogoMark className="w-12 h-12 animate-pulse" /></div>;
  }
  if (status !== "ready") return <Navigate to={meta.login} replace />;
  const Icon = portal === "admin" ? ShieldCheck : Headset;
  return (
    <div className="min-h-dvh bg-page">
      <header className="sticky top-0 z-30 bg-ink-950 text-white border-b border-white/10">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <Logo inverse size="sm" />
            <span className="hidden xs:inline-flex items-center gap-1.5 rounded-full bg-white/10 border border-white/15 px-2.5 py-1 text-xs font-semibold text-mint-300">
              <Icon className="w-3.5 h-3.5" aria-hidden /> {meta.title}
            </span>
          </div>
          <div className="flex items-center gap-3 min-w-0">
            <span className="hidden sm:block text-sm text-neutral-300 truncate max-w-[220px]" title={user.email}>{user.email}</span>
            <button type="button" onClick={logout}
              className="inline-flex items-center gap-1.5 h-9 px-3 rounded-xl text-sm font-semibold text-white bg-white/10 hover:bg-white/15">
              <LogOut className="w-4 h-4" aria-hidden /> Sign out
            </button>
          </div>
        </div>
      </header>
      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8">
        <Outlet />
      </main>
    </div>
  );
}

export function useStaffQuery(path) {
  const { api } = useStaff();
  const [state, setState] = useState({ loading: true, data: null, error: null });
  const load = useCallback(async () => {
    if (!path) return;
    setState((s) => ({ ...s, loading: true }));
    const r = await api(path);
    setState({ loading: false, data: r.ok ? r.data : null, error: r.ok ? null : r.message });
  }, [api, path]);
  useEffect(() => { load(); }, [load]);
  return { ...state, reload: load };
}

export function Stat({ label, value, hint, tone }) {
  return (
    <Card className="p-5">
      <p className="text-xs font-semibold uppercase tracking-wider text-muted">{label}</p>
      <p className={`mt-2 text-[28px] leading-none font-extrabold tabular ${tone === "danger" ? "text-danger-fg" : tone === "warning" ? "text-warning-fg" : "text-fg"}`}>{value}</p>
      {hint && <p className="mt-2 text-xs text-muted">{hint}</p>}
    </Card>
  );
}

export function StatusBadge({ user }) {
  if (user.status === "DELETED") return <Badge tone="neutral">Closed by customer</Badge>;
  if (user.status === "SUSPENDED") return <Badge tone="danger">Suspended</Badge>;
  if (!user.email_verified) return <Badge tone="warning">Email not verified</Badge>;
  if (!user.onboarded) return <Badge tone="neutral">Setting up</Badge>;
  return <Badge tone="success">Active</Badge>;
}

export function PaymentBadge({ status }) {
  const s = PAYMENT_STATUS[status] || { label: status, tone: "neutral" };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

/** Searchable, paged customer list. */
export function CustomerSearch({ onOpen }) {
  const [input, setInput] = useState("");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { loading, data, error } = useStaffQuery(`/${useStaff().portal}/users?q=${encodeURIComponent(q)}&page=${page}&per_page=15`);

  return (
    <Card className="overflow-hidden">
      <form onSubmit={(e) => { e.preventDefault(); setQ(input.trim()); setPage(1); }}
        className="p-4 sm:p-5 border-b border-line flex gap-2">
        <div className="relative flex-1">
          <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-muted" aria-hidden />
          <input value={input} onChange={(e) => setInput(e.target.value)} aria-label="Search customers"
            placeholder="Search by name, email or mobile"
            className="w-full h-11 pl-10 pr-3 rounded-[var(--radius-control)] border border-line-strong bg-surface text-fg placeholder:text-subtle text-sm" />
        </div>
        <Button type="submit" className="!h-11">Search</Button>
      </form>
      {error && <div className="p-5"><Banner tone="error">{error}</Banner></div>}
      {loading && !data ? (
        <div className="p-5 space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12" />)}</div>
      ) : data && data.users.length === 0 ? (
        <div className="p-6"><EmptyState icon={Search} title="No customers found" text={q ? `Nothing matches "${q}".` : "No customer accounts yet."} /></div>
      ) : data && (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wider text-muted border-b border-line">
                  <th className="px-5 py-3 font-semibold">Customer</th>
                  <th className="px-5 py-3 font-semibold hidden md:table-cell">Mobile</th>
                  <th className="px-5 py-3 font-semibold">Status</th>
                  <th className="px-5 py-3 font-semibold hidden sm:table-cell">Joined</th>
                </tr>
              </thead>
              <tbody>
                {data.users.map((u) => (
                  <tr key={u.user_id} onClick={() => onOpen(u.user_id)} tabIndex={0}
                    onKeyDown={(e) => { if (e.key === "Enter") onOpen(u.user_id); }}
                    className="border-b border-line last:border-0 hover:bg-surface-2 cursor-pointer focus:bg-surface-2 outline-none">
                    <td className="px-5 py-3.5">
                      <p className="font-semibold text-fg">{u.full_name || "—"}</p>
                      <p className="text-xs text-muted break-all">{u.email}</p>
                    </td>
                    <td className="px-5 py-3.5 hidden md:table-cell text-muted tabular">{u.mobile_number}</td>
                    <td className="px-5 py-3.5"><StatusBadge user={u} /></td>
                    <td className="px-5 py-3.5 hidden sm:table-cell text-muted">{fmtDateTime(u.created_on)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="px-5 py-3 border-t border-line flex items-center justify-between text-sm text-muted">
            <span>{data.total} customer{data.total === 1 ? "" : "s"}</span>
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
  );
}

function Row({ k, v }) {
  return (
    <div className="flex justify-between gap-4 py-2 border-b border-line last:border-0 text-sm">
      <span className="text-muted">{k}</span><span className="text-fg font-medium text-right break-all">{v}</span>
    </div>
  );
}

/** Customer detail in a dialog. `actions(user, reload)` renders portal-specific controls (Admin only). */
export function CustomerDialog({ userId, onClose, actions }) {
  const { portal } = useStaff();
  const { loading, data, error, reload } = useStaffQuery(userId ? `/${portal}/users/${userId}` : null);
  const u = data?.user;
  return (
    <ModalShell title={u?.full_name || "Customer"} subtitle={u?.email} onClose={onClose} wide>
      {error && <Banner tone="error">{error}</Banner>}
      {loading && !u && <div className="space-y-3">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}</div>}
      {u && (
        <div className="space-y-6">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge user={u} />
            {u.has_mpin && <Badge tone="neutral">MPIN set</Badge>}
            {u.biometric_enabled && <Badge tone="neutral">Biometrics</Badge>}
          </div>
          <div>
            <Row k="Mobile" v={u.mobile_number ? `${u.mobile_number} · ${u.mobile_verified ? "verified" : "not verified"}` : "—"} />
            <Row k="Email verified" v={u.email_verified ? "Yes" : "No"} />
            <Row k="Onboarding" v={u.onboarding.complete ? "Complete" : `Next: ${u.onboarding.next_step}`} />
            <Row k="Joined" v={fmtDateTime(u.created_on)} />
            <Row k="Last sign-in" v={u.last_login ? fmtDateTime(u.last_login) : "Never"} />
            <Row k="Signed-in devices" v={u.active_sessions} />
            <Row k="Linked loans" v={u.loans_linked} />
          </div>
          <div>
            <h3 className="text-sm font-bold text-fg mb-2">Linked cards ({u.cards.length})</h3>
            {u.cards.length === 0 ? <p className="text-sm text-muted">No cards linked.</p> : (
              <ul className="space-y-2">
                {u.cards.map((c) => (
                  <li key={c.card_id} className="flex items-center justify-between gap-3 rounded-xl border border-line px-3.5 py-2.5 text-sm">
                    <span className="text-fg font-medium">{c.provider.name} <span className="font-mono text-muted">{c.masked_number}</span></span>
                    {c.is_primary && <Badge tone="success">Primary</Badge>}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="text-sm font-bold text-fg mb-2">Recent payments</h3>
            {u.recent_payments.length === 0 ? <p className="text-sm text-muted">No payments yet.</p> : (
              <ul className="space-y-2">
                {u.recent_payments.map((p) => (
                  <li key={p.payment_id} className="rounded-xl border border-line px-3.5 py-2.5 text-sm flex items-center justify-between gap-3">
                    <span className="min-w-0">
                      <span className="block font-semibold text-fg tabular">{fmtINR(p.total)}</span>
                      <span className="block text-xs text-muted truncate">{p.loan_label} · {fmtDateTime(p.created_at)} · {p.receipt_number}</span>
                      {p.failure_reason && <span className="block text-xs text-danger-fg">{p.failure_reason}</span>}
                    </span>
                    <PaymentBadge status={p.status} />
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <h3 className="text-sm font-bold text-fg mb-2">Recent bill payments</h3>
            {u.recent_bill_payments.length === 0 ? <p className="text-sm text-muted">No bill payments yet.</p> : (
              <ul className="rounded-xl border border-line overflow-hidden">
                {u.recent_bill_payments.map((p) => <StaffPaymentRow key={p.payment_id} p={{ ...p, kind: "BILL" }} />)}
              </ul>
            )}
          </div>
          <div>
            <h3 className="text-sm font-bold text-fg mb-2">Support tickets</h3>
            {u.tickets.length === 0 ? <p className="text-sm text-muted">No support requests.</p> : (
              <ul className="space-y-2">
                {u.tickets.map((t) => (
                  <li key={t.id} className="rounded-xl border border-line px-3.5 py-2.5 text-sm flex items-center justify-between gap-3">
                    <span className="min-w-0">
                      <span className="block font-semibold text-fg truncate">{t.subject}</span>
                      <span className="block text-xs text-muted">{t.reference} · {fmtDateTime(t.last_message_at)}</span>
                    </span>
                    <Badge tone={TICKET_STATUS[t.status].tone}>{TICKET_STATUS[t.status].label}</Badge>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {actions && actions(u, reload)}
        </div>
      )}
    </ModalShell>
  );
}
