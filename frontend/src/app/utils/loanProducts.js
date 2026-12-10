/**
 * Per-loan-type maths for the "Add a loan" form. The rules themselves (fields, limits, rates, LTV caps,
 * eligibility) come from the server — GET /v1/tracked-loans/products, portal/helpers/loan_products.py —
 * which also re-checks everything on save. This file mirrors only the arithmetic, so the form can show the
 * amount financed and the eligibility checks as the user types.
 */

const num = (v) => {
  if (v === null || v === undefined || String(v).trim() === "") return null;
  const n = Number(String(v).replace(/,/g, "").trim());
  return Number.isFinite(n) ? n : null;
};
const r2 = (x) => Math.round(x * 100) / 100;

/** ₹ with Indian digit grouping, whole rupees (₹12,34,567). */
export const inr = (x) => `₹${Math.round(Number(x) || 0).toLocaleString("en-IN")}`;

/** The rules for a form's (category, product_key), falling back to the "other" rules. */
export function ruleFor(products, category, productKey) {
  const cat = products?.[category];
  return cat?.[productKey] || cat?.other || null;
}

export function ltvCap(tiers, amount) {
  for (const [upto, ltv] of tiers) if (upto === null || amount <= upto) return ltv;
  return tiers[tiers.length - 1][1];
}

/** The largest loan an EMI of `emi` repays over `months` at `annualRate` % a year. */
export function maxLoanForEmi(emi, annualRate, months) {
  const r = Number(annualRate) / 1200;
  if (!r) return emi * months;
  return (emi * (1 - (1 + r) ** -months)) / r;
}

const lower = (s) => s.charAt(0).toLowerCase() + s.slice(1);

/**
 * Validate a type's own fields and work out its figures.
 * Returns { principal, checks: [{ok, text}], errors: {field: message}, derived: bool }.
 */
export function evaluateProduct(rule, raw = {}, principal, rate, months) {
  const out = { principal: num(principal), checks: [], errors: {}, derived: false };
  if (!rule) return out;
  const vals = {};
  for (const f of rule.fields) {
    const v = raw[f.key];
    if (v === undefined || v === null || String(v).trim() === "") {
      if (f.required) out.errors[f.key] = f.type === "select" ? `Choose the ${f.label.toLowerCase()}.` : `Enter the ${lower(f.label)}.`;
      continue;
    }
    if (f.type === "select") {
      if (!f.options.some(([k]) => k === String(v))) { out.errors[f.key] = `Choose the ${f.label.toLowerCase()}.`; continue; }
      vals[f.key] = String(v);
    } else {
      const n = num(v);
      if (n === null || n < 0 || n > 1e10) { out.errors[f.key] = `Enter a valid ${f.label.toLowerCase()}.`; continue; }
      if (f.type === "number" && !Number.isInteger(n)) { out.errors[f.key] = `Enter a whole number for the ${f.label.toLowerCase()}.`; continue; }
      vals[f.key] = n;
    }
  }
  if (Object.keys(out.errors).length) return out;

  let p = out.principal;
  const rt = num(rate);
  const push = (ok, text) => out.checks.push({ ok, text });

  switch (rule.funding) {
    case "down": {
      const price = vals.price, down = vals.down_payment || 0;
      if (!(price > 0)) out.errors.price = "Enter the price.";
      else if (down >= price) out.errors.down_payment = "The down payment must be less than the price.";
      else {
        p = r2(price - down);
        out.derived = true;
        if (rule.ltv) {
          const cap = ltvCap(rule.ltv, price);
          const ok = p <= price * cap;
          push(ok, `Financing ${Math.round((p / price) * 100)}% of the price` +
            (ok ? "" : ` — lenders usually fund up to ${Math.round(cap * 100)}% (down payment of at least ${inr(price * (1 - cap))})`));
        }
      }
      break;
    }
    case "property": {
      if (!p) break;
      const value = vals.property_value;
      if (!(value > 0)) { out.errors.property_value = "Enter the property value."; break; }
      const cap = ltvCap(rule.ltv, p);
      const ltv = p / value;
      push(ltv <= cap, `Loan-to-value ${Math.round(ltv * 100)}%` + (ltv <= cap
        ? ` — within the ${Math.round(cap * 100)}% limit`
        : ` — above the ${Math.round(cap * 100)}% limit: lenders lend at most ${inr(value * cap)} on this property`));
      break;
    }
    case "gold": {
      const value = (vals.gold_grams * Number(vals.purity)) / 24 * vals.gold_rate;
      let best = 0;
      for (const [upto, ltv] of rule.ltv) best = Math.max(best, upto === null ? value * ltv : Math.min(value * ltv, upto));
      if (p) push(p <= best, `Gold worth ${inr(value)}: up to ${inr(best)} can be lent (RBI LTV)` + (p <= best ? "" : " — this loan is above that"));
      else push(true, `Gold worth ${inr(value)}: up to ${inr(best)} can be lent (RBI LTV)`);
      break;
    }
    case "securities": {
      const cap = rule.ltv_by_type[vals.security_type];
      const best = vals.portfolio_value * cap;
      const head = `Up to ${inr(best)} (${Math.round(cap * 100)}% of the securities)`;
      push(!p || p <= best, head + (p && p > best ? " — this loan is above that" : ""));
      break;
    }
    case "moratorium": {
      if (!p || rt === null) break;
      const m = Number(vals.course_months) + Number(vals.grace_months);
      if (m > 120) { out.errors.course_months = "The course and grace period can be at most 10 years."; break; }
      const interest = r2((p * rt) / 100 * (m / 12));
      if (vals.moratorium_interest === "capitalised") {
        p = r2(p + interest);
        out.derived = true;
        push(true, `${inr(interest)} interest over the ${m}-month moratorium is added: you repay ${inr(p)}`);
      } else {
        push(true, `Interest of ${inr(interest / m)} a month during the ${m}-month moratorium, then EMIs on ${inr(p)}`);
      }
      break;
    }
    case "income": {
      if (!p || rt === null || !months || !vals.monthly_income) break;
      const room = vals.monthly_income * rule.foir - (vals.existing_emis || 0);
      const best = room > 0 ? Math.max(0, maxLoanForEmi(room, rt, months)) : 0;
      push(p <= best, `At ${Math.round(rule.foir * 100)}% of income for EMIs you can borrow about ${inr(best)} over ${months} months` +
        (p <= best ? "" : " — this loan is above that"));
      break;
    }
    case "business": {
      if (vals.annual_turnover !== undefined) {
        const ok = vals.annual_turnover >= rule.min_turnover;
        push(ok, `Turnover ${inr(vals.annual_turnover)}${ok ? " meets" : " is below"} the usual ${inr(rule.min_turnover)} minimum`);
      }
      if (vals.vintage_years !== undefined) {
        const ok = vals.vintage_years >= rule.min_vintage;
        push(ok, `${vals.vintage_years} years in business${ok ? " meets" : " is below"} the usual ${rule.min_vintage}-year minimum`);
      }
      break;
    }
    default:
  }
  if (rt !== null && !(rt >= rule.rate[0] && rt <= rule.rate[1])) {
    push(false, `${rt}% is outside the typical ${rule.rate[0]}%–${rule.rate[1]}% for a ${rule.name.toLowerCase()} — check your loan agreement`);
  }
  out.principal = p;
  return out;
}

/** The type's hard limits on the amount and the tenure (the server enforces the same). */
export function limitErrors(rule, principal, months) {
  const e = {};
  if (!rule) return e;
  const [alo, ahi] = rule.amount;
  if (principal !== null && principal !== undefined && !(principal >= alo && principal <= ahi)) {
    e.principal = `A ${rule.name.toLowerCase()} can be ${inr(alo)} to ${inr(ahi)}.`;
  }
  const [tlo, thi] = rule.tenure;
  if (months && !(months >= tlo && months <= thi)) e.tenure = `A ${rule.name.toLowerCase()} runs ${tlo} to ${thi} months.`;
  return e;
}

/** "6 months to 8 years" style text for a tenure range in months. */
export function tenureRange([lo, hi]) {
  const t = (m) => (m % 12 === 0 && m >= 12 ? `${m / 12} year${m === 12 ? "" : "s"}` : `${m} months`);
  return `${t(lo)} to ${t(hi)}`;
}

/** The details to send for the type: only its own fields, as entered. */
export function detailsPayload(rule, raw) {
  const out = {};
  for (const f of rule?.fields || []) {
    const v = raw[f.key];
    if (v !== undefined && String(v).trim() !== "") out[f.key] = String(v).replace(/,/g, "").trim();
  }
  return out;
}
