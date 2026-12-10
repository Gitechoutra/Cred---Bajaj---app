import { describe, expect, it } from "vitest";
import { detailsPayload, evaluateProduct, inr, limitErrors, ruleFor, tenureRange } from "./loanProducts";

// Trimmed copies of the server's rules (portal/helpers/loan_products.py).
const f = (key, label, type, required = false, extra = {}) => ({ key, label, type, required, ...extra });
const BIKE = {
  name: "Two-Wheeler Loan", funding: "down", amount: [10000, 2500000], tenure: [6, 60], rate: [9, 28],
  fields: [f("price", "On-road price", "money", true), f("down_payment", "Down payment", "money")], ltv: [[null, 0.95]],
};
const HOME = {
  name: "Home Loan", funding: "property", amount: [100000, 100000000], tenure: [12, 360], rate: [7.5, 12],
  fields: [f("property_value", "Property value", "money", true)], ltv: [[3000000, 0.9], [7500000, 0.8], [null, 0.75]],
};
const GOLD = {
  name: "Gold Loan", funding: "gold", amount: [1000, 20000000], tenure: [3, 48], rate: [8.5, 26],
  fields: [f("gold_grams", "Gold weight (grams)", "decimal", true),
    f("purity", "Purity", "select", true, { options: [["22", "22 carat"], ["24", "24 carat"], ["18", "18 carat"]] }),
    f("gold_rate", "Gold rate", "money", true)],
  ltv: [[250000, 0.85], [500000, 0.8], [null, 0.75]],
};
const EDU = {
  name: "Education Loan", funding: "moratorium", amount: [50000, 20000000], tenure: [12, 180], rate: [8, 16],
  fields: [f("course_months", "Course length (months)", "number", true),
    f("grace_months", "Grace period", "select", true, { options: [["6", "6"], ["12", "12"], ["0", "None"]] }),
    f("moratorium_interest", "Interest during the course", "select", true,
      { options: [["capitalised", "Added"], ["paid", "Paid"]] })],
};
const PERSONAL = {
  name: "Personal Loan", funding: "income", amount: [5000, 5000000], tenure: [3, 96], rate: [9.99, 24], foir: 0.5,
  fields: [f("monthly_income", "Net monthly income", "money"), f("existing_emis", "Other EMIs you pay", "money")],
};

describe("evaluateProduct", () => {
  it("works out a vehicle loan from the price and the down payment", () => {
    const r = evaluateProduct(BIKE, { price: "1,20,000", down_payment: "20000" }, "", 12, 24);
    expect(r.principal).toBe(100000);
    expect(r.derived).toBe(true);
    expect(r.checks[0]).toEqual({ ok: true, text: "Financing 83% of the price" });
    expect(evaluateProduct(BIKE, { price: "50000", down_payment: "60000" }).errors.down_payment).toMatch(/less than the price/);
    expect(evaluateProduct(BIKE, {}).errors.price).toBe("Enter the on-road price.");
  });

  it("checks a home loan's loan-to-value against the RBI tier for its size", () => {
    expect(evaluateProduct(HOME, { property_value: "50,00,000" }, 4000000, 8.5, 240).checks[0].ok).toBe(true);   // 80% ≤ 80%
    const over = evaluateProduct(HOME, { property_value: "3000000" }, 2800000, 8.5, 240).checks[0];           // 93% > 90%
    expect(over.ok).toBe(false);
    expect(over.text).toContain(inr(2700000));
  });

  it("values gold and applies the RBI LTV tiers", () => {
    const r = evaluateProduct(GOLD, { gold_grams: "40", purity: "22", gold_rate: "7200" }, 220000, 10, 12);
    expect(r.checks[0]).toEqual({ ok: true, text: `Gold worth ${inr(264000)}: up to ${inr(224400)} can be lent (RBI LTV)` });
    expect(Object.keys(evaluateProduct(GOLD, { gold_grams: "x", purity: "21" }).errors).sort()).toEqual(["gold_grams", "gold_rate", "purity"]);
  });

  it("adds moratorium interest to an education loan only when it is capitalised", () => {
    const d = { course_months: "24", grace_months: "12", moratorium_interest: "capitalised" };
    expect(evaluateProduct(EDU, d, 1000000, 10, 120).principal).toBe(1300000);
    expect(evaluateProduct(EDU, { ...d, moratorium_interest: "paid" }, 1000000, 10, 120).principal).toBe(1000000);
  });

  it("checks a personal loan against 50% of income, and warns about unusual rates", () => {
    const ok = evaluateProduct(PERSONAL, { monthly_income: "100000" }, 500000, 12, 36);
    expect(ok.checks).toHaveLength(1);
    expect(ok.checks[0].ok).toBe(true);
    const tight = evaluateProduct(PERSONAL, { monthly_income: "20000", existing_emis: "8000" }, 500000, 30, 36);
    expect(tight.checks.map((c) => c.ok)).toEqual([false, false]);
    expect(tight.checks[1].text).toMatch(/outside the typical 9.99%–24%/);
  });
});

describe("limits and helpers", () => {
  it("applies each type's own amount and tenure limits", () => {
    expect(limitErrors(PERSONAL, 300000, 240).tenure).toBe("A personal loan runs 3 to 96 months.");
    expect(limitErrors(HOME, 4000000, 240)).toEqual({});
    expect(limitErrors(BIKE, 5000, 24).principal).toMatch(/₹10,000 to ₹25,00,000/);
  });

  it("formats tenure ranges and picks rules", () => {
    expect(tenureRange([12, 360])).toBe("1 year to 30 years");
    expect(tenureRange([3, 96])).toBe("3 months to 8 years");
    const products = { LOAN: { home: HOME, other: PERSONAL } };
    expect(ruleFor(products, "LOAN", "home")).toBe(HOME);
    expect(ruleFor(products, "LOAN", "x")).toBe(PERSONAL);
    expect(ruleFor(null, "LOAN", "home")).toBe(null);
  });

  it("sends only the type's own fields", () => {
    expect(detailsPayload(BIKE, { price: "1,20,000", down_payment: "", junk: "1" })).toEqual({ price: "120000" });
  });
});
