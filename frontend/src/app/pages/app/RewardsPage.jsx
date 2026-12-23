import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { BadgePercent, Copy, Gift, Share2, Sparkles, Users } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, Card, EmptyState, Field, Skeleton, inputCls, useToast } from "../../components/ui";
import { Num } from "../../motion/Num";
import { PageHeader } from "./AppShell";
import { Segmented } from "./Segmented";
import { ScratchCards } from "./ScratchCards";
import { CoinStore, coins as pts } from "./CoinStore";

/** Rewards: the Kredo Coins balance and history, the coins store, offers and coupons, and inviting friends. */
export function RewardsPage() {
  const { api } = useAuth();
  const [params] = useSearchParams();
  const [tab, setTab] = useState(["cards", "offers", "history", "invite"].includes(params.get("tab")) ? params.get("tab") : "store");
  const [r, setR] = useState(null);
  const [offers, setOffers] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const [a, b] = await Promise.all([api("/rewards"), api("/offers")]);
    if (!a.ok || !b.ok) { setError((a.ok ? b : a).message); return; }
    setError(""); setR(a.data); setOffers(b.data);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const worthKnown = r && Number(r.rules.point_value_inr) > 0;
  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Rewards & offers" text="Kredo Coins from your payments, rewards to spend them on, and friends you invite." />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : !r ? <div className="space-y-4"><Skeleton className="h-40" /><Skeleton className="h-48" /></div> : (
          <>
            <div data-tilt className="relative overflow-hidden rounded-[26px] p-6 sm:p-7 mb-6 text-white bg-[linear-gradient(140deg,#0A0F0D_0%,#14211D_55%,#023D2E_100%)] shadow-[0_24px_50px_-28px_rgb(0_58_45/0.85)]">
              <div aria-hidden className="absolute -right-20 -top-24 w-64 h-64 rounded-full bg-mint-500/15 blur-3xl" />
              <p className="relative flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.16em] text-mint-200/80"><Sparkles className="w-4 h-4" aria-hidden />Your Kredo Coins</p>
              <p className="relative text-4xl font-extrabold tracking-tight tabular mt-1"><Num>{Number(r.balance).toLocaleString("en-IN")}</Num></p>
              {worthKnown && <p className="relative text-sm text-white/70 mt-1">Worth {fmtINR(r.worth)} off your fees</p>}
              <p className="relative text-sm text-white/70 mt-4 max-w-md">
                {!r.enabled ? "Rewards are paused right now. Your coins are safe."
                  : `Earn ${r.rules.points_per_100} per ₹100 of bills paid${r.rules.max_points_per_payment ? `, up to ${r.rules.max_points_per_payment} a payment` : ""}. Spend them in the store, or use ${r.rules.min_redeem_points > 1 ? `${r.rules.min_redeem_points} or more ` : "them "}when you review a payment.`}
              </p>
              {r.expiring.points > 0 && <p className="relative text-sm text-gold-100 mt-2">{pts(r.expiring.points)} expire from {fmtDate(r.expiring.on.slice(0, 10))}</p>}
            </div>
            <div className="mb-5"><Segmented id="rewards" label="Rewards" value={tab} onChange={setTab} tabs={[
              { key: "store", label: "For you" }, { key: "offers", label: "Offers", count: offers.offers.length },
              { key: "cards", label: "Scratch cards", count: r.scratch_cards || undefined },
              { key: "history", label: "Coins history" }, { key: "invite", label: "Invite" }]} /></div>
            {tab === "store" ? <CoinStore onChange={load} /> : tab === "offers" ? <Offers data={offers} /> : tab === "cards" ? <ScratchCards onChange={load} /> : tab === "history" ? <History /> : <Invite r={r.referral} onDone={load} />}
          </>
        )}
    </>
  );
}

function offerValue(o) {
  if (o.kind === "BONUS_POINTS") return `${Number(o.value)} bonus Kredo Coins`;
  if (o.kind === "FEE_PERCENT") return `${Number(o.value)}% off the fee${o.max_discount ? `, up to ${fmtINR(o.max_discount, { decimals: 0 })}` : ""}`;
  return `${fmtINR(o.value, { decimals: 0 })} off the fee`;
}

function Offers({ data }) {
  const toast = useToast();
  return (
    <div className="space-y-5">
      {data.offers.length === 0 ? <EmptyState icon={BadgePercent} title="No offers right now" text="New offers and coupons appear here." /> : (
        <ul className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.offers.map((o) => (
            <Card as="li" data-tilt key={o.id} className="p-5 flex flex-col">
              <div className="flex items-start justify-between gap-3">
                <span className="min-w-0"><span className="block font-bold text-fg">{o.title}</span>
                  {o.merchant && <span className="block text-xs text-muted">{o.merchant}</span>}</span>
                {o.new_customers_only && <Badge tone="gold">First payment</Badge>}
              </div>
              {o.code && <p className="text-sm font-semibold text-accent mt-2">{offerValue(o)}</p>}
              {o.description && <p className="text-sm text-muted mt-1">{o.description}</p>}
              <p className="text-xs text-muted mt-2">
                {[o.code && o.applies_to, Number(o.min_amount) > 0 && `Min. ${fmtINR(o.min_amount, { decimals: 0 })}`, o.ends_at && `Until ${fmtDate(o.ends_at.slice(0, 10))}`].filter(Boolean).join(" · ")}
              </p>
              {o.terms && <details className="text-xs text-muted mt-2"><summary className="cursor-pointer font-semibold">Terms</summary><p className="mt-1 whitespace-pre-line">{o.terms}</p></details>}
              <div className="mt-auto pt-4">
                {o.code ? (
                  <Button variant="secondary" size="sm" onClick={() => navigator.clipboard?.writeText(o.code).then(() => toast("success", "Code copied. Use it when you review a payment."))}>
                    <Copy className="w-4 h-4" aria-hidden /><span className="font-mono">{o.code}</span></Button>
                ) : o.url && (
                  <a href={o.url} target="_blank" rel="noopener noreferrer nofollow" className="inline-flex items-center h-9 px-3.5 rounded-xl border border-line-strong text-sm font-semibold text-fg hover:bg-surface-2">View offer</a>
                )}
              </div>
            </Card>
          ))}
        </ul>
      )}
      {data.used.length > 0 && (
        <Card className="p-5">
          <h2 className="text-lg font-bold text-fg mb-2">Used offers</h2>
          <ul className="divide-y divide-line">
            {data.used.map((u) => (
              <li key={u.transaction_id + u.code} className="flex items-center justify-between gap-3 py-3 text-sm">
                <span className="min-w-0"><span className="block font-semibold text-fg truncate">{u.title}</span>
                  <span className="block text-xs text-muted">{fmtDate(u.used_at.slice(0, 10))} · <span className="font-mono">{u.transaction_id}</span></span></span>
                <span className="font-semibold text-fg tabular shrink-0">{u.points ? `+${pts(u.points)}` : `− ${fmtINR(u.discount)}`}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function History() {
  const { api } = useAuth();
  const [d, setD] = useState(null);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const load = useCallback(async (page) => {
    const r = await api(`/rewards/history?page=${page}`);
    if (!r.ok) { setError(r.message); return; }
    setD(r.data); setRows((x) => (page === 1 ? r.data.items : [...x, ...r.data.items]));
  }, [api]);
  useEffect(() => { load(1); }, [load]);
  if (error) return <Banner tone="error">{error}</Banner>;
  if (!d) return <Skeleton className="h-40" />;
  if (!rows.length) return <EmptyState icon={Sparkles} title="No Kredo Coins yet" text="Pay a bill to start earning." />;
  return (
    <Card className="p-4 sm:p-6">
      <ul className="divide-y divide-line">
        {rows.map((h) => (
          <li key={h.id} className="flex items-center justify-between gap-3 py-3">
            <span className="min-w-0"><span className="block text-sm font-semibold text-fg">{h.label}</span>
              <span className="block text-xs text-muted truncate">{h.description}</span>
              <span className="block text-xs text-subtle">{fmtDate(h.created_at.slice(0, 10))}{h.points > 0 && h.expires_at ? ` · expires ${fmtDate(h.expires_at.slice(0, 10))}` : ""}</span></span>
            <span className={`text-sm font-bold tabular shrink-0 ${h.points > 0 ? "text-success-fg" : "text-fg"}`}>{h.points > 0 ? "+" : "−"}{Math.abs(h.points).toLocaleString("en-IN")}</span>
          </li>
        ))}
      </ul>
      {d.page < d.pages && <div className="flex justify-center mt-3"><Button size="sm" variant="secondary" onClick={() => load(d.page + 1)}>Load more</Button></div>}
    </Card>
  );
}

function Invite({ r, onDone }) {
  const { api } = useAuth();
  const toast = useToast();
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  if (!r.enabled) return <EmptyState icon={Users} title="Invites are paused" text="Check back soon." />;
  const apply = async (e) => {
    e.preventDefault();
    if (!code.trim()) { setErr("Enter your friend's code."); return; }
    setBusy(true);
    const x = await api("/rewards/referral", { method: "POST", body: { code: code.trim() } });
    setBusy(false);
    if (x.ok) { toast("success", x.data.message); onDone(); } else setErr(x.errors.code || x.message);
  };
  const share = async () => {
    if (navigator.share) { try { await navigator.share({ title: "Join me on Kredo", text: `Use my code ${r.code}`, url: r.link }); } catch { /* closed */ } return; }
    await navigator.clipboard?.writeText(r.link);
    toast("success", "Invite link copied.");
  };
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-5 items-start">
      <Card className="p-5">
        <h2 className="flex items-center gap-2 text-lg font-bold text-fg"><Gift className="w-5 h-5 text-accent" aria-hidden />Invite a friend</h2>
        <p className="text-sm text-muted mt-1">You get {pts(r.you_get)} and they get {pts(r.friend_gets)} after their first payment of {fmtINR(r.min_amount, { decimals: 0 })} or more.</p>
        <p className="mt-4 rounded-2xl border border-dashed border-mint-600/60 bg-accent-soft text-center font-mono text-xl font-bold tracking-[0.2em] text-fg py-3">{r.code}</p>
        <Button className="w-full mt-3" onClick={share}><Share2 className="w-4 h-4" aria-hidden />Share invite</Button>
      </Card>
      <div className="space-y-5">
        {r.can_apply && (
          <Card as="form" className="p-5 space-y-3" onSubmit={apply} noValidate>
            <Field label="Have a friend's code?" error={err}>
              {(p) => <input {...p} className={`${inputCls(err)} font-mono uppercase`} value={code} maxLength={12} autoComplete="off" onChange={(e) => { setCode(e.target.value.toUpperCase()); setErr(""); }} />}
            </Field>
            <Button type="submit" variant="secondary" loading={busy}>Add code</Button>
          </Card>
        )}
        <Card className="p-5">
          <h2 className="text-lg font-bold text-fg mb-1">Friends who joined</h2>
          {r.friends.length === 0 ? <p className="text-sm text-muted">No one yet.</p> : (
            <ul className="divide-y divide-line">
              {r.friends.map((f, i) => (
                <li key={f.joined_at + i} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <span><span className="block font-semibold text-fg">{f.name}</span><span className="block text-xs text-muted">Joined {fmtDate(f.joined_at.slice(0, 10))}</span></span>
                  <Badge tone={f.rewarded_at ? "success" : "neutral"}>{f.rewarded_at ? "Rewarded" : "Waiting for first payment"}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
