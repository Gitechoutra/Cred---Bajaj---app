/* While a payment window (Razorpay Checkout) is open, the site keeps completely still around it: no reveals, no page
   or pointer motion, no smooth scrolling, nothing layered above it. It only watches the page for the checkout's own
   container and never touches the checkout — no styles, transforms or listeners are added to it.

   html.pay-open is set while the window is showing and removed when it closes (success, failure or dismiss). */

const CHECKOUT = ".razorpay-container, iframe[src*='razorpay.com']";

const showing = () => [...document.querySelectorAll(CHECKOUT)].some((el) => {
  const cs = getComputedStyle(el);
  return cs.display !== "none" && cs.visibility !== "hidden" && el.getClientRects().length > 0;
});

export const paymentOpen = () => document.documentElement.classList.contains("pay-open");

export function startPaymentGuard() {
  const html = document.documentElement;
  let raf = 0, hadSmooth = false;
  const check = () => {
    raf = 0;
    const open = showing();
    if (open === paymentOpen()) return;
    if (open) {
      hadSmooth = html.classList.contains("smooth-scroll");
      html.classList.remove("smooth-scroll");
      // Finish anything mid-flight, so nothing is left half-moved behind the window.
      document.getAnimations().forEach((a) => { if (a.id === "reveal") a.finish(); });
      html.classList.add("pay-open");
    } else {
      html.classList.remove("pay-open");
      if (hadSmooth) html.classList.add("smooth-scroll");
    }
  };
  const later = () => { if (!raf) raf = requestAnimationFrame(check); };

  // The checkout adds its container to <body> and shows or hides it with inline styles.
  const watched = new WeakSet();
  const styles = new MutationObserver(later);
  new MutationObserver(() => {
    document.querySelectorAll(".razorpay-container").forEach((c) => {
      if (!watched.has(c)) { watched.add(c); styles.observe(c, { attributes: true, attributeFilter: ["style", "class"] }); }
    });
    later();
  }).observe(document.body, { childList: true });
}
