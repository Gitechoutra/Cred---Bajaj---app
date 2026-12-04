import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, ArrowRightLeft, Info } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtINR } from "../../utils/format";
import { Banner, Button, Card, EmptyState, Row, Skeleton } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { TransferDialog, TransferRow, useTransferConfig } from "./OtherBills";

/**
 * Home → Transfer to self: credit card → the customer's own verified bank account.
 * A separate entry point to the SAME transfer service as Bills → Other Bills → Pay / Transfer
 * (/card-transfers): same dialog, limits, provider, history and receipts — no second payment flow.
 */
export function SelfTransferPage() {
  const { api } = useAuth();
  const { version, reload } = useApp();
  const cfg = useTransferConfig();
  const [transfers, setTransfers] = useState(null);
  const [open, setOpen] = useState(false);

  const load = useCallback(async () => {
    const r = await api("/card-transfers?limit=20");
    setTransfers(r.ok ? r.data.transfers : []);
  }, [api]);
  useEffect(() => { load(); }, [load, version]);

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Transfer to self"
        text="Move money from your linked credit card to your own verified bank account."
        action={cfg?.available && <Button size="sm" onClick={() => setOpen(true)}><ArrowRightLeft className="w-4 h-4" aria-hidden />New transfer</Button>} />

      {cfg && !cfg.available && (
        <div className="mb-6">
          <Banner tone="warn" icon={AlertTriangle} title="Transfer to self isn't available yet">
            {cfg.reason} No money has been charged.
          </Banner>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_340px] gap-6 items-start">
        <Card className="p-4 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
            <h2 className="text-lg font-bold text-fg">Your transfers</h2>
            <Button size="sm" variant="secondary" onClick={() => setOpen(true)} disabled={!cfg}>
              <ArrowRightLeft className="w-4 h-4" aria-hidden />Transfer to my bank
            </Button>
          </div>
          {transfers === null ? <div className="space-y-2.5">{[0, 1].map((i) => <Skeleton key={i} className="h-16" />)}</div>
            : transfers.length === 0 ? (
              <EmptyState icon={ArrowRightLeft} title="No transfers yet"
                text="Transfers from your credit card to your bank account appear here with their status." />
            ) : <ul className="divide-y divide-line">{transfers.map((t) => <TransferRow key={t.transfer_id} t={t} />)}</ul>}
        </Card>

        <Card className="p-5">
          <h2 className="text-base font-bold text-fg">Fees & limits</h2>
          {!cfg ? <Skeleton className="h-24 mt-2" /> : cfg.limits ? (
            <>
              <Row k="Per transfer" v={`${fmtINR(cfg.limits.min, { decimals: 0 })} – ${fmtINR(cfg.limits.max, { decimals: 0 })}`} />
              <Row k="Daily limit" v={fmtINR(cfg.limits.daily, { decimals: 0 })} />
              {cfg.used && <Row k="Used today" v={fmtINR(cfg.used.today)} />}
            </>
          ) : <p className="text-sm text-muted mt-2">Shown once transfers are available.</p>}
          <p className="flex items-start gap-1.5 text-xs text-muted mt-3">
            <Info className="w-3.5 h-3.5 mt-0.5 shrink-0" aria-hidden />
            Fees are shown before you confirm. Your card issuer may treat this as a cash-advance-type transaction and charge its own fees and interest.
          </p>
        </Card>
      </div>

      {open && <TransferDialog cfg={cfg} onClose={() => { setOpen(false); load(); reload(); }} />}
    </>
  );
}
