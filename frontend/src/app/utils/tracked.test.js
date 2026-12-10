import { describe, expect, it } from "vitest";
import { loanName, loanTotals, toLoanLike } from "./tracked";

const t = (x) => toLoanLike({ id: "a1", lender_name: "HDFC", status: "ACTIVE", outstanding_principal: "1000.00", emi_amount: "100.00",
  next_due_amount: "90.00", overdue_count: 0, overdue_amount: "0.00", ...x });

describe("tracked loans", () => {
  it("names a loan by nickname, then product", () => {
    expect(loanName({ nickname: "Bike", product_name: "Two-Wheeler Loan" })).toBe("Bike");
    expect(loanName({ product_name: "Two-Wheeler Loan" })).toBe("Two-Wheeler Loan");
  });
  it("links to the loan's own page", () => expect(t({}).href).toBe("/dashboard/tracked/a1"));
  it("totals open loans only", () => {
    expect(loanTotals([t({}), t({ overdue_count: 2, overdue_amount: "180.00" }), t({ status: "CLOSED" })]))
      .toEqual({ count: 2, outstanding: 2000, monthly: 180, overdue: 180, overdueCount: 1 });
  });
});
