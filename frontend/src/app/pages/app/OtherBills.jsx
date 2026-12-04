import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { AlertTriangle, ArrowRightLeft, CheckCircle2, ChevronRight, Clock, CreditCard, Landmark, Loader2, Plus, ReceiptText, XCircle } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtDateTime, fmtINR } from "../../utils/format";
import { DUE_STATE, dueText } from "../../utils/bills";
import { newIdempotencyKey } from "../../utils/validation";
import { Badge, Banner, Button, Card, EmptyState, Field, ModalShell, Row, Skeleton, inputCls, useToast } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";

/**
 * Bills → Other Bills: every bill the customer saved, with "Pay / Transfer" — a transfer from a linked
 * credit card to the customer's OWN verified bank account through an authorised provider.
 * The server refuses (and nothing is charged) while no such provider is configured; the status
 * shown here always comes from the server, which confirms it with the provider.
 */

export const TRANSFER_STATE = {
  CREATED: { label: "Awaiting authorisation", tone: "neutral" },
  PROCESSING: { label: "Processing", tone: "warning" },
  SUCCESS: { label: "Transferred", tone: "success" },
  FAILED: { label: "Failed", tone: "danger" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
};
const OPEN = ["CREATED", "PROCESSING"];

export function useTransferConfig() {
  const { api } = useAuth();
  const [cfg, setCfg] = useState(null);
  useEffect(() => {
    let live = true;
    api("/card-transfers/config").then((r) => {
      if (live) setCfg(r.ok ? r.data : { available: false, reason: r.message || "Card transfers are unavailable right now." });
    });
    return () => { live = false; };
  }, [api]);
  return cfg;
}

/* ── /dashboard/bill-pay/other ──────────────────────────────────────────── */

export function OtherBillsPage() {
  const { api } = useAuth();
  const { version } = useApp();
  const cfg = useTransferConfig();
  const [bills, setBills] = useState(null);
  const [transfers, setTransfers] = useState(null);
  const [error, setError] = useState("");
  const [paying, setPaying] = useState(null);

  const load = useCallback(async () => {
    const [b, t] = await Promise.all([api("/bills/saved"), api("/card-transfers?limit=10")]);
    if (b.ok) { setBills(b.data.billers); setError(""); } else setError(b.message);
    setTransfers(t.ok ? t.data.transfers : []);
  }, [api]);
  useEffect(() => { load(); }, [load, version]);

  return (
    <>
      <PageHeader back={{ to: "/dashboard/bill-pay", label: "Bills & Payments" }} title="Other Bills"
        text="All the bills you've added. Pay / Transfer moves money from your linked credit card to your own bank account." />

      {cfg && !cfg.available && (
        <div className="mb-6">
          <Banner tone="warn" icon={AlertTriangle} title="Credit card to bank transfers aren't available">{cfg.reason}</Banner>
        </div>
      )}

      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner> : (
        <Card className="p-4 sm:p-6">
          {bills === null ? <div className="space-y-2.5">{[0, 1].map((i) => <Skeleton key={i} className="h-16" />)}</div>
            : bills.length === 0 ? (
              <EmptyState icon={ReceiptText} title="No bills added yet"
                text="Add a bill from Bills & Payments — it will appear here with its due date and amount."
                action={<Link to="/dashboard/bill-pay" className="text-sm font-semibold text-accent hover:underline underline-offset-4">Go to Bills & Payments</Link>} />
            ) : (
              <ul className="divide-y divide-line">
                {bills.map((s) => {
                  const st = s.due_state ? DUE_STATE[s.due_state] : null;
                  return (
                    <li key={s.id} className="flex flex-wrap sm:flex-nowrap items-center gap-3 py-3.5">
                      <span aria-hidden className="w-11 h-11 rounded-2xl bg-surface-2 flex items-center justify-center text-[22px] shrink-0">{s.emoji}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-bold text-fg truncate">{s.nickname || s.biller_name}</span>
                        <span className="block text-xs text-muted truncate">
                          {s.category_name} · {s.next_due_date ? `Due ${fmtDate(s.next_due_date)}` : "No due date"}
                        </span>
                      </span>
                      <span className="flex items-center gap-2 ml-auto">
                        {st && <Badge tone={st.tone}>{s.due_state === "UPCOMING" ? dueText(s.next_due_date) : st.label}</Badge>}
                        <span className="text-sm font-bold text-fg tabular min-w-[84px] text-right" aria-label="Outstanding amount">
                          {s.amount ? fmtINR(s.amount) : <span className="text-xs font-medium text-muted">Amount not set</span>}
                        </span>
                        <Button size="sm" onClick={() => setPaying(s)} disabled={!cfg}>
                          <ArrowRightLeft className="w-4 h-4" aria-hidden />Pay / Transfer
                        </Button>
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
        </Card>
      )}

      {transfers?.length > 0 && (
        <Card className="p-4 sm:p-6 mt-6">
          <h2 className="text-lg font-bold text-fg mb-2">Recent transfers</h2>
          <ul className="divide-y divide-line">{transfers.map((t) => <TransferRow key={t.transfer_id} t={t} />)}</ul>
        </Card>
      )}

      {paying && <TransferDialog bill={paying} cfg={cfg} onClose={() => { setPaying(null); load(); }} />}
    </>
  );
}

export function TransferRow({ t }) {
  const st = TRANSFER_STATE[t.status] || TRANSFER_STATE.PROCESSING;
  return (
    <li>
      <Link to={`/dashboard/bill-pay/transfers/${t.transfer_id}`} className="flex items-center gap-3 py-3.5 group">
        <span aria-hidden className="w-11 h-11 rounded-2xl bg-accent-soft flex items-center justify-center shrink-0"><ArrowRightLeft className="w-5 h-5 text-accent" /></span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-bold text-fg truncate group-hover:text-accent tabular">{fmtINR(t.amount)}{t.bill.name ? ` · ${t.bill.name}` : ""}</span>
          <span className="block text-xs text-muted truncate">Card {t.card.masked_number} → Bank {t.bank_account.masked_number} · {fmtDateTime(t.created_at)}</span>
        </span>
        <Badge tone={st.tone}>{st.label}</Badge>
        <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
      </Link>
    </li>
  );
}

/* ── Pay / Transfer dialog ──────────────────────────────────────────────── */

/** Also opened from Home → Transfer to self, where there is no bill (`bill` is null). */
export function TransferDialog({ bill = null, cfg, onClose }) {
  const { api } = useAuth();
  const navigate = useNavigate();
  const [cards, setCards] = useState(null);
  const [banks, setBanks] = useState(null);
  const [cardId, setCardId] = useState("");
  const [bankId, setBankId] = useState("");
  const [amount, setAmount] = useState(bill?.amount ? String(Number(bill.amount)) : "");
  const [adding, setAdding] = useState(false);
  const [review, setReview] = useState(null);
  const [errors, setErrors] = useState({});
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const idem = useRef(null);
  const available = !!cfg?.available;

  const loadBanks = useCallback(async () => {
    const r = await api("/card-transfers/bank-accounts");
    const list = r.ok ? r.data.bank_accounts : [];
    setBanks(list);
    setBankId((cur) => cur || list[0]?.id || "");
  }, [api]);

  useEffect(() => {
    api("/cards").then((r) => {
      const list = r.ok ? r.data.cards.filter((c) => c.status === "LINKED") : [];
      setCards(list);
      setCardId((list.find((c) => c.is_primary) || list[0])?.card_id || "");
    });
    loadBanks();
  }, [api, loadBanks]);

  const body = { card_id: cardId, bank_account_id: bankId, amount: amount.trim(), ...(bill ? { saved_biller_id: bill.id } : {}) };

  const doReview = async () => {
    setBusy(true); setErrors({}); setNotice("");
    const r = await api("/card-transfers/review", { method: "POST", body });
    setBusy(false);
    if (r.ok) { setReview(r.data); idem.current = newIdempotencyKey(); } else { setErrors(r.errors); setNotice(Object.keys(r.errors).length ? "" : r.message); }
  };

  const confirm = async () => {
    setBusy(true); setNotice("");
    const r = await api("/card-transfers", { method: "POST", body: { ...body, idempotency_key: idem.current } });
    if (!r.ok) {
      setBusy(false);
      if (r.code === "TRANSFER_IN_PROGRESS" && r.data.transfer_id) { navigate(`/dashboard/bill-pay/transfers/${r.data.transfer_id}`); return; }
      setNotice(r.message); return;
    }
    const t = r.data.transfer;
    if (t.checkout_url) { window.location.assign(t.checkout_url); return; }       // provider's secure page (3-D Secure)
    navigate(`/dashboard/bill-pay/transfers/${t.transfer_id}`);
  };

  return (
    <ModalShell title={bill ? "Pay / Transfer" : "Transfer to self"} onClose={onClose} busy={busy}
      subtitle={bill ? `${bill.nickname || bill.biller_name} · ${bill.category_name}` : "From your credit card to your own bank account"}>
      {!available ? (
        <div className="space-y-4">
          <Banner tone="warn" icon={AlertTriangle} title="Not available">{cfg?.reason}</Banner>
          <p className="text-sm text-muted">No money has been charged. This option becomes available once an authorised provider for credit card to bank transfers is set up.</p>
          <Button variant="secondary" className="w-full" onClick={onClose}>Close</Button>
        </div>
      ) : review ? (
        <div className="space-y-4">
          <div className="rounded-2xl border border-line bg-surface-2 p-4">
            <Row k="From card" v={review.card.masked_number} />
            <Row k="To your bank account" v={`${review.bank_account.bank_name || review.bank_account.ifsc} ${review.bank_account.masked_number}`} />
            <Row k="Amount to your account" v={<span className="tabular">{fmtINR(review.amount)}</span>} />
            <Row k="Fee" v={<span className="tabular">{fmtINR(review.fee)}</span>} />
            <Row k="Charged to your card" v={<span className="tabular font-bold">{fmtINR(review.total)}</span>} strong />
          </div>
          <p className="text-xs text-muted">You'll authorise the charge on your card on the provider's secure page. Your card issuer may treat this as a cash-advance-type transaction and charge its own fees and interest.</p>
          {notice && <Banner tone="error">{notice}</Banner>}
          <div className="flex gap-2">
            <Button variant="secondary" className="flex-1" onClick={() => setReview(null)} disabled={busy}>Back</Button>
            <Button className="flex-1" onClick={confirm} loading={busy}>Confirm & pay {fmtINR(review.total)}</Button>
          </div>
        </div>
      ) : (
        <div className="space-y-5">
          <fieldset>
            <legend className="text-sm font-medium text-fg mb-1.5">Credit card</legend>
            {cards === null ? <Skeleton className="h-14" /> : cards.length === 0 ? (
              <Banner tone="info">Link a credit card first on the <Link to="/dashboard/cards" className="text-accent font-semibold">Cards</Link> page.</Banner>
            ) : (
              <div className="space-y-2">
                {cards.map((c) => (
                  <Choice key={c.card_id} name="card" checked={cardId === c.card_id} onChange={() => setCardId(c.card_id)}
                    icon={CreditCard} title={`${c.provider.short_name || c.provider.name} ${c.masked_number}`} sub={c.is_primary ? "Primary card" : null} />
                ))}
              </div>
            )}
            {errors.card_id && <p className="mt-1.5 text-[13px] text-danger-fg" role="alert">{errors.card_id}</p>}
          </fieldset>

          <fieldset>
            <legend className="text-sm font-medium text-fg mb-1.5">Your bank account</legend>
            {banks === null ? <Skeleton className="h-14" /> : (
              <div className="space-y-2">
                {banks.map((b) => (
                  <Choice key={b.id} name="bank" checked={bankId === b.id} onChange={() => setBankId(b.id)}
                    icon={Landmark} title={`${b.bank_name || b.ifsc} ${b.masked_number}`} sub={`${b.holder_name} · Verified`} />
                ))}
                {adding ? (
                  <BankAccountForm onCancel={() => setAdding(false)}
                    onAdded={(b) => { setAdding(false); setBankId(b.id); loadBanks(); }} />
                ) : (
                  <Button size="sm" variant="secondary" onClick={() => setAdding(true)}><Plus className="w-4 h-4" aria-hidden />Add a bank account</Button>
                )}
              </div>
            )}
            {errors.bank_account_id && <p className="mt-1.5 text-[13px] text-danger-fg" role="alert">{errors.bank_account_id}</p>}
          </fieldset>

          <Field label="Amount" error={errors.amount}
            hint={cfg?.limits ? `Between ${fmtINR(cfg.limits.min, { decimals: 0 })} and ${fmtINR(cfg.limits.max, { decimals: 0 })}. Used today: ${fmtINR(cfg.used.today)} of ${fmtINR(cfg.limits.daily, { decimals: 0 })}.` : undefined}>
            {(p) => <input {...p} inputMode="decimal" className={inputCls(errors.amount)} value={amount}
              onChange={(e) => setAmount(e.target.value.replace(/[^\d.]/g, ""))} placeholder="0.00" />}
          </Field>

          {notice && <Banner tone="error">{notice}</Banner>}
          <Button className="w-full" onClick={doReview} loading={busy} disabled={!cardId || !bankId || !amount || adding}>Review transfer</Button>
        </div>
      )}
    </ModalShell>
  );
}

function Choice({ name, checked, onChange, icon: Icon, title, sub }) {
  return (
    <label className={`flex items-center gap-3 p-3 rounded-2xl border cursor-pointer transition-colors ${checked ? "border-mint-600 bg-accent-soft" : "border-line bg-surface hover:border-line-strong"}`}>
      <input type="radio" name={name} checked={checked} onChange={onChange} className="sr-only" />
      <span className="w-9 h-9 rounded-xl bg-surface-2 flex items-center justify-center shrink-0"><Icon className="w-[18px] h-[18px] text-accent" aria-hidden /></span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-fg truncate tabular">{title}</span>
        {sub && <span className="block text-xs text-muted truncate">{sub}</span>}
      </span>
      {checked && <CheckCircle2 className="w-5 h-5 text-mint-600 shrink-0" aria-hidden />}
    </label>
  );
}

function BankAccountForm({ onAdded, onCancel }) {
  const { api, user } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ holder_name: user?.full_name || "", account_number: "", confirm_account_number: "", ifsc: "" });
  const [errors, setErrors] = useState({});
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: k === "ifsc" ? e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") : k.includes("account") ? e.target.value.replace(/\D/g, "") : e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true); setErrors({}); setNotice("");
    const r = await api("/card-transfers/bank-accounts", { method: "POST", body: f });
    setBusy(false);
    if (r.ok) { toast("success", r.data.message); onAdded(r.data.bank_account); return; }
    setErrors(r.errors); setNotice(Object.keys(r.errors).length ? "" : r.message);
  };

  return (
    <form onSubmit={submit} className="rounded-2xl border border-line p-4 space-y-3" noValidate>
      <p className="text-sm font-semibold text-fg">Add your bank account</p>
      <p className="text-xs text-muted">It must be in your own name. The bank confirms the account and the name on it before it can be used.</p>
      <Field label="Account holder name" error={errors.holder_name}>{(p) => <input {...p} className={inputCls(errors.holder_name)} value={f.holder_name} onChange={set("holder_name")} autoComplete="name" />}</Field>
      <Field label="Account number" error={errors.account_number}>{(p) => <input {...p} inputMode="numeric" className={inputCls(errors.account_number)} value={f.account_number} onChange={set("account_number")} autoComplete="off" />}</Field>
      <Field label="Confirm account number" error={errors.confirm_account_number}>{(p) => <input {...p} inputMode="numeric" className={inputCls(errors.confirm_account_number)} value={f.confirm_account_number} onChange={set("confirm_account_number")} autoComplete="off" onPaste={(e) => e.preventDefault()} />}</Field>
      <Field label="IFSC" error={errors.ifsc}>{(p) => <input {...p} className={inputCls(errors.ifsc)} value={f.ifsc} onChange={set("ifsc")} maxLength={11} placeholder="HDFC0001234" />}</Field>
      {notice && <Banner tone="error">{notice}</Banner>}
      <div className="flex gap-2">
        <Button variant="secondary" size="sm" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button type="submit" size="sm" loading={busy}>Verify & add</Button>
      </div>
    </form>
  );
}

/* ── receipt / return ───────────────────────────────────────────────────── */

/** /dashboard/bill-pay/transfers/:transferId — the server reconciles open transfers with the provider. */
export function TransferReceiptPage() {
  const { transferId } = useParams();
  const { api } = useAuth();
  const [t, setT] = useState(undefined);
  const [error, setError] = useState("");
  const timer = useRef(null);
  useEffect(() => {
    let live = true;
    const load = async (tries = 0) => {
      const r = await api(`/card-transfers/${transferId}`);
      if (!live) return;
      if (!r.ok) { setError(r.message); setT(null); return; }
      setT(r.data.transfer);
      if (OPEN.includes(r.data.transfer.status) && tries < 40) timer.current = setTimeout(() => load(tries + 1), 3000);
    };
    load();
    return () => { live = false; clearTimeout(timer.current); };
  }, [api, transferId]);

  const st = t ? TRANSFER_STATE[t.status] || TRANSFER_STATE.PROCESSING : null;
  const Icon = !t ? Loader2 : t.status === "SUCCESS" ? CheckCircle2 : ["FAILED", "CANCELLED"].includes(t.status) ? XCircle : Clock;
  const message = t && {
    SUCCESS: "The provider confirmed the money was credited to your bank account.",
    PROCESSING: "Your card was charged and the provider is crediting your bank account. This updates automatically — please don't transfer again.",
    CREATED: "Waiting for you to authorise the charge on the provider's secure page.",
    FAILED: t.failure_reason || "The transfer didn't go through. If your card was charged, the provider reverses it.",
    CANCELLED: "This transfer was cancelled before your card was charged.",
  }[t.status];

  return (
    <>
      <PageHeader back={{ to: "/dashboard/bill-pay/other", label: "Other Bills" }} title="Transfer status" />
      <Card className="p-5 sm:p-6 max-w-xl">
        {error ? <Banner tone="error">{error}</Banner> : t === undefined ? <Skeleton className="h-80" /> : (
          <div className="space-y-5">
            <div className="flex flex-col items-center text-center pt-1" aria-live="polite">
              <Icon className={`w-14 h-14 ${t.status === "SUCCESS" ? "text-mint-600" : ["FAILED", "CANCELLED"].includes(t.status) ? "text-danger" : "text-warning"}`} aria-hidden />
              <p className="text-3xl font-extrabold text-fg mt-3 tabular">{fmtINR(t.amount)}</p>
              <Badge tone={st.tone} className="mt-2">{st.label}</Badge>
              <p className="text-sm text-muted mt-3 max-w-sm">{message}</p>
            </div>
            <div className="rounded-2xl border border-line bg-surface-2 p-4">
              <p className="flex items-center gap-2 text-sm font-semibold text-fg mb-1"><ReceiptText className="w-4 h-4" aria-hidden />Transaction details</p>
              <Row k="Transaction ID" v={<span className="font-mono text-xs">{t.transaction_id}</span>} />
              {t.bill.name && <Row k="For bill" v={t.bill.name} />}
              <Row k="From card" v={`${t.card.provider_name || ""} ${t.card.masked_number}`.trim()} />
              <Row k="To bank account" v={`${t.bank_account.bank_name || t.bank_account.ifsc} ${t.bank_account.masked_number}`} />
              <Row k="Amount" v={<span className="tabular">{fmtINR(t.amount)}</span>} />
              <Row k="Fee" v={<span className="tabular">{fmtINR(t.fee)}</span>} />
              <Row k="Charged to card" v={<span className="tabular">{fmtINR(t.total)}</span>} />
              {t.bank_ref && <Row k="Bank reference (UTR)" v={<span className="font-mono text-xs">{t.bank_ref}</span>} />}
              <Row k="Created" v={fmtDateTime(t.created_at)} />
              {t.completed_at && <Row k="Completed" v={fmtDateTime(t.completed_at)} />}
              {t.provider_mode === "test" && <p className="text-xs text-warning-fg pt-1">Sandbox (test mode) — no real money moved.</p>}
            </div>
          </div>
        )}
      </Card>
    </>
  );
}

/** Return URL from the provider's page (?transfer=…). The URL proves nothing: the server checks. */
export function TransferReturnPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const id = params.get("transfer") || "";
  useEffect(() => { if (id) navigate(`/dashboard/bill-pay/transfers/${id}`, { replace: true }); }, [id, navigate]);
  return (
    <>
      <PageHeader title="Transfer status" />
      <Card className="p-5 sm:p-6 max-w-xl">
        {id ? <div className="flex items-center justify-center gap-2 py-12 text-muted text-sm" role="status"><Loader2 className="w-5 h-5 animate-spin text-mint-600" aria-hidden />Checking transfer status…</div>
          : <Banner tone="error">This link has no transfer reference.</Banner>}
      </Card>
    </>
  );
}
