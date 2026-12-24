import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { AlertCircle, AlertTriangle, ChevronRight, Info, Lightbulb, Plus, Trash2 } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { Banner, Button, Card, Field, ModalShell, Skeleton, inputCls, useToast } from "../../components/ui";
import { useApp } from "./AppContext";
import { Num } from "../../motion/Num";
import { PageHeader } from "./AppShell";
import { DueList } from "./NotificationsPage";

const inr = (v) => fmtINR(v, { decimals: 0 });
const BUREAUS = [["CIBIL", "TransUnion CIBIL"], ["EXPERIAN", "Experian"], ["EQUIFAX", "Equifax"], ["CRIF", "CRIF High Mark"]];
const ALERT = { danger: [AlertCircle, "text-danger"], warning: [AlertTriangle, "text-warning"], info: [Info, "text-accent"] };
const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };

/** Insights: spending, card utilization, what's due and credit scores. Everything is the customer's own data. */
export function InsightsPage() {
  const { api } = useAuth();
  const { version } = useApp();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const r = await api("/insights");
    if (r.ok) { setD(r.data); setError(""); } else setError(r.message);
  }, [api]);
  useEffect(() => { load(); }, [load, version]);

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Insights" text="Your spending, credit use and what's coming up." />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : !d ? <div className="grid lg:grid-cols-2 gap-5"><Skeleton className="h-64" /><Skeleton className="h-64" /></div> : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-5 items-start">
            {d.alerts.length > 0 && (
              <Card className="p-5 sm:p-6 lg:col-span-2">
                <h2 className="t-section mb-1">Needs attention</h2>
                <ul className="divide-y divide-line">
                  {d.alerts.map((a, i) => {
                    const [Icon, cls] = ALERT[a.tone] || ALERT.info;
                    return <LinkRow key={a.kind + i} to={a.path} icon={<Icon className={`w-5 h-5 ${cls}`} aria-hidden />} title={a.title} text={a.text} />;
                  })}
                </ul>
              </Card>
            )}
            <Card className="p-5 sm:p-6">
              <h2 className="t-section">Paid through Kredo</h2>
              <p className="text-sm text-muted">Last 6 months · {inr(d.total)} in {d.payments} payment{d.payments === 1 ? "" : "s"}{Number(d.charges_paid) > 0 && ` · ${inr(d.charges_paid)} in fees`}</p>
              <MonthBars months={d.months} />
            </Card>
            <Card className="p-5 sm:p-6">
              <h2 className="t-section mb-3">Where it went</h2>
              {d.categories.length === 0 ? <p className="text-sm text-muted">No payments in the last 6 months.</p> : <CategoryBars items={d.categories} total={Number(d.total)} />}
            </Card>
            <Card className="p-5 sm:p-6">
              <h2 className="t-section">Credit card use</h2>
              <CardUse c={d.cards} p={d.punctuality} />
            </Card>
            <CreditScores onChanged={load} />
            <Card className="p-5 sm:p-6">
              <div className="flex items-baseline justify-between gap-3 mb-1">
                <h2 className="t-section">Due in 30 days</h2>
                {d.obligations.items.length > 0 && <span className="font-bold text-fg tabular"><Num>{inr(d.obligations.total)}</Num></span>}
              </div>
              {d.obligations.items.length === 0 ? <p className="text-sm text-muted">Nothing due.</p> : (
                <>
                  <DueList dues={d.obligations.items} />
                  {d.obligations.unknown > 0 && <p className="text-xs text-muted mt-2">{d.obligations.unknown} of these {d.obligations.unknown === 1 ? "has" : "have"} no amount yet, so the total is higher.</p>}
                </>
              )}
            </Card>
            {d.tips.length > 0 && (
              <Card className="p-5 sm:p-6">
                <h2 className="t-section mb-1">Suggestions</h2>
                <ul className="divide-y divide-line">
                  {d.tips.map((t) => <LinkRow key={t.title} to={t.path} icon={<Lightbulb className="w-5 h-5 text-gold-fg" aria-hidden />} title={t.title} text={t.text} />)}
                </ul>
              </Card>
            )}
          </div>
        )}
    </>
  );
}

function LinkRow({ to, icon, title, text }) {
  return (
    <li><Link to={to} className="flex items-start gap-3 py-3 -mx-2 px-2 rounded-xl hover:bg-surface-2/60">
      <span className="mt-0.5 shrink-0">{icon}</span>
      <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-fg">{title}</span><span className="block text-sm text-muted">{text}</span></span>
      <ChevronRight className="w-4 h-4 text-subtle mt-1 shrink-0" aria-hidden />
    </Link></li>
  );
}

/** Six monthly totals. One colour; the value shows on hover, focus or tap, and always for the current month. */
function MonthBars({ months }) {
  const [on, setOn] = useState(null);
  const max = Math.max(...months.map((m) => Number(m.total)), 1);
  const shown = on ?? months.length - 1;
  return (
    <div className="mt-5">
      <div className="flex items-end gap-2 h-40 border-b border-line" onPointerLeave={() => setOn(null)}>
        {months.map((m, i) => (
          <button key={m.month} type="button" aria-label={`${m.label}: ${inr(m.total)}`} onPointerEnter={() => setOn(i)} onFocus={() => setOn(i)} onBlur={() => setOn(null)} onClick={() => setOn(i)}
            className="flex-1 h-full flex flex-col items-center justify-end rounded-t-lg focus-visible:outline-2 focus-visible:outline-mint-600">
            <span className={`text-xs font-semibold tabular mb-1 whitespace-nowrap ${shown === i ? "text-fg" : "invisible"}`} aria-hidden>{inr(m.total)}</span>
            <span className={`grow-y w-5 rounded-t-[4px] bg-accent transition-opacity ${on !== null && on !== i ? "opacity-40" : ""}`}
              style={{ animationDelay: `${i * 60}ms`, height: Number(m.total) > 0 ? `${Math.max(3, (Number(m.total) / max) * 78)}%` : 0 }} />
          </button>
        ))}
      </div>
      <div className="flex gap-2 mt-1.5" aria-hidden>{months.map((m) => <span key={m.month} className="flex-1 text-center text-xs text-muted">{m.label}</span>)}</div>
    </div>
  );
}

function CategoryBars({ items, total }) {
  const top = items.slice(0, 6), rest = items.slice(6);
  const rows = rest.length ? [...top, { code: "REST", name: `${rest.length} others`, emoji: "", total: rest.reduce((n, c) => n + Number(c.total), 0) }] : top;
  return (
    <ul className="space-y-3">
      {rows.map((c) => {
        const pct = total ? (Number(c.total) / total) * 100 : 0;
        return (
          <li key={c.code}>
            <div className="flex items-baseline justify-between gap-3 text-sm">
              <span className="text-fg truncate">{c.emoji} {c.name}</span>
              <span className="text-fg font-semibold tabular shrink-0">{inr(c.total)} <span className="text-muted font-normal">{Math.round(pct)}%</span></span>
            </div>
            <div className="h-1.5 mt-1 rounded-full bg-surface-2 overflow-hidden" aria-hidden><div className="grow-x h-full rounded-full bg-accent" style={{ width: `${pct}%` }} /></div>
          </li>
        );
      })}
    </ul>
  );
}

function CardUse({ c, p }) {
  if (!c.count) return <p className="text-sm text-muted mt-1">Link a credit card to see this.</p>;
  return (
    <div className="space-y-4 mt-3">
      <dl className="grid grid-cols-3 gap-3 text-sm">
        <div><dt className="text-xs text-muted">Outstanding</dt><dd className="font-bold text-fg tabular">{c.outstanding === null ? <span className="font-medium text-subtle">Not added</span> : inr(c.outstanding)}</dd></div>
        <div><dt className="text-xs text-muted">Available credit</dt><dd className="font-bold text-fg tabular">{c.available_credit === null ? <span className="font-medium text-subtle">Not added</span> : inr(c.available_credit)}</dd></div>
        <div><dt className="text-xs text-muted">Bills on time</dt><dd className="font-bold text-fg tabular">{p.percent === null ? <span className="font-medium text-subtle">Not known</span> : `${p.percent}%`}</dd></div>
      </dl>
      <ul className="space-y-3">{c.items.map((x) => (
        <li key={x.card_id}>
          <div className="flex justify-between gap-3 text-sm"><span className="text-fg truncate">{x.name} <span className="text-muted tabular">•••• {x.last4}</span></span>
            <span className="text-muted shrink-0">{x.utilization === null ? "Not known" : <><b className="text-fg tabular">{x.utilization}%</b> used</>}</span></div>
          <Utilization value={x.utilization} />
        </li>))}
      </ul>
      <p className="text-xs text-muted">From the bills and limits you added. Lenders usually prefer under 30%.</p>
    </div>
  );
}

/** Share of a card's limit in use. Over 30% is amber, over 75% red; the number is always shown beside it. */
export function Utilization({ value }) {
  if (value === null || value === undefined) return null;
  return (
    <div className="h-1.5 mt-1.5 rounded-full bg-surface-2 overflow-hidden" role="progressbar" aria-label="Credit used" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.min(100, Math.round(value))}>
      <div className={`grow-x h-full rounded-full ${value > 75 ? "bg-danger" : value > 30 ? "bg-warning" : "bg-accent"}`} style={{ width: `${Math.min(100, value)}%` }} />
    </div>
  );
}

/** Credit scores the customer types in. Kredo does not fetch or estimate a score. */
function CreditScores({ onChanged }) {
  const { api } = useAuth();
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [adding, setAdding] = useState(false);
  const load = useCallback(async () => { const r = await api("/credit-scores"); setRows(r.ok ? r.data.scores : []); }, [api]);
  useEffect(() => { load(); }, [load]);
  const remove = async (id) => {
    const r = await api(`/credit-scores/${id}`, { method: "DELETE" });
    if (r.ok) { load(); onChanged(); } else toast("error", r.message);
  };
  const last = rows?.[0];
  return (
    <Card className="p-5 sm:p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="t-section">Credit score</h2>
        <Button size="sm" variant="secondary" onClick={() => setAdding(true)}><Plus className="w-4 h-4" aria-hidden />Add score</Button>
      </div>
      {rows === null ? <Skeleton className="h-24 mt-3" /> : !last ? (
        <p className="text-sm text-muted mt-2">Each bureau gives you one free report a year. Add the score from yours to track it here.</p>
      ) : (
        <>
          <p className="mt-3 flex items-baseline gap-2"><span className="text-4xl font-extrabold text-fg tabular"><Num>{last.score}</Num></span><span className="text-sm text-muted">out of 900 · {last.bureau} · {fmtDate(last.checked_on)}</span></p>
          <div className="relative h-1.5 rounded-full bg-surface-2 mt-3" aria-hidden>
            <div className="grow-x h-full rounded-full bg-accent" style={{ width: `${((last.score - 300) / 600) * 100}%` }} />
          </div>
          <div className="flex justify-between text-xs text-subtle mt-1 tabular" aria-hidden><span>300</span><span>900</span></div>
          <ul className="divide-y divide-line mt-3 max-h-60 overflow-y-auto">
            {rows.map((s) => {
              const prev = rows.slice(rows.indexOf(s) + 1).find((x) => x.bureau === s.bureau);
              const diff = prev ? s.score - prev.score : null;
              return (
                <li key={s.id} className="flex items-center gap-3 py-2 text-sm">
                  <span className="font-bold text-fg tabular w-10">{s.score}</span>
                  <span className="flex-1 text-muted">{s.bureau} · {fmtDate(s.checked_on)}</span>
                  {diff !== null && <span className={`text-xs font-semibold tabular ${diff > 0 ? "text-success-fg" : diff < 0 ? "text-danger-fg" : "text-muted"}`}>{diff > 0 ? "+" : ""}{diff}</span>}
                  <button type="button" onClick={() => remove(s.id)} aria-label={`Delete score ${s.score} from ${fmtDate(s.checked_on)}`} className="touch-target p-2 rounded-xl text-muted hover:text-danger-fg hover:bg-danger-soft"><Trash2 className="w-4 h-4" aria-hidden /></button>
                </li>
              );
            })}
          </ul>
        </>
      )}
      <p className="text-xs text-muted mt-3">You enter these scores. Kredo doesn't contact the bureaus.</p>
      {adding && <ScoreDialog onClose={() => setAdding(false)} onSaved={() => { setAdding(false); toast("success", "Score added."); load(); onChanged(); }} />}
    </Card>
  );
}

function ScoreDialog({ onClose, onSaved }) {
  const { api } = useAuth();
  const [f, setF] = useState({ score: "", bureau: "", checked_on: today() });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: "" })); };
  const save = async (e) => {
    e.preventDefault();
    const errs = {};
    if (!(Number(f.score) >= 300 && Number(f.score) <= 900)) errs.score = "Enter a score between 300 and 900.";
    if (!f.bureau) errs.bureau = "Choose the credit bureau.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    const r = await api("/credit-scores", { method: "POST", body: f });
    setBusy(false);
    if (r.ok) onSaved(); else setErrors(Object.keys(r.errors).length ? r.errors : { score: r.message });
  };
  return (
    <ModalShell title="Add credit score" subtitle="From your latest credit report." busy={busy} onClose={onClose}>
      <form onSubmit={save} noValidate className="space-y-4">
        <Field label="Score" error={errors.score}>{(p) => <input {...p} autoFocus inputMode="numeric" maxLength={3} className={`${inputCls(errors.score)} tabular`} placeholder="300 to 900" value={f.score} onChange={(e) => set("score", e.target.value.replace(/\D/g, ""))} />}</Field>
        <Field label="Credit bureau" error={errors.bureau}>{(p) => <select {...p} className={inputCls(errors.bureau)} value={f.bureau} onChange={(e) => set("bureau", e.target.value)}>
          <option value="">Choose</option>{BUREAUS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>}</Field>
        <Field label="Date on the report" error={errors.checked_on}>{(p) => <input {...p} type="date" max={today()} className={inputCls(errors.checked_on)} value={f.checked_on} onChange={(e) => set("checked_on", e.target.value)} />}</Field>
        <Button type="submit" className="w-full" loading={busy}>Save</Button>
      </form>
    </ModalShell>
  );
}
