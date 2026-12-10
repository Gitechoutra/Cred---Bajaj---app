/** Labels for loan and EMI dates. Pure functions (unit-tested). */

import { daysUntil } from "./format";

export const dueLabel = (days) => (days === null || days === undefined ? ""
  : days < 0 ? `${-days} day${days === -1 ? "" : "s"} overdue`
  : days === 0 ? "Due today" : `Due in ${days} day${days === 1 ? "" : "s"}`);

/** EMI payment status of a tracked loan. */
export function emiStatus(loan, today = new Date()) {
  const days = loan.next_due_date ? daysUntil(loan.next_due_date, today) : null;
  if (loan.loan_status === "OVERDUE" || (days !== null && days < 0)) return { label: "Overdue", tone: "danger" };
  if (days === 0) return { label: "Due today", tone: "danger" };
  if (days !== null) return days <= 5 ? { label: "Due soon", tone: "warning" } : { label: "Upcoming", tone: "neutral" };
  return { label: "No date", tone: "neutral" };
}
