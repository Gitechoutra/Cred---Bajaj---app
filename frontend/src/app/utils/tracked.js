/** Loans the customer tracks themselves (/tracked-loans), shaped like lender-linked
 *  loans (/loans) so the Home grids, Loans, EMIs and Bills pages treat both alike. */

/** A tracked loan as a loan-like object. `tracked: true` and `href` tell the UI apart. */
export function toLoanLike(t) {
  return {
    ...t,
    tracked: true,
    loan_id: `t-${t.id}`,
    href: `/dashboard/tracked/${t.id}`,
    provider_name: t.lender_name,
    masked_number: t.account_last4 ? `••${t.account_last4}` : "",
    loan_status: t.status,
    sanctioned_amount: t.principal,
    outstanding_balance: t.outstanding_principal,
    emi_amount: t.next_due_amount ?? t.emi_amount,
    next_due_date: t.next_due_date,
  };
}

/** Where a loan opens: tracked loans have their own page; linked loans open the loan or EMI view. */
export const loanHref = (l, kind = "loan") => l.href || `/dashboard/${kind === "emi" ? "emis" : "loans"}/${l.loan_id}`;

/** Display name: the customer's nickname, else the product name. */
export const loanName = (l) => l.nickname || l.product_name || "Loan";

/** Linked + tracked loans in one list. Fails only when both sources fail. */
export async function loadAllLoans(api) {
  const [l, t] = await Promise.all([api("/loans"), api("/tracked-loans")]);
  if (!l.ok && !t.ok) return { ok: false, message: l.message };
  return { ok: true, loans: [...(l.ok ? l.data.loans : []), ...(t.ok ? t.data.loans.map(toLoanLike) : [])] };
}
