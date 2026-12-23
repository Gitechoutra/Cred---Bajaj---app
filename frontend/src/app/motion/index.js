import { startPaymentGuard } from "./paymentGuard";
import { startPointer } from "./pointer";
import { startReveal } from "./reveal";

/** Starts Kredo's motion system once, before the first render. */
export function startMotion() {
  if (window.__kredoMotion || !Element.prototype.animate || !window.IntersectionObserver) return;
  window.__kredoMotion = true;
  startPaymentGuard();
  startReveal();
  startPointer();
}
