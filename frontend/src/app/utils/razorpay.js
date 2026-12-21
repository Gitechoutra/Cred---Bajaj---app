/** Razorpay Checkout (https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/).
 *
 *    const end = await openRazorpay(options);      // options come from our server, already fixed to one order
 *    // end.paid   → { razorpay_payment_id, razorpay_order_id, razorpay_signature }: the server checks the signature
 *    // end.closed → closed, failed or timed out: the server asks Razorpay what really happened
 *    // null       → the window could not be loaded
 *
 *  What this window reports never decides anything: the payment's status always comes from the server. */
const SDK_URL = "https://checkout.razorpay.com/v1/checkout.js";
let pending = null;

export function loadRazorpay() {
  if (window.Razorpay) return Promise.resolve(window.Razorpay);
  if (!pending) {
    pending = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = SDK_URL;
      s.async = true;
      s.onload = () => { pending = null; resolve(window.Razorpay || null); };
      s.onerror = () => { pending = null; s.remove(); resolve(null); };
      document.body.appendChild(s);
    });
  }
  return pending;
}

const AFTER_FAILURE = 4000;           // long enough to read Razorpay's message, if it doesn't close by itself

export async function openRazorpay(options) {
  const Razorpay = await loadRazorpay();
  if (!Razorpay) return null;
  return new Promise((resolve) => {
    let rzp;
    const timers = [];
    const done = (end) => { timers.forEach(clearTimeout); resolve(end); };
    const giveUp = (ms) => timers.push(setTimeout(() => { try { rzp.close(); } catch { /* already closed */ } done({ closed: true }); }, ms));
    try {
      rzp = new Razorpay({
        ...options,
        handler: (paid) => done({ paid }),
        modal: { confirm_close: true, ondismiss: () => done({ closed: true }) },
      });
      rzp.on("payment.failed", () => giveUp(AFTER_FAILURE));
      if (options.timeout) giveUp((options.timeout + 15) * 1000);
      rzp.open();
    } catch {
      done(null);
    }
  });
}
