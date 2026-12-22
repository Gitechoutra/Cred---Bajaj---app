import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { CheckCircle2, ChevronRight, CreditCard, Layers, RefreshCw } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { BankLogo } from "../../components/BankLogo";
import { MpinDialog } from "../../components/MpinDialog";
import { SlideToPay } from "../../components/SlideToPay";
import { Badge, Banner, Button, Card, EmptyState, Row, Skeleton, inputCls } from "../../components/ui";
import { fmtDate, fmtINR } from "../../utils/format";
import { BILL_STATE } from "../../utils/bills";
import { loadCashfree } from "../../utils/cashfree";
import { openRazorpay } from "../../utils/razorpay";
import { newIdempotencyKey } from "../../utils/validation";
import { PageHeader } from "./AppShell";
import { billBadge } from "./CardsPage";

const OPEN = ["AWAITING_PAYMENT", "PROCESSING"];
const BASKET_STATE = {
  ...BILL_STATE,
  PARTLY_PAID: { label: "Partly paid", tone: "warning" },
};
const clean = (v) => String(v || "").replace(/[^\d.]/g, "");

/**
 * Several credit card bills in one payment. The customer picks cards, Kredo asks each biller for the bill, then one
 * secure checkout (UPI, net banking or debit card) collects the total. Each bill gets its own transaction ID, biller
 * payment and receipt; a bill the biller refuses is refunded on its own. Every state shown comes from the server.
 */
export function PayCardBillsPage() {
  const { api } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState({});              // card_id → true
  const [bills, setBills] = useState(null);              // fetched: card_id → bill (with bill_token)
  const [amounts, setAmounts] = useState({});
  const [review, setReview] = useState(null);
  const [busy, setBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [askMpin, setAskMpin] = useState(false);
  const [basket, setBasket] = useState(null);
  const key = useRef(newIdempotencyKey());
  const timer = useRef(null);
  useEffect(() => () => clearTimeout(timer.current), []);

  const load = useCallback(async () => {
    setError("");
    const r = await api("/bills/baskets/cards");
    if (!r.ok) { setError(r.message); return; }
    setData(r.data);
    setPicked(Object.fromEntries(r.data.cards.filter((c) => c.payable && c.bill && c.bill.status !== "PAID").map((c) => [c.card_id, true])));
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const chosen = (data?.cards || []).filter((c) => picked[c.card_id]);
  const changed = () => { setReview(null); key.current = newIdempotencyKey(); };

  const fetchBills = async () => {
    setBusy("fetch"); setNotice(""); setReview(null);
    const r = await api("/bills/baskets/cards/fetch", { method: "POST", body: { card_ids: chosen.map((c) => c.card_id) } });
    setBusy("");
    if (!r.ok) { setNotice(r.message); return; }
    const byId = Object.fromEntries(r.data.bills.map((b) => [b.card_id, b]));
    setBills(byId);
    setAmounts(Object.fromEntries(r.data.bills.filter((b) => !b.error).map((b) => {
      const kredo = Number(b.kredo_remaining || 0);
      return [b.card_id, kredo > 0 ? b.kredo_remaining : b.amount_due];
    })));
    key.current = newIdempotencyKey();
  };

  const items = () => chosen.filter((c) => bills?.[c.card_id] && !bills[c.card_id].error)
    .map((c) => ({ card_id: c.card_id, amount: clean(amounts[c.card_id]), bill_token: bills[c.card_id].bill_token }));

  const doReview = async () => {
    setBusy("review"); setNotice("");
    const r = await api("/bills/baskets/review", { method: "POST", body: { items: items() } });
    setBusy("");
    if (r.ok) setReview(r.data); else setNotice(r.message);
  };

  const poll = useCallback(async (ref, tries = 0) => {
    clearTimeout(timer.current);
    const r = await api(`/bills/baskets/${ref}`);
    if (r.ok) setBasket(r.data.basket);
    if (r.ok && OPEN.includes(r.data.basket.state) && tries < 40) timer.current = setTimeout(() => poll(ref, tries + 1), 3000);
  }, [api]);

  const pay = async (mpin) => {
    const r = await api("/bills/baskets/session", { method: "POST", body: { items: items(), mpin, idempotency_key: key.current } });
    if (r.code === "MPIN_INVALID" || r.code === "MPIN_REQUIRED") return r.message;
    setAskMpin(false);
    if (!r.ok) { setNotice(r.message); return ""; }
    const b = r.data.basket, co = r.data.checkout;
    setBasket(b);
    const first = b.payments[0].payment_id;
    const closed = async (message = "Payment cancelled. No money was taken.") => {
      const c = await api(`/bills/payments/${first}/cancel`, { method: "POST" });
      if (c.ok && c.data.payments?.every((p) => p.state === "CANCELLED")) {
        setBasket(null); setNotice(message); key.current = newIdempotencyKey(); return;
      }
      poll(b.basket_ref);
    };
    const verify = async (signed) => {
      await api("/bills/payments/verify", { method: "POST", body: { order_id: co.order_id, ...signed } });
      poll(b.basket_ref);
    };
    if (co.provider === "RAZORPAY" && co.options) {
      const end = await openRazorpay(co.options);
      if (end?.paid) await verify({ razorpay_payment_id: end.paid.razorpay_payment_id, razorpay_signature: end.paid.razorpay_signature });
      else await closed(end ? undefined : "Couldn't load the secure payment window. Check your connection and try again.");
      return "";
    }
    if (!co.payment_session_id) { poll(b.basket_ref); return ""; }
    const cashfree = await loadCashfree(co.environment);
    if (!cashfree) { await closed("Couldn't load the secure payment window. Check your connection and try again."); return ""; }
    let result;
    try { result = await cashfree.checkout({ paymentSessionId: co.payment_session_id, redirectTarget: "_modal" }); } catch { result = { error: true }; }
    if (result?.redirect) return "";
    if (result?.paymentDetails) await verify(); else await closed();
    return "";
  };

  const header = <PageHeader back={{ to: "/dashboard/cards", label: "Cards" }} title="Pay card bills together"
    text="Choose the cards, check each bill, then pay them all in one go by UPI, net banking or debit card." />;

  if (basket) return <div>{header}<BasketResult b={basket} onAgain={() => { setBasket(null); setReview(null); setBills(null); load(); }} /></div>;

  return (
    <div>
      {header}
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : data === null ? <div className="space-y-3"><Skeleton className="h-20" /><Skeleton className="h-20" /></div>
        : data.cards.length === 0 ? (
          <EmptyState icon={CreditCard} title="No linked cards" text="Link your credit cards first, then pay their bills here."
            action={<Link to="/dashboard/cards"><Button size="sm">Go to cards</Button></Link>} />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_360px] gap-6 items-start">
            <Card className="p-2 sm:p-3">
              <ul className="divide-y divide-line">
                {data.cards.map((c) => {
                  const fetched = bills?.[c.card_id];
                  const badge = billBadge(c.bill);
                  return (
                    <li key={c.card_id} className="p-3">
                      <label className={`flex items-center gap-3 ${c.payable ? "cursor-pointer" : "opacity-60"}`}>
                        <input type="checkbox" className="w-5 h-5 accent-mint-600" disabled={!c.payable || !!busy}
                          checked={!!picked[c.card_id]} onChange={(e) => { setPicked((p) => ({ ...p, [c.card_id]: e.target.checked })); setBills(null); changed(); }} />
                        <BankLogo provider={c.provider} />
                        <span className="min-w-0 flex-1">
                          <span className="block font-semibold text-fg">{c.label}</span>
                          <span className="flex flex-wrap items-center gap-1.5 mt-1 text-xs text-muted">
                            {c.bill ? <>Left to pay {fmtINR(c.bill.remaining)} · due {fmtDate(c.bill.due_date)}</> : "No bill added"}
                            {badge && <Badge tone={badge.tone}>{badge.label}</Badge>}
                            {!c.payable && <span>Kredo can't pay this bank's card bills yet</span>}
                          </span>
                        </span>
                      </label>
                      {fetched && (fetched.error
                        ? <p className="mt-2 ml-8 text-sm text-danger-fg">{fetched.error}</p>
                        : (
                          <div className="mt-3 ml-8 grid grid-cols-1 sm:grid-cols-2 gap-3 items-end">
                            <div className="text-sm">
                              <Row k="Bank says due" v={<span className="tabular">{fmtINR(fetched.amount_due)}</span>} />
                              {fetched.minimum_due && <Row k="Minimum" v={<span className="tabular">{fmtINR(fetched.minimum_due)}</span>} />}
                              {fetched.customer_name === "TEST BILL" && <p className="text-xs text-muted">Test bill (sandbox)</p>}
                            </div>
                            <label className="block text-sm">
                              <span className="font-medium text-fg">Amount to pay</span>
                              <input className={`${inputCls} mt-1 tabular`} inputMode="decimal" value={amounts[c.card_id] ?? ""}
                                disabled={!fetched.partial_allowed || !!busy}
                                onChange={(e) => { setAmounts((a) => ({ ...a, [c.card_id]: clean(e.target.value) })); changed(); }} />
                            </label>
                          </div>
                        ))}
                    </li>
                  );
                })}
              </ul>
            </Card>

            <div className="space-y-4">
              <Card className="p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-muted">All card bills</p>
                <Row k="Left to pay" v={<span className="tabular font-bold">{fmtINR(data.total_remaining)}</span>} />
                <Row k="Minimum due" v={<span className="tabular">{fmtINR(data.minimum_remaining)}</span>} />
                <Row k="Cards with a bill" v={`${data.with_bills} of ${data.cards.length}`} />
                {data.mode === "test" && <p className="text-xs text-muted mt-2">{data.gateway} test mode: no real money moves.</p>}
              </Card>
              {!data.live && <Banner tone="warning">{data.reason}</Banner>}
              {notice && <Banner tone="error">{notice}</Banner>}
              {data.live && !bills && (
                <Button className="w-full" disabled={!chosen.length} loading={busy === "fetch"} onClick={fetchBills}>
                  <RefreshCw className="w-4 h-4" aria-hidden />Get the latest bills ({chosen.length})
                </Button>
              )}
              {data.live && bills && !review && (
                <Button className="w-full" disabled={!items().length || items().some((i) => !Number(i.amount))} loading={busy === "review"} onClick={doReview}>
                  Review {items().length} bill{items().length === 1 ? "" : "s"}
                </Button>
              )}
              {review && (
                <Card className="p-4 space-y-1">
                  <p className="text-xs font-semibold uppercase tracking-wider text-muted mb-1">One payment for {review.count} bill{review.count === 1 ? "" : "s"}</p>
                  {review.bills.map((l) => (
                    <div key={l.card_id} className="text-sm">
                      <Row k={l.label} v={<span className="tabular">{fmtINR(l.total)}</span>} />
                      {Number(l.fee) + Number(l.tax) > 0 && <p className="text-xs text-muted -mt-1 text-right">{fmtINR(l.amount)} + fee {fmtINR(Number(l.fee) + Number(l.tax))}</p>}
                    </div>
                  ))}
                  <div className="border-t border-line mt-2 pt-2"><Row k="Total" strong v={<span className="tabular text-lg">{fmtINR(review.total)}</span>} /></div>
                  <p className="text-xs text-muted pt-1">
                    {review.gateway}'s secure window opens next. Pay by {review.pay_label}; a credit card can't pay a credit card bill.
                    Each bill gets its own receipt. If a bank refuses one, only that bill's amount is refunded.
                  </p>
                  <div className="pt-2"><SlideToPay label={`Slide to pay ${fmtINR(review.total)}`} onConfirm={() => setAskMpin(true)} /></div>
                </Card>
              )}
            </div>
          </div>
        )}
      {askMpin && review && (
        <MpinDialog subtitle={`Pay ${fmtINR(review.total)} · ${review.count} card bill${review.count === 1 ? "" : "s"}`} onSubmit={pay} onClose={() => setAskMpin(false)} />
      )}
    </div>
  );
}

function BasketResult({ b, onAgain }) {
  const st = BASKET_STATE[b.state] || BASKET_STATE.PROCESSING;
  const open = OPEN.includes(b.state);
  return (
    <Card className="p-5 max-w-2xl">
      <div className="flex items-center gap-3">
        {b.state === "PAID" ? <CheckCircle2 className="w-8 h-8 text-success-fg" aria-hidden /> : <Layers className="w-8 h-8 text-muted" aria-hidden />}
        <div className="flex-1">
          <p className="text-lg font-bold text-fg tabular">{fmtINR(b.total)}</p>
          <p className="text-sm text-muted">{b.payments.length} card bills · ref {b.basket_ref}</p>
        </div>
        <Badge tone={st.tone}>{st.label}</Badge>
      </div>
      {open && <p className="text-sm text-muted mt-3" aria-live="polite">Checking with the payment provider and the banks… please don't pay again.</p>}
      <ul className="divide-y divide-line mt-4">
        {b.payments.map((p) => {
          const s = BILL_STATE[p.state] || BILL_STATE.PROCESSING;
          return (
            <li key={p.payment_id}>
              <Link to={`/dashboard/bill-pay/payments/${p.payment_id}`} className="flex items-center gap-3 py-3 hover:bg-surface-2 rounded-lg px-2">
                <span className="flex-1 min-w-0">
                  <span className="block font-medium text-fg">{p.biller_name} · {p.account_label}</span>
                  <span className="block text-xs text-muted">{p.transaction_id}{p.refund_status && p.refund_status !== "NONE" ? ` · refund ${p.refund_status.toLowerCase()}` : ""}</span>
                </span>
                <span className="tabular text-sm">{fmtINR(p.total)}</span>
                <Badge tone={s.tone}>{s.label}</Badge>
                <ChevronRight className="w-4 h-4 text-subtle" aria-hidden />
              </Link>
            </li>
          );
        })}
      </ul>
      {!open && <div className="mt-4"><Button variant="secondary" onClick={onAgain}>Done</Button></div>}
    </Card>
  );
}
