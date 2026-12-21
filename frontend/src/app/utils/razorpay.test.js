import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { openRazorpay } from "./razorpay";

const options = { key: "rzp_test_x", order_id: "order_1", amount: 145000, timeout: 600 };
let rzp;

beforeEach(() => {
  vi.useFakeTimers();
  globalThis.window = {
    Razorpay: class {
      constructor(o) { this.o = o; this.on = (e, f) => { this[e] = f; }; this.open = vi.fn(); this.close = vi.fn(); rzp = this; }
    },
  };
});
afterEach(() => { vi.useRealTimers(); delete globalThis.window; });
const opened = async () => { const end = openRazorpay(options); await vi.advanceTimersByTimeAsync(0); return { end }; };

describe("openRazorpay", () => {
  it("opens the server's order and hands back the signed answer", async () => {
    const { end } = await opened();
    expect(rzp.open).toHaveBeenCalledOnce();
    expect(rzp.o).toMatchObject(options);
    const answer = { razorpay_payment_id: "pay_1", razorpay_order_id: "order_1", razorpay_signature: "s" };
    rzp.o.handler(answer);
    expect(await end).toEqual({ paid: answer });
  });
  it("reports a closed window, never a payment", async () => {
    const { end } = await opened();
    rzp.o.modal.ondismiss();
    expect(await end).toEqual({ closed: true });
  });
  it("closes after a failed payment", async () => {
    const { end } = await opened();
    rzp["payment.failed"]({});
    await vi.advanceTimersByTimeAsync(4000);
    expect(await end).toEqual({ closed: true });
    expect(rzp.close).toHaveBeenCalled();
  });
  it("gives up when the time is over", async () => {
    const { end } = await opened();
    await vi.advanceTimersByTimeAsync(615000);
    expect(await end).toEqual({ closed: true });
  });
  it("is null when Razorpay cannot open", async () => {
    window.Razorpay = class { constructor() { throw new Error("bad key"); } };
    expect(await openRazorpay(options)).toBeNull();
  });
});
