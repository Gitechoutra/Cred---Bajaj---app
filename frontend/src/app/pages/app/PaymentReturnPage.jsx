import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Loader2 } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { PaymentReceipt } from "../../components/PaymentFlow";
import { Banner, Card } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";

/** Cashfree sends the browser here (return_url ?order_id=…) when checkout could not stay in the
 *  pop-up. The page asks the server to verify the order with Cashfree and shows the result —
 *  the URL itself proves nothing about the payment. */
export function PaymentReturnPage() {
  const { api } = useAuth();
  const { reload } = useApp();
  const reloadRef = useRef(reload);           // AppShell passes a new function each render
  reloadRef.current = reload;
  const [params] = useSearchParams();
  const orderId = params.get("order_id") || "";
  const [txn, setTxn] = useState(null);
  const [error, setError] = useState(orderId ? "" : "This link has no payment reference.");
  const timer = useRef(null);

  useEffect(() => {
    if (!orderId) return undefined;
    let cancelled = false;
    const poll = async (paymentId, tries = 0) => {
      const r = await api(`/payments/${paymentId}`);
      if (cancelled) return;
      if (r.ok) setTxn(r.data.payment);
      if (r.ok && ["CREATED", "PENDING"].includes(r.data.payment.status) && tries < 40) {
        timer.current = setTimeout(() => poll(paymentId, tries + 1), 3000);
      } else {
        reloadRef.current?.();
      }
    };
    api("/payments/verify", { method: "POST", body: { order_id: orderId } }).then((r) => {
      if (cancelled) return;
      if (!r.ok) { setError(r.message || "We couldn't find this payment."); return; }
      setTxn(r.data.payment);
      if (["CREATED", "PENDING"].includes(r.data.payment.status)) poll(r.data.payment.payment_id);
      else reloadRef.current?.();
    });
    return () => { cancelled = true; clearTimeout(timer.current); };
  }, [api, orderId]);

  return (
    <>
      <PageHeader title="Payment status" text="We confirm every payment directly with Cashfree." />
      <Card className="p-5 sm:p-6 max-w-xl">
        {error ? <Banner tone="error">{error}</Banner>
          : txn ? <PaymentReceipt txn={txn} />
          : (
            <div className="flex items-center justify-center gap-2 py-12 text-muted text-sm" role="status">
              <Loader2 className="w-5 h-5 animate-spin text-mint-600" aria-hidden />Checking payment status…
            </div>
          )}
        <div className="mt-6 flex flex-wrap gap-2">
          <Link to="/dashboard" className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] bg-mint-600 text-on-primary text-sm font-semibold hover:bg-mint-500">Back to dashboard</Link>
          <Link to="/dashboard/history" className="inline-flex items-center h-11 px-4 rounded-[var(--radius-control)] border border-line-strong text-fg text-sm font-semibold hover:bg-surface-2">Payment history</Link>
        </div>
      </Card>
    </>
  );
}
