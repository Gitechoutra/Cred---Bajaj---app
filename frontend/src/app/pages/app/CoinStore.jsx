import { useCallback, useEffect, useState } from "react";
import { Check, Coins, Copy, TicketPercent } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, Card, EmptyState, ModalShell, Skeleton, useToast } from "../../components/ui";

export const coins = (n) => `${Number(n).toLocaleString("en-IN")} Kredo Coin${Math.abs(n) === 1 ? "" : "s"}`;
const STATE = { ISSUED: ["Ready to use", "success"], USED: ["Used", "neutral"], EXPIRED: ["Expired", "neutral"] };
const newRequestId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`).replace(/-/g, "").slice(0, 32);

/** For you: Kredo rewards bought with coins (each a single-use coupon off Kredo's fee), and the coupons already bought. */
export function CoinStore({ onChange }) {
  const { api } = useAuth();
  const toast = useToast();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState(null);           // { item, requestId }
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState(null);         // { code, message }
  const [bought, setBought] = useState(null);

  const load = useCallback(async () => {
    const r = await api("/rewards/store");
    if (r.ok) { setD(r.data); setError(""); } else setError(r.message);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  // One request id per confirmation: a double tap or a retry after a lost answer can't spend coins twice.
  const open = (item) => { setFailure(null); setBought(null); setPicked({ item, requestId: newRequestId() }); };
  const redeem = async () => {
    if (busy) return;
    setBusy(true); setFailure(null);
    const r = await api(`/rewards/store/${picked.item.key}/redeem`, { method: "POST", body: { request_id: picked.requestId } });
    setBusy(false);
    if (r.ok) { setBought(r.data.coupon); load(); onChange?.(); }
    else setFailure({ code: r.code, message: r.message });
  };
  const copy = (code) => navigator.clipboard?.writeText(code).then(() => toast("success", "Code copied. Use it when you review a payment."));

  if (error) return <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>;
  if (!d) return <div className="grid md:grid-cols-3 gap-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-44" />)}</div>;
  if (!d.enabled) return <EmptyState icon={Coins} title="Kredo Coins are paused" text="Your coins are safe. The store opens again soon." />;

  return (
    <div className="space-y-6">
      <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        {d.items.map((i) => {
          const short = d.balance < i.coins;
          return (
            <Card as="li" data-tilt key={i.key} className="p-5 flex flex-col">
              <span className="w-11 h-11 rounded-xl bg-accent-soft text-accent flex items-center justify-center" aria-hidden><TicketPercent className="w-5 h-5" /></span>
              <p className="font-bold text-fg mt-3">{i.title}</p>
              <p className="text-sm text-muted mt-1">On one bill, card bill or transfer payment. Valid {i.valid_days} days after you redeem.</p>
              <p className="mt-3 flex items-center gap-1.5 text-sm font-semibold text-fg"><Coins className="w-4 h-4 text-accent" aria-hidden />{coins(i.coins)}</p>
              <div className="mt-auto pt-4">
                <Button className="w-full" variant={short ? "secondary" : "primary"} disabled={short} onClick={() => open(i)}>
                  {short ? `Need ${(i.coins - d.balance).toLocaleString("en-IN")} more` : "Redeem"}
                </Button>
              </div>
            </Card>
          );
        })}
      </ul>
      <p className="text-xs text-muted">You earn {d.coins_per_100} Kredo Coin{d.coins_per_100 === 1 ? "" : "s"} per ₹100 of bills paid. One coin is worth {fmtINR(d.coin_value)} off Kredo's fee. Coins are added only after a payment is confirmed, and taken back if it is refunded.</p>

      <Card className="p-5 sm:p-6">
        <h2 className="text-lg font-bold text-fg mb-1">Your coupons</h2>
        {d.coupons.length === 0 ? <p className="text-sm text-muted">Coupons you redeem appear here.</p> : (
          <ul className="divide-y divide-line">
            {d.coupons.map((c) => {
              const [label, tone] = STATE[c.state] || STATE.ISSUED;
              return (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-fg">{c.title}</span>
                    <span className="block text-xs text-muted">{coins(c.coins)} · {c.state === "EXPIRED" ? "Expired" : "Valid until"} {fmtDate(c.expires_at.slice(0, 10))}</span>
                  </span>
                  <span className="flex items-center gap-2">
                    <Badge tone={tone}>{label}</Badge>
                    {c.state === "ISSUED" && <Button size="sm" variant="secondary" onClick={() => copy(c.code)}><Copy className="w-4 h-4" aria-hidden /><span className="font-mono">{c.code}</span></Button>}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </Card>

      {picked && (
        <ModalShell title={bought ? "Coupon ready" : "Redeem this reward?"} busy={busy} onClose={() => setPicked(null)}>
          {bought ? (
            <div className="text-center space-y-3">
              <span className="w-14 h-14 mx-auto rounded-full bg-accent-soft text-accent flex items-center justify-center" aria-hidden><Check className="w-7 h-7" /></span>
              <p className="text-sm text-muted">{bought.title}. Use this code when you review a payment.</p>
              <p className="rounded-2xl border border-dashed border-mint-600/60 bg-accent-soft font-mono text-xl font-bold tracking-[0.18em] text-fg py-3">{bought.code}</p>
              <div className="flex gap-2">
                <Button variant="secondary" className="flex-1" onClick={() => copy(bought.code)}><Copy className="w-4 h-4" aria-hidden />Copy code</Button>
                <Button className="flex-1" onClick={() => setPicked(null)}>Done</Button>
              </div>
            </div>
          ) : (
            <div className="space-y-4">
              <p className="text-sm text-fg"><b>{picked.item.title}</b> for <b>{coins(picked.item.coins)}</b>.</p>
              <p className="text-xs text-muted leading-relaxed">{picked.item.terms}</p>
              {failure && (
                <Banner tone={failure.code === "INSUFFICIENT_COINS" || failure.code === "EXPIRED" ? "warn" : "error"}>
                  {failure.code === "EXPIRED" ? "This reward is no longer available." : failure.message}
                </Banner>
              )}
              <div className="flex gap-2">
                <Button variant="secondary" className="flex-1" onClick={() => setPicked(null)} disabled={busy}>Cancel</Button>
                <Button className="flex-1" loading={busy} disabled={failure?.code === "INSUFFICIENT_COINS" || failure?.code === "EXPIRED"} onClick={redeem}>
                  {failure && failure.code !== "INSUFFICIENT_COINS" && failure.code !== "EXPIRED" ? "Try again" : "Redeem"}</Button>
              </div>
            </div>
          )}
        </ModalShell>
      )}
    </div>
  );
}
