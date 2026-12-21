import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  AlertTriangle, CheckCircle2, ChevronRight, MoreHorizontal, Pencil, ReceiptText, Search,
  Star, Trash2, Wallet, XCircle,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtDateTime, fmtINR, titleCase } from "../../utils/format";
import { loadCashfree } from "../../utils/cashfree";
import { openRazorpay } from "../../utils/razorpay";
import { BILL_STATE, DUE_STATE, dueText, gatewayName } from "../../utils/bills";
import {
  Badge, Banner, Button, Card, ConfirmDialog, EmptyState, Row, Skeleton, inputCls, useToast,
} from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { Segmented } from "./Segmented";
import { BillGroups } from "./BillsHome";
import { categoryHref, useBillCatalogue } from "./billData";
import { FeeLines } from "../../components/FeeLines";
import { ReceiptButton } from "./Transactions";
import { StatusMark } from "../../motion/StatusMark";
import { prefersReduced } from "../../motion/reveal";

const REFUND_LABEL = { REQUESTED: "On its way", PARTIAL: "Partly refunded", REFUNDED: "Refunded" };
const OPEN = ["AWAITING_PAYMENT", "PROCESSING"];

/* ── checkout (Razorpay or Cashfree) ────────────────────────────────────── */

/**
 * Starts a bill payment: POST /bills/payments/session → the gateway's secure pop-up → the server
 * verifies with the gateway and only then pays the biller. The pop-up's own result is never trusted.
 */
export function useBillCheckout({ onFinished } = {}) {
  const { api } = useAuth();
  const [txn, setTxn] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [showStatus, setShowStatus] = useState(false);
  const timer = useRef(null);
  const finished = useRef(false);
  useEffect(() => () => clearTimeout(timer.current), []);

  const poll = useCallback(async (pid, tries = 0) => {
    clearTimeout(timer.current);
    const r = await api(`/bills/payments/${pid}`);
    if (r.ok) setTxn(r.data.payment);
    const open = r.ok && OPEN.includes(r.data.payment.state);
    if (open && tries < 40) timer.current = setTimeout(() => poll(pid, tries + 1), 3000);
    if (r.ok && !open && !finished.current) { finished.current = true; onFinished?.(r.data.payment); }
  }, [api, onFinished]);

  /** Returns an error message when the MPIN was refused (ask again). `onSession` runs once the payment is
   *  created, or failed for another reason: the MPIN dialog can close. `onCancelled`: this payment is over, so the next try
   *  needs a new idempotency key. */
  const start = async (body, { onSession, onCancelled } = {}) => {
    if (busy) return "";
    setBusy(true); setNotice("");
    const r = await api("/bills/payments/session", { method: "POST", body });
    if (r.code === "MPIN_INVALID" || r.code === "MPIN_REQUIRED") { setBusy(false); return r.message; }
    onSession?.();
    if (!r.ok) {
      setBusy(false);
      if (r.code === "PAYMENT_IN_PROGRESS" && r.data.payment_id) { setShowStatus(true); poll(r.data.payment_id); return ""; }
      setNotice(r.message);
      return "";
    }
    const pid = r.data.payment.payment_id;
    const co = r.data.checkout;
    setTxn(r.data.payment);
    const closed = async (message = "Payment cancelled. No money was taken.") => {
      setBusy(false);
      const c = await api(`/bills/payments/${pid}/cancel`, { method: "POST" });
      if (c.ok && c.data.payment.state === "CANCELLED") { setNotice(message); setTxn(null); onCancelled?.(); return; }
      setShowStatus(true); poll(pid);
    };
    const verify = async (signed) => {
      setShowStatus(true); setBusy(false);
      const v = await api("/bills/payments/verify", { method: "POST", body: { order_id: co.order_id, ...signed } });
      if (v.ok) setTxn(v.data.payment);
      poll(pid);
      return "";
    };
    if (co.provider === "RAZORPAY" && co.options) {
      const end = await openRazorpay(co.options);
      if (end?.paid) return verify({ razorpay_payment_id: end.paid.razorpay_payment_id, razorpay_signature: end.paid.razorpay_signature });
      await closed(end ? undefined : "Couldn't load the secure payment window. Check your connection and try again.");
      return "";
    }
    if (!co.payment_session_id) { setBusy(false); setShowStatus(true); poll(pid); return ""; }
    const cashfree = await loadCashfree(co.environment);
    if (!cashfree) { await closed("Couldn't load the secure payment window. Check your connection and try again."); return ""; }
    let result;
    try {
      result = await cashfree.checkout({ paymentSessionId: co.payment_session_id, redirectTarget: "_modal" });
    } catch {
      result = { error: true };
    }
    if (result?.redirect) return "";                             // the return page resumes
    if (result?.paymentDetails) return verify();
    await closed();
    return "";
  };

  return { txn, busy, notice, showStatus, start };
}

/* ── receipt ────────────────────────────────────────────────────────────── */

/** "To": who received the money — the biller, or the payee's bank account / UPI ID (masked). */
function recipientLine(p) {
  const r = p.recipient;
  if (!r) return p.biller_name;
  if (r.type === "BANK") return [r.account_holder || r.name, r.bank_name, r.account_number].filter(Boolean).join(" · ");
  if (r.type === "UPI") return [r.name, r.upi].filter(Boolean).join(" · ");
  return r.name || p.biller_name;
}

export function BillReceipt({ p }) {
  // The outcome is the first thing to see, even if the page was scrolled down to the pay button.
  const top = useRef(null);
  useEffect(() => { top.current?.scrollIntoView({ block: "center", behavior: prefersReduced() ? "auto" : "smooth" }); }, [p.state]);
  const st = BILL_STATE[p.state] || BILL_STATE.PROCESSING;
  // Charged on a card other than the one chosen (or not on a card): the biller isn't paid and it's refunded.
  const wrongCard = !!p.card && p.status === "SUCCESS" && p.state === "FAILED"
    && (!String(p.payment_method || "").startsWith("credit_card") || !p.card_used || !p.card.label.endsWith(p.card_used.slice(-4)));
  // A credit card bill paid with credit instead of from a bank account: also refunded.
  const wrongMethod = p.pay_from === "BANK" && p.category === "CREDIT_CARD" && p.status === "SUCCESS" && p.state === "FAILED"
    && !["upi", "net_banking", "debit_card"].includes(p.payment_method);
  const message = {
    PAID: `Paid to ${p.biller_name}. Keep the biller reference for your records.`,
    PROCESSING: p.status === "SUCCESS"
      ? "Your payment is confirmed and the biller is processing it. This updates automatically — please don't pay again."
      : "Waiting for confirmation from the payment provider. This updates automatically — please don't pay again.",
    AWAITING_PAYMENT: `Waiting for you to complete the payment in ${gatewayName(p.provider)}'s window.`,
    CANCELLED: "This payment was cancelled before any money was taken.",
    FAILED: p.status === "FAILED" ? (p.failure_reason || "The payment didn't go through. If money left your account, your bank will refund it.")
      : wrongCard || wrongMethod ? p.fulfilment_message
      : p.refund_status === "REFUNDED" ? "The biller couldn't accept this payment. The full amount has been refunded to your original payment method."
      : p.refund_status === "PARTIAL" ? "Part of this payment has been refunded to your original payment method."
      : p.refund_status === "REQUESTED" ? "The biller couldn't accept this payment, so we've started a full refund to your original payment method (usually 5–7 working days)."
      : "The biller couldn't accept this payment. Our support team will refund you — contact support with the transaction ID.",
  }[p.state];
  return (
    <div className="space-y-5">
      <div ref={top} className="flex flex-col items-center text-center pt-1" aria-live="polite">
        <StatusMark state={{ PAID: "success", FAILED: "failed", CANCELLED: "cancelled" }[p.state] || "pending"} size={p.state === "PAID" ? 96 : 64} />
        <p className="text-3xl font-extrabold text-fg mt-4 tabular">{fmtINR(p.total)}</p>
        <Badge key={p.state} tone={st.tone} className="pill-in mt-2">{st.label}</Badge>
        <p className="text-sm text-muted mt-3 max-w-sm">{message}</p>
      </div>
      <div key={p.state} className="print-lines rounded-2xl border border-line bg-surface-2 p-4">
        <p className="flex items-center gap-2 text-sm font-semibold text-fg mb-1"><ReceiptText className="w-4 h-4" aria-hidden />Transaction details</p>
        <Row k="Transaction ID" v={<span className="font-mono text-xs">{p.transaction_id}</span>} />
        <Row k="Bill" v={`${p.emoji || ""} ${p.category_name}`} />
        {p.recipient?.type === "BANK" || p.recipient?.type === "UPI" ? (
          <>
            {p.recipient.name && <Row k="To" v={p.recipient.name} />}
            {p.recipient.type === "BANK" ? (
              <>
                {p.recipient.account_holder && <Row k="Account holder" v={p.recipient.account_holder} />}
                {p.recipient.bank_name && <Row k="Bank" v={p.recipient.bank_name} />}
                {p.recipient.account_number && <Row k="Account number" v={<span className="tabular">{p.recipient.account_number}</span>} />}
                {p.recipient.ifsc && <Row k="IFSC" v={<span className="font-mono text-xs">{p.recipient.ifsc}</span>} />}
              </>
            ) : <Row k="UPI ID" v={p.recipient.upi} />}
          </>
        ) : (
          <>
            <Row k="Biller" v={p.biller_name} />
            <Row k="Account" v={p.account_label} />
          </>
        )}
        {p.plan_description && <Row k="Plan" v={p.plan_description} />}
        <FeeLines q={p} />
        {p.card && <Row k="Chosen card" v={p.card.label} />}
        {p.payment_method && <Row k="Paid with" v={`${titleCase(p.payment_method)}${p.card_used ? ` ${p.card_used}` : ""}`} />}
        {p.state === "FAILED" && p.status === "SUCCESS" && !wrongCard && !wrongMethod && p.fulfilment_message && <Row k="Biller's reason" v={p.fulfilment_message} />}
        {p.provider_payment_id && <Row k={`${gatewayName(p.provider)} payment ID`} v={<span className="font-mono text-xs">{p.provider_payment_id}</span>} />}
        {p.fulfilment_ref && <Row k="Biller reference" v={<span className="font-mono text-xs">{p.fulfilment_ref}</span>} />}
        {p.refund_status !== "NONE" && <Row k="Refund" v={REFUND_LABEL[p.refund_status] ? `${REFUND_LABEL[p.refund_status]}${p.refund_ref ? ` · ${p.refund_ref}` : ""}` : "Being handled by support"} />}
        <Row k="Created" v={fmtDateTime(p.created_at)} />
        {p.fulfilled_at && <Row k="Paid to biller" v={fmtDateTime(p.fulfilled_at)} />}
        {p.provider_mode === "test" && <p className="text-xs text-warning-fg pt-1">Sandbox (test mode) — no real money moved.</p>}
      </div>
    </div>
  );
}

/** /dashboard/bill-pay/payments/:paymentId */
export function BillPaymentPage() {
  const { paymentId } = useParams();
  const { api } = useAuth();
  const [p, setP] = useState(undefined);
  const [error, setError] = useState("");
  const timer = useRef(null);
  useEffect(() => {
    let live = true;
    const load = async (tries = 0) => {
      const r = await api(`/bills/payments/${paymentId}`);
      if (!live) return;
      if (!r.ok) { setError(r.message); setP(null); return; }
      setP(r.data.payment);
      if (OPEN.includes(r.data.payment.state) && tries < 40) timer.current = setTimeout(() => load(tries + 1), 3000);
    };
    load();
    return () => { live = false; clearTimeout(timer.current); };
  }, [api, paymentId]);
  return (
    <>
      <PageHeader back={{ to: "/dashboard/bill-pay?tab=paid", label: "Bills & Payments" }} title="Payment receipt" />
      <Card className="p-5 sm:p-6 max-w-xl">
        {error ? <Banner tone="error">{error}</Banner> : p === undefined ? <Skeleton className="h-80" /> : <BillReceipt p={p} />}
        {p && (
          <div className="mt-6 flex flex-wrap gap-2">
            <Link to={categoryHref(p.category, p.saved_biller_id ? `?saved=${p.saved_biller_id}` : "")}
              className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] bg-mint-600 text-on-primary text-sm font-semibold hover:bg-mint-500">
              {p.state === "PAID" ? "Pay again" : "Try again"}
            </Link>
            <Link to="/dashboard/bill-pay" className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] border border-line-strong text-fg text-sm font-semibold hover:bg-surface-2">All bills</Link>
            {p.state !== "CANCELLED" && !OPEN.includes(p.state) && <ReceiptButton id={`bill-${p.payment_id}`} name={p.transaction_id} />}
            {p.state !== "PAID" && (
              <Link to={`/dashboard/help?new=1&ref=${encodeURIComponent(p.transaction_id)}`}
                className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] text-accent text-sm font-semibold hover:bg-surface-2">Get help</Link>
            )}
          </div>
        )}
      </Card>
    </>
  );
}

/** Cashfree return_url for bill payments (?order_id=…). The URL proves nothing: the server verifies. */
export function BillReturnPage() {
  const { api } = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const orderId = params.get("order_id") || "";
  const [error, setError] = useState(orderId ? "" : "This link has no payment reference.");
  useEffect(() => {
    if (!orderId) return;
    api("/bills/payments/verify", { method: "POST", body: { order_id: orderId } }).then((r) => {
      if (r.ok) navigate(`/dashboard/bill-pay/payments/${r.data.payment.payment_id}`, { replace: true });
      else setError(r.message || "We couldn't find this payment.");
    });
  }, [api, orderId, navigate]);
  return (
    <>
      <PageHeader title="Payment status" text="We confirm every payment directly with the payment gateway." />
      <Card className="p-5 sm:p-6 max-w-xl">
        {error ? <Banner tone="error">{error}</Banner> : (
          <div className="flex items-center justify-center gap-2.5 py-12 text-muted text-sm" role="status">
            <span className="ring-spin" aria-hidden />Checking payment status…
          </div>
        )}
      </Card>
    </>
  );
}

/* ── Bills & Payments dashboard ─────────────────────────────────────────── */

function SavedRow({ s, onChanged }) {
  const { api } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [menu, setMenu] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const st = s.due_state ? DUE_STATE[s.due_state] : null;
  const call = async (path, opts, after) => {
    setBusy(true);
    const r = await api(path, opts);
    setBusy(false); setMenu(false); setConfirm(false);
    if (r.ok) { if (after) toast("success", after(r)); onChanged(); } else toast("error", r.message);
  };
  return (
    <li className="flex flex-wrap sm:flex-nowrap items-center gap-3 py-3.5">
      <span aria-hidden className="w-11 h-11 rounded-2xl bg-surface-2 flex items-center justify-center text-[22px] shrink-0">{s.emoji}</span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5 text-sm font-bold text-fg">
          <span className="truncate">{s.nickname || s.biller_name}</span>
          {s.is_favourite && <Star className="w-3.5 h-3.5 fill-gold-300 text-gold-300 shrink-0" aria-label="Favourite" />}
        </span>
        <span className="block text-xs text-muted truncate">
          {s.category_name} · {s.nickname && !s.payee ? `${s.biller_name} · ` : ""}{s.account_label}
          {s.next_due_date ? ` · ${fmtDate(s.next_due_date)}` : ""}{s.amount ? ` · ${fmtINR(s.amount)}` : ""}
        </span>
      </span>
      <span className="flex items-center gap-2 ml-auto">
        {st && <Badge tone={st.tone}>{s.due_state === "UPCOMING" ? dueText(s.next_due_date) : st.label}</Badge>}
        <Button size="sm" onClick={() => navigate(categoryHref(s.category, `?saved=${s.id}`))}>Pay</Button>
        <span className="relative">
          <Button size="sm" variant="ghost" aria-label={`More actions for ${s.nickname || s.biller_name}`} aria-expanded={menu}
            onClick={() => setMenu((m) => !m)} disabled={busy}><MoreHorizontal className="w-4 h-4" aria-hidden /></Button>
          {menu && (
            <span role="menu" className="absolute right-0 top-10 z-20 w-52 rounded-2xl border border-line bg-surface shadow-[var(--shadow-pop)] p-1.5 flex flex-col">
              {[
                [Star, s.is_favourite ? "Remove favourite" : "Mark as favourite",
                  () => call(`/bills/saved/${s.id}`, { method: "PATCH", body: { is_favourite: !s.is_favourite } })],
                [Pencil, "Edit details", () => navigate(categoryHref(s.category, `?saved=${s.id}&edit=1`))],
                ...(s.next_due_date ? [[CheckCircle2, "Paid elsewhere", () => call(`/bills/saved/${s.id}/paid-elsewhere`, { method: "POST" }, (r) => r.data.message)]] : []),
                [Trash2, "Delete", () => { setMenu(false); setConfirm(true); }],
              ].map(([Icon, label, fn]) => (
                <button key={label} type="button" role="menuitem" onClick={fn}
                  className={`flex items-center gap-2.5 px-3 py-2 rounded-xl text-sm text-left hover:bg-surface-2 ${label === "Delete" ? "text-danger-fg" : "text-fg"}`}>
                  <Icon className="w-4 h-4" aria-hidden />{label}
                </button>
              ))}
            </span>
          )}
        </span>
      </span>
      {confirm && (
        <ConfirmDialog danger title="Delete this biller?" confirmLabel="Delete" busy={busy} onClose={() => setConfirm(false)}
          onConfirm={() => call(`/bills/saved/${s.id}`, { method: "DELETE" }, () => "Biller deleted.")}
          message={`${s.nickname || s.biller_name} (${s.account_label}) will be removed with its reminders. Past payments stay in your history.`} />
      )}
    </li>
  );
}

function PaymentRow({ p }) {
  const st = BILL_STATE[p.state] || BILL_STATE.PROCESSING;
  return (
    <li>
      <Link to={`/dashboard/bill-pay/payments/${p.payment_id}`} className="flex items-center gap-3 py-3.5 group">
        <span aria-hidden className="w-11 h-11 rounded-2xl bg-surface-2 flex items-center justify-center text-[22px] shrink-0">{p.emoji}</span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-bold text-fg truncate group-hover:text-accent">{fmtINR(p.total)} · {recipientLine(p)}</span>
          <span className="block text-xs text-muted truncate">{p.category_name} · {p.account_label}{p.card ? ` · ${p.card.label}` : ""} · {fmtDateTime(p.created_at)}</span>
          <span className="block text-xs text-subtle font-mono truncate">{p.transaction_id}{p.state === "FAILED" && (p.failure_reason || p.fulfilment_message) ? ` · ${p.failure_reason || p.fulfilment_message}` : ""}</span>
        </span>
        <Badge tone={st.tone}>{st.label}</Badge>
        <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
      </Link>
    </li>
  );
}

/** /dashboard/bill-pay — categories, saved billers and payments with tabs, search and filters. */
export function BillPayPage() {
  const { api } = useAuth();
  const { version } = useApp();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "all";
  const setTab = (t) => setParams(t === "all" ? {} : { tab: t }, { replace: true });
  const { data, categories, error: catError, retry } = useBillCatalogue();
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("");
  const [ov, setOv] = useState(null);
  const [saved, setSaved] = useState(null);
  const [pays, setPays] = useState(null);
  const [error, setError] = useState("");
  const [n, setN] = useState(0);
  const refresh = () => setN((x) => x + 1);

  useEffect(() => {
    api("/bills/overview").then((r) => (r.ok ? setOv(r.data) : setError(r.message)));
  }, [api, version, n]);

  useEffect(() => {
    let live = true;
    const qs = new URLSearchParams({ ...(q.trim() && { q: q.trim() }), ...(cat && { category: cat }) }).toString();
    const t = setTimeout(async () => {
      if (tab === "paid" || tab === "failed") {
        setPays(null);
        const r = await api(`/bills/payments?state=${tab.toUpperCase()}&per_page=50${qs ? `&${qs}` : ""}`);
        if (live) { if (r.ok) setPays(r.data.payments); else setError(r.message); }
      } else {
        const r = await api(`/bills/saved${qs ? `?${qs}` : ""}`);
        if (live) { if (r.ok) setSaved(r.data.billers); else setError(r.message); }
      }
    }, 200);
    return () => { live = false; clearTimeout(t); };
  }, [api, tab, q, cat, version, n]);

  const counts = ov?.counts || {};
  const notLive = categories.filter((c) => !c.live);
  const shownSaved = saved && (tab === "upcoming" ? saved.filter((s) => ["DUE_SOON", "UPCOMING"].includes(s.due_state))
    : tab === "pending" ? saved.filter((s) => ["OVERDUE", "DUE_TODAY"].includes(s.due_state)) : saved);

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Bills & Payments"
        text="Recharges, utilities, rent, fees and subscriptions — saved billers, due dates and receipts in one place." />

      {data && notLive.length > 0 && (
        <div className="mb-6">
          <Banner tone="warn" icon={AlertTriangle} title={notLive.length === categories.length ? "Live bill payment isn't switched on yet" : "Some bills can't be paid yet"}>
            {notLive[0].reason} Payments stay disabled until then, so no money is ever taken for a bill Kredo can't pay.
          </Banner>
        </div>
      )}

      {catError ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={retry}>Retry</Button>}>{catError}</Banner>
        : !data ? <Skeleton className="h-64 mb-8" /> : (
          <div className="mb-10"><BillGroups groups={data.groups} onPick={(c) => navigate(categoryHref(c.code))} /></div>
        )}

      <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
        <Segmented id="billpay" label="Bills" value={tab} onChange={setTab} tabs={[
          { key: "all", label: "All bills", count: counts.saved },
          { key: "upcoming", label: "Upcoming", count: counts.upcoming },
          { key: "pending", label: "Pending", count: ov ? counts.pending + counts.processing : undefined },
          { key: "paid", label: "Paid", count: counts.paid },
          { key: "failed", label: "Failed", count: counts.failed },
        ]} />
        <div className="flex gap-2 w-full sm:w-auto">
          <label className="relative flex-1 sm:w-56">
            <span className="sr-only">Search bills</span>
            <Search className="w-4 h-4 text-subtle absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden />
            <input className={`${inputCls()} !h-10 pl-10 text-sm`} placeholder="Search bills" value={q} onChange={(e) => setQ(e.target.value)} />
          </label>
          <select aria-label="Filter by bill type" className={`${inputCls()} !h-10 !w-40 text-sm`} value={cat} onChange={(e) => setCat(e.target.value)}>
            <option value="">All types</option>
            {categories.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
          </select>
        </div>
      </div>

      {error && <div className="mb-4"><Banner tone="error" action={<Button size="sm" variant="secondary" onClick={() => { setError(""); refresh(); }}>Retry</Button>}>{error}</Banner></div>}

      <Card className="p-4 sm:p-6">
        {tab === "paid" || tab === "failed" ? (
          pays === null ? <div className="space-y-2.5">{[0, 1].map((i) => <Skeleton key={i} className="h-16" />)}</div>
            : pays.length === 0 ? <EmptyState icon={tab === "paid" ? Wallet : XCircle} title={tab === "paid" ? "No paid bills yet" : "No failed payments"}
              text={tab === "paid" ? "Bills you pay through Kredo appear here with their receipts." : "Payments that didn't go through appear here."} />
            : <ul className="divide-y divide-line">{pays.map((p) => <PaymentRow key={p.payment_id} p={p} />)}</ul>
        ) : (
          <>
            {tab === "pending" && ov?.processing.length > 0 && (
              <ul className="divide-y divide-line mb-2">{ov.processing.map((p) => <PaymentRow key={p.payment_id} p={p} />)}</ul>
            )}
            {shownSaved === null ? <div className="space-y-2.5">{[0, 1].map((i) => <Skeleton key={i} className="h-16" />)}</div>
              : shownSaved.length === 0 && !(tab === "pending" && ov?.processing.length) ? (
                <EmptyState icon={ReceiptText}
                  title={tab === "all" ? (q || cat ? "No bills match" : "No saved billers yet") : tab === "upcoming" ? "No upcoming bills" : "Nothing pending"}
                  text={tab === "all" ? "Choose a bill type above, enter your details and save it — Kredo reminds you before it's due."
                    : tab === "upcoming" ? "Saved bills with a due date in the future appear here." : "No overdue bills and no payments in progress."} />
              ) : <ul className="divide-y divide-line">{shownSaved.map((s) => <SavedRow key={s.id} s={s} onChanged={refresh} />)}</ul>}
          </>
        )}
      </Card>
    </>
  );
}
