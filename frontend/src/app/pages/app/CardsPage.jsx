import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { CalendarClock, CheckCircle2, CreditCard, History, Info, Layers, Pencil, Repeat, Plus, ShieldCheck, Star, Trash2 } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { BankLogo } from "../../components/BankLogo";
import { CardLinker } from "../../components/CardLinker";
import { CardStack } from "../../components/CardStack";
import { fmtDate, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, Card, ConfirmDialog, EmptyState, Field, ModalShell, Row, Skeleton, inputCls, useToast } from "../../components/ui";
import { useApp } from "./AppContext";
import { PageHeader } from "./AppShell";
import { CardDetailsDialog } from "./CardDetails";
import { Utilization } from "./InsightsPage";

const todayIso = () => {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
};

/** Bill state → label + tone (status text always accompanies the colour). */
export function billBadge(bill) {
  if (!bill) return null;
  if (bill.status === "PAID") return { label: "Paid", tone: "success" };
  const d = bill.days_left;
  if (d < 0) return { label: `${-d} day${d === -1 ? "" : "s"} overdue`, tone: "danger" };
  if (d === 0) return { label: "Due today", tone: "danger" };
  return { label: `Due in ${d} day${d === 1 ? "" : "s"}`, tone: d <= 5 ? "warning" : "neutral" };
}

function BillDialog({ card, onClose, onSaved }) {
  const { api } = useAuth();
  const open = card.bill && card.bill.status !== "PAID" ? card.bill : null;
  const [f, setF] = useState({
    total_due: open ? open.total_due : "", minimum_due: open ? open.minimum_due : "",
    due_date: open ? open.due_date : "", statement_date: open?.statement_date || "",
  });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState("");
  const set = (k) => (e) => {
    const v = k.endsWith("_due") ? e.target.value.replace(/[^\d.,]/g, "") : e.target.value;    // amounts: digits only
    setF((x) => ({ ...x, [k]: v }));
    setErrors((x) => ({ ...x, [k]: "" }));
  };

  const save = async (e) => {
    e.preventDefault();
    const errs = {};
    if (!f.total_due) errs.total_due = "Enter the total amount due.";
    if (!f.due_date) errs.due_date = "Enter the due date.";
    if (f.minimum_due && Number(f.minimum_due.replace(/,/g, "")) > Number(f.total_due.replace(/,/g, ""))) errs.minimum_due = "The minimum due cannot be more than the total due.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy("save");
    const r = await api(`/cards/${card.card_id}/bill`, { method: "PUT", body: {
      total_due: f.total_due.replace(/,/g, ""), minimum_due: (f.minimum_due || "0").replace(/,/g, ""),
      due_date: f.due_date, statement_date: f.statement_date || undefined } });
    setBusy("");
    if (r.ok) onSaved(r.data.message); else if (r.code === "VALIDATION_ERROR") setErrors(r.errors); else setErrors({ total_due: r.message });
  };
  const remove = async () => {
    setBusy("delete");
    const r = await api(`/cards/${card.card_id}/bill`, { method: "DELETE" });
    setBusy("");
    if (r.ok) onSaved(r.data.message); else setErrors({ total_due: r.message });
  };

  return (
    <ModalShell title={open ? "Edit card bill" : "Add card bill"} busy={!!busy} onClose={onClose}
      subtitle={`${card.provider.name} ${card.masked_number} — from your latest card statement.`}>
      <form onSubmit={save} noValidate className="space-y-4">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Total amount due" error={errors.total_due}>
            {(p) => <input {...p} inputMode="decimal" className={`${inputCls(errors.total_due)} tabular`} placeholder="25,400" value={f.total_due} onChange={set("total_due")} autoFocus />}
          </Field>
          <Field label="Minimum due" optional error={errors.minimum_due}>
            {(p) => <input {...p} inputMode="decimal" className={`${inputCls(errors.minimum_due)} tabular`} placeholder="1,270" value={f.minimum_due} onChange={set("minimum_due")} />}
          </Field>
          <Field label="Payment due date" error={errors.due_date}>
            {(p) => <input {...p} type="date" className={inputCls(errors.due_date)} value={f.due_date} onChange={set("due_date")} />}
          </Field>
          <Field label="Statement date" optional error={errors.statement_date}>
            {(p) => <input {...p} type="date" max={todayIso()} className={inputCls(errors.statement_date)} value={f.statement_date} onChange={set("statement_date")} />}
          </Field>
        </div>
        <p className="text-xs text-muted">Kredo reminds you before the due date (Settings → Notifications). Paying through Bills & Payments updates this automatically.</p>
        <div className="flex gap-2">
          {open && <Button variant="ghost" className="text-danger-fg" onClick={remove} loading={busy === "delete"}><Trash2 className="w-4 h-4" aria-hidden />Remove</Button>}
          <Button type="submit" className="flex-1" loading={busy === "save"}>Save bill</Button>
        </div>
      </form>
    </ModalShell>
  );
}

function PaidDialog({ card, onClose, onSaved }) {
  const { api } = useAuth();
  const b = card.bill;
  const [choice, setChoice] = useState("full");
  const [custom, setCustom] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const amount = choice === "full" ? b.remaining : choice === "min" ? b.minimum_remaining : custom.replace(/,/g, "");
  const submit = async () => {
    if (!(Number(amount) > 0)) { setErr("Enter the amount you paid."); return; }
    setBusy(true);
    const r = await api(`/cards/${card.card_id}/bill/payments`, { method: "POST", body: { amount } });
    setBusy(false);
    if (r.ok) onSaved(r.data.message); else setErr(r.errors?.amount || r.message);
  };
  const opts = [["full", "Full amount", b.remaining], ...(Number(b.minimum_remaining) > 0 && Number(b.minimum_remaining) < Number(b.remaining) ? [["min", "Minimum due", b.minimum_remaining]] : []), ["custom", "Other amount", null]];
  return (
    <ModalShell title="Mark bill as paid" busy={busy} onClose={onClose}
      subtitle={`A payment you made to ${card.provider.short_name} outside Kredo (net banking, the bank's app…).`}>
      <div className="space-y-3">
        {opts.map(([k, l, v]) => (
          <label key={k} className={`flex items-center justify-between gap-3 p-3 rounded-[var(--radius-control)] border cursor-pointer transition-colors ${choice === k ? "border-mint-600 bg-accent-soft" : "border-line-strong hover:border-mint-600/50"}`}>
            <span className="flex items-center gap-2.5 text-sm font-semibold text-fg">
              <input type="radio" name="paid" className="accent-[var(--le-accent)]" checked={choice === k} onChange={() => { setChoice(k); setErr(""); }} />{l}
            </span>
            {v && <span className="text-sm tabular text-fg">{fmtINR(v)}</span>}
          </label>
        ))}
        {choice === "custom" && (
          <Field label="Amount paid" error={err}>
            {(p) => <input {...p} inputMode="decimal" className={`${inputCls(err)} tabular`} value={custom} autoFocus
              onChange={(e) => { setCustom(e.target.value.replace(/[^\d.,]/g, "")); setErr(""); }} placeholder="0.00" />}
          </Field>
        )}
        {err && choice !== "custom" && <Banner tone="error">{err}</Banner>}
        <Button className="w-full" onClick={submit} loading={busy}>Mark paid</Button>
      </div>
    </ModalShell>
  );
}

function HistoryDialog({ card, onClose }) {
  const { api } = useAuth();
  const [rows, setRows] = useState(null);
  useEffect(() => { api(`/cards/${card.card_id}/bills`).then((r) => setRows(r.ok ? r.data.bills : [])); }, [api, card.card_id]);
  return (
    <ModalShell title="Bill history" subtitle={`${card.provider.name} ${card.masked_number}`} onClose={onClose}>
      {rows === null ? <Skeleton className="h-32" /> : rows.length === 0 ? <p className="text-sm text-muted">No bills yet.</p> : (
        <ul className="divide-y divide-line">
          {rows.map((b) => {
            const st = billBadge(b);
            return (
              <li key={b.id} className="flex items-center justify-between gap-3 py-3">
                <span>
                  <span className="block text-sm font-semibold text-fg tabular">{fmtINR(b.total_due)}</span>
                  <span className="block text-xs text-muted">Due {fmtDate(b.due_date)}{b.paid_at ? ` · paid ${fmtDate(b.paid_at)}` : ""}{b.source === "BBPS" ? " · fetched from your bank" : ""}</span>
                </span>
                <Badge tone={st.tone}>{st.label}</Badge>
              </li>
            );
          })}
        </ul>
      )}
    </ModalShell>
  );
}

/** The amount owed on one card, next to its name: what is left on its open bill; ₹0 once paid. */
export function CardAmount({ card }) {
  const owed = card.outstanding;
  return (
    <span className="text-right shrink-0 ml-auto" aria-label={owed == null ? "No bill added" : `Outstanding ${fmtINR(owed)}`}>
      <span className="block text-xs font-semibold uppercase tracking-wider text-muted">Outstanding</span>
      {owed == null
        ? <span className="block text-sm text-subtle">No bill added</span>
        : <span className={`block text-lg font-extrabold tabular leading-tight ${Number(owed) > 0 ? "text-fg" : "text-success-fg"}`}>{fmtINR(owed)}</span>}
    </span>
  );
}

/** One card's bill strip with its actions. */
function BillStrip({ card, onAction }) {
  const navigate = useNavigate();
  const b = card.bill;
  const st = billBadge(b);
  const payHref = `/dashboard/bill-pay/credit_card?issuer=${encodeURIComponent(card.provider.code)}&last4=${card.last4}`;
  if (!b) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-dashed border-line-strong px-3.5 py-3">
        <span className="text-sm text-muted">No bill added yet — add it from your statement to get reminders.</span>
        <Button size="sm" variant="secondary" onClick={() => onAction("bill", card)}><Plus className="w-4 h-4" aria-hidden />Add bill</Button>
      </div>
    );
  }
  const open = b.status !== "PAID";
  return (
    <div className={`rounded-2xl border px-3.5 py-3 ${open && b.days_left < 0 ? "border-danger/40 bg-danger-soft/40" : open && b.days_left <= 5 ? "border-warning/40 bg-warning-soft/40" : "border-line bg-surface-2/60"}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-xs text-muted">{open ? (Number(b.paid_amount) > 0 ? "Left to pay" : "Total due") : "Last bill"}</p>
          <p className="text-xl font-extrabold text-fg tabular leading-tight">{fmtINR(open ? b.remaining : b.total_due)}</p>
          <p className="text-xs text-muted mt-0.5">
            {open && Number(b.minimum_remaining) > 0 && <>Minimum {fmtINR(b.minimum_remaining)} · </>}
            Due {fmtDate(b.due_date)}{b.source === "BBPS" ? " · fetched from your bank" : ""}
          </p>
        </div>
        <Badge tone={st.tone} icon={open ? CalendarClock : CheckCircle2}>{st.label}</Badge>
      </div>
      <div className="flex flex-wrap gap-2 mt-3">
        {open ? (
          <>
            <Button size="sm" onClick={() => navigate(payHref)}>Pay bill</Button>
            <Button size="sm" variant="secondary" onClick={() => onAction("paid", card)}>Mark as paid</Button>
            <Button size="sm" variant="ghost" onClick={() => onAction("bill", card)}><Pencil className="w-3.5 h-3.5" aria-hidden />Edit</Button>
          </>
        ) : <Button size="sm" variant="secondary" onClick={() => onAction("bill", card)}><Plus className="w-4 h-4" aria-hidden />Add next bill</Button>}
        <Button size="sm" variant="ghost" onClick={() => onAction("history", card)}><History className="w-3.5 h-3.5" aria-hidden />History</Button>
      </div>
    </div>
  );
}

/** The front card of the stack: what is owed, when, and how much of the limit is used. */
function FrontCard({ card }) {
  const navigate = useNavigate();
  const b = card.bill && card.bill.status !== "PAID" ? card.bill : null;
  return (
    <Card className="p-4" aria-live="polite">
      {card.credit_limit && (
        <div className="mb-3">
          <p className="flex justify-between gap-3 text-sm text-muted">Used of limit
            <b className="text-fg tabular">{card.utilization != null ? `${card.utilization}% of ` : ""}{fmtINR(card.credit_limit, { decimals: 0 })}</b></p>
          <Utilization value={card.utilization} />
        </div>
      )}
      <Row k={`${card.provider.short_name} ${card.masked_number}`} strong v={b ? fmtINR(b.remaining) : card.bill ? "All paid" : "No bill added"} />
      {b && <Row k="Due date" v={<>{fmtDate(b.due_date)} <Badge tone={billBadge(b).tone}>{billBadge(b).label}</Badge></>} />}
      {b && <Button className="w-full mt-3" onClick={() => navigate(`/dashboard/bill-pay/credit_card?issuer=${encodeURIComponent(card.provider.code)}&last4=${card.last4}`)}>Pay {fmtINR(b.remaining)}</Button>}
    </Card>
  );
}

/** Cards: linked credit cards, their bills (amount due, minimum, due date) and management. */
export function CardsPage() {
  const { api, user } = useAuth();
  const { version, reload } = useApp();
  const navigate = useNavigate();
  const toast = useToast();
  const [cards, setCards] = useState(null);
  const [summary, setSummary] = useState(null);
  const [error, setError] = useState("");
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState(null);
  const [busy, setBusy] = useState(null);
  const [frontId, setFrontId] = useState(null);              // the card at the front of the stack
  const [dialog, setDialog] = useState(null);                // { kind: bill | paid | history, card }

  const load = useCallback(async () => {
    const r = await api("/cards");
    if (r.ok) { setCards(r.data.cards); setSummary(r.data.summary || null); setError(""); } else setError(r.message);
  }, [api]);
  useEffect(() => { load(); }, [load, version]);

  const makePrimary = async (c) => {
    setBusy(c.card_id);
    const r = await api(`/cards/${c.card_id}/primary`, { method: "POST" });
    setBusy(null);
    if (r.ok) { toast("success", `${c.provider.short_name} ${c.masked_number} is now your primary card.`); load(); }
    else toast("error", r.message);
  };
  const remove = async () => {
    setBusy(removing.card_id);
    const r = await api(`/cards/${removing.card_id}`, { method: "DELETE" });
    setBusy(null);
    setRemoving(null);
    if (r.ok) { toast("success", "Card removed."); load(); } else toast("error", r.message);
  };
  const saved = (msg) => { setDialog(null); toast("success", msg); load(); reload(); };

  const primary = cards?.find((c) => c.is_primary) || cards?.[0];
  const front = cards?.find((c) => c.card_id === frontId) || primary;
  const open = (cards || []).filter((c) => c.bill && c.bill.status !== "PAID");
  const totalDue = summary ? Number(summary.total_outstanding) : open.reduce((s, c) => s + Number(c.bill.remaining), 0);
  const unknown = (cards || []).filter((c) => c.outstanding == null).length;
  const known = (cards || []).length > unknown;              // is the amount owed known for any card?
  const limited = (cards || []).filter((c) => c.available_credit != null);
  const next = [...open].sort((a, b) => a.bill.due_date.localeCompare(b.bill.due_date))[0];

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Cards" text="Your credit cards, what's due on each and when. Add a bill from your statement to get reminders."
        action={cards?.length > 0 && <Button size="sm" onClick={() => setAdding(true)}><Plus className="w-4 h-4" aria-hidden />Link card</Button>} />

      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : cards === null ? <div className="grid grid-cols-1 lg:grid-cols-[380px_minmax(0,1fr)] gap-6"><Skeleton className="h-60" /><Skeleton className="h-60" /></div>
        : cards.length === 0 ? (
          <EmptyState icon={CreditCard} title="No linked cards" text="Link your credit cards to track their bills and due dates."
            action={<Button size="sm" onClick={() => setAdding(true)}><Plus className="w-4 h-4" aria-hidden />Link a card</Button>} />
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-[380px_minmax(0,1fr)] gap-6 items-start">
            <div className="space-y-4">
              <CardStack cards={cards} frontId={front.card_id} onFront={setFrontId} holder={user.full_name} />
              <FrontCard card={front} />
              <Card className="p-4">
                <p className="text-xs font-semibold uppercase tracking-wider text-muted">Card bills</p>
                <Row k="Total outstanding" v={<span className="tabular font-bold">{known ? fmtINR(totalDue) : <span className="text-muted font-normal">Add a bill to see it</span>}</span>} />
                {known && unknown > 0 && <p className="text-xs text-muted -mt-1 mb-1 text-right">{unknown === 1 ? "1 card has" : `${unknown} cards have`} no bill added</p>}
                <Row k="Cards with a bill due" v={`${open.length} of ${cards.length}`} />
                {limited.length > 0 && <Row k="Available credit" v={<span className="tabular">{fmtINR(limited.reduce((s, c) => s + Number(c.available_credit), 0))}</span>} />}
                <Row k="Next due" v={next ? `${next.provider.short_name} · ${fmtDate(next.bill.due_date)}` : "—"} />
                <Button size="sm" variant="secondary" className="w-full mt-2" onClick={() => navigate("/dashboard/cards/pay")}>
                  <Layers className="w-4 h-4" aria-hidden />Pay card bills together
                </Button>
                <Button size="sm" variant="ghost" className="w-full" onClick={() => navigate("/dashboard/autopay")}>
                  <Repeat className="w-4 h-4" aria-hidden />Autopay
                </Button>
                <p className="flex items-start gap-1.5 text-xs text-muted mt-2">
                  {front.confirmed ? <ShieldCheck className="w-3.5 h-3.5 mt-0.5 text-mint-600 shrink-0" aria-hidden /> : <Info className="w-3.5 h-3.5 mt-0.5 text-subtle shrink-0" aria-hidden />}{front.provider.short_name} {front.masked_number}: {front.verification_label}
                </p>
              </Card>
            </div>
            <Card className="p-2 sm:p-3">
              <ul className="divide-y divide-line">
                {cards.map((c) => (
                  <li key={c.card_id} className="p-3 space-y-3">
                    <div className="flex flex-wrap items-center gap-3">
                      <BankLogo provider={c.provider} />
                      <span className="min-w-0 flex-[1_1_9rem]">
                        <span className="flex flex-wrap items-baseline gap-x-2"><span className="font-semibold text-fg">{c.nickname || c.provider.name}</span>
                          <span className="text-muted tabular whitespace-nowrap">{c.masked_number}</span></span>
                        <span className="flex flex-wrap items-center gap-1.5 mt-1 text-xs text-muted">
                          {c.is_primary && <Badge tone="gold" icon={Star}>Primary</Badge>}
                          {c.nickname && <span>{c.provider.name} ·</span>}
                          {c.provider.card_product_name && <span>{c.provider.card_product_name} ·</span>}
                          Linked {fmtDate(c.verified_at)}
                        </span>
                      </span>
                      <CardAmount card={c} />
                      <span className="flex items-center gap-1 ml-auto">
                        {!c.is_primary && (
                          <Button size="sm" variant="ghost" onClick={() => makePrimary(c)} loading={busy === c.card_id}>Make primary</Button>
                        )}
                        <button type="button" onClick={() => setRemoving(c)} aria-label={`Remove ${c.provider.short_name} card ${c.masked_number}`}
                          className="touch-target p-2 rounded-xl text-muted hover:text-danger-fg hover:bg-danger-soft">
                          <Trash2 className="w-4 h-4" aria-hidden />
                        </button>
                      </span>
                    </div>
                    <div>
                      {c.credit_limit ? (
                        <div className="mb-2">
                          <p className="text-xs text-muted">{c.available_credit != null && <><b className="text-fg tabular">{fmtINR(c.available_credit, { decimals: 0 })}</b> available of </>}
                            <span className="tabular">{fmtINR(c.credit_limit, { decimals: 0 })}</span> limit{c.utilization != null && ` · ${c.utilization}% used`}</p>
                          <Utilization value={c.utilization} />
                        </div>
                      ) : null}
                      <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
                        <button type="button" onClick={() => setDialog({ kind: "details", card: c })} className="touch-link font-semibold text-accent hover:underline underline-offset-4">
                          {c.credit_limit ? "Card details" : "Add limit and details"}</button>
                        <Link to={`/dashboard/cards/${c.card_id}`} className="touch-link font-semibold text-accent hover:underline underline-offset-4">View card insights</Link>
                        <Link to={`/dashboard/history?card=${c.card_id}`} className="touch-link font-semibold text-accent hover:underline underline-offset-4">Payments</Link>
                      </p>
                    </div>
                    <BillStrip card={c} onAction={(kind, card) => setDialog({ kind, card })} />
                  </li>
                ))}
              </ul>
            </Card>
          </div>
        )}

      {adding && (
        <ModalShell title="Link a credit card" subtitle="Choose your bank or card provider." wide onClose={() => setAdding(false)}>
          <CardLinker onLinked={() => { setAdding(false); toast("success", "Card linked."); load(); }} />
        </ModalShell>
      )}
      {removing && (
        <ConfirmDialog title="Remove this card?" danger busy={busy === removing.card_id} confirmLabel="Remove card"
          message={`Your ${removing.provider.name} card ${removing.masked_number} will be removed from your account.`}
          onConfirm={remove} onClose={() => setRemoving(null)} />
      )}
      {dialog?.kind === "bill" && <BillDialog card={dialog.card} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.kind === "details" && <CardDetailsDialog card={dialog.card} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.kind === "paid" && <PaidDialog card={dialog.card} onClose={() => setDialog(null)} onSaved={saved} />}
      {dialog?.kind === "history" && <HistoryDialog card={dialog.card} onClose={() => setDialog(null)} />}
    </>
  );
}
