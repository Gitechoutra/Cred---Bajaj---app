/** Bills & Payments helpers. Field rules mirror backend/portal/helpers/bill_forms.py (the server
 *  re-validates everything). Pure functions (unit-tested). */

/** The gateway a payment was made with (payment.provider). */
export const gatewayName = (provider) => ({ RAZORPAY: "Razorpay", CASHFREE: "Cashfree" }[provider] || "Payment gateway");

export const BILL_STATE = {
  PAID: { label: "Paid", tone: "success" },
  PROCESSING: { label: "Processing", tone: "warning" },
  AWAITING_PAYMENT: { label: "Awaiting payment", tone: "neutral" },
  FAILED: { label: "Failed", tone: "danger" },
  CANCELLED: { label: "Cancelled", tone: "neutral" },
};

export const DUE_STATE = {
  OVERDUE: { label: "Overdue", tone: "danger" },
  DUE_TODAY: { label: "Due today", tone: "danger" },
  DUE_SOON: { label: "Due soon", tone: "warning" },
  UPCOMING: { label: "Upcoming", tone: "neutral" },
};

const RX = {
  mobile: /^[6-9]\d{9}$/,
  email: /^[A-Za-z0-9._%+'-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$/,
  upi: /^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9]{1,63}$/,
  bank_account: /^\d{9,18}$/,
  ifsc: /^[A-Z]{4}0[A-Z0-9]{6}$/,
  pan: /^[A-Z]{3}[PCHFATBLJG][A-Z]\d{4}[A-Z]$/,
  vehicle: /^([A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}|\d{2}BH\d{4}[A-Z]{1,2})$/,
  digits4: /^\d{4}$/,
  name: /^[A-Za-z][A-Za-z .'-]{1,79}$/,
  ref: /^[A-Za-z0-9/-]{2,30}$/,
};
const MSG = {
  mobile: "Enter a valid 10-digit mobile number.", email: "Enter a valid email address.",
  upi: "Enter a valid UPI ID (like name@bank).", bank_account: "Enter a valid bank account number (9 to 18 digits).",
  ifsc: "Enter a valid 11-character IFSC (like HDFC0001234).", pan: "Enter a valid PAN (like ABCPE1234F).",
  vehicle: "Enter a valid vehicle number (like MH12AB1234).", digits4: "Enter exactly 4 digits.",
  name: "Enter a valid name.", ref: "Use letters, numbers, / and - only.",
};

const compact = (v) => String(v ?? "").replace(/[\s-]/g, "").toUpperCase();

/** Normalise what the user typed into the value the server expects. */
export function normalizeField(type, v) {
  const s = String(v ?? "").trim();
  if (type === "mobile") return s.replace(/\D/g, "").slice(-10);
  if (["ifsc", "pan", "vehicle", "ref", "account"].includes(type)) return compact(s);
  if (type === "bank_account") return s.replace(/\s/g, "");
  if (["email", "upi"].includes(type)) return s.toLowerCase();
  return s.replace(/\s+/g, " ");
}

/** Whether a field applies given the other values (e.g. UPI ID only when paying to UPI). */
export const fieldVisible = (f, values) => !f.required_if || values[f.required_if[0]] === f.required_if[1];

/** Error for one field ("" when valid). `biller` supplies the account label / pattern. */
export function validateField(f, raw, { values = {}, biller = null, amount = null } = {}) {
  if (!fieldVisible(f, values)) return "";
  const v = normalizeField(f.type, raw);
  const required = f.required || f.required_if || (f.required_over && Number(amount) > f.required_over);
  if (!v) {
    if (!required) return "";
    return ["select", "state", "biller"].includes(f.type) ? `Choose the ${f.label.toLowerCase()}.`
      : `Enter the ${f.label.charAt(0).toLowerCase()}${f.label.slice(1)}.`;
  }
  if (RX[f.type]) return RX[f.type].test(v) ? "" : MSG[f.type];
  if (f.type === "account") {
    const label = biller?.account_label || f.label;
    const rx = new RegExp(`^(?:${biller?.account_pattern || "[A-Za-z0-9/-]{4,25}"})$`, "i");
    return rx.test(v) && v.length <= 40 ? "" : `Enter a valid ${label.toLowerCase()}.${biller?.account_hint ? ` (${biller.account_hint})` : ""}`;
  }
  if (f.type === "day") return Number.isInteger(Number(v)) && Number(v) >= 1 && Number(v) <= 28 ? "" : "Choose a day between 1 and 28.";
  if (f.type === "text") return v.length <= (f.max_len || 200) && v.length >= 2 ? "" : `Keep it between 2 and ${f.max_len || 200} characters.`;
  if (f.type === "select") return f.options.some((o) => o[0] === v) ? "" : `Choose the ${f.label.toLowerCase()}.`;
  return "";
}

/** All errors for a category form. */
export function validateForm(category, values, { biller = null, amount = null } = {}) {
  const errors = {};
  for (const f of category.fields) {
    if (f.type === "biller") {
      if (!values.biller) errors.biller = `Choose the ${f.label.toLowerCase()}.`;
      continue;
    }
    const e = validateField(f, values[f.key], { values, biller, amount });
    if (e) errors[f.key] = e;
  }
  return errors;
}

/** The details object sent to the server (biller excluded, hidden fields dropped, values normalised). */
export function detailsFrom(category, values) {
  const out = {};
  for (const f of category.fields) {
    if (f.type === "biller" || !fieldVisible(f, values)) continue;
    const v = normalizeField(f.type, values[f.key]);
    if (v !== "") out[f.key] = f.type === "day" ? Number(v) : v;
  }
  return out;
}

/** Amount check against the category limits and a fetched bill's rules. */
export function validateBillAmount(raw, category, bill = null) {
  const s = String(raw ?? "").replace(/,/g, "").trim();
  if (!s) return "Enter the amount to pay.";
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return "Enter a valid amount (up to 2 decimals).";
  const n = Number(s);
  if (bill && !category.amount_entered) {
    if (!bill.partial_allowed && n !== Number(bill.amount)) return `This biller accepts only the full amount due (₹${Number(bill.amount).toLocaleString("en-IN")}).`;
    if (bill.partial_allowed && bill.min_amount && n < Number(bill.min_amount)) return `Pay at least ₹${Number(bill.min_amount).toLocaleString("en-IN")}.`;
  }
  if (n < category.min_amount || n > category.max_amount) {
    return `Enter an amount between ₹${category.min_amount.toLocaleString("en-IN")} and ₹${category.max_amount.toLocaleString("en-IN")}.`;
  }
  return "";
}

/** "Due in 3 days" / "2 days overdue" for a YYYY-MM-DD date. */
export function dueText(iso, today = new Date()) {
  if (!iso) return "";
  const a = new Date(`${iso}T00:00:00`);
  const b = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  const d = Math.round((a - b) / 86400000);
  return d < 0 ? `${-d} day${d === -1 ? "" : "s"} overdue` : d === 0 ? "Due today" : `Due in ${d} day${d === 1 ? "" : "s"}`;
}

/** Map a linked credit card (from /cards) to its credit-card-bill biller code. */
export const cardBillerCode = (card) => `CREDIT_CARD:${card?.provider?.code || ""}`;
