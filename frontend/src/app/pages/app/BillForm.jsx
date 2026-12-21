import { useEffect, useMemo, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { motion } from "motion/react";
import { AlertTriangle, ArrowLeft, Info, Landmark, Lock, Pencil, RefreshCw, Save, Search } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { newIdempotencyKey } from "../../utils/validation";
import { preloadCashfree } from "../../utils/cashfree";
import { loadRazorpay } from "../../utils/razorpay";
import { cardBillerCode, detailsFrom, validateBillAmount, validateForm } from "../../utils/bills";
import { BankLogo } from "../../components/BankLogo";
import { SlideToPay } from "../../components/SlideToPay";
import { MpinDialog } from "../../components/MpinDialog";
import { Badge, Banner, Button, Card, Field, Row, Skeleton, inputCls, useToast } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { BillReceipt, useBillCheckout } from "./BillPay";
import { categoryHref, useBillCatalogue } from "./billData";
import { CategoryTransferPanel } from "./OtherBills";
import { FeeLines, SavingsBox } from "../../components/FeeLines";

const FREQ = [["", "Doesn't repeat"], ["MONTHLY", "Every month"], ["QUARTERLY", "Every 3 months"], ["HALF_YEARLY", "Every 6 months"], ["YEARLY", "Every year"]];
const UPPER = ["vehicle", "ifsc", "pan", "ref", "account"];
// Typed twice so a mistyped account number is caught before money is sent. Never sent or stored.
const CONFIRM_FIELD = { key: "payee_account_confirm", label: "Re-enter account number", type: "bank_account", required: true };
const MONTHLY_BILLS = ["MOBILE_POSTPAID", "BROADBAND", "CABLE_TV", "ELECTRICITY", "CREDIT_CARD", "LOAN_REPAYMENT"];

/* ── one form field ─────────────────────────────────────────────────────── */

function FormField({ f, value, error, onChange, billers, states, biller, values }) {
  const label = f.type === "account" && biller?.account_label ? biller.account_label : f.label;
  const hint = f.type === "account" ? biller?.account_hint || f.hint : f.hint;
  return (
    <Field label={label} error={error} hint={hint} optional={!f.required && !f.required_if && !f.required_over}>
      {(p) => {
        if (f.type === "biller") {
          const list = f.key === "biller" && values.state !== undefined && states?.length ? billers.filter((b) => b.state === values.state) : billers;
          return (
            <select {...p} className={inputCls(error)} value={value || ""} onChange={(e) => onChange(e.target.value)}
              disabled={states?.length > 0 && !values.state}>
              <option value="">{states?.length && !values.state ? "Choose your state first" : `Select ${f.label.toLowerCase()}`}</option>
              {list.map((b) => <option key={b.code} value={b.code}>{b.name}</option>)}
            </select>
          );
        }
        if (f.type === "state") {
          return (
            <select {...p} className={inputCls(error)} value={value || ""} onChange={(e) => onChange(e.target.value)}>
              <option value="">Select state</option>
              {(states || []).map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          );
        }
        if (f.type === "select") {
          if (f.key === "payee_type") {
            return (
              <div role="radiogroup" aria-label={f.label} className="grid grid-cols-2 gap-2">
                {f.options.map(([v, l]) => (
                  <button key={v} type="button" role="radio" aria-checked={value === v} onClick={() => onChange(v)}
                    className={`h-12 rounded-[var(--radius-control)] border text-sm font-semibold transition-colors ${value === v ? "border-mint-600 bg-accent-soft text-fg" : "border-line-strong text-muted hover:text-fg"}`}>{l}</button>
                ))}
              </div>
            );
          }
          return (
            <select {...p} className={inputCls(error)} value={value || ""} onChange={(e) => onChange(e.target.value)}>
              <option value="">Select</option>
              {f.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          );
        }
        if (f.type === "day") {
          return (
            <select {...p} className={inputCls(error)} value={value || ""} onChange={(e) => onChange(e.target.value)}>
              <option value="">Select day</option>
              {Array.from({ length: 28 }, (_, i) => i + 1).map((d) => <option key={d} value={d}>{d}</option>)}
            </select>
          );
        }
        if (f.type === "date") return <input {...p} type="date" className={inputCls(error)} value={value || ""} onChange={(e) => onChange(e.target.value)} />;
        const numeric = ["mobile", "bank_account", "digits4"].includes(f.type);
        return (
          <input {...p} className={`${inputCls(error)} ${UPPER.includes(f.type) ? "uppercase" : ""} ${numeric ? "tabular" : ""}`}
            type={f.type === "email" ? "email" : "text"} inputMode={numeric ? "numeric" : f.type === "email" ? "email" : undefined}
            maxLength={f.type === "digits4" ? 4 : f.type === "mobile" ? 14 : f.max_len || 60} autoComplete="off"
            placeholder={f.placeholder || ""} value={value || ""} onChange={(e) => onChange(e.target.value)} />
        );
      }}
    </Field>
  );
}

/* ── category-specific helpers ──────────────────────────────────────────── */

/** Credit Card Bill: pick one of the user's linked cards. */
function LinkedCardPicker({ onPick, selected }) {
  const { api } = useAuth();
  const [cards, setCards] = useState(null);
  useEffect(() => { api("/cards").then((r) => setCards(r.ok ? r.data.cards : [])); }, [api]);
  if (!cards?.length) return null;
  return (
    <div>
      <p className="text-sm font-medium text-fg mb-2">Your cards</p>
      <div className="flex flex-wrap gap-2">
        {cards.map((c) => (
          <button key={c.card_id} type="button" onClick={() => onPick(c)} aria-pressed={selected === c.last4}
            className={`flex items-center gap-2.5 pl-2 pr-3.5 h-12 rounded-[var(--radius-control)] border text-sm transition-colors ${selected === c.last4 ? "border-mint-600 bg-accent-soft" : "border-line-strong hover:border-mint-600/50"}`}>
            <BankLogo provider={c.provider} size="sm" />
            <span className="font-semibold text-fg">{c.provider.short_name}</span><span className="tabular text-muted">{c.masked_number}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** "Pay with": a bank account (UPI, net banking, debit card) or one of the customer's own linked credit cards.
 *  value is "BANK" or a card_id. A credit card bill can only be paid from a bank account. */
function PayWith({ value, onChange, error, bankOnly }) {
  const { api } = useAuth();
  const [cards, setCards] = useState(bankOnly ? [] : null);
  useEffect(() => {
    if (bankOnly) { onChange("BANK"); return; }
    api("/cards").then((r) => {
      const list = r.ok ? r.data.cards : [];
      setCards(list);
      if (!list.length && !value) onChange("BANK");
    });
  }, [api, bankOnly]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (cards === null) return <Skeleton className="h-[74px]" />;
  const cls = (on) => `flex items-center gap-2.5 pl-2 pr-3.5 min-h-12 py-1.5 rounded-[var(--radius-control)] border text-sm text-left transition-colors ${on ? "border-mint-600 bg-accent-soft" : error ? "border-danger" : "border-line-strong hover:border-mint-600/50"}`;
  return (
    <div role="radiogroup" aria-label="Pay with">
      <p className="text-sm font-medium text-fg mb-2">Pay with</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" role="radio" aria-checked={value === "BANK"} onClick={() => onChange("BANK")} className={cls(value === "BANK")}>
          <span className="w-8 h-8 rounded-lg bg-surface-2 flex items-center justify-center shrink-0"><Landmark className="w-4 h-4 text-accent" aria-hidden /></span>
          <span><span className="block font-semibold text-fg">Bank account</span><span className="block text-xs text-muted">UPI, net banking or debit card</span></span>
        </button>
        {cards.map((c) => (
          <button key={c.card_id} type="button" role="radio" aria-checked={value === c.card_id} onClick={() => onChange(c.card_id)} className={cls(value === c.card_id)}>
            <BankLogo provider={c.provider} size="sm" />
            <span className="font-semibold text-fg">{c.provider.short_name}</span><span className="tabular text-muted">{c.masked_number}</span>
          </button>
        ))}
      </div>
      {error ? <p className="text-xs text-danger mt-1.5" role="alert">{error}</p>
        : <p className="text-xs text-muted mt-1.5">{bankOnly ? "A credit card can't be used to pay off a credit card. " : ""}You'll finish in the payment gateway's secure window. Kredo never sees your card number, CVV, UPI PIN or OTP.</p>}
    </div>
  );
}

/* ── the page ───────────────────────────────────────────────────────────── */

/** /dashboard/bill-pay/:category — the category's own form → fetch bill / choose plan / amount →
 *  review → payment gateway → receipt. ?saved=<id> pays (or with &edit=1 edits) a saved biller. */
export function BillCategoryPage() {
  const { category: slug } = useParams();
  const [params] = useSearchParams();
  const savedId = params.get("saved");
  const editing = params.get("edit") === "1";
  const { api, user } = useAuth();
  const { reload } = useApp();
  const navigate = useNavigate();
  const toast = useToast();
  const { data, categories, error: catError } = useBillCatalogue();
  const cat = categories.find((c) => c.code.toLowerCase() === String(slug).toLowerCase());

  const [billers, setBillers] = useState(null);
  const [states, setStates] = useState([]);
  const [values, setValues] = useState({});
  const [errors, setErrors] = useState({});
  const [saved, setSaved] = useState(null);
  const [bill, setBill] = useState(null);                 // { bill, bill_token }
  const [plans, setPlans] = useState(null);
  const [planQ, setPlanQ] = useState("");
  const [plan, setPlan] = useState(null);
  const [amount, setAmount] = useState("");
  const [amountErr, setAmountErr] = useState("");
  const [save, setSave] = useState(false);
  const [nickname, setNickname] = useState("");
  const [remind, setRemind] = useState({ next_due_date: "", frequency: "" });
  const [review, setReview] = useState(null);
  const [confirmAcct, setConfirmAcct] = useState("");      // "Re-enter account number" — checked here, never sent
  const [busy, setBusy] = useState("");
  const [payCard, setPayCard] = useState("");               // "BANK", or the card_id of the linked card that pays
  const [askMpin, setAskMpin] = useState(false);
  const [cardErr, setCardErr] = useState("");
  const [banner, setBanner] = useState("");
  const idem = useRef(null);
  const checkout = useBillCheckout({ onFinished: () => reload() });

  // Billers (+ states for electricity)
  useEffect(() => {
    if (!cat) return;
    api(`/bills/billers?category=${cat.code}`).then((r) => {
      if (!r.ok) { setBanner(r.message); return; }
      setBillers(r.data.billers);
      setStates(r.data.states || []);
    });
  }, [api, cat?.code]);   // eslint-disable-line react-hooks/exhaustive-deps

  // Defaults: the user's own number for mobile; a saved biller's details when paying / editing one.
  useEffect(() => {
    if (!cat) return;
    const init = {};
    // Pre-fill the user's own number only when the profile carries it unmasked.
    const own = String(user?.mobile_number || "").replace(/\D/g, "").slice(-10);
    if (/^[6-9]\d{9}$/.test(own)) {
      if (cat.code === "MOBILE_PREPAID" || cat.code === "MOBILE_POSTPAID") init.mobile = own;
      if (cat.code === "CREDIT_CARD") init.registered_mobile = own;
    }
    // "Pay bill" on the Cards page opens this form for that card.
    if (cat.code === "CREDIT_CARD" && params.get("issuer") && /^\d{4}$/.test(params.get("last4") || "")) {
      init.biller = `CREDIT_CARD:${params.get("issuer")}`;
      init.card_last4 = params.get("last4");
    }
    // Payees (rent, fees, maintenance) are paid to a bank account unless the user picks UPI; their details
    // are offered to be saved (encrypted on the server) so the next transfer is one tap.
    if (cat.payee) { init.payee_type = "BANK"; setSave(true); }
    if (!savedId) { setValues(init); setConfirmAcct(""); return; }
    api(`/bills/saved/${savedId}`).then((r) => {
      if (!r.ok) { setBanner(r.message); return; }
      const s = r.data.biller;
      setSaved(s);
      setValues({ ...init, ...s.details, ...(s.biller ? { biller: s.biller } : {}) });
      setConfirmAcct(s.details?.payee_account || "");
      setNickname(s.nickname || "");
      setRemind({ next_due_date: s.next_due_date || "", frequency: s.frequency || "" });
      if (s.amount) setAmount(Number(s.amount).toFixed(2));
    });
  }, [api, cat?.code, savedId, user]);   // eslint-disable-line react-hooks/exhaustive-deps

  const biller = useMemo(() => billers?.find((b) => b.code === values.biller) || (billers?.length === 1 ? billers[0] : null), [billers, values.biller]);
  const hasBillerField = cat?.fields.some((f) => f.type === "biller");

  if (catError) return <><PageHeader back={{ to: "/dashboard/bill-pay", label: "Bills & Payments" }} title="Bills" /><Banner tone="error">{catError}</Banner></>;
  if (data && !cat) return <Navigate to="/dashboard/bill-pay" replace />;
  if (!cat) return <><PageHeader back={{ to: "/dashboard/bill-pay", label: "Bills & Payments" }} title="Bills" /><Skeleton className="h-96" /></>;

  const set = (k) => (v) => {
    setValues((x) => {
      const next = { ...x, [k]: v };
      if (k === "state") next.biller = "";
      return next;
    });
    setErrors((e) => ({ ...e, [k]: "", ...(k === "state" ? { biller: "" } : {}) }));
    setBill(null); setPlans(null); setPlan(null); setReview(null); setBanner("");
  };
  const fullValues = () => ({ ...values, ...(hasBillerField ? {} : { biller: biller?.code }) });
  const base = () => ({ category: cat.code, biller: fullValues().biller, details: detailsFrom(cat, values) });
  const needsConfirm = cat.fields.some((f) => f.key === "payee_account") && fullValues().payee_type === "BANK";
  const checkForm = () => {
    const e = validateForm(cat, fullValues(), { biller, amount });
    const acct = String(values.payee_account || "").replace(/\s/g, "");
    if (needsConfirm && acct && !e.payee_account && confirmAcct.replace(/\s/g, "") !== acct) {
      e.payee_account_confirm = confirmAcct ? "The account numbers don't match." : "Re-enter the account number.";
    }
    setErrors(e);
    return !Object.keys(e).length;
  };
  const serverErrors = (r) => {
    if (r.code === "VALIDATION_ERROR") {
      const { amount: a, card_id: c, ...rest } = r.errors || {};
      setErrors(rest); if (a) setAmountErr(a); if (c) setCardErr(c);
      if (!Object.keys(rest).length && !a && !c) setBanner(r.message);
    } else setBanner(r.message);
  };

  const fetchBill = async () => {
    if (!checkForm()) return;
    setBusy("fetch"); setBanner("");
    const r = await api("/bills/fetch", { method: "POST", body: base() });
    setBusy("");
    if (!r.ok) { serverErrors(r); return; }
    setBill(r.data);
    // The biller's due date becomes the reminder (monthly for bills that recur monthly) unless one is set.
    if (r.data.bill.due_date) {
      setRemind((x) => (x.next_due_date ? x : { next_due_date: r.data.bill.due_date, frequency: x.frequency || (MONTHLY_BILLS.includes(cat.code) ? "MONTHLY" : "") }));
    }
    setAmount(cat.amount_entered ? "" : Number(r.data.bill.amount).toFixed(2));
    setAmountErr("");
  };
  const loadPlans = async () => {
    if (!checkForm()) return;
    setBusy("plans"); setBanner("");
    const r = await api("/bills/plans", { method: "POST", body: base() });
    setBusy("");
    if (!r.ok) { serverErrors(r); return; }
    setPlans(r.data.plans);
  };
  const goReview = async () => {
    if (!checkForm()) return;
    const e = validateBillAmount(amount, cat, bill?.bill);
    setAmountErr(e);
    if (!payCard) setCardErr("Choose how to pay.");
    if (e || !payCard) return;
    setBusy("review"); setBanner("");
    const body = { ...base(), amount: String(amount).replace(/,/g, ""), bill_token: bill?.bill_token, plan_id: plan?.plan_id,
      ...(payCard === "BANK" ? { pay_from: "BANK" } : { pay_from: "CARD", card_id: payCard }) };
    const r = await api("/bills/payments/review", { method: "POST", body });
    setBusy("");
    if (!r.ok) { serverErrors(r); return; }
    idem.current = newIdempotencyKey();
    if (r.data.gateway === "Razorpay") loadRazorpay(); else preloadCashfree();        // warm it up during the review
    setReview({ ...r.data, body });
  };
  /** Coupon / points changed on the review step: the server prices it again. Resolves to an error message or "". */
  const reprice = async ({ offer_code, use_points }) => {
    const body = { ...review.body, offer_code: offer_code || undefined, use_points: use_points || undefined };
    setBusy("reprice");
    const r = await api("/bills/payments/review", { method: "POST", body });
    setBusy("");
    if (!r.ok) return r.errors.offer_code || r.message;
    idem.current = newIdempotencyKey();               // a different price is a different payment
    setReview({ ...r.data, body });
    return "";
  };
  const pay = (mpin) => checkout.start({
    ...review.body, mpin, idempotency_key: idem.current,
    ...(saved ? { saved_biller_id: saved.id } : save ? { save: true, nickname: nickname.trim() || undefined } : {}),
  }, { onSession: () => setAskMpin(false), onCancelled: () => { idem.current = newIdempotencyKey(); } });
  const saveBiller = async () => {
    if (!checkForm()) return;
    setBusy("save"); setBanner("");
    const extra = cat.recurring ? {} : { next_due_date: remind.next_due_date || null, frequency: remind.frequency || null };
    const body = { ...base(), nickname: nickname.trim(), ...extra, ...(amount && cat.recurring ? { amount: String(amount).replace(/,/g, "") } : {}) };
    const r = saved ? await api(`/bills/saved/${saved.id}`, { method: "PATCH", body })
      : await api("/bills/saved", { method: "POST", body });
    setBusy("");
    if (!r.ok) { serverErrors(r); return; }
    toast("success", r.data.message);
    reload();
    if (editing || !saved) navigate("/dashboard/bill-pay", { replace: !!editing });
  };

  // ── after Confirm & pay ──
  if (checkout.showStatus) {
    return (
      <>
        <PageHeader back={{ to: "/dashboard/bill-pay", label: "Bills & Payments" }} title={`${cat.emoji} ${cat.name}`} />
        <Card className="p-5 sm:p-6 max-w-xl">
          {checkout.txn ? <BillReceipt p={checkout.txn} /> : <Skeleton className="h-80" />}
          <div className="mt-6 flex flex-wrap gap-2">
            <Link to="/dashboard/bill-pay" className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] bg-mint-600 text-on-primary text-sm font-semibold hover:bg-mint-500">Done</Link>
            {checkout.txn && <Link to={`/dashboard/bill-pay/payments/${checkout.txn.payment_id}`} className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] border border-line-strong text-fg text-sm font-semibold hover:bg-surface-2">View receipt</Link>}
          </div>
        </Card>
      </>
    );
  }

  const visible = cat.fields.filter((f) => !f.required_if || fullValues()[f.required_if[0]] === f.required_if[1])
    .flatMap((f) => (f.key === "payee_account" ? [f, CONFIRM_FIELD] : [f]));
  // "Continue" with saved details: show them as a summary and ask only for the amount. Any problem with the
  // saved details (an error from the server) opens the full form again.
  const compact = !!saved && !editing && !Object.values(errors).some(Boolean);
  const isTransfer = !!cat.payee;
  const shownPlans = plans?.filter((p) => !planQ || `${p.amount} ${p.description} ${p.validity}`.toLowerCase().includes(planQ.toLowerCase()));
  const canAmount = cat.flow === "AMOUNT" || cat.flow === "PLANS" || (cat.flow === "FETCH" && bill);

  return (
    <>
      <PageHeader back={{ to: "/dashboard/bill-pay", label: "Bills & Payments" }} title={`${cat.emoji} ${cat.name}`}
        text={editing ? "Edit the saved details." : saved ? `${saved.nickname || saved.biller_name} · ${saved.account_label}` : undefined} />

      {!cat.live && (
        <div className="mb-5"><Banner tone="warn" icon={AlertTriangle} title="Live payment unavailable">{cat.reason}</Banner></div>
      )}

      <div className={`grid grid-cols-1 gap-6 items-start ${compact ? "max-w-2xl" : "lg:grid-cols-[minmax(0,1fr)_360px]"}`}>
        <Card className="p-5 sm:p-6">
          {banner && <div className="mb-4"><Banner tone="error">{banner}</Banner></div>}
          {review ? (
            <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-5">
              <h2 className="text-lg font-bold text-fg">{isTransfer ? "Review transfer" : "Review payment"}</h2>
              <div className="rounded-2xl border border-mint-600/30 bg-accent-soft p-4">
                <Row k={isTransfer ? "For" : "Bill"} v={`${cat.emoji} ${review.category_name}`} />
                {!isTransfer && <Row k="Biller" v={review.biller_name} />}
                <Row k={isTransfer ? (["SCHOOL_FEES", "COLLEGE_FEES", "EDUCATION", "EXAM_FEES"].includes(cat.code) ? "Student" : cat.code === "RENT" || cat.code === "MAINTENANCE" ? "Property" : "Details") : "Account"} v={review.account_label} />
                {isTransfer && (fullValues().payee_type === "UPI" ? (
                  <Row k="Paid to (UPI)" v={values.payee_upi} />
                ) : (
                  <>
                    <Row k="Account holder" v={values.payee_name} />
                    {values.payee_bank && <Row k="Bank" v={values.payee_bank} />}
                    <Row k="Account number" v={<span className="tabular">••••{String(values.payee_account || "").slice(-4)}</span>} />
                    <Row k="IFSC" v={<span className="font-mono text-xs">{String(values.payee_ifsc || "").toUpperCase()}</span>} />
                  </>
                ))}
                {plan && <Row k="Plan" v={`${plan.validity ? `${plan.validity} · ` : ""}${plan.description}`} />}
                {review.due_date && <Row k="Due date" v={fmtDate(review.due_date)} />}
                <FeeLines q={review} />
                <Row k="Pay with" v={review.pay_label} />
                <Row k="Via" v={`${review.gateway} secure checkout${review.mode === "test" ? " (sandbox)" : ""}`} />
              </div>
              <SavingsBox rewards={review.rewards} onChange={reprice} busy={busy === "reprice" || checkout.busy} />
              {!saved && (
                <label className="flex items-start gap-3 text-sm text-fg cursor-pointer">
                  <input type="checkbox" className="mt-1 w-4 h-4 accent-[var(--le-accent)]" checked={save} onChange={(e) => setSave(e.target.checked)} />
                  <span>{isTransfer ? "Save these details securely for next time" : "Save this biller for next time"}{save && (
                    <input className={`${inputCls()} !h-10 mt-2 text-sm`} placeholder="Nickname (optional)" maxLength={60} value={nickname} onChange={(e) => setNickname(e.target.value)} />
                  )}</span>
                </label>
              )}
              {checkout.notice && <Banner tone="error">{checkout.notice}</Banner>}
              {!review.live && <Banner tone="warn">{review.reason}</Banner>}
              <p className="text-xs text-muted leading-relaxed">
                {review.gateway}'s secure window opens next. Your payment details are entered there, never in Kredo.
                {review.card ? ` Pay with your ${review.card.label} there; if another card or method is used, ${isTransfer ? "the money isn't sent" : "the bill isn't paid"} and the full amount is refunded. `
                  : cat.code === "CREDIT_CARD" ? " Pay by UPI, net banking or debit card; a payment made on credit is refunded in full. " : " "}
                {isTransfer
                  ? `The transfer is marked done only after ${review.gateway} confirms the payment and the payout partner confirms the money reached this account.`
                  : `Your bill is marked paid only after ${review.gateway} confirms the payment and the biller accepts it.`}
              </p>
              <SlideToPay label={`Slide to ${isTransfer ? "transfer" : "pay"} ${fmtINR(review.total)}`} onConfirm={() => setAskMpin(true)}
                loading={checkout.busy} disabled={!review.live || busy === "reprice"} />
              <Button variant="ghost" className="w-full" onClick={() => setReview(null)} disabled={checkout.busy}><ArrowLeft className="w-4 h-4" aria-hidden />Edit</Button>
            </motion.div>
          ) : (
            <form noValidate onSubmit={(e) => { e.preventDefault(); if (canAmount) goReview(); else if (cat.flow === "FETCH") fetchBill(); }} className="space-y-4">
              {cat.code === "CREDIT_CARD" && !compact && (
                <LinkedCardPicker selected={values.card_last4}
                  onPick={(c) => {
                    setValues((x) => ({ ...x, biller: cardBillerCode(c), card_last4: c.last4 }));
                    setErrors({}); setBill(null); setReview(null); setBanner("");
                  }} />
              )}
              {compact ? (
                <div className="rounded-2xl border border-line bg-surface-2/60 p-4">
                  <div className="flex items-start gap-3">
                    <span aria-hidden className="w-11 h-11 rounded-xl bg-surface flex items-center justify-center text-2xl shrink-0 shadow-[var(--shadow-card)]">{cat.emoji}</span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-xs font-semibold uppercase tracking-wider text-muted">{isTransfer ? "Paying to" : "Saved details"}</span>
                      <span className="block text-base font-bold text-fg truncate">{saved.nickname || saved.biller_name}</span>
                      <span className="block text-sm text-muted truncate">{saved.account_label}{values.payee_ifsc ? ` · ${values.payee_ifsc}` : ""}</span>
                    </span>
                    <Button size="sm" variant="secondary" onClick={() => navigate(categoryHref(cat.code, `?saved=${saved.id}&edit=1`))}>
                      <Pencil className="w-3.5 h-3.5" aria-hidden />Edit details
                    </Button>
                  </div>
                  <p className="flex items-center gap-1.5 text-xs text-muted mt-3"><Lock className="w-3 h-3" aria-hidden />Saved securely — encrypted, account number masked. Kredo never stores your card number, CVV, PIN or OTP.</p>
                </div>
              ) : (
              <div className="grid sm:grid-cols-2 gap-4">
                {visible.filter((f) => f.type !== "biller" || hasBillerField).map((f) => (
                  <div key={f.key} className={["text", "account", "biller"].includes(f.type) && f.key !== "academic_term" && f.key !== "institution_name" ? "sm:col-span-2" : ""}>
                    {f.type === "biller" && !billers ? <Skeleton className="h-[74px]" /> : f === CONFIRM_FIELD ? (
                      <FormField f={f} value={confirmAcct} error={errors.payee_account_confirm} values={values}
                        onChange={(v) => { setConfirmAcct(v.replace(/[^\d]/g, "")); setErrors((x) => ({ ...x, payee_account_confirm: "" })); setReview(null); }} />
                    ) : (
                      <FormField f={f} value={values[f.key]} error={errors[f.key]} onChange={set(f.key)}
                        billers={billers || []} states={states} biller={biller} values={values} />
                    )}
                  </div>
                ))}
              </div>
              )}

              {/* Fetched bill */}
              {cat.flow === "FETCH" && bill && (
                <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
                  className="rounded-2xl p-4 sm:p-5 text-white bg-[linear-gradient(140deg,#0A0F0D_0%,#14211D_55%,#023D2E_100%)]">
                  <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-200/80">
                    {cat.code === "FASTAG" ? "FASTag account" : "Amount due"}
                  </p>
                  {cat.code === "FASTAG" ? (
                    <p className="text-2xl font-extrabold tabular mt-1">Balance {bill.bill.extra?.balance ? fmtINR(bill.bill.extra.balance) : "—"}</p>
                  ) : <p className="text-3xl font-extrabold tabular mt-1">{fmtINR(bill.bill.amount)}</p>}
                  <dl className="grid grid-cols-2 gap-2 mt-3 text-sm">
                    {bill.bill.customer_name && <div><dt className="text-white/60 text-xs">Name</dt><dd className="font-semibold">{bill.bill.customer_name}</dd></div>}
                    {bill.bill.due_date && <div><dt className="text-white/60 text-xs">Due date</dt><dd className="font-semibold">{fmtDate(bill.bill.due_date)}</dd></div>}
                    {bill.bill.bill_number && <div><dt className="text-white/60 text-xs">Bill number</dt><dd className="font-semibold">{bill.bill.bill_number}</dd></div>}
                    {bill.bill.min_amount && <div><dt className="text-white/60 text-xs">Minimum due</dt><dd className="font-semibold tabular">{fmtINR(bill.bill.min_amount)}</dd></div>}
                  </dl>
                  <button type="button" onClick={fetchBill} className="mt-3 inline-flex items-center gap-1.5 text-xs font-semibold text-mint-200 hover:text-white">
                    <RefreshCw className="w-3.5 h-3.5" aria-hidden />Fetch again
                  </button>
                </motion.div>
              )}

              {/* Plans */}
              {cat.flow === "PLANS" && plans && (
                <div>
                  <div className="flex items-center justify-between gap-3 mb-2">
                    <p className="text-sm font-medium text-fg">Plans</p>
                    <label className="relative w-44">
                      <span className="sr-only">Search plans</span>
                      <Search className="w-3.5 h-3.5 text-subtle absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
                      <input className={`${inputCls()} !h-9 pl-8 text-sm`} placeholder="Search" value={planQ} onChange={(e) => setPlanQ(e.target.value)} />
                    </label>
                  </div>
                  {shownPlans.length === 0 ? <p className="text-sm text-muted">No plans match.</p> : (
                    <ul className="grid sm:grid-cols-2 gap-2 max-h-80 overflow-y-auto pr-1">
                      {shownPlans.map((p) => (
                        <li key={p.plan_id}>
                          <button type="button" onClick={() => { setPlan(p); setAmount(Number(p.amount).toFixed(2)); setAmountErr(""); }} aria-pressed={plan?.plan_id === p.plan_id}
                            className={`w-full text-left p-3 rounded-[var(--radius-control)] border transition-colors ${plan?.plan_id === p.plan_id ? "border-mint-600 bg-accent-soft" : "border-line-strong hover:border-mint-600/50"}`}>
                            <span className="flex items-baseline justify-between gap-2"><span className="font-bold text-fg tabular">{fmtINR(p.amount, { decimals: 0 })}</span>{p.validity && <span className="text-xs text-muted">{p.validity}</span>}</span>
                            <span className="block text-xs text-muted mt-0.5">{p.description}</span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {/* Amount */}
              {canAmount && (
                <div>
                  <Field label={cat.code === "FASTAG" ? "Recharge amount (₹)" : cat.flow === "PLANS" ? "Amount (₹) — or choose a plan" : isTransfer ? "Amount to transfer (₹)" : "Amount (₹)"} error={amountErr}
                    hint={bill?.bill.partial_allowed ? "You can pay the full amount, the minimum due or any amount in between." : `₹${cat.min_amount.toLocaleString("en-IN")} – ₹${cat.max_amount.toLocaleString("en-IN")}`}>
                    {(p) => <input {...p} inputMode="decimal" className={`${inputCls(amountErr)} text-lg font-bold tabular`} placeholder="0.00"
                      value={amount} readOnly={!!bill && !bill.bill.partial_allowed && !cat.amount_entered}
                      onChange={(e) => { setAmount(e.target.value.replace(/[^\d.,]/g, "")); setAmountErr(""); setPlan(null); setReview(null); }} />}
                  </Field>
                  {(cat.presets || (bill?.bill.partial_allowed && [bill.bill.min_amount, bill.bill.amount])) && (
                    <div className="flex flex-wrap gap-2 mt-2">
                      {(bill?.bill.partial_allowed ? [["Minimum due", bill.bill.min_amount], ["Total due", bill.bill.amount]] : cat.presets.map((v) => [null, v]))
                        .filter(([, v]) => v).map(([l, v]) => (
                          <button key={`${l}${v}`} type="button" onClick={() => { setAmount(Number(v).toFixed(2)); setAmountErr(""); }}
                            className="h-9 px-3.5 rounded-full border border-line-strong text-sm font-semibold text-fg hover:border-mint-600/60 tabular">
                            {l ? `${l} · ` : ""}{fmtINR(v, { decimals: 0 })}
                          </button>
                        ))}
                    </div>
                  )}
                </div>
              )}

              {canAmount && !editing && (
                <PayWith value={payCard} error={cardErr} bankOnly={cat.code === "CREDIT_CARD"}
                  onChange={(id) => { setPayCard(id); setCardErr(""); setReview(null); }} />
              )}

              <div className="flex flex-wrap gap-2 pt-1">
                {cat.flow === "FETCH" && !bill && (
                  <Button type="submit" className="flex-1" loading={busy === "fetch"} disabled={!cat.live}>Fetch bill</Button>
                )}
                {cat.flow === "PLANS" && !plans && (
                  <Button variant="secondary" className="flex-1" onClick={loadPlans} loading={busy === "plans"} disabled={!cat.live}>Browse plans</Button>
                )}
                {canAmount && !editing && <Button type="submit" className="flex-1" loading={busy === "review"}>{isTransfer ? "Review transfer" : "Review payment"}</Button>}
              </div>
              {!cat.live && cat.flow !== "AMOUNT" && (
                <p className="flex items-start gap-1.5 text-xs text-muted"><Info className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
                  {cat.flow === "FETCH" ? "Fetching bills" : "Live plans"} need the bill-payment provider. You can still save this biller and get reminders.</p>
              )}
            </form>
          )}
        </Card>

        {/* Save / reminders */}
        {!review && !compact && (
          <Card className="p-5 sm:p-6">
            <h2 className="text-base font-bold text-fg flex items-center gap-2"><Save className="w-4 h-4 text-accent" aria-hidden />{saved ? (isTransfer ? "Saved details" : "Saved biller") : isTransfer ? "Save these details" : "Save this biller"}</h2>
            <p className="text-sm text-muted mt-1">
              {cat.recurring ? "Kredo reminds you before every due date." : "Pay it in two taps next time and get reminded before it's due."}
            </p>
            <div className="space-y-4 mt-4">
              <Field label="Nickname" optional error={errors.nickname}>
                {(p) => <input {...p} className={inputCls(errors.nickname)} maxLength={60} placeholder={cat.code === "RENT" ? "e.g. Flat rent" : "e.g. Home"} value={nickname} onChange={(e) => setNickname(e.target.value)} />}
              </Field>
              {!cat.recurring && (
                /* Side by side on a shared subgrid: label, control and error each sit on a common row, so the two
                   controls stay level even when one label wraps ("Next due date (optional)") or one shows an error. */
                <div className="grid grid-cols-2 gap-x-3">
                  <Field className="row-span-3 grid grid-rows-subgrid min-w-0" label="Next due date" optional error={errors.next_due_date}>
                    {(p) => <input {...p} type="date" className={`${inputCls(errors.next_due_date)} px-3! min-w-0`} value={remind.next_due_date} onChange={(e) => setRemind((x) => ({ ...x, next_due_date: e.target.value }))} />}
                  </Field>
                  <Field className="row-span-3 grid grid-rows-subgrid min-w-0" label="Repeats" error={errors.frequency}>
                    {(p) => (
                      <select {...p} className={`${inputCls(errors.frequency)} px-3! min-w-0`} value={remind.frequency} onChange={(e) => setRemind((x) => ({ ...x, frequency: e.target.value }))}>
                        {FREQ.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </select>
                    )}
                  </Field>
                </div>
              )}
              {saved?.next_due_date && <p className="text-xs text-muted">Next due {fmtDate(saved.next_due_date)}{saved.last_paid_at ? ` · last paid ${fmtDate(saved.last_paid_at)}` : ""}</p>}
              <Button variant={editing ? "primary" : "secondary"} className="w-full" onClick={saveBiller} loading={busy === "save"}>
                {saved ? (isTransfer ? "Update details" : "Update biller") : isTransfer ? "Save details" : "Save biller"}
              </Button>
              {saved?.is_favourite && <Badge tone="gold">★ Favourite</Badge>}
            </div>
          </Card>
        )}
      </div>

      {askMpin && review && (
        <MpinDialog subtitle={`${isTransfer ? "Transfer" : "Pay"} ${fmtINR(review.total)} · ${isTransfer ? review.category_name : review.biller_name}`} onSubmit={pay} onClose={() => setAskMpin(false)} />
      )}

      {/* Credit card → own bank account, below every bill category */}
      {!review && (
        <div className={`mt-6 ${compact ? "max-w-2xl" : ""}`}>
          <CategoryTransferPanel cat={cat} bill={saved || null} />
        </div>
      )}
    </>
  );
}
