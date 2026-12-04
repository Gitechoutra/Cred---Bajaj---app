import { describe, expect, it } from "vitest";
import { calcEmi, emiBreakdown, emisFallenDue } from "./emi";
import { loanHref, toLoanLike } from "./tracked";
import { groupByProduct, EMI_TYPES, LOAN_TYPES, OTHER_EMI, OTHER_LOAN } from "./products";

describe("EMI calculator", () => {
  it("matches bank calculators (same figures as the server)", () => {
    expect(calcEmi(500000, 10.5, 60)).toBe(10747);
    expect(calcEmi(100000, 12, 12)).toBe(8885);
    expect(calcEmi("25,00,000", "8.5", 240)).toBe(21696);
    expect(calcEmi(60000, 0, 12)).toBe(5000);
  });

  it("rejects invalid input", () => {
    expect(calcEmi(0, 10, 12)).toBeNull();
    expect(calcEmi(1000, -1, 12)).toBeNull();
    expect(calcEmi(1000, 10, 0)).toBeNull();
    expect(calcEmi("abc", 10, 12)).toBeNull();
  });

  it("breaks down interest and total payable", () => {
    const b = emiBreakdown(100000, 12, 12);
    expect(b.emi).toBe(8885);
    expect(b.instalments).toBe(12);
    expect(b.totalInterest).toBeCloseTo(6618.4, 0);
    expect(b.totalPayable).toBeCloseTo(100000 + b.totalInterest, 2);
    expect(emiBreakdown(100000, 12, 12, 500)).toBeNull();          // EMI below the interest
  });

  it("counts EMIs that have fallen due", () => {
    const today = new Date(2026, 2, 20);                            // 20 Mar 2026
    expect(emisFallenDue("2026-01-10", 12, today)).toBe(3);
    expect(emisFallenDue("2026-03-25", 12, today)).toBe(0);
    expect(emisFallenDue("2025-01-31", 6, today)).toBe(6);
  });
});

describe("tracked loans", () => {
  const t = { id: "abc", category: "LOAN", product_name: "Personal Loan", lender_name: "HDFC Bank", account_last4: "4821",
    status: "OVERDUE", principal: "100000.00", outstanding_principal: "60000.00", emi_amount: "8885.00",
    next_due_amount: "8885.00", next_due_date: "2026-03-10" };

  it("look like linked loans and open their own page", () => {
    const l = toLoanLike(t);
    expect(l.loan_status).toBe("OVERDUE");
    expect(l.provider_name).toBe("HDFC Bank");
    expect(l.masked_number).toBe("••4821");
    expect(loanHref(l)).toBe("/dashboard/tracked/abc");
    expect(loanHref({ loan_id: "x" }, "emi")).toBe("/dashboard/emis/x");
  });

  it("land on their product tile in both grids", () => {
    const loan = toLoanLike(t);
    const phone = toLoanLike({ ...t, id: "p", category: "EMI", product_name: "Mobile Phone EMI" });
    expect(groupByProduct([loan], LOAN_TYPES, OTHER_LOAN)[0].key).toBe("personal");
    expect(groupByProduct([loan], EMI_TYPES, OTHER_EMI)[0].key).toBe("personal");
    expect(groupByProduct([phone], EMI_TYPES, OTHER_EMI)[0].key).toBe("mobile");
  });
});
