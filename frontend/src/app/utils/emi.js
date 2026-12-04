/** EMI calculator for instant feedback while typing (reducing balance). It mirrors
 *  backend/portal/helpers/emi.py; the server's figures are the ones stored and shown
 *  for a tracked loan. Pure functions (unit-tested). Amounts are worked in paise. */

const toNum = (v) => {
  const n = Number(String(v ?? "").replace(/,/g, "").trim());
  return Number.isFinite(n) ? n : NaN;
};

/** Monthly EMI in rupees, rounded up to the rupee (as lenders do); null for invalid input. */
export function calcEmi(principal, annualRate, months) {
  const p = toNum(principal), rate = toNum(annualRate), n = Math.trunc(toNum(months));
  if (!(p > 0) || !(rate >= 0) || !(n > 0)) return null;
  const r = rate / 1200;
  const emi = r === 0 ? p / n : (p * r * (1 + r) ** n) / ((1 + r) ** n - 1);
  return Math.ceil(emi - 1e-9);
}

/** EMI, total interest, total payable and the number of instalments for a loan. */
export function emiBreakdown(principal, annualRate, months, emiOverride) {
  const p = toNum(principal), rate = toNum(annualRate);
  const emi = emiOverride ? toNum(emiOverride) : calcEmi(principal, annualRate, months);
  if (!emi || !(p > 0) || !(rate >= 0)) return null;
  const r = rate / 1200;
  let bal = Math.round(p * 100), interest = 0, k = 0;
  const emiP = Math.round(emi * 100);
  while (bal > 0 && k < 600) {
    const i = Math.round(bal * r);
    const pay = bal + i <= emiP ? bal + i : emiP;
    if (pay - i <= 0) return null;                 // EMI below the month's interest: never repaid
    interest += i; bal -= pay - i; k += 1;
  }
  return { emi, totalInterest: interest / 100, totalPayable: p + interest / 100, instalments: k };
}

/** Months between the first EMI date and today whose due date has passed (≥ 0). */
export function emisFallenDue(firstEmiDate, months, today = new Date()) {
  if (!firstEmiDate) return 0;
  const [y, m, d] = firstEmiDate.split("-").map(Number);
  if (!y || !m || !d) return 0;
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  let count = 0;
  for (let k = 0; k < (Number(months) || 0); k += 1) {
    const last = new Date(y, m - 1 + k + 1, 0).getDate();
    const due = new Date(y, m - 1 + k, Math.min(d, last));
    if (due <= t) count += 1; else break;
  }
  return count;
}
