/** Loans the customer tracks themselves (/tracked-loans), with the few extra fields the list pages use. */
export function toLoanLike(t) {
  return {
    ...t,
    loan_id: t.id,
    href: `/dashboard/tracked/${t.id}`,
    provider_name: t.lender_name,
    masked_number: t.account_last4 ? `••${t.account_last4}` : "",
    loan_status: t.status,
    emi_amount: t.next_due_amount ?? t.emi_amount,
  };
}

/** Display name: the customer's nickname, else the product name. */
export const loanName = (l) => l.nickname || l.product_name || "Loan";

/** Every loan and EMI the customer tracks. */
export async function loadLoans(api) {
  const r = await api("/tracked-loans");
  return r.ok ? { ok: true, loans: r.data.loans.map(toLoanLike) } : { ok: false, message: r.message };
}

/** Totals for the top of the Loans page. Closed loans don't count. */
export function loanTotals(loans) {
  const open = loans.filter((l) => l.loan_status !== "CLOSED");
  const sum = (f) => open.reduce((n, l) => n + Number(f(l) || 0), 0);
  return {
    count: open.length,
    outstanding: sum((l) => l.outstanding_principal),
    monthly: sum((l) => l.emi_amount),
    overdue: sum((l) => l.overdue_amount),
    overdueCount: open.filter((l) => l.overdue_count > 0).length,
  };
}
