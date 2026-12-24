import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowDownRight, ArrowUpRight, CreditCard, Pencil, Star, Trash2 } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { CardPreview } from "../../components/CardPreview";
import { Badge, Banner, Button, Card, ConfirmDialog, EmptyState, Skeleton, useToast } from "../../components/ui";
import { fmtDate, fmtINR } from "../../utils/format";
import { PageHeader } from "./AppShell";
import { useApp } from "./AppContext";
import { CardDetailsDialog } from "./CardDetails";
import { DueBadge, payCardPath } from "./HomeExtras";
import { Segmented } from "./Segmented";
import { Transactions } from "./Transactions";

const TABS = [{ key: "overview", label: "Overview" }, { key: "transactions", label: "Transactions" }, { key: "insights", label: "Insights" }];

/** The last 12 months as YYYY-MM, newest first (the month selector). */
function lastMonths(n = 12) {
  const d = new Date();
  return Array.from({ length: n }, (_, i) => {
    const m = new Date(d.getFullYear(), d.getMonth() - i, 1);
    return { key: `${m.getFullYear()}-${String(m.getMonth() + 1).padStart(2, "0")}`, label: m.toLocaleDateString("en-IN", { month: "long", year: "numeric" }) };
  });
}

/** One card: what is owed and the credit used, its transactions, and where its money went. */
export function CardInsightsPage() {
  const { cardId } = useParams();
  const { api, user } = useAuth();
  const { version, reload } = useApp();
  const toast = useToast();
  const navigate = useNavigate();
  const months = useMemo(() => lastMonths(), []);
  const [tab, setTab] = useState("overview");
  const [month, setMonth] = useState(months[0].key);
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    const r = await api(`/cards/${encodeURIComponent(cardId)}/insights?month=${month}`);
    if (r.ok) { setD(r.data); setError(""); } else setError(r.code === "NOT_FOUND" ? "This card isn't linked to your account." : r.message);
  }, [api, cardId, month]);
  useEffect(() => { load(); }, [load, version]);

  const c = d?.card;
  const makePrimary = async () => {
    setBusy("primary");
    const r = await api(`/cards/${c.card_id}/primary`, { method: "POST" });
    setBusy("");
    if (r.ok) { toast("success", "This is now your primary card."); reload(); } else toast("error", r.message);
  };
  const remove = async () => {
    setBusy("remove");
    const r = await api(`/cards/${c.card_id}`, { method: "DELETE" });
    setBusy("");
    if (r.ok) { toast("success", "Card removed."); reload(); navigate("/dashboard/cards", { replace: true }); } else toast("error", r.message);
  };

  return (
    <>
      <PageHeader back={{ to: "/dashboard/cards", label: "Cards" }} title={c ? (c.nickname || c.provider.name) : "Card"}
        text={c ? `${c.provider.name} ${c.masked_number}` : undefined} />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : !d ? <div className="grid lg:grid-cols-[360px_1fr] gap-6"><Skeleton className="h-[227px] rounded-[22px]" /><Skeleton className="h-[227px]" /></div> : (
          <>
            <div className="grid lg:grid-cols-[360px_1fr] gap-6 items-start mb-6">
              <div>
                <CardPreview last4={c.last4} network={c.network} name={c.holder_name || user.full_name} issuer={c.provider.name} brand={c.provider.brand_color}
                  expiry={c.expiry_month && c.expiry_year ? `${String(c.expiry_month).padStart(2, "0")}/${String(c.expiry_year).slice(-2)}` : undefined} />
                <div className="flex flex-wrap items-center gap-2 mt-3">
                  {c.is_primary && <Badge tone="success" icon={Star}>Primary</Badge>}
                  <span className="text-sm text-muted font-mono">{c.masked_number}</span>
                </div>
              </div>
              <Summary c={c} onAddLimit={() => setEditing(true)} />
            </div>

            <div className="mb-5"><Segmented id="card-tabs" label="Card sections" tabs={TABS} value={tab} onChange={setTab} /></div>

            {tab === "overview" && (
              <Card className="p-5 sm:p-6">
                <h2 className="t-section mb-3">Manage this card</h2>
                <div className="flex flex-wrap gap-2">
                  <Button variant="secondary" onClick={() => setEditing(true)}><Pencil className="w-4 h-4" aria-hidden />Edit details</Button>
                  {!c.is_primary && <Button variant="secondary" loading={busy === "primary"} onClick={makePrimary}><Star className="w-4 h-4" aria-hidden />Set as primary</Button>}
                  <Button variant="ghost" className="text-danger-fg" onClick={() => setRemoving(true)}><Trash2 className="w-4 h-4" aria-hidden />Remove card</Button>
                </div>
                <p className="text-xs text-muted mt-4">Kredo keeps only the bank, network, last 4 digits, nickname, limit, bill and due date. Never your full card number, CVV, PIN or OTP.</p>
              </Card>
            )}
            {tab === "transactions" && (
              <Card className="p-5 sm:p-6">
                <Transactions cardId={c.card_id} version={version} emptyTitle="No payments with this card yet"
                  emptyText="Bills and transfers you pay with this card through Kredo appear here." />
              </Card>
            )}
            {tab === "insights" && <Insights d={d} months={months} month={month} onMonth={(m) => { setMonth(m); setD((x) => ({ ...x, loading: true })); }} />}
          </>
        )}
      {editing && c && <CardDetailsDialog card={c} onClose={() => setEditing(false)} onSaved={(msg) => { setEditing(false); toast("success", msg); reload(); }} />}
      {removing && c && (
        <ConfirmDialog title="Remove this card?" danger busy={busy === "remove"} confirmLabel="Remove card" onClose={() => setRemoving(false)} onConfirm={remove}
          message={`${c.provider.name} ${c.masked_number} will be removed from Kredo. Your payment history stays.`} />
      )}
    </>
  );
}

/** Bill, due date, credit used and available credit, all from the card's own figures on the server. */
function Summary({ c, onAddLimit }) {
  const bill = c.bill && c.bill.status !== "PAID" ? c.bill : null;
  const limit = c.credit_limit != null ? Number(c.credit_limit) : null;
  const used = c.outstanding != null ? Number(c.outstanding) : null;
  const pct = c.utilization != null ? Math.min(100, c.utilization) : null;
  const tone = pct == null ? "bg-mint-600" : pct >= 70 ? "bg-danger" : pct >= 30 ? "bg-warning" : "bg-mint-600";
  return (
    <Card className="p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-sm text-muted">Current bill</p>
          {bill || c.bill ? <p className="t-amount text-3xl text-fg mt-0.5">{bill ? fmtINR(bill.remaining) : "Paid"}</p> : <p className="text-lg font-semibold text-subtle mt-1">No bill added</p>}
          <p className="text-sm text-muted mt-1">{bill ? <>Due {fmtDate(bill.due_date)}</> : c.bill ? "Your latest bill is paid." : "Add it from your card statement to track the due date."}</p>
        </div>
        <div className="flex flex-col items-end gap-2">
          {bill && <DueBadge days={bill.days_left} />}
          {bill ? <Link to={payCardPath(c)} data-magnetic className="inline-flex items-center gap-2 h-11 px-5 rounded-[var(--radius-control)] bg-mint-600 text-on-primary text-sm font-semibold">
            <CreditCard className="w-4 h-4" aria-hidden />Pay this bill</Link>
            : <Link to="/dashboard/cards" className="text-sm font-semibold text-accent hover:underline underline-offset-4 min-h-[44px] inline-flex items-center">Add a bill on Cards</Link>}
        </div>
      </div>

      <div className="mt-6">
        {limit == null ? (
          <button type="button" onClick={onAddLimit} className="w-full text-left p-3 rounded-2xl border border-dashed border-line-strong hover:border-mint-600/50">
            <span className="block text-sm font-semibold text-fg">Credit limit not added</span>
            <span className="block text-xs text-muted">Add it to see the credit used and what's available.</span>
          </button>
        ) : (
          <>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="text-muted">Credit used{pct != null && <span className="ml-1 font-semibold text-fg tabular">{pct}%</span>}</span>
              <span className="tabular text-fg">{used != null ? fmtINR(used, { decimals: 0 }) : "—"} <span className="text-muted">of {fmtINR(limit, { decimals: 0 })}</span></span>
            </div>
            <div className="h-2.5 rounded-full bg-surface-2 overflow-hidden mt-2" role="progressbar" aria-label="Credit used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct ?? 0}>
              <div className={`grow-x h-full rounded-full ${tone}`} style={{ width: `${pct ?? 0}%` }} />
            </div>
            <p className="text-sm text-muted mt-2">Available credit <span className="font-semibold text-fg tabular">{c.available_credit != null ? fmtINR(c.available_credit, { decimals: 0 }) : "—"}</span>
              {used == null && <span className="block text-xs">Add this card's bill to see the credit used.</span>}</p>
          </>
        )}
      </div>
    </Card>
  );
}

/** Spend by month (six months, the chosen month highlighted) and by category, from one list of payments. */
function Insights({ d, months, month, onMonth }) {
  const spent = Number(d.spent);
  const change = d.change_percent;
  const max = Math.max(...d.months.map((m) => Number(m.total)), 1);
  const [on, setOn] = useState(null);
  return (
    <div className={`grid lg:grid-cols-2 gap-5 items-start transition-opacity duration-200 ${d.loading ? "opacity-60" : ""}`} aria-busy={d.loading || undefined}>
      <Card className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h2 className="t-section">Monthly spend</h2>
            <p className="text-3xl font-extrabold tabular text-fg mt-1">{fmtINR(spent)}</p>
            <p className="text-sm text-muted mt-1">
              {change == null ? "No payments the month before to compare with." : (
                <span className={`inline-flex items-center gap-1 font-semibold ${change > 0 ? "text-warning-fg" : "text-accent"}`}>
                  {change > 0 ? <ArrowUpRight className="w-4 h-4" aria-hidden /> : <ArrowDownRight className="w-4 h-4" aria-hidden />}
                  {Math.abs(change)}% {change > 0 ? "more" : "less"} than last month
                </span>
              )}
            </p>
          </div>
          <label className="text-sm">
            <span className="sr-only">Month</span>
            <select value={month} onChange={(e) => onMonth(e.target.value)}
              className="h-11 rounded-[var(--radius-control)] border border-line bg-surface px-3 text-sm text-fg">
              {months.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </select>
          </label>
        </div>
        <div className="mt-6">
          <div className="flex items-end gap-2 h-40 border-b border-line" onPointerLeave={() => setOn(null)}>
            {d.months.map((m, i) => (
              <button key={m.month} type="button" aria-label={`${m.label}: ${fmtINR(m.total)}`} onPointerEnter={() => setOn(i)} onFocus={() => setOn(i)} onBlur={() => setOn(null)}
                onClick={() => onMonth(m.month)} className="flex-1 h-full flex flex-col items-center justify-end rounded-t-lg focus-visible:outline-2 focus-visible:outline-mint-600">
                <span className={`text-xs font-semibold tabular mb-1 whitespace-nowrap ${on === i || (on === null && m.current) ? "text-fg" : "invisible"}`} aria-hidden>
                  {fmtINR(m.total, { decimals: 0 })}</span>
                <span className={`grow-y w-6 rounded-t-[4px] ${m.current ? "bg-mint-600" : "bg-mint-600/30"}`}
                  style={{ animationDelay: `${i * 60}ms`, height: Number(m.total) > 0 ? `${Math.max(3, (Number(m.total) / max) * 78)}%` : 0 }} />
              </button>
            ))}
          </div>
          <div className="flex gap-2 mt-1.5" aria-hidden>
            {d.months.map((m) => <span key={m.month} className={`flex-1 text-center text-xs ${m.current ? "font-bold text-fg" : "text-muted"}`}>{m.label}</span>)}
          </div>
          <table className="sr-only"><caption>Spend by month</caption><tbody>
            {d.months.map((m) => <tr key={m.month}><th scope="row">{m.month}</th><td>{fmtINR(m.total)}</td></tr>)}
          </tbody></table>
        </div>
        <p className="text-xs text-muted mt-4">{d.source}</p>
      </Card>

      <Card className="p-5 sm:p-6">
        <h2 className="t-section mb-3">Where you spent</h2>
        {d.categories.length === 0 ? <EmptyState icon={CreditCard} title="Nothing this month" text="Payments made with this card through Kredo show up here by category." /> : (
          <ul className="space-y-4">
            {d.categories.map((cat) => (
              <li key={cat.code}>
                <div className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="font-semibold text-fg truncate"><span aria-hidden className="mr-1.5">{cat.emoji}</span>{cat.name}
                    <span className="ml-1.5 text-xs font-normal text-muted">{cat.count} payment{cat.count === 1 ? "" : "s"}</span></span>
                  <span className="tabular text-fg shrink-0">{fmtINR(cat.total)} <span className="text-muted">· {cat.percent}%</span></span>
                </div>
                <div className="h-2 rounded-full bg-surface-2 overflow-hidden mt-1.5">
                  <div className="grow-x h-full rounded-full bg-mint-600" style={{ width: `${cat.percent}%` }} />
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
