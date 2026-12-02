/** Loads Cashfree's browser SDK (v3) on demand and returns a checkout instance.
 *  https://www.cashfree.com/docs/payments/online/web/redirect
 *
 *    const cf = await loadCashfree("sandbox" | "production");
 *    const result = await cf.checkout({ paymentSessionId, redirectTarget: "_modal" });
 *    // result.error → closed / failed, result.redirect → going to return_url, result.paymentDetails → completed
 *
 *  The result only tells us the pop-up finished: the payment's real status always comes from the
 *  server, which asks Cashfree directly. */
const SDK_URL = "https://sdk.cashfree.com/js/v3/cashfree.js";
let pending = null;

function loadScript() {
  if (window.Cashfree) return Promise.resolve(window.Cashfree);
  if (!pending) {
    pending = new Promise((resolve) => {
      const s = document.createElement("script");
      s.src = SDK_URL;
      s.async = true;
      s.onload = () => { pending = null; resolve(window.Cashfree || null); };
      s.onerror = () => { pending = null; s.remove(); resolve(null); };
      document.body.appendChild(s);
    });
  }
  return pending;
}

/** Resolves to a Cashfree instance for the environment, or null if the SDK could not be loaded. */
export async function loadCashfree(environment) {
  const factory = await loadScript();
  if (!factory) return null;
  try {
    return factory({ mode: environment === "production" ? "production" : "sandbox" });
  } catch {
    return null;
  }
}

/** Warm the SDK while the user reviews the payment. */
export const preloadCashfree = () => { loadScript(); };
