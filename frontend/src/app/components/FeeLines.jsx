import { useEffect, useState } from "react";
import { BadgePercent, Sparkles } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { fmtINR } from "../utils/format";
import { Button, Row, inputCls } from "./ui";

const rs = (v) => <span className="tabular">{fmtINR(v)}</span>;
const some = (v) => Number(v) > 0;

/** What a payment costs, line by line, exactly as the server priced it: amount, Kredo's fee, the
 *  provider's charge, tax, discount and total. Lines that don't apply are left out; the fee never is. */
export function FeeLines({ q, amountLabel = "Amount", feeLabel = "Platform fee", totalLabel = "Total" }) {
  const taxPct = Number(q.tax_percent);
  return (
    <>
      <Row k={amountLabel} v={rs(q.amount)} />
      <Row k={feeLabel} v={rs(q.fee)} />
      {some(q.provider_charge) && <Row k="Payment provider charge" v={rs(q.provider_charge)} />}
      {some(q.tax) && <Row k={taxPct > 0 ? `Tax on fee (${taxPct}%)` : "Tax on fee"} v={rs(q.tax)} />}
      {some(q.discount) && <Row k="Discount" v={<span className="tabular text-success-fg font-semibold">− {fmtINR(q.discount)}</span>} />}
      <div className="border-t border-mint-600/20 mt-1.5 pt-1.5"><Row k={totalLabel} strong v={<span className="tabular text-lg">{fmtINR(q.total)}</span>} /></div>
    </>
  );
}

/** Coupon and reward points on the review step. `onChange({offer_code, use_points})` re-prices on the server
 *  and resolves to an error message ("" when it worked). Hidden when there is nothing to use. */
export function SavingsBox({ rewards, onChange, busy }) {
  const { api } = useAuth();
  const [offers, setOffers] = useState(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  useEffect(() => { api("/offers").then((r) => setOffers(r.ok ? r.data.offers.filter((o) => o.code) : [])); }, [api]);
  if (!rewards || !offers) return null;
  const applied = rewards.offer_code;
  const points = rewards.points_used || rewards.points_available;
  const change = async (patch) => {
    setError("");
    setError(await onChange({ offer_code: applied || "", use_points: rewards.points_used > 0, ...patch }) || "");
  };
  return (
    <div className="rounded-2xl border border-line p-4 space-y-3">
      <p className="flex items-center gap-2 text-sm font-semibold text-fg"><BadgePercent className="w-4 h-4 text-accent" aria-hidden />Offers & Kredo Coins</p>
      {applied ? (
        <div className="flex items-center justify-between gap-3 rounded-xl bg-success-soft border border-mint-600/30 px-3 py-2">
          <span className="text-sm text-fg min-w-0"><b className="font-mono">{applied}</b> · {rewards.offer_title}
            {rewards.bonus_points > 0 && <span className="block text-xs text-muted">+{rewards.bonus_points} Kredo Coins once the bill is paid</span>}</span>
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => change({ offer_code: "" })}>Remove</Button>
        </div>
      ) : (
        <>
          <div className="flex gap-2">
            <label className="flex-1 min-w-0"><span className="sr-only">Coupon code</span>
              <input className={`${inputCls(error)} !h-10 text-sm uppercase font-mono`} placeholder="Coupon code" maxLength={20} value={code}
                onChange={(e) => { setCode(e.target.value.replace(/\s/g, "").toUpperCase()); setError(""); }}
                onKeyDown={(e) => { if (e.key === "Enter" && code) { e.preventDefault(); change({ offer_code: code }); } }} />
            </label>
            <Button variant="secondary" size="sm" className="!h-10" disabled={!code || busy} onClick={() => change({ offer_code: code })}>Apply</Button>
          </div>
          {offers.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {offers.slice(0, 4).map((o) => (
                <button key={o.id} type="button" disabled={busy} title={o.title} onClick={() => { setCode(o.code); change({ offer_code: o.code }); }}
                  className="h-7 px-2.5 rounded-full border border-dashed border-mint-600/60 text-xs font-semibold text-accent font-mono hover:bg-accent-soft">{o.code}</button>
              ))}
            </div>
          )}
        </>
      )}
      {error && <p className="text-[13px] text-danger-fg" role="alert">{error}</p>}
      {points > 0 && (
        <label className="flex items-center gap-3 text-sm text-fg cursor-pointer">
          <input type="checkbox" className="w-4 h-4 accent-[var(--le-accent)]" disabled={busy} checked={rewards.points_used > 0} onChange={(e) => change({ use_points: e.target.checked })} />
          <span className="inline-flex items-center gap-1.5"><Sparkles className="w-4 h-4 text-gold-fg" aria-hidden />
            Use {points.toLocaleString("en-IN")} Kredo Coins — {fmtINR(rewards.points_used ? rewards.points_value : rewards.points_available_value)} off the fee</span>
        </label>
      )}
    </div>
  );
}
