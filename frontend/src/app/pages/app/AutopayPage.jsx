import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { CalendarClock, Pause, Play, Plus, Repeat, Trash2 } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, Card, ConfirmDialog, EmptyState, Field, ModalShell, Row, Skeleton, inputCls, useToast } from "../../components/ui";
import { PageHeader } from "./AppShell";

const STATUS = { ACTIVE: { label: "On", tone: "success" }, PAUSED: { label: "Paused", tone: "warning" }, CANCELLED: { label: "Cancelled", tone: "neutral" } };
const RUN = {
  ACTION_NEEDED: { label: "Waiting for you to approve", tone: "warning" },
  CHARGED: { label: "Paid automatically", tone: "success" },
  OVER_LIMIT: { label: "Over your limit, not paid", tone: "danger" },
  NOTHING_DUE: { label: "Nothing due", tone: "neutral" },
  ALREADY_PAID: { label: "Already paid", tone: "neutral" },
};
const clean = (v) => String(v || "").replace(/[^\d.]/g, "");

/** Autopay for card bills and saved bills. Kredo never pays on its own until the payment gateway turns on recurring
 *  payments for Kredo's account: until then, on the autopay date the customer is told and the payment is opened for them. */
export function AutopayPage() {
  const { api } = useAuth();
  const toast = useToast();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const [form, setForm] = useState(null);           // { rule? } or { target }
  const [cancelling, setCancelling] = useState(null);
  const [busy, setBusy] = useState("");

  const load = useCallback(async () => {
    const r = await api("/autopay");
    if (r.ok) { setD(r.data); setError(""); } else setError(r.message);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const act = async (rule, what, body) => {
    setBusy(rule.id + what);
    const r = await api(`/autopay/${rule.id}/${what}`, { method: "POST", body });
    setBusy("");
    if (r.ok) { toast("success", { pause: "Autopay paused.", resume: "Autopay is on again.", cancel: "Autopay cancelled." }[what]); load(); }
    else toast("error", r.message);
  };

  const canAdd = d && (d.available.cards.length + d.available.saved_bills.length) > 0;
  return (
    <div>
      <PageHeader back={{ to: "/dashboard/cards", label: "Cards" }} title="Autopay"
        text="Choose what to pay, your limit and how many days before the due date. You can pause or cancel any time."
        action={canAdd && <Button size="sm" onClick={() => setForm({})}><Plus className="w-4 h-4" aria-hidden />Set up autopay</Button>} />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : d === null ? <div className="space-y-3"><Skeleton className="h-28" /><Skeleton className="h-28" /></div>
        : (
          <div className="space-y-4 max-w-3xl">
            {!d.charging.available && <Banner tone="info" title="Kredo asks before it pays">{d.charging.reason}</Banner>}
            {d.rules.length === 0 ? (
              <EmptyState icon={Repeat} title="No autopay yet"
                text={canAdd ? "Set up autopay for a card bill or a saved bill." : "Link a card, or save a bill with a due date, to set up autopay."}
                action={canAdd ? <Button size="sm" onClick={() => setForm({})}><Plus className="w-4 h-4" aria-hidden />Set up autopay</Button>
                  : <Link to="/dashboard/cards"><Button size="sm" variant="secondary">Go to cards</Button></Link>} />
            ) : d.rules.map((r) => {
              const st = STATUS[r.status];
              const last = r.last_run && (RUN[r.last_run.status] || RUN.NOTHING_DUE);
              return (
                <Card key={r.id} className="p-4">
                  <div className="flex flex-wrap items-center gap-2">
                    <Repeat className="w-5 h-5 text-mint-600" aria-hidden />
                    <span className="font-semibold text-fg flex-1">{r.name}</span>
                    <Badge tone={st.tone}>{st.label}{r.paused_until ? ` until ${fmtDate(r.paused_until)}` : ""}</Badge>
                  </div>
                  <div className="mt-2 text-sm">
                    <Row k="Pays" v={r.amount_rule === "FIXED" ? `${fmtINR(r.fixed_amount)} each time` : r.amount_rule_label} />
                    <Row k="Limit per bill" v={<span className="tabular">{fmtINR(r.max_amount)}</span>} />
                    <Row k="When" v={r.days_before === 0 ? "On the due date" : `${r.days_before} day${r.days_before === 1 ? "" : "s"} before the due date`} />
                    {r.bill_due_date
                      ? <Row k="This bill" v={<span className="tabular">{fmtINR(r.bill_amount)} · due {fmtDate(r.bill_due_date)}</span>} />
                      : <p className="text-xs text-muted">{r.note}</p>}
                    {r.next_on && <Row k="Autopay date" v={<span className="inline-flex items-center gap-1"><CalendarClock className="w-3.5 h-3.5" aria-hidden />{fmtDate(r.next_on)}</span>} />}
                    {r.over_limit && <p className="text-xs text-danger-fg">This bill is more than your limit, so autopay won't pay it.</p>}
                    {last && <p className="text-xs text-muted mt-1">Last: {last.label} ({fmtDate(r.last_run.due_date)}).</p>}
                  </div>
                  <div className="flex flex-wrap gap-2 mt-3">
                    {r.last_run?.status === "ACTION_NEEDED" && <Link to={r.pay_path}><Button size="sm">Approve payment</Button></Link>}
                    <Button size="sm" variant="secondary" onClick={() => setForm({ rule: r })}>Change</Button>
                    {r.status === "ACTIVE"
                      ? <Button size="sm" variant="ghost" loading={busy === r.id + "pause"} onClick={() => act(r, "pause", {})}><Pause className="w-4 h-4" aria-hidden />Pause</Button>
                      : <Button size="sm" variant="ghost" loading={busy === r.id + "resume"} onClick={() => act(r, "resume")}><Play className="w-4 h-4" aria-hidden />Resume</Button>}
                    <Button size="sm" variant="ghost" onClick={() => setCancelling(r)}><Trash2 className="w-4 h-4" aria-hidden />Cancel autopay</Button>
                  </div>
                </Card>
              );
            })}
          </div>
        )}
      {form && <AutopayForm d={d} rule={form.rule} onClose={() => setForm(null)} onSaved={(m) => { setForm(null); toast("success", m); load(); }} />}
      {cancelling && (
        <ConfirmDialog title="Cancel autopay?" danger confirmLabel="Cancel autopay" busy={busy === cancelling.id + "cancel"}
          message={`Autopay for ${cancelling.name} stops. Bills already paid are not affected.`}
          onConfirm={async () => { await act(cancelling, "cancel"); setCancelling(null); }} onClose={() => setCancelling(null)} />
      )}
    </div>
  );
}

function AutopayForm({ d, rule, onClose, onSaved }) {
  const { api } = useAuth();
  const targets = [
    ...d.available.cards.map((c) => ({ key: `c:${c.card_id}`, label: c.name, card: true })),
    ...d.available.saved_bills.map((s) => ({ key: `s:${s.saved_biller_id}`, label: `${s.name}${s.amount ? ` · usually ${fmtINR(s.amount)}` : ""}`, card: false, amount: s.amount })),
  ];
  const [target, setTarget] = useState(rule ? "" : targets[0]?.key || "");
  const isCard = rule ? rule.target_type === "CARD" : target.startsWith("c:");
  const [f, setF] = useState({
    amount_rule: rule?.amount_rule || (isCard ? "TOTAL" : "FIXED"), fixed_amount: rule?.fixed_amount || "",
    max_amount: rule?.max_amount || "50000", days_before: String(rule?.days_before ?? 2),
  });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: "" })); };

  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    const body = { amount_rule: f.amount_rule, max_amount: clean(f.max_amount), days_before: Number(f.days_before),
      ...(f.amount_rule === "FIXED" ? { fixed_amount: clean(f.fixed_amount) } : {}) };
    if (!rule) Object.assign(body, target.startsWith("c:") ? { card_id: target.slice(2) } : { saved_biller_id: target.slice(2) });
    const r = rule ? await api(`/autopay/${rule.id}`, { method: "PATCH", body }) : await api("/autopay", { method: "POST", body });
    setBusy(false);
    if (r.ok) onSaved(r.data.message);
    else setErrors(r.errors && Object.keys(r.errors).length ? r.errors : { target: r.message });
  };

  return (
    <ModalShell title={rule ? `Change autopay · ${rule.name}` : "Set up autopay"} onClose={onClose} busy={busy}>
      <form onSubmit={save} className="space-y-4">
        {!rule && (
          <Field label="Pay automatically" error={errors.target}>
            {(p) => <select {...p} className={inputCls} value={target} onChange={(e) => { setTarget(e.target.value); setF((x) => ({ ...x, amount_rule: e.target.value.startsWith("c:") ? "TOTAL" : "FIXED" })); }}>
              {targets.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            </select>}
          </Field>
        )}
        <Field label="How much" error={errors.amount_rule}>
          {(p) => <select {...p} className={inputCls} value={f.amount_rule} onChange={set("amount_rule")}>
            {isCard ? <><option value="TOTAL">Full amount due</option><option value="MINIMUM">Minimum due</option></> : <option value="TOTAL">The usual amount</option>}
            <option value="FIXED">A fixed amount</option>
          </select>}
        </Field>
        {f.amount_rule === "FIXED" && (
          <Field label="Fixed amount (₹)" error={errors.fixed_amount}>{(p) => <input {...p} className={inputCls} inputMode="decimal" value={f.fixed_amount} onChange={set("fixed_amount")} />}</Field>
        )}
        <Field label="Never pay more than (₹)" hint="If a bill is more than this, autopay won't pay it and tells you." error={errors.max_amount}>
          {(p) => <input {...p} className={inputCls} inputMode="decimal" value={f.max_amount} onChange={set("max_amount")} />}
        </Field>
        <Field label="When" error={errors.days_before}>
          {(p) => <select {...p} className={inputCls} value={f.days_before} onChange={set("days_before")}>
            {[0, 1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n === 0 ? "On the due date" : `${n} day${n === 1 ? "" : "s"} before the due date`}</option>)}
          </select>}
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Close</Button>
          <Button type="submit" loading={busy}>{rule ? "Save" : "Turn on autopay"}</Button>
        </div>
      </form>
    </ModalShell>
  );
}
