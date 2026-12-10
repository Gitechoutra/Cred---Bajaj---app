import { describe, expect, it } from "vitest";
import { dueLabel, emiStatus } from "./loans";

const today = new Date(2026, 9, 27);
const a = { next_due_date: "2026-11-05", loan_status: "ACTIVE" };

describe("EMI status", () => {
  it("follows the due date and the loan's state", () => {
    expect(emiStatus({ ...a, loan_status: "OVERDUE" }, today).label).toBe("Overdue");
    expect(emiStatus({ ...a, next_due_date: "2026-10-20" }, today).label).toBe("Overdue");
    expect(emiStatus({ ...a, next_due_date: "2026-10-27" }, today).label).toBe("Due today");
    expect(emiStatus({ ...a, next_due_date: "2026-10-30" }, today).label).toBe("Due soon");
    expect(emiStatus(a, today).label).toBe("Upcoming");
    expect(emiStatus({}, today).label).toBe("No date");
  });
  it("labels days", () => {
    expect(dueLabel(-1)).toBe("1 day overdue");
    expect(dueLabel(0)).toBe("Due today");
    expect(dueLabel(3)).toBe("Due in 3 days");
    expect(dueLabel(null)).toBe("");
  });
});
