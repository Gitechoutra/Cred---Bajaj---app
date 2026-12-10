import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { Calculator, ChevronRight, Landmark, Plus } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { emiStatus } from "../../utils/loans";
import { loadLoans, loanName, loanTotals } from "../../utils/tracked";
import { Badge, Banner, Button, Card, EmptyState, Skeleton } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { MarkPaidButton, TrackLoanModal } from "./TrackedLoans";

/** Loans & EMIs: what is owed, what is due, and every loan or EMI the customer tracks. */
export function LoansPage() {
  const { api } = useAuth();
  const { version } = useApp();
  const [loans, setLoans] = useState(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState("");         // loan | emi

  const load = useCallback(async () => {
    const r = await loadLoans(api);
    if (r.ok) {
      const late = (l) => (l.loan_status === "CLOSED" ? "9999" : l.next_due_date || "9998");
      setLoans([...r.loans].sort((a, b) => late(a).localeCompare(late(b)))); setError("");
    } else setError(r.message);
  }, [api]);
  useEffect(() => { load(); }, [load, version]);

  const t = loans && loanTotals(loans);
  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Loans & EMIs"
        text="Add your loans and purchases on EMI to see their dues, schedule and interest. You keep paying your lender as usual."
        action={loans?.length > 0 && (
          <div className="flex gap-2">
            <Button size="sm" variant="secondary" onClick={() => setAdding("emi")}><Plus className="w-4 h-4" aria-hidden />Add EMI</Button>
            <Button size="sm" onClick={() => setAdding("loan")}><Plus className="w-4 h-4" aria-hidden />Add loan</Button>
          </div>)} />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : loans === null ? <div className="space-y-4"><Skeleton className="h-24" /><Skeleton className="h-48" /></div>
        : loans.length === 0 ? (
          <EmptyState icon={Landmark} title="No loans or EMIs yet" text="Add one with its amount, interest rate and tenure. Kredo works out the EMI, schedule and dues."
            action={<div className="flex flex-wrap justify-center gap-2">
              <Button onClick={() => setAdding("loan")}><Plus className="w-4 h-4" aria-hidden />Add loan</Button>
              <Button variant="secondary" onClick={() => setAdding("emi")}><Plus className="w-4 h-4" aria-hidden />Add EMI</Button>
            </div>} />
        ) : (
          <>
            <Card className="p-5 mb-5">
              <dl className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                <Figure k="Outstanding" v={fmtINR(t.outstanding, { decimals: 0 })} />
                <Figure k="EMIs per month" v={fmtINR(t.monthly, { decimals: 0 })} />
                <Figure k="Active" v={t.count} />
                <Figure k="Overdue" v={t.overdueCount ? fmtINR(t.overdue, { decimals: 0 }) : "None"} tone={t.overdueCount ? "text-danger-fg" : "text-success-fg"} />
              </dl>
            </Card>
            <Card className="p-2 sm:p-3">
              <ul className="divide-y divide-line">
                {loans.map((l) => {
                  const closed = l.loan_status === "CLOSED";
                  const st = emiStatus(l);
                  return (
                    <li key={l.id} className="flex flex-wrap sm:flex-nowrap items-center gap-3 p-3">
                      <Link to={l.href} className="flex items-center gap-3 min-w-0 flex-1 basis-full sm:basis-auto rounded-xl group">
                        <span className="w-12 h-12 rounded-2xl bg-accent-soft flex items-center justify-center shrink-0">
                          <Landmark className="w-5 h-5 text-accent" aria-hidden />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block font-bold text-fg truncate group-hover:text-accent">{loanName(l)} <span className="text-muted font-medium tabular">{l.masked_number}</span></span>
                          <span className="block text-xs text-muted truncate">{l.provider_name} · {l.instalments_paid} of {l.instalments_total} EMIs paid</span>
                          {!closed && <span className="block text-xs text-muted truncate">EMI {fmtINR(l.emi_amount)} · due {fmtDate(l.next_due_date)} · {fmtINR(l.outstanding_principal, { decimals: 0 })} left</span>}
                        </span>
                        <Badge tone={closed ? "neutral" : st.tone}>{closed ? "Closed" : st.label}</Badge>
                        <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
                      </Link>
                      {!closed && <MarkPaidButton loan={l} />}
                    </li>
                  );
                })}
              </ul>
            </Card>
            <p className="flex items-start gap-1.5 text-xs text-muted mt-4"><Calculator className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
              Worked out by Kredo from the terms you entered. Your lender's statement is the final word.</p>
          </>
        )}
      {adding && <TrackLoanModal kind={adding} onClose={() => setAdding("")} />}
    </>
  );
}

function Figure({ k, v, tone = "text-fg" }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted">{k}</dt>
      <dd className={`text-xl font-extrabold tabular tracking-tight truncate ${tone}`}>{v}</dd>
    </div>
  );
}
