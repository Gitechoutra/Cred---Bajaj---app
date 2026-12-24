import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { BadgePercent, BadgeIndianRupee, ChevronRight, Copy, Gift, Lock, ReceiptText, Share2, ShieldCheck, Sparkles, Star, TicketPercent, Users } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, Card, EmptyState, Field, Skeleton, inputCls, useToast } from "../../components/ui";
import { PageHeader } from "./AppShell";
import { Segmented } from "./Segmented";
import { ScratchCards } from "./ScratchCards";
import { CoinStore, coins as pts } from "./CoinStore";
import { KredoCoin } from "./KredoCoin";

const TABS = ["store", "earn", "history", "offers", "cards", "invite"];
const n = (v) => Number(v || 0).toLocaleString("en-IN");

/** Kredo Coins: balance, how to earn, redeeming (with what is coming soon), rewards history, offers, scratch cards and invites. */
export function RewardsPage() {
  const { api } = useAuth();
  const [params] = useSearchParams();
  const [tab, setTab] = useState(TABS.includes(params.get("tab")) ? params.get("tab") : "store");
  const [r, setR] = useState(null);
  const [offers, setOffers] = useState(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    const [a, b] = await Promise.all([api("/rewards"), api("/offers")]);
    if (!a.ok || !b.ok) { setError((a.ok ? b : a).message); return; }
    setError(""); setR(a.data); setOffers(b.data);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Kredo Coins" text="Earn coins on the bills you pay, track every coin, and redeem them for rewards." />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : !r ? <div className="space-y-4"><Skeleton className="h-44" /><Skeleton className="h-48" /></div> : (
          <>
            <CoinHero r={r} />
            <div className="mb-5"><Segmented id="rewards" label="Kredo Coins" value={tab} onChange={setTab} tabs={[
              { key: "store", label: "Redeem Coins" }, { key: "earn", label: "Earn Coins" }, { key: "history", label: "Rewards history" },
              { key: "offers", label: "Offers", count: offers.offers.length || undefined },
              { key: "cards", label: "Scratch cards", count: r.scratch_cards || undefined }, { key: "invite", label: "Invite" }]} /></div>
            {tab === "store" ? <Redeem r={r} onChange={load} /> : tab === "earn" ? <Earn r={r} /> : tab === "offers" ? <Offers data={offers} />
              : tab === "cards" ? <ScratchCards onChange={load} /> : tab === "history" ? <History /> : <Invite r={r.referral} onDone={load} />}
          </>
        )}
    </>
  );
}

/** Coin Balance with total earned and this month. Static numbers: money-like values do not count up. */
function CoinHero({ r }) {
  const worthKnown = Number(r.rules.point_value_inr) > 0 && r.redeem.enabled;
  return (
    <section aria-label="Coin Balance" className="statement relative overflow-hidden rounded-[var(--radius-card)] p-5 sm:p-7 mb-6 text-white">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="t-eyebrow !text-mint-200/80">Coin Balance</p>
          <p className="t-amount text-[40px] sm:text-5xl leading-none mt-2 tabular">{n(r.balance)}</p>
          <p className="text-sm text-white/65 mt-2">{!r.enabled ? "Kredo Coins are paused right now. Your coins are safe."
            : worthKnown ? `Worth ${fmtINR(r.worth)} off Kredo's fees` : "Kredo Coins"}</p>
        </div>
        <KredoCoin className="w-14 h-14 sm:w-16 sm:h-16 shrink-0" />
      </div>
      <dl className="grid grid-cols-2 gap-4 mt-6 pt-5 border-t border-white/10 max-w-md">
        <div><dt className="text-xs text-white/55">Total coins earned</dt><dd className="text-lg font-bold tabular mt-0.5">{n(r.earned_total)}</dd></div>
        <div><dt className="text-xs text-white/55">Earned this month</dt><dd className="text-lg font-bold tabular mt-0.5">{n(r.earned_this_month)}</dd></div>
      </dl>
      {r.expiring.points > 0 && <p className="text-sm text-gold-100 mt-4">{pts(r.expiring.points)} expire from {fmtDate(r.expiring.on.slice(0, 10))}</p>}
    </section>
  );
}

const REDEEM_ICON = { FEE_COUPON: TicketPercent, CASHBACK: BadgeIndianRupee, BILL_DISCOUNT: ReceiptText, GIFT_VOUCHER: Gift, EXCLUSIVE_OFFER: Star };

/** Redeem Coins: the live store (when redeeming is open) and the ways to redeem that are coming soon. */
function Redeem({ r, onChange }) {
  const soon = r.redeem.options.filter((o) => o.status !== "LIVE");
  return (
    <div className="space-y-6">
      {r.redeem.enabled ? <CoinStore onChange={onChange} />
        : <Banner tone="info">Redeeming coins is not open yet. You keep earning, and your coins are safe until it opens.</Banner>}
      <section aria-labelledby="soon-h">
        <h2 id="soon-h" className="t-section mb-1">{r.redeem.enabled ? "More ways to redeem" : "Ways to redeem"}</h2>
        <p className="text-sm text-muted mb-3">These open once their value and rules are final. Nothing is charged or converted until then.</p>
        <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {soon.map((o) => {
            const Icon = REDEEM_ICON[o.key] || Gift;
            return (
              <li key={o.key} className="p-4 rounded-[var(--radius-card)] border border-line bg-surface">
                <span className="flex items-center justify-between gap-2">
                  <span className="w-9 h-9 rounded-lg bg-surface-2 text-muted flex items-center justify-center" aria-hidden><Icon className="w-[18px] h-[18px]" /></span>
                  <Badge tone="neutral"><Lock className="w-3 h-3" aria-hidden />{o.status === "PAUSED" ? "Paused" : "Coming soon"}</Badge>
                </span>
                <p className="font-semibold text-fg mt-3">{o.title}</p>
                <p className="text-xs text-muted mt-0.5">{o.text}</p>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}

/** Earn Coins: the rules as the server applies them. */
function Earn({ r }) {
  const x = r.rules;
  const rows = [
    ["Rate", `${x.points_per_100} ${x.points_per_100 === 1 ? "coin" : "coins"} for every ₹100 of the bill amount`],
    ["Per payment", x.max_points_per_payment ? `Up to ${n(x.max_points_per_payment)} coins` : "No coins per payment right now"],
    ["Per month", x.max_points_per_month ? `Up to ${n(x.max_points_per_month)} coins from payments` : "No monthly limit"],
    ["Expiry", x.expiry_days ? `Coins expire ${n(x.expiry_days)} days after they are added` : "Coins do not expire"],
  ];
  return (
    <div className="grid grid-cols-1 lg:grid-cols-[1.2fr_1fr] gap-5 items-start">
      <Card className="p-5 sm:p-6">
        <h2 className="t-section">Payments that earn coins</h2>
        {x.eligible.length === 0 ? <p className="text-sm text-muted mt-2">No payment types earn coins right now.</p> : (
          <ul className="flex flex-wrap gap-2 mt-3">{x.eligible.map((e) => <li key={e} className="px-3 h-8 inline-flex items-center rounded-full bg-accent-soft text-sm font-medium text-fg">{e}</li>)}</ul>
        )}
        <p className="t-eyebrow mt-5">Never earns coins</p>
        <ul className="flex flex-wrap gap-2 mt-2">{x.excluded.map((e) => <li key={e} className="px-3 h-8 inline-flex items-center rounded-full border border-line text-sm text-muted">{e}</li>)}</ul>
        <dl className="mt-5 divide-y divide-line border-t border-line">
          {rows.map(([k, v]) => <div key={k} className="flex flex-wrap justify-between gap-x-4 gap-y-0.5 py-2.5 text-sm"><dt className="text-muted">{k}</dt><dd className="font-medium text-fg">{v}</dd></div>)}
        </dl>
      </Card>
      <Card className="p-5 sm:p-6">
        <h2 className="flex items-center gap-2 t-section"><ShieldCheck className="w-5 h-5 text-accent" aria-hidden />How coins are added</h2>
        <ul className="mt-3 space-y-2.5 text-sm text-muted list-disc pl-5">
          <li>Coins are added only after Kredo confirms with the payment gateway that your payment went through and the biller was paid.</li>
          <li>Failed, pending and cancelled payments do not earn coins.</li>
          <li>Each payment earns coins once, however many times it is checked.</li>
          <li>If a payment is refunded in full, the coins it earned are taken back.</li>
          <li>You get a notification every time coins are added or taken back.</li>
        </ul>
      </Card>
    </div>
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
          <h2 className="t-section mb-2">Used offers</h2>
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

/** Rewards history: every coin added or taken away, with the payment it came from. */
export function CoinHistoryList({ rows, admin = false }) {
  return (
    <ul className="divide-y divide-line">
      {rows.map((h) => {
        const body = (
          <>
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-fg">{h.payment ? h.payment.name : h.label}</span>
              <span className="block text-xs text-muted truncate">
                {h.payment ? `${h.label} · ${fmtINR(h.payment.amount)} payment` : h.description}
              </span>
              <span className="block text-xs text-subtle">{fmtDate(h.created_at.slice(0, 10))}{h.transaction_id ? ` · ${h.transaction_id}` : ""}
                {h.points > 0 && h.expires_at ? ` · expires ${fmtDate(h.expires_at.slice(0, 10))}` : ""}</span>
            </span>
            <span className="flex items-center gap-1 shrink-0">
              <span className={`text-sm font-bold tabular ${h.points > 0 ? "text-success-fg" : "text-fg"}`}>{h.points > 0 ? "+" : "−"}{Math.abs(h.points).toLocaleString("en-IN")}</span>
              {h.payment && !admin && <ChevronRight className="w-4 h-4 text-subtle" aria-hidden />}
            </span>
          </>
        );
        return (
          <li key={h.id}>
            {h.payment && !admin
              ? <Link to={`/dashboard/bill-pay/payments/${h.payment.id}`} className="flex items-center justify-between gap-3 py-3 -mx-2 px-2 rounded-lg hover:bg-surface-2">{body}</Link>
              : <div className="flex items-center justify-between gap-3 py-3">{body}</div>}
          </li>
        );
      })}
    </ul>
  );
}

function History() {
  const { api } = useAuth();
  const [show, setShow] = useState("all");
  const [d, setD] = useState(null);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const load = useCallback(async (page) => {
    const r = await api(`/rewards/history?page=${page}&show=${show}`);
    if (!r.ok) { setError(r.message); return; }
    setError(""); setD(r.data); setRows((x) => (page === 1 ? r.data.items : [...x, ...r.data.items]));
  }, [api, show]);
  useEffect(() => { setD(null); load(1); }, [load]);
  return (
    <div className="space-y-4">
      <Segmented id="coin-history" label="Show" value={show} onChange={setShow} tabs={[{ key: "all", label: "All" }, { key: "earned", label: "Earned" }, { key: "used", label: "Used or taken back" }]} />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={() => load(1)}>Retry</Button>}>{error}</Banner>
        : !d ? <Skeleton className="h-40" />
        : !rows.length ? <EmptyState icon={Sparkles} title={show === "all" ? "No Kredo Coins yet" : "Nothing here yet"} text={show === "used" ? "Coins you redeem, or that expire or are taken back, show here." : "Pay an eligible bill to start earning."} />
        : (
          <Card className="p-4 sm:p-6">
            <CoinHistoryList rows={rows} />
            {d.page < d.pages && <div className="flex justify-center mt-3"><Button size="sm" variant="secondary" onClick={() => load(d.page + 1)}>Load more</Button></div>}
          </Card>
        )}
    </div>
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
          <h2 className="t-section mb-1">Friends who joined</h2>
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
