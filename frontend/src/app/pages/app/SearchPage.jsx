import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import {
  BarChart3, Bell, Gift, LifeBuoy, CreditCard, Fingerprint, History, KeyRound, Landmark, Plus, ReceiptText, ScanLine, Search, Smartphone, UserRound, X,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { BankLogo } from "../../components/BankLogo";
import { fmtINR } from "../../utils/format";
import { Card, EmptyState, Skeleton } from "../../components/ui";
import { PageHeader } from "./AppShell";
import { ActivityRow } from "./ActivityList";

/** App destinations and actions you can search for. */
const ACTIONS = [
  { label: "Scan & pay", keywords: "scan qr upi scanner pay", to: "/dashboard/scanner", icon: ScanLine },
  { label: "Bills & Payments", keywords: "bills pay recharge electricity mobile dth fastag rent fees subscription credit card bill", to: "/dashboard/bill-pay", icon: ReceiptText },
  { label: "Linked cards", keywords: "cards credit card primary remove", to: "/dashboard/cards", icon: CreditCard },
  { label: "Link a credit card", keywords: "add link new card bank", to: "/dashboard/cards", icon: Plus },
  { label: "Payment history", keywords: "history transactions receipts payments", to: "/dashboard/history", icon: History },
  { label: "Edit profile", keywords: "profile name email account", to: "/dashboard/settings#profile", icon: UserRound },
  { label: "Change MPIN", keywords: "mpin pin security change", to: "/dashboard/settings#security", icon: KeyRound },
  { label: "Biometric unlock", keywords: "biometrics fingerprint face id security", to: "/dashboard/settings#security", icon: Fingerprint },
  { label: "Signed-in devices", keywords: "devices sessions sign out logout security", to: "/dashboard/settings#security", icon: Smartphone },
  { label: "Notifications", keywords: "notifications bell alerts", to: "/dashboard/notifications", icon: Bell },
  { label: "Reminder settings", keywords: "notifications alerts email reminders due", to: "/dashboard/settings#notifications", icon: Bell },
  { label: "Transfer to self", keywords: "transfer self bank account card to bank money send move", to: "/dashboard/self-transfer", icon: Landmark },
  { label: "Loans & EMIs", keywords: "loans emi calculator prepayment track schedule interest", to: "/dashboard/loans", icon: Landmark },
  { label: "Kredo Coins & offers", keywords: "kredo coins rewards points balance history redeem offers coupons cashback refer invite friend referral", to: "/dashboard/rewards", icon: Gift },
  { label: "Insights & credit score", keywords: "insights spending credit score cibil utilization analytics", to: "/dashboard/insights", icon: BarChart3 },
  { label: "Change password", keywords: "password security change", to: "/dashboard/settings#security", icon: KeyRound },
  { label: "Help & support", keywords: "help support contact complaint issue ticket problem refund", to: "/dashboard/help", icon: LifeBuoy },
];

const matches = (text, q) => q.split(/\s+/).every((t) => text.toLowerCase().includes(t));

/** Search: actions, cards, bill payments and scanned payees. */
export function SearchPage() {
  const { api } = useAuth();
  const navigate = useNavigate();
  const inputRef = useRef(null);
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);

  useEffect(() => {
    inputRef.current?.focus();
    Promise.all([api("/cards"), api("/scan/payments?limit=50"), api("/activity?per_page=50")]).then(([c, s, a]) =>
      setData({ other: a.ok ? a.data.items.filter((i) => i.kind === "BILL") : [], cards: c.ok ? c.data.cards : [],
                payees: s.ok ? s.data.payments : [] }));
  }, [api]);

  const query = q.trim().toLowerCase();
  const results = useMemo(() => {
    if (!query || !data) return null;
    return {
      actions: ACTIONS.filter((a) => matches(`${a.label} ${a.keywords}`, query)),
      cards: data.cards.filter((c) => matches(`${c.provider.name} ${c.provider.short_name} ${c.last4} ${c.provider.card_product_name || ""} card`, query)),
      payees: data.payees.filter((r) => matches(`${r.payee_name || ""} ${r.payee_vpa} ${r.amount || ""}`, query)),
      other: data.other.filter((i) => matches(`${i.title} ${i.subtitle} ${i.amount || ""} ${i.status_label} ${i.ref || ""} bill payment`, query)),
    };
  }, [query, data]);
  const total = results ? Object.values(results).reduce((n, r) => n + r.length, 0) : 0;

  return (
    <>
      <PageHeader title="Search" text="Find cards, bill payments, payees and settings." />
      <div className="relative mb-6 max-w-2xl">
        <Search className="w-5 h-5 text-subtle absolute left-4 top-1/2 -translate-y-1/2" aria-hidden />
        <input ref={inputRef} type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search"
          placeholder="Search e.g. HDFC, receipt number, MPIN, bills"
          className="w-full h-14 pl-12 pr-12 rounded-2xl bg-surface border border-line-strong text-[15px] text-fg placeholder:text-subtle
            focus:outline-none focus:border-mint-600 focus:ring-4 focus:ring-mint-500/15 shadow-[var(--shadow-card)]" />
        {q && (
          <button type="button" onClick={() => { setQ(""); inputRef.current?.focus(); }} aria-label="Clear search"
            className="absolute right-3 top-1/2 -translate-y-1/2 p-2 rounded-xl text-muted hover:text-fg hover:bg-surface-2">
            <X className="w-4 h-4" aria-hidden />
          </button>
        )}
      </div>

      {!query ? (
        <section aria-label="Suggestions">
          <h2 className="text-xs font-bold uppercase tracking-widest text-muted mb-3">Quick links</h2>
          <div className="flex flex-wrap gap-2">
            {ACTIONS.slice(0, 8).map((a) => (
              <button key={a.label} type="button" onClick={() => navigate(a.to)}
                className="inline-flex items-center gap-2 h-10 px-3.5 rounded-full border border-line bg-surface text-sm font-semibold text-fg hover:border-mint-600/50 hover:bg-accent-soft">
                <a.icon className="w-4 h-4 text-accent" aria-hidden />{a.label}
              </button>
            ))}
          </div>
        </section>
      ) : !data ? (
        <div className="space-y-2.5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>
      ) : total === 0 ? (
        <EmptyState icon={Search} title={`No results for “${q.trim()}”`} text="Try a bank name, the last 4 digits of a card, a receipt number or an amount." />
      ) : (
        <div className="space-y-5" aria-live="polite">
          <Group title="Actions" items={results.actions} render={(a) => (
            <Row key={a.label} onClick={() => navigate(a.to)} icon={<a.icon className="w-[18px] h-[18px] text-accent" aria-hidden />} title={a.label} />
          )} />
          <Group title="Cards" items={results.cards} render={(c) => (
            <Row key={c.card_id} onClick={() => navigate("/dashboard/cards")} icon={<BankLogo provider={c.provider} size="sm" />}
              title={`${c.provider.name} ${c.masked_number}`} sub={c.is_primary ? "Primary card" : "Linked card"} />
          )} />
          <Group title="Bill payments" items={results.other} render={(i) => <ActivityRow key={i.id} item={i} />} />
          <Group title="Scanned payees" items={results.payees} render={(r) => (
            <Row key={r.id} onClick={() => navigate("/dashboard/history")} icon={<ScanLine className="w-[18px] h-[18px] text-accent" aria-hidden />}
              title={r.payee_name || r.payee_vpa} sub={r.payee_vpa} right={<span className="text-sm text-fg tabular">{r.amount ? fmtINR(r.amount) : "—"}</span>} />
          )} />
        </div>
      )}
    </>
  );
}

function Group({ title, items, render }) {
  if (!items.length) return null;
  return (
    <Card className="p-2 sm:p-3">
      <h2 className="text-xs font-bold uppercase tracking-widest text-muted px-3 pt-2 pb-1">{title} <span className="tabular">· {items.length}</span></h2>
      <ul>{items.map(render)}</ul>
    </Card>
  );
}

function Row({ icon, title, sub, right, onClick }) {
  return (
    <li>
      <button type="button" onClick={onClick} className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left hover:bg-surface-2">
        <span className="w-9 h-9 rounded-xl bg-accent-soft flex items-center justify-center shrink-0">{icon}</span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold text-fg truncate">{title}</span>
          {sub && <span className="block text-xs text-muted truncate">{sub}</span>}
        </span>
        {right}
      </button>
    </li>
  );
}
