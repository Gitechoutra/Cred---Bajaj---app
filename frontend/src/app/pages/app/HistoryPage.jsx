import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { ScanLine } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDateTime, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, Card, EmptyState, Skeleton } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { Segmented } from "./Segmented";
import { Transactions } from "./Transactions";

/** History: every transaction in one list, or one type at a time. */
export function HistoryPage() {
  const { version } = useApp();
  const [params, setParams] = useSearchParams();
  const tab = ["bills", "transfers", "loans", "scan"].includes(params.get("tab")) ? params.get("tab") : "all";
  const cardId = params.get("card") || "";
  const setTab = (t) => setParams({ ...(t === "all" ? {} : { tab: t }), ...(cardId ? { card: cardId } : {}) }, { replace: true });

  return (
    <>
      <PageHeader title="History" text="Your complete payment and transaction history." />
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <Segmented id="history" label="History type" value={tab} onChange={setTab} tabs={[
          { key: "all", label: "All activity" },
          { key: "bills", label: "Bills" },
          { key: "transfers", label: "Transfers" },
          { key: "loans", label: "Loans" },
          { key: "scan", label: "Scan & pay" },
        ]} />
      </div>
      {cardId && tab !== "scan" && (
        <div className="mb-4"><Banner action={<Button size="sm" variant="secondary" onClick={() => setParams(tab === "all" ? {} : { tab }, { replace: true })}>Show all</Button>}>
          Showing payments made with one card.</Banner></div>
      )}
      <Card className="p-4 sm:p-6">
        {tab === "scan" ? <ScanHistory /> : (
          <Transactions key={tab + cardId} cardId={cardId} kind={{ bills: "BILL", transfers: "TRANSFER", loans: "LOAN" }[tab] || ""} version={version}
            emptyTitle={{ bills: "No bill payments yet", transfers: "No transfers yet", loans: "No loan payments recorded" }[tab]}
            emptyText={{ bills: "Bills you pay from Bills & Payments appear here with their receipts.",
              transfers: "Transfers from your credit card to your bank account appear here.",
              loans: "EMIs and prepayments you record on your loans appear here." }[tab] || "Bill payments, transfers, scans and loan payments appear here."} />
        )}
      </Card>
    </>
  );
}

function ScanHistory() {
  const { api } = useAuth();
  const [rows, setRows] = useState(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api("/scan/payments?limit=100").then((r) => { if (r.ok) setRows(r.data.payments); else setError(r.message); });
  }, [api]);
  if (error) return <Banner tone="error">{error}</Banner>;
  if (rows === null) return <div className="space-y-2.5">{[0, 1].map((i) => <Skeleton key={i} className="h-14" />)}</div>;
  if (rows.length === 0) return <EmptyState icon={ScanLine} title="No scans yet" text="UPI codes you scan and open in your UPI app are listed here." />;
  return (
    <>
      <ul className="divide-y divide-line">
        {rows.map((r) => (
          <li key={r.id} className="flex items-center gap-3 py-3">
            <span className="w-10 h-10 rounded-xl bg-accent-soft flex items-center justify-center shrink-0"><ScanLine className="w-[18px] h-[18px] text-accent" aria-hidden /></span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold text-fg truncate">{r.payee_name || r.payee_vpa}</span>
              <span className="block text-xs text-muted font-mono truncate">{r.payee_vpa}</span>
            </span>
            <span className="text-right shrink-0">
              <span className="block text-sm font-semibold text-fg tabular">{r.amount ? fmtINR(r.amount) : "—"}</span>
              <span className="block text-[11px] text-subtle">{fmtDateTime(r.created_at)}</span>
            </span>
            <span className="hidden sm:block shrink-0"><Badge>Opened in UPI app</Badge></span>
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted mt-4">These payments are completed in your UPI app, so Kredo doesn't know their final status.</p>
    </>
  );
}
