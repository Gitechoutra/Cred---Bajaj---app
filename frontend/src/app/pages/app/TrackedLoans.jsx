import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router";
import { motion } from "motion/react";
import {
  AlertTriangle, ArrowLeft, Calculator, CalendarCheck, CheckCircle2, ChevronDown, Info, Pencil, PiggyBank, ShieldCheck, Trash2,
  Undo2, Wallet,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { daysUntil, fmtDate, fmtINR } from "../../utils/format";
import { dueLabel, emiStatus } from "../../utils/loans";
import { calcEmi, emiBreakdown, emisFallenDue } from "../../utils/emi";
import { loanName, toLoanLike } from "../../utils/tracked";
import { EMI_TYPES, LOAN_TYPES } from "../../utils/products";
import { detailsPayload, evaluateProduct, inr, limitErrors, ruleFor, tenureRange } from "../../utils/loanProducts";
import {
  Badge, Banner, Button, Card, ConfirmDialog, Field, ModalShell, Row, Skeleton, inputCls, useToast,
} from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { CountUp, DueRing } from "./HomeWidgets";

/* ── helpers ────────────────────────────────────────────────────────────── */

const todayIso = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};
const nextMonth5th = () => {
  const d = new Date();
  const n = new Date(d.getFullYear(), d.getMonth() + 1, 5);
  return new Date(n.getTime() - n.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const STATUS = {
  ACTIVE: { label: "Active", tone: "success" },
  OVERDUE: { label: "Overdue", tone: "danger" },
  CLOSED: { label: "Closed", tone: "neutral" },
};
const ROW_STATUS = {
  PAID: { label: "Paid", tone: "success" },
  OVERDUE: { label: "Overdue", tone: "danger" },
  DUE: { label: "Next", tone: "warning" },
  UPCOMING: { label: "Upcoming", tone: "neutral" },
};
// EMI-grid products that are really loans are tracked as loans, so they show in both grids.
const EMI_KEY_IS_LOAN = { personal: "personal", home: "home", car: "car", two_wheeler: "two_wheeler", education: "education" };

function categoryFor(kind, key) {
  if (kind !== "emi") return { category: "LOAN", product_key: key };
  return EMI_KEY_IS_LOAN[key] ? { category: "LOAN", product_key: EMI_KEY_IS_LOAN[key] } : { category: "EMI", product_key: key };
}

function NumField({ label, hint, error, value, onChange, prefix, suffix, optional, ...rest }) {
  return (
    <Field label={label} hint={hint} error={error} optional={optional}>
      {(p) => (
        <div className="relative">
          {prefix && <span className="absolute left-4 top-1/2 -translate-y-1/2 text-muted text-[15px]" aria-hidden>{prefix}</span>}
          <input {...p} inputMode="decimal" {...rest} className={`${inputCls(error)} tabular ${prefix ? "pl-9" : ""} ${suffix ? "pr-16" : ""}`}
            value={value} onChange={(e) => onChange(e.target.value.replace(/[^\d.,]/g, ""))} />
          {suffix && <span className="absolute right-4 top-1/2 -translate-y-1/2 text-muted text-sm" aria-hidden>{suffix}</span>}
        </div>
      )}
    </Field>
  );
}

/** Principal vs interest split of the total payable. */
function SplitBar({ principal, interest }) {
  const total = principal + interest;
  const pct = total > 0 ? (principal / total) * 100 : 100;
  return (
    <div>
      <div className="h-2.5 rounded-full bg-gold-soft overflow-hidden flex" aria-hidden>
        <motion.div className="h-full bg-[linear-gradient(90deg,#00C594,#00F5B8)]" initial={{ width: 0 }} animate={{ width: `${pct}%` }}
          transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }} />
      </div>
      <div className="flex justify-between text-xs text-muted mt-1.5">
        <span><span className="inline-block w-2 h-2 rounded-full bg-mint-500 mr-1.5" aria-hidden />Principal {Math.round(pct)}%</span>
        <span><span className="inline-block w-2 h-2 rounded-full bg-gold-300 mr-1.5" aria-hidden />Interest {Math.round(100 - pct)}%</span>
      </div>
    </div>
  );
}

/* ── Per-loan-type rules (GET /tracked-loans/products) ──────────────────── */

let productsCache = null;
/** Each loan type's fields, limits, typical rates and eligibility — fetched once per session. */
function useLoanProducts() {
  const { api } = useAuth();
  const [products, setProducts] = useState(productsCache);
  useEffect(() => {
    if (productsCache) return undefined;
    let live = true;
    api("/tracked-loans/products").then((r) => {
      if (r.ok) { productsCache = r.data.products; if (live) setProducts(productsCache); }
    });
    return () => { live = false; };
  }, [api]);
  return products;
}

/** One of a loan type's own fields (money, number, decimal or a choice). */
function ProductField({ field, value, onChange, error }) {
  if (field.type === "select") {
    return (
      <Field label={field.label} hint={field.hint} error={error} optional={!field.required}>
        {(p) => (
          <select {...p} className={inputCls(error)} value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
            <option value="" disabled>Choose…</option>
            {field.options.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
          </select>
        )}
      </Field>
    );
  }
  return (
    <NumField label={field.label} hint={field.hint} error={error} optional={!field.required} value={value ?? ""}
      prefix={field.type === "money" ? "₹" : undefined} placeholder={field.placeholder}
      inputMode={field.type === "number" ? "numeric" : "decimal"}
      onChange={(v) => onChange(field.type === "number" ? v.replace(/\D/g, "") : v)} />
  );
}

/** "Eligibility, rates & fees" for the chosen loan type. */
function ProductInfo({ rule }) {
  if (!rule || (!rule.eligibility.length && !rule.notes.length)) return null;
  return (
    <details className="group rounded-2xl border border-line bg-surface-2 px-4 py-3 text-sm">
      <summary className="cursor-pointer list-none flex items-center justify-between gap-3 font-semibold text-fg">
        <span className="flex items-center gap-2"><ShieldCheck className="w-4 h-4 text-accent" aria-hidden />{rule.name}: eligibility, rates &amp; fees</span>
        <ChevronDown className="w-4 h-4 text-muted transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <dl className="grid grid-cols-2 sm:grid-cols-3 gap-3 mt-3">
        <div><dt className="text-xs text-muted">Typical rate</dt><dd className="font-semibold text-fg tabular">{rule.rate[0]}% – {rule.rate[1]}% a year</dd></div>
        <div><dt className="text-xs text-muted">Tenure</dt><dd className="font-semibold text-fg">{tenureRange(rule.tenure)}</dd></div>
        <div className="col-span-2 sm:col-span-1"><dt className="text-xs text-muted">Amount</dt><dd className="font-semibold text-fg tabular">{inr(rule.amount[0])} – {inr(rule.amount[1])}</dd></div>
      </dl>
      {rule.fee && <p className="mt-3 text-muted"><span className="font-semibold text-fg">Fees:</span> {rule.fee}</p>}
      {rule.eligibility.length > 0 && (
        <>
          <p className="mt-3 font-semibold text-fg">Who can get one</p>
          <ul className="mt-1 space-y-1 text-muted list-disc pl-5">{rule.eligibility.map((t) => <li key={t}>{t}</li>)}</ul>
        </>
      )}
      {rule.notes.length > 0 && (
        <>
          <p className="mt-3 font-semibold text-fg">Good to know</p>
          <ul className="mt-1 space-y-1 text-muted list-disc pl-5">{rule.notes.map((t) => <li key={t}>{t}</li>)}</ul>
        </>
      )}
      <p className="mt-3 text-xs text-muted">Typical market figures — your lender's offer and agreement decide the actual terms.</p>
    </details>
  );
}

/** The live eligibility checks for the entered figures. */
function ProductChecks({ checks }) {
  if (!checks.length) return null;
  return (
    <ul className="space-y-1.5" aria-live="polite">
      {checks.map((c) => (
        <li key={c.text} className={`flex items-start gap-2 text-sm rounded-xl px-3 py-2 ${c.ok ? "bg-success-soft text-fg" : "bg-warning-soft text-fg"}`}>
          {c.ok ? <CheckCircle2 className="w-4 h-4 mt-0.5 text-mint-700 shrink-0" aria-hidden />
            : <AlertTriangle className="w-4 h-4 mt-0.5 text-gold-fg shrink-0" aria-hidden />}
          <span>{c.text}</span>
        </li>
      ))}
    </ul>
  );
}

/* ── EMI calculator + "Track this loan" form ────────────────────────────── */

/**
 * Step 1 is an EMI calculator built from the chosen loan type's rules: its own fields (price and down
 * payment for vehicles, property value for home loans, gold weight for gold loans …), typical rates,
 * tenure limits and eligibility checks. Step 2 adds the loan's details and saves it to /tracked-loans,
 * where the server re-checks the same rules and keeps the schedule.
 */
export function TrackLoanForm({ kind = "loan", productKey, startWith = "calc", onSaved, onCancel }) {
  const { api } = useAuth();
  const products = useLoanProducts();
  const types = kind === "emi" ? EMI_TYPES : LOAN_TYPES;
  const [step, setStep] = useState(startWith);
  const [f, setF] = useState({
    product_key: productKey && productKey !== "other" ? productKey : types[0].key,
    principal: "", annual_rate: kind === "emi" ? "0" : "", tenure: "", tenureUnit: "months", details: {},
    lender_name: "", first_emi_date: nextMonth5th(), emis_paid: null, emi_amount: "", account_last4: "", nickname: "",
  });
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState("");
  const [busy, setBusy] = useState(false);
  const sending = useRef(false);      // synchronous guard: a double click / Enter + click must not add the loan twice
  const unitTouched = useRef(false);
  const set = (k) => (v) => { setF((x) => ({ ...x, [k]: typeof v === "string" ? v : v.target.value })); setErrors((e) => ({ ...e, [k]: "" })); };
  const setDetail = (k) => (v) => { setF((x) => ({ ...x, details: { ...x.details, [k]: v } })); setErrors((e) => ({ ...e, [k]: "", principal: "" })); };

  const cat = categoryFor(kind, f.product_key);
  const rule = ruleFor(products, cat.category, cat.product_key);
  const derivedAmount = rule?.funding === "down";

  // Each type has its own fields: start them afresh when the type changes, and show its usual tenure unit.
  useEffect(() => {
    setF((x) => ({ ...x, details: {}, tenureUnit: unitTouched.current ? x.tenureUnit : (rule?.tenure_unit || "months") }));
    setErrors({});
  }, [f.product_key, rule?.tenure_unit]);

  const months = f.tenure ? Math.round(Number(f.tenure) * (f.tenureUnit === "years" ? 12 : 1)) : 0;
  const entered = Number(String(f.principal).replace(/,/g, ""));
  const ev = evaluateProduct(rule, f.details, derivedAmount ? null : f.principal, f.annual_rate, months);
  const principal = ev.principal ?? (derivedAmount ? 0 : entered);
  const b = emiBreakdown(principal || "", f.annual_rate, months, f.emi_amount || undefined);
  const fallenDue = emisFallenDue(f.first_emi_date, b?.instalments || months);
  // null = not edited yet: follow the EMIs fallen due by the first EMI date. Once the user types (or clears the
  // box) their value is kept as is, so the suggested number can be deleted and replaced.
  const emisPaid = f.emis_paid === null ? fallenDue : Number(f.emis_paid);

  const checkCalc = () => {
    const e = { ...ev.errors };
    if (!derivedAmount && !(entered >= 500 && entered <= 1e8)) e.principal = "Enter the loan amount (₹500 to ₹10 crore).";
    const r = Number(f.annual_rate);
    if (f.annual_rate === "" || !(r >= 0 && r <= 60)) e.annual_rate = "Enter the interest rate per year (0% to 60%).";
    if (!(months >= 1 && months <= 360)) e.tenure = "Enter the tenure (1 to 360 months).";
    if (!Object.keys(e).length) {
      const lim = limitErrors(rule, principal, months);
      if (lim.principal && derivedAmount) e.price = `${lim.principal} This works out to ${inr(principal)}.`;
      else Object.assign(e, lim);
    }
    setErrors(e);
    return !Object.keys(e).length;
  };

  const submit = async (ev_) => {
    ev_.preventDefault();
    if (busy || !checkCalc()) return;
    const e = {};
    if (!f.lender_name.trim()) e.lender_name = "Enter the lender name.";
    if (!f.first_emi_date) e.first_emi_date = "Enter the date of the first EMI.";
    if (f.account_last4 && !/^[A-Za-z0-9]{4}$/.test(f.account_last4)) e.account_last4 = "Enter exactly 4 characters.";
    const total = b?.instalments || months;
    if (f.emis_paid === "") e.emis_paid = "Enter how many EMIs you have already paid (0 if none).";
    else if (emisPaid > total) e.emis_paid = `This ${kind === "emi" ? "EMI" : "loan"} has only ${plural(total, "EMI")}.`;
    if (Object.keys(e).length) { setErrors(e); return; }
    if (sending.current) return;
    sending.current = true;
    setBusy(true); setBanner("");
    // The entered amount is sent (for vehicles / gadgets the amount financed); the server works out the
    // amount to repay from the type's own fields, exactly as shown here.
    const amount = derivedAmount ? principal : entered;
    const r = await api("/tracked-loans", {
      method: "POST",
      body: {
        ...cat, lender_name: f.lender_name.trim(), principal: String(amount),
        annual_rate: f.annual_rate, tenure_months: months, first_emi_date: f.first_emi_date, emis_paid: emisPaid,
        emi_amount: f.emi_amount || undefined, account_last4: f.account_last4 || undefined, nickname: f.nickname.trim() || undefined,
        ...(rule ? { details: detailsPayload(rule, f.details) } : {}),
      },
    });
    setBusy(false);
    sending.current = false;
    if (r.ok) { onSaved?.(r.data.loan, r.data.message); return; }
    if (r.code === "VALIDATION_ERROR") {
      const map = { ...r.errors, tenure: r.errors.tenure_months };
      setErrors(map);
      const calcKeys = ["principal", "annual_rate", "tenure_months", ...(rule?.fields || []).map((x) => x.key)];
      if (calcKeys.some((k) => r.errors[k])) setStep("calc");
    } else setBanner(r.message);
  };

  const fields = rule?.fields || [];
  const amountFields = derivedAmount ? fields.filter((x) => x.key === "price" || x.key === "down_payment") : [];
  const otherFields = fields.filter((x) => !amountFields.includes(x));
  const rateHint = kind === "emi" && rule?.rate[0] === 0 ? "0% for no-cost EMI"
    : rule && rule.funding !== "plain" ? `Typical ${rule.rate[0]}–${rule.rate[1]}% · reducing balance` : "Reducing balance, per year";
  const unitPlaceholder = (m) => (f.tenureUnit === "years" ? String(Math.round(m / 12)) : String(m));

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {banner && <Banner tone="error">{banner}</Banner>}
      <Field label={kind === "emi" ? "What did you buy on EMI?" : "Loan type"}>
        {(p) => (
          <select {...p} className={inputCls()} value={f.product_key} onChange={set("product_key")}>
            {types.map((t) => <option key={t.key} value={t.key}>{t.emoji}  {t.name}</option>)}
            <option value="other">{kind === "emi" ? "🗓️  Something else" : "🏦  Other loan"}</option>
          </select>
        )}
      </Field>
      {step === "calc" && <ProductInfo rule={rule} />}
      {derivedAmount ? (
        <div className="grid sm:grid-cols-2 gap-4">
          {amountFields.map((x) => (
            <ProductField key={x.key} field={x} value={f.details[x.key]} onChange={setDetail(x.key)} error={errors[x.key]} />
          ))}
        </div>
      ) : null}
      <div className="grid sm:grid-cols-2 gap-4">
        {!derivedAmount && (
          <NumField label={rule?.amount_label || (kind === "emi" ? "Amount financed" : "Loan amount")} prefix="₹" value={f.principal}
            onChange={set("principal")} error={errors.principal}
            placeholder={rule?.amount_placeholder || (kind === "emi" ? "60,000" : "5,00,000")} autoFocus />
        )}
        <NumField label="Interest rate" suffix="% / yr" value={f.annual_rate} onChange={set("annual_rate")} error={errors.annual_rate}
          placeholder={rule ? String(rule.default_rate) : "10.5"} hint={rateHint} />
        <Field label="Tenure" error={errors.tenure} hint={rule ? tenureRange(rule.tenure) : undefined}>
          {(p) => (
            <div className="flex gap-2">
              <input {...p} inputMode="numeric" className={`${inputCls(errors.tenure)} tabular min-w-0`} value={f.tenure}
                onChange={(e) => set("tenure")(e.target.value.replace(/[^\d.]/g, ""))}
                placeholder={rule ? unitPlaceholder(rule.default_tenure) : f.tenureUnit === "years" ? "5" : "60"} />
              <select aria-label="Tenure unit" className={`${inputCls()} !w-32 shrink-0`} value={f.tenureUnit}
                onChange={(e) => { unitTouched.current = true; set("tenureUnit")(e); }}>
                <option value="months">months</option><option value="years">years</option>
              </select>
            </div>
          )}
        </Field>
        {otherFields.map((x) => (
          <ProductField key={x.key} field={x} value={f.details[x.key]} onChange={setDetail(x.key)} error={errors[x.key]} />
        ))}
      </div>

      {/* Live result */}
      <motion.div layout className="rounded-2xl p-4 sm:p-5 text-white bg-[linear-gradient(140deg,#0A0F0D_0%,#14211D_55%,#023D2E_100%)]">
        <div className="flex items-end justify-between gap-3 flex-wrap">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-200/80">Monthly EMI</p>
            <p className="text-3xl font-extrabold tracking-tight tabular mt-0.5" aria-live="polite">{b ? fmtINR(b.emi, { decimals: 0 }) : "—"}</p>
          </div>
          {b && <p className="text-sm text-white/70">{plural(b.instalments, "EMI")}</p>}
        </div>
        {b && (
          <>
            <dl className={`grid ${ev.derived ? "grid-cols-3" : "grid-cols-2"} gap-3 mt-4 text-sm`}>
              {ev.derived && (
                <div><dt className="text-white/60 text-xs">{derivedAmount ? "Amount financed" : "Amount to repay"}</dt>
                  <dd className="font-bold tabular">{fmtINR(principal, { decimals: 0 })}</dd></div>
              )}
              <div><dt className="text-white/60 text-xs">Total interest</dt><dd className="font-bold tabular">{fmtINR(b.totalInterest, { decimals: 0 })}</dd></div>
              <div><dt className="text-white/60 text-xs">Total payable</dt><dd className="font-bold tabular">{fmtINR(b.totalPayable, { decimals: 0 })}</dd></div>
            </dl>
            <div className="mt-4 [&_.text-muted]:!text-white/70"><SplitBar principal={principal} interest={b.totalInterest} /></div>
          </>
        )}
      </motion.div>
      <ProductChecks checks={ev.checks} />

      {step === "calc" ? (
        <div className={`grid ${onCancel ? "grid-cols-2" : "grid-cols-1"} gap-3 pt-1`}>
          {onCancel && <Button variant="secondary" className="w-full" onClick={onCancel}>Close</Button>}
          <Button className="w-full" onClick={() => checkCalc() && setStep("details")}>
            Track this {kind === "emi" ? "EMI" : "loan"}
          </Button>
        </div>
      ) : (
        <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} className="space-y-4 pt-1">
          <h3 className="text-sm font-bold text-fg pt-1">{kind === "emi" ? "EMI details" : "Loan details"}</h3>
          <Field label={kind === "emi" ? "Financed by (bank / NBFC / card)" : "Lender (bank / NBFC)"} error={errors.lender_name}>
            {(p) => <input {...p} className={inputCls(errors.lender_name)} value={f.lender_name} onChange={set("lender_name")}
              maxLength={80} placeholder={kind === "emi" ? "e.g. HDFC Bank Credit Card" : "e.g. HDFC Bank"} autoComplete="off" />}
          </Field>
          <div className="grid sm:grid-cols-2 gap-4">
            <Field label="First EMI date" error={errors.first_emi_date} hint="From your loan agreement">
              {(p) => <input {...p} type="date" className={inputCls(errors.first_emi_date)} value={f.first_emi_date} onChange={set("first_emi_date")} />}
            </Field>
            <NumField label="EMIs already paid" value={f.emis_paid === null ? String(fallenDue) : f.emis_paid}
              onChange={(v) => set("emis_paid")(v.replace(/\D/g, "").slice(0, 3))} error={errors.emis_paid} placeholder="0"
              inputMode="numeric" onFocus={(e) => e.target.select()}
              hint={`${fallenDue ? `${plural(fallenDue, "EMI")} fallen due so far` : "None due yet"} · include any paid in advance`} />
          </div>
          <div className="grid sm:grid-cols-2 gap-4">
            <NumField label="EMI on your statement" optional prefix="₹" value={f.emi_amount} onChange={set("emi_amount")}
              error={errors.emi_amount} placeholder={b && !f.emi_amount ? String(calcEmi(principal, f.annual_rate, months)) : ""}
              hint="Only if it differs from the calculated EMI" />
            <Field label="Account last 4" optional error={errors.account_last4}>
              {(p) => <input {...p} className={`${inputCls(errors.account_last4)} tabular uppercase`} value={f.account_last4}
                onChange={(e) => set("account_last4")(e.target.value.replace(/[^A-Za-z0-9]/g, "").slice(0, 4))} placeholder="4821" />}
            </Field>
          </div>
          <Field label="Nickname" optional error={errors.nickname}>
            {(p) => <input {...p} className={inputCls(errors.nickname)} value={f.nickname} onChange={set("nickname")} maxLength={60}
              placeholder={kind === "emi" ? "e.g. iPhone 16" : "e.g. Home renovation"} />}
          </Field>
          <p className="flex items-start gap-1.5 text-xs text-muted">
            <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
            Kredo calculates the schedule, dues and interest from these terms. You keep paying your lender as usual and mark each EMI paid here.
          </p>
          {/* Same two equal columns as the calculator step (Close | Track this loan), on every screen size. */}
          <div className="grid grid-cols-2 gap-3">
            <Button variant="secondary" className="w-full" onClick={() => setStep("calc")} disabled={busy}><ArrowLeft className="w-4 h-4" aria-hidden />Back</Button>
            <Button type="submit" className="w-full" loading={busy}>Start tracking</Button>
          </div>
        </motion.div>
      )}
    </form>
  );
}

/** "Add a loan / EMI" dialog: saves, refreshes every page and opens the new loan. */
export function TrackLoanModal({ kind = "loan", productKey, title, onClose }) {
  const navigate = useNavigate();
  const toast = useToast();
  const { reload } = useApp();
  return (
    <ModalShell wide title={title || (kind === "emi" ? "Add an EMI" : "Add a loan")}
      subtitle="Calculate the EMI, then track the loan's dues and repayments." onClose={onClose}>
      <TrackLoanForm kind={kind} productKey={productKey} onCancel={onClose}
        onSaved={(loan, msg) => { toast("success", msg); reload(); onClose(); navigate(`/dashboard/tracked/${loan.id}`); }} />
    </ModalShell>
  );
}

/* ── Pay / mark paid (used by every list) ───────────────────────────────── */

/** Linked loans open the payment sheet; tracked loans record the next EMI as paid (after a confirmation). */
export function PayButton({ loan, size = "sm", variant = "primary", label = "Pay now" }) {
  const { openPay, reload } = useApp();
  const { api } = useAuth();
  const toast = useToast();
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!loan.tracked) {
    return <Button size={size} variant={variant} onClick={() => openPay(loan)}>{loan.open_payment_id ? "Status" : label}</Button>;
  }
  if (loan.loan_status === "CLOSED") return <Badge>Closed</Badge>;
  const mark = async () => {
    setBusy(true);
    const r = await api(`/tracked-loans/${loan.id}/payments`, { method: "POST", body: { kind: "EMI" } });
    setBusy(false); setConfirm(false);
    toast(r.ok ? "success" : "error", r.ok ? r.data.message : r.message);
    if (r.ok) reload();
  };
  return (
    <>
      <Button size={size} variant={variant} onClick={() => setConfirm(true)}>Mark paid</Button>
      {confirm && (
        <ConfirmDialog title="Mark EMI as paid?" confirmLabel="Mark paid" busy={busy} onConfirm={mark} onClose={() => setConfirm(false)}
          message={`${loanName(loan)} · EMI of ${fmtINR(loan.emi_amount)} due ${fmtDate(loan.next_due_date)} will be recorded as paid today. Pay your lender directly — you can undo this on the loan's page.`} />
      )}
    </>
  );
}

/* ── Tracked loan page ──────────────────────────────────────────────────── */

function PaymentDialog({ loan, kind, onClose, onDone }) {
  const { api } = useAuth();
  const left = loan.schedule.filter((r) => r.status !== "PAID");
  const [count, setCount] = useState(Math.max(1, Math.min(loan.overdue_count || 1, left.length)));
  const [amount, setAmount] = useState("");
  const [paidOn, setPaidOn] = useState(todayIso());
  const [note, setNote] = useState("");
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState("");
  const [busy, setBusy] = useState(false);
  const emiTotal = left.slice(0, count).reduce((s, r) => s + Number(r.payment), 0);
  const outstanding = Number(loan.outstanding_principal);
  const amt = Number(String(amount).replace(/,/g, ""));

  const submit = async (e) => {
    e.preventDefault();
    if (kind === "PREPAYMENT" && !(amt > 0)) { setErrors({ amount: "Enter the prepayment amount." }); return; }
    setBusy(true); setBanner("");
    const r = await api(`/tracked-loans/${loan.id}/payments`, {
      method: "POST",
      body: { kind, paid_on: paidOn, note: note.trim() || undefined, ...(kind === "EMI" ? { count } : { amount: String(amt) }) },
    });
    setBusy(false);
    if (r.ok) onDone(r.data.loan, r.data.message);
    else if (r.code === "VALIDATION_ERROR") setErrors(r.errors);
    else setBanner(r.message);
  };

  return (
    <ModalShell title={kind === "EMI" ? "Mark EMI paid" : "Record a part-prepayment"} busy={busy} onClose={onClose}
      subtitle={kind === "EMI" ? "Record EMIs you've paid to your lender." : "Extra principal paid to your lender. Your EMI stays the same and the loan ends sooner."}>
      <form onSubmit={submit} noValidate className="space-y-4">
        {banner && <Banner tone="error">{banner}</Banner>}
        {kind === "EMI" ? (
          <Field label="How many EMIs?" error={errors.count} hint={`${plural(left.length, "EMI")} left${loan.overdue_count ? ` · ${loan.overdue_count} overdue` : ""}`}>
            {(p) => (
              <select {...p} className={inputCls(errors.count)} value={count} onChange={(e) => setCount(Number(e.target.value))}>
                {Array.from({ length: Math.min(left.length, 24) }, (_, i) => i + 1).map((n) => (
                  <option key={n} value={n}>{n} — EMI{n > 1 ? "s" : ""} #{left[0].n}{n > 1 ? `–#${left[n - 1].n}` : ""}</option>
                ))}
              </select>
            )}
          </Field>
        ) : (
          <NumField label="Amount" prefix="₹" value={amount} onChange={(v) => { setAmount(v); setErrors({}); }} error={errors.amount}
            hint={`Outstanding principal ${fmtINR(outstanding)}`} autoFocus />
        )}
        <Field label="Paid on" error={errors.paid_on}>
          {(p) => <input {...p} type="date" max={todayIso()} className={inputCls(errors.paid_on)} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />}
        </Field>
        <Field label="Note" optional error={errors.note}>
          {(p) => <input {...p} className={inputCls(errors.note)} value={note} onChange={(e) => setNote(e.target.value)} maxLength={120} placeholder="e.g. Paid via NetBanking" />}
        </Field>
        <div className="rounded-2xl bg-surface-2 border border-line px-4 py-3">
          {kind === "EMI" ? <Row k="Total" v={fmtINR(emiTotal)} strong /> : (
            <Row k="Principal after this" v={amt > 0 && amt <= outstanding ? fmtINR(outstanding - amt) : "—"} strong />
          )}
        </div>
        <div className="flex gap-2">
          <Button variant="secondary" className="flex-1" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" className="flex-1" loading={busy}>{kind === "EMI" ? "Mark paid" : "Record prepayment"}</Button>
        </div>
      </form>
    </ModalShell>
  );
}

function EditDialog({ loan, onClose, onDone }) {
  const { api } = useAuth();
  const products = useLoanProducts();
  const rule = ruleFor(products, loan.category, loan.product_key);
  const stored = loan.details || {};
  // Loans saved before per-type details existed keep their entered amount; their type's fields are optional here.
  const legacy = Object.keys(stored).length === 0;
  const isPriceField = (x) => x.key === "price" || x.key === "down_payment";
  const fields = (rule?.fields || []).filter((x) => !(legacy && rule.funding === "down" && isPriceField(x)));
  const derivedAmount = rule?.funding === "down" && !legacy;
  const canEditTerms = loan.payments.length === 0;
  const [f, setF] = useState({
    lender_name: loan.lender_name, nickname: loan.nickname || "", account_last4: loan.account_last4 || "",
    // Education: the amount saved includes the moratorium interest; edit the amount disbursed.
    principal: stored.disbursed || loan.principal, annual_rate: loan.annual_rate, tenure_months: String(loan.tenure_months),
    first_emi_date: loan.first_emi_date, emi_amount: loan.emi_is_custom ? loan.emi_amount : "",
    details: Object.fromEntries(Object.entries(stored).filter(([k]) => fields.length === 0 || fields.some((x) => x.key === k))),
  });
  const setDetail = (k) => (v) => { setF((x) => ({ ...x, details: { ...x.details, [k]: v } })); setErrors((e) => ({ ...e, [k]: "" })); };
  const ev = evaluateProduct(rule, f.details, derivedAmount ? null : f.principal, f.annual_rate, Number(f.tenure_months) || 0);
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => { setF((x) => ({ ...x, [k]: typeof v === "string" ? v : v.target.value })); setErrors((e) => ({ ...e, [k]: "" })); };

  const submit = async (e) => {
    e.preventDefault();
    const body = { lender_name: f.lender_name, nickname: f.nickname, account_last4: f.account_last4 };
    if (canEditTerms) {
      Object.assign(body, { principal: derivedAmount && ev.principal ? String(ev.principal) : f.principal, annual_rate: f.annual_rate,
        tenure_months: f.tenure_months, first_emi_date: f.first_emi_date, emi_amount: f.emi_amount || null });
      const details = detailsPayload(rule, f.details);
      if (rule && fields.length && (!legacy || Object.keys(details).length)) body.details = details;
    }
    setBusy(true); setBanner("");
    const r = await api(`/tracked-loans/${loan.id}`, { method: "PATCH", body });
    setBusy(false);
    if (r.ok) onDone(r.data.loan, r.data.message);
    else if (r.code === "VALIDATION_ERROR") setErrors(r.errors);
    else setBanner(r.message);
  };

  return (
    <ModalShell title="Edit loan" busy={busy} onClose={onClose} wide>
      <form onSubmit={submit} noValidate className="space-y-4">
        {banner && <Banner tone="error">{banner}</Banner>}
        <div className="grid sm:grid-cols-2 gap-4">
          <Field label="Lender" error={errors.lender_name}>{(p) => <input {...p} className={inputCls(errors.lender_name)} value={f.lender_name} onChange={set("lender_name")} maxLength={80} />}</Field>
          <Field label="Nickname" optional error={errors.nickname}>{(p) => <input {...p} className={inputCls(errors.nickname)} value={f.nickname} onChange={set("nickname")} maxLength={60} />}</Field>
        </div>
        <Field label="Account last 4" optional error={errors.account_last4}>
          {(p) => <input {...p} className={`${inputCls(errors.account_last4)} uppercase tabular`} value={f.account_last4}
            onChange={(e) => set("account_last4")(e.target.value.replace(/[^A-Za-z0-9]/g, "").slice(0, 4))} />}
        </Field>
        {canEditTerms ? (
          <>
            <div className="grid sm:grid-cols-2 gap-4">
              {fields.filter((x) => derivedAmount && isPriceField(x)).map((x) => (
                <ProductField key={x.key} field={x} value={f.details[x.key]} onChange={setDetail(x.key)} error={errors[x.key]} />
              ))}
              {!derivedAmount && <NumField label={rule?.amount_label || "Loan amount"} prefix="₹" value={f.principal} onChange={set("principal")} error={errors.principal} />}
              <NumField label="Interest rate" suffix="% / yr" value={f.annual_rate} onChange={set("annual_rate")} error={errors.annual_rate} />
              <NumField label="Tenure (months)" value={f.tenure_months} onChange={set("tenure_months")} error={errors.tenure_months} />
              <Field label="First EMI date" error={errors.first_emi_date}>{(p) => <input {...p} type="date" className={inputCls(errors.first_emi_date)} value={f.first_emi_date} onChange={set("first_emi_date")} />}</Field>
              {fields.filter((x) => !(derivedAmount && isPriceField(x))).map((x) => (
                <ProductField key={x.key} field={x} value={f.details[x.key]} onChange={setDetail(x.key)} error={errors[x.key]} />
              ))}
            </div>
            <ProductChecks checks={ev.checks} />
            <NumField label="EMI on your statement" optional prefix="₹" value={f.emi_amount} onChange={set("emi_amount")} error={errors.emi_amount}
              hint="Leave empty to use the calculated EMI" />
          </>
        ) : (
          <p className="flex items-start gap-1.5 text-xs text-muted"><Info className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
            The loan terms are locked once a payment is recorded. Undo the payments to change them.</p>
        )}
        <div className="flex gap-2">
          <Button variant="secondary" className="flex-1" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" className="flex-1" loading={busy}>Save</Button>
        </div>
      </form>
    </ModalShell>
  );
}

function ForecloseDialog({ loan, onClose, onDone }) {
  const { api } = useAuth();
  const [paidOn, setPaidOn] = useState(todayIso());
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true); setErr("");
    const r = await api(`/tracked-loans/${loan.id}/foreclose`, { method: "POST", body: { paid_on: paidOn } });
    setBusy(false);
    if (r.ok) onDone(r.data.loan, r.data.message); else setErr(r.errors?.paid_on || r.message);
  };
  return (
    <ModalShell title="Close this loan" busy={busy} onClose={onClose}
      subtitle="Use this once you've repaid the loan in full (foreclosure) to your lender.">
      <div className="rounded-2xl bg-surface-2 border border-line px-4 py-3 mb-4">
        <Row k="Outstanding principal" v={fmtINR(loan.outstanding_principal)} />
        {loan.overdue_count > 0 && <Row k={`${plural(loan.overdue_count, "overdue EMI")}`} v={fmtINR(loan.overdue_amount)} />}
        <Row k="Approx. foreclosure amount" v={fmtINR(loan.foreclosure_amount)} strong />
      </div>
      <Field label="Closed on" error={err}>
        {(p) => <input {...p} type="date" max={todayIso()} className={inputCls(err)} value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />}
      </Field>
      <p className="text-xs text-muted mt-3">Your lender may add interest for the days since your last EMI and a foreclosure charge — check the final amount with them.</p>
      <div className="flex gap-2 mt-5">
        <Button variant="secondary" className="flex-1" onClick={onClose} disabled={busy}>Cancel</Button>
        <Button className="flex-1" onClick={submit} loading={busy}>Close loan</Button>
      </div>
    </ModalShell>
  );
}

function Schedule({ rows }) {
  const [all, setAll] = useState(false);
  const firstOpen = Math.max(0, rows.findIndex((r) => r.status !== "PAID"));
  const start = all ? 0 : Math.max(0, (firstOpen === -1 ? rows.length : firstOpen) - 2);
  const shown = all ? rows : rows.slice(start, start + 12);
  return (
    <>
      <div className="overflow-x-auto -mx-4 sm:mx-0">
        <table className="w-full text-sm tabular min-w-[560px]">
          <thead>
            <tr className="text-xs text-muted text-left border-b border-line">
              <th className="font-semibold py-2 pl-4 sm:pl-0">#</th><th className="font-semibold py-2">Due</th>
              <th className="font-semibold py-2 text-right">EMI</th><th className="font-semibold py-2 text-right">Principal</th>
              <th className="font-semibold py-2 text-right">Interest</th><th className="font-semibold py-2 text-right">Balance</th>
              <th className="font-semibold py-2 text-right pr-4 sm:pr-0">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {shown.map((r) => (
              <tr key={r.n} className={r.status === "DUE" ? "bg-accent-soft/40" : r.status === "OVERDUE" ? "bg-danger-soft/40" : ""}>
                <td className="py-2.5 pl-4 sm:pl-0 text-muted">{r.n}</td>
                <td className="py-2.5 text-fg">{fmtDate(r.due_date)}{Number(r.prepayment) > 0 && <span className="block text-[11px] text-mint-700">+{fmtINR(r.prepayment, { decimals: 0 })} prepaid</span>}</td>
                <td className="py-2.5 text-right font-semibold text-fg">{fmtINR(r.payment)}</td>
                <td className="py-2.5 text-right text-fg">{fmtINR(r.principal)}</td>
                <td className="py-2.5 text-right text-muted">{fmtINR(r.interest)}</td>
                <td className="py-2.5 text-right text-fg">{fmtINR(r.closing)}</td>
                <td className="py-2.5 text-right pr-4 sm:pr-0"><Badge tone={ROW_STATUS[r.status].tone}>{ROW_STATUS[r.status].label}</Badge></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {rows.length > 12 && (
        <Button variant="link" className="mt-3" onClick={() => setAll((a) => !a)}>{all ? "Show fewer" : `Show all ${rows.length} EMIs`}</Button>
      )}
    </>
  );
}

/** One tracked loan: next EMI, mark paid / prepay / close, figures, schedule, payments. */
export function TrackedLoanPage() {
  const { trackedId } = useParams();
  const { api } = useAuth();
  const { reload, version } = useApp();
  const navigate = useNavigate();
  const toast = useToast();
  const [loan, setLoan] = useState(undefined);
  const [error, setError] = useState("");
  const [dialog, setDialog] = useState(null);       // EMI | PREPAYMENT | edit | close | remove
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const r = await api(`/tracked-loans/${trackedId}`);
    if (r.ok) { setLoan(r.data.loan); setError(""); }
    else if (r.code === "NOT_FOUND") setLoan(null);
    else setError(r.message);
  }, [api, trackedId]);
  useEffect(() => { load(); }, [load, version]);

  const done = (l, msg) => { setLoan(l); setDialog(null); toast("success", msg); reload(); };
  const latestEmi = useMemo(() => loan?.payments.find((p) => p.kind === "EMI")?.id, [loan]);

  const undo = async (p) => {
    setBusy(true);
    const r = await api(`/tracked-loans/${loan.id}/payments/${p.id}`, { method: "DELETE" });
    setBusy(false);
    if (r.ok) done(r.data.loan, r.data.message); else toast("error", r.message);
  };
  const remove = async () => {
    setBusy(true);
    const r = await api(`/tracked-loans/${loan.id}`, { method: "DELETE" });
    setBusy(false);
    if (r.ok) { toast("success", r.data.message); reload(); navigate(loan.category === "EMI" ? "/dashboard/emis" : "/dashboard/loans", { replace: true }); }
    else toast("error", r.message);
  };

  if (loan === null) return <Navigate to="/dashboard/loans" replace />;
  const back = loan?.category === "EMI" ? { to: "/dashboard/emis", label: "EMIs" } : { to: "/dashboard/loans", label: "Loans" };
  if (error) return (<><PageHeader back={back} title="Loan" /><Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner></>);
  if (loan === undefined) return (<><PageHeader back={back} title="Loan" /><Skeleton className="h-72 !rounded-[26px]" /></>);

  const closed = loan.status === "CLOSED";
  const days = daysUntil(loan.next_due_date);
  const st = closed ? { tone: "neutral" } : emiStatus(toLoanLike(loan));
  const repaidPct = Math.min(100, (Number(loan.principal_paid) / Number(loan.principal)) * 100);

  return (
    <>
      <PageHeader back={back} title={loanName(loan)}
        text={`${loan.lender_name}${loan.account_last4 ? ` · ••${loan.account_last4}` : ""} · ${loan.product_name} · Tracked by you`}
        action={<Button size="sm" variant="secondary" onClick={() => setDialog("edit")}><Pencil className="w-4 h-4" aria-hidden />Edit</Button>} />

      {loan.overdue_count > 0 && (
        <div className="mb-5"><Banner tone="error" title={`${plural(loan.overdue_count, "EMI")} overdue · ${fmtINR(loan.overdue_amount)}`}
          action={<Button size="sm" onClick={() => setDialog("EMI")}>Mark paid</Button>}>
          Pay your lender to avoid late fees and a hit to your credit score, then mark the EMIs paid here.
        </Banner></div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_380px] gap-6 items-start">
        <div className="space-y-6 min-w-0">
          <motion.div initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.4 }}
            className="relative overflow-hidden rounded-[26px] p-6 sm:p-7 text-white bg-[linear-gradient(140deg,#0A0F0D_0%,#14211D_55%,#023D2E_100%)] shadow-[0_24px_50px_-28px_rgb(0_58_45/0.85)]">
            <div aria-hidden className="absolute -right-20 -top-24 w-64 h-64 rounded-full bg-mint-500/15 blur-3xl" />
            {closed ? (
              <div className="relative flex items-center gap-4">
                <CheckCircle2 className="w-12 h-12 text-mint-300 shrink-0" aria-hidden />
                <div>
                  <p className="text-2xl font-extrabold tracking-tight">Loan closed</p>
                  <p className="text-sm text-white/70 mt-1">Closed on {fmtDate(loan.closed_on)} · {fmtINR(loan.principal_paid)} principal and {fmtINR(loan.interest_paid)} interest repaid</p>
                </div>
              </div>
            ) : (
              <>
                <div className="relative flex items-start justify-between gap-4">
                  <div>
                    <p className="text-xs font-semibold uppercase tracking-[0.16em] text-mint-200/80">Next EMI · #{loan.instalments_paid + 1} of {loan.instalments_total}</p>
                    <p className="text-4xl font-extrabold tracking-tight tabular mt-1"><CountUp value={loan.next_due_amount} format={(n) => fmtINR(n)} /></p>
                    <p className="text-sm text-white/70 mt-2">Due {fmtDate(loan.next_due_date)} · {dueLabel(days)}</p>
                  </div>
                  <span className="rounded-full bg-surface p-1 shrink-0"><DueRing days={days} tone={st.tone} size={72} /></span>
                </div>
                <div className="relative flex flex-wrap items-center gap-2.5 mt-7">
                  <Button size="lg" onClick={() => setDialog("EMI")}><CalendarCheck className="w-4 h-4" aria-hidden />Mark EMI paid</Button>
                  <Button size="lg" variant="secondary" onClick={() => setDialog("PREPAYMENT")}><PiggyBank className="w-4 h-4" aria-hidden />Prepay</Button>
                  <Badge tone={st.tone}>{st.label}</Badge>
                </div>
              </>
            )}
          </motion.div>

          <Card className="p-5 sm:p-6">
            <div className="flex items-baseline justify-between gap-3 mb-2">
              <h2 className="text-lg font-bold text-fg">Repayment</h2>
              <span className="text-sm text-muted tabular">{loan.instalments_paid} of {loan.instalments_total} EMIs paid</span>
            </div>
            <div className="h-2.5 rounded-full bg-surface-2 overflow-hidden" role="progressbar" aria-valuenow={Math.round(repaidPct)} aria-valuemin={0} aria-valuemax={100} aria-label="Principal repaid">
              <motion.div className="h-full rounded-full bg-[linear-gradient(90deg,#00C594,#00F5B8)]" initial={{ width: 0 }} animate={{ width: `${repaidPct}%` }} transition={{ duration: 0.9 }} />
            </div>
            <p className="text-xs text-muted mt-1.5"><span className="font-semibold text-fg tabular">{Math.round(repaidPct)}%</span> of the principal repaid</p>
            <div className="mt-5"><SplitBar principal={Number(loan.principal)} interest={Number(loan.total_interest)} /></div>
            {Number(loan.interest_saved) > 0 && (
              <p className="mt-4 flex items-start gap-2 text-sm rounded-2xl bg-success-soft border border-mint-600/30 px-4 py-3">
                <PiggyBank className="w-4 h-4 mt-0.5 text-mint-700 shrink-0" aria-hidden />
                <span>Your prepayments save <b className="tabular">{fmtINR(loan.interest_saved)}</b> in interest and end the loan {plural(loan.months_saved, "month")} sooner.</span>
              </p>
            )}
          </Card>

          <Card className="p-4 sm:p-6">
            <h2 className="text-lg font-bold text-fg mb-3">EMI schedule</h2>
            <Schedule rows={loan.schedule} />
          </Card>

          <Card className="p-4 sm:p-6">
            <h2 className="text-lg font-bold text-fg mb-3">Payments recorded</h2>
            {loan.payments.length === 0 ? <p className="text-sm text-muted">No payments recorded yet.</p> : (
              <ul className="divide-y divide-line">
                {loan.payments.map((p) => (
                  <li key={p.id} className="flex items-center gap-3 py-3">
                    <span className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${p.kind === "EMI" ? "bg-accent-soft text-accent" : "bg-gold-soft text-gold-fg"}`}>
                      {p.kind === "EMI" ? <Wallet className="w-4 h-4" aria-hidden /> : <PiggyBank className="w-4 h-4" aria-hidden />}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-semibold text-fg tabular">{fmtINR(p.amount)} · {p.kind === "EMI" ? "EMI" : "Prepayment"}</span>
                      <span className="block text-xs text-muted truncate">{fmtDate(p.paid_on)}{p.note ? ` · ${p.note}` : ""}</span>
                    </span>
                    {(p.kind === "PREPAYMENT" || p.id === latestEmi) && (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => undo(p)} aria-label={`Undo ${p.kind === "EMI" ? "EMI" : "prepayment"} of ${fmtINR(p.amount)}`}>
                        <Undo2 className="w-4 h-4" aria-hidden />Undo
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>

        <Card className="p-5 sm:p-6 lg:sticky lg:top-24">
          <h2 className="text-lg font-bold text-fg mb-2">Loan details</h2>
          <Row k="Status" v={<Badge tone={STATUS[loan.status].tone}>{STATUS[loan.status].label}</Badge>} />
          <Row k={loan.details?.disbursed ? "Amount to repay" : "Loan amount"} v={fmtINR(loan.principal)} />
          <Row k="Interest rate" v={`${Number(loan.annual_rate)}% per year`} />
          <Row k="Tenure" v={`${loan.tenure_months} months`} />
          <Row k="EMI" v={<>{fmtINR(loan.emi_amount)}{loan.emi_is_custom && <span className="block text-[11px] text-muted">as on your statement</span>}</>} strong />
          <Row k="First EMI" v={fmtDate(loan.first_emi_date)} />
          <Row k="Last EMI" v={fmtDate(loan.ends_on)} />
          {loan.details_view?.length > 0 && (
            <>
              <div className="border-t border-line my-2" />
              <p className="text-xs font-semibold uppercase tracking-[0.12em] text-muted pt-1">{loan.product_name}</p>
              {loan.details_view.map(([k, v]) => <Row key={k} k={k} v={v} />)}
            </>
          )}
          <div className="border-t border-line my-2" />
          <Row k="Outstanding principal" v={fmtINR(loan.outstanding_principal)} strong />
          <Row k="Principal repaid" v={fmtINR(loan.principal_paid)} />
          <Row k="Interest paid" v={fmtINR(loan.interest_paid)} />
          {Number(loan.prepaid_total) > 0 && <Row k="Prepaid" v={fmtINR(loan.prepaid_total)} />}
          <Row k="Total interest" v={fmtINR(loan.total_interest)} />
          <Row k="Total payable" v={fmtINR(loan.total_payable)} />
          {!closed && <Row k="Foreclosure (approx.)" v={fmtINR(loan.foreclosure_amount)} />}
          <div className="flex flex-wrap gap-2 mt-5">
            {!closed && <Button size="sm" variant="secondary" onClick={() => setDialog("close")}><CheckCircle2 className="w-4 h-4" aria-hidden />Close loan</Button>}
            <Button size="sm" variant="ghost" className="text-danger-fg" onClick={() => setDialog("remove")}><Trash2 className="w-4 h-4" aria-hidden />Remove</Button>
          </div>
          <p className="flex items-start gap-1.5 text-xs text-muted mt-4">
            <Calculator className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
            Figures are calculated by Kredo from the terms you entered (reducing balance). Your lender's statement is the final word.
          </p>
        </Card>
      </div>

      {(dialog === "EMI" || dialog === "PREPAYMENT") && <PaymentDialog loan={loan} kind={dialog} onClose={() => setDialog(null)} onDone={done} />}
      {dialog === "edit" && <EditDialog loan={loan} onClose={() => setDialog(null)} onDone={done} />}
      {dialog === "close" && <ForecloseDialog loan={loan} onClose={() => setDialog(null)} onDone={done} />}
      {dialog === "remove" && (
        <ConfirmDialog danger title="Remove this loan?" confirmLabel="Remove" busy={busy} onConfirm={remove} onClose={() => setDialog(null)}
          message="The loan, its schedule and every payment recorded on it will be deleted from Kredo. This does not affect the loan with your lender." />
      )}
    </>
  );
}
