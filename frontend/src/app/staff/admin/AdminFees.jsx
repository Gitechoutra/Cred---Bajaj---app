import { useState } from "react";
import { Info, Pencil, Percent, Plus, Trash2 } from "lucide-react";
import { Badge, Banner, Button, ConfirmDialog, Field, inputCls } from "../../components/ui";
import { fmtDate, fmtDateTime, fmtINR } from "../../utils/format";
import { Empty, ErrorState, PageTitle, Panel, Pill, TableSkeleton, Tabs, useAdmin, useFilters } from "./kit";
import { FormDialog, STATE, Table, toLocalInput, useAction } from "./platformKit";

const today = () => { const d = new Date(); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
const trim = (v) => (v === null || v === undefined ? "" : String(Number(v)));

/** Fees: the rules customers are charged by, and verified competitor fees to compare with. */
export function AdminFees() {
  const [f, setF] = useFilters({ tab: "rules", amount: "10000" });
  const { data, error, reload } = useAdmin(`/admin/fees?amount=${encodeURIComponent(f.amount)}`);
  const [dialog, setDialog] = useState(null);             // {kind: rule | benchmark, rule?}
  const [confirm, setConfirm] = useState(null);           // {title, message, label, path, method, done}
  const [run, busy] = useAction();
  const close = () => { setDialog(null); reload(); };
  return (
    <>
      <PageTitle eyebrow="Money" title="Fees" text="What customers pay. Changing a rule starts a new version; past payments keep the fee they were charged."
        actions={f.tab === "rules" ? <Button size="sm" className="!h-10" onClick={() => setDialog({ kind: "rule" })} disabled={!data}><Plus className="w-4 h-4" aria-hidden />Add rule</Button>
          : <Button size="sm" className="!h-10" onClick={() => setDialog({ kind: "benchmark" })} disabled={!data}><Plus className="w-4 h-4" aria-hidden />Add competitor fee</Button>} />
      <div className="mb-4"><Tabs id="fees" label="Fees" value={f.tab} onChange={(tab) => setF({ tab })} tabs={[{ key: "rules", label: "Rules" }, { key: "compare", label: "Compare" }]} /></div>
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <TableSkeleton /> : f.tab === "rules" ? (
        <>
          <div className="mb-4"><Banner icon={Info}>The most specific rule wins: a bill type, then its category, then all payments. With no rule, bills cost {fmtINR(data.default.bill)} and card transfers {Number(data.default.transfer_percent)}%, from the server settings.</Banner></div>
          <Panel bodyClass="p-0">
            {!data.rules.length ? <Empty icon={Percent} title="No fee rules yet" text="Add one to charge a fee." /> : (
              <Table rows={data.rules} rowKey={(r) => r.id} cols={[
                ["Rule", (r) => <><b className="block">{r.name}</b><span className="text-xs text-muted">{r.summary}</span>{r.override_reason && <span className="block text-xs text-warning-fg">Not below benchmark: {r.override_reason}</span>}</>],
                ["Applies to", (r) => <span className="text-muted">{r.bill_category_label || r.fee_category_label}{r.payment_method !== "ANY" && " · credit card"}</span>],
                ["From", (r) => <span className="text-muted whitespace-nowrap">{fmtDateTime(r.effective_from)}{r.effective_to && <span className="block text-xs">to {fmtDateTime(r.effective_to)}</span>}</span>, "hidden md:table-cell"],
                ["Status", (r) => <><Pill status={r.state} map={STATE} /><span className="block text-xs text-subtle mt-1">{r.created_by}</span></>],
                ["", (r) => r.state !== "ENDED" && (
                  <span className="flex justify-end gap-1">
                    <Button size="sm" variant="ghost" onClick={() => setDialog({ kind: "rule", rule: r })}><Pencil className="w-3.5 h-3.5" aria-hidden />Change</Button>
                    <Button size="sm" variant="ghost" onClick={() => setConfirm({ title: "End this rule?", label: "End rule", path: `/fees/rules/${r.id}/end`, method: "POST", done: "Rule ended.",
                      message: `“${r.name}” stops applying to new payments now. The next most specific rule applies instead.` })}>End</Button>
                  </span>)],
              ]} />)}
          </Panel>
        </>
      ) : <Compare data={data} amount={f.amount} setAmount={(amount) => setF({ amount })}
        onRetire={(b) => setConfirm({ title: "Remove this competitor fee?", label: "Remove", path: `/fees/benchmarks/${b.id}`, method: "DELETE", done: "Removed.", message: `${b.competitor}'s fee will no longer be compared.` })} />}
      {dialog?.kind === "rule" && <RuleDialog rule={dialog.rule} data={data} onClose={() => setDialog(null)} onSaved={close} />}
      {dialog?.kind === "benchmark" && (
        <FormDialog title="Add a competitor's fee" subtitle="Only add a fee you have seen yourself, with where you saw it." onClose={() => setDialog(null)} onSaved={close}
          initial={{ fee_category: data.categories[0].code, competitor: "CRED", percent: "", flat: "", source: "", verified_on: today(), note: "" }}
          save={(v) => run("/fees/benchmarks", { body: v, done: "Saved." })} fields={[
            { key: "fee_category", label: "Payment type", type: "select", options: data.categories.map((c) => [c.code, c.label]) },
            { key: "competitor", label: "Competitor", max: 60 }, { key: "percent", label: "Fee (%)", type: "number", optional: true }, { key: "flat", label: "Fee (₹)", type: "number", optional: true },
            { key: "source", label: "Where you saw it", full: true, max: 255, placeholder: "Link or description" }, { key: "verified_on", label: "Date checked", type: "date" }, { key: "note", label: "Note", optional: true, max: 255 }]} />
      )}
      {confirm && <ConfirmDialog title={confirm.title} message={confirm.message} confirmLabel={confirm.label} danger busy={!!busy} onClose={() => setConfirm(null)}
        onConfirm={async () => { await run(confirm.path, { method: confirm.method, done: confirm.done }); setConfirm(null); reload(); }} />}
    </>
  );
}

function Compare({ data, amount, setAmount, onRetire }) {
  const [v, setV] = useState(amount);
  const apply = (e) => { e.preventDefault(); if (Number(v) >= 1) setAmount(v); };
  return (
    <Panel bodyClass="p-0" title={`Fee on ${fmtINR(amount, { decimals: 0 })}`} subtitle="Kredo has no competitor fees of its own to show. They appear once you add ones you have checked."
      actions={<form onSubmit={apply} className="flex gap-2"><label><span className="sr-only">Amount</span><input className={`${inputCls()} !h-9 !w-32 text-sm`} inputMode="decimal" value={v} onChange={(e) => setV(e.target.value.replace(/[^\d.]/g, ""))} /></label><Button size="sm" variant="secondary" type="submit">Compare</Button></form>}>
      <Table rows={data.comparison} rowKey={(r) => r.category} cols={[
        ["Payment type", (r) => <b>{r.label}</b>],
        ["Kredo", (r) => <><span className="tabular font-semibold">{fmtINR(r.kredo_fee)}</span><span className="block text-xs text-muted">{r.kredo_rule}</span></>],
        ["Competitor", (r) => r.benchmark ? <><span className="tabular">{fmtINR(r.benchmark.fee)}</span><span className="block text-xs text-muted">{r.benchmark.competitor} · checked {fmtDate(r.benchmark.verified_on)}</span><span className="block text-xs text-subtle break-all max-w-xs">{r.benchmark.source}</span></> : <span className="text-muted">Not checked</span>],
        ["", (r) => r.benchmark && <span className="flex items-center justify-end gap-2">
          <Badge tone={r.below ? "success" : "warning"}>{r.below ? `${fmtINR(r.difference)} cheaper` : Number(r.difference) === 0 ? "Same" : `${fmtINR(Math.abs(Number(r.difference)))} dearer`}</Badge>
          <Button size="sm" variant="ghost" aria-label={`Remove ${r.benchmark.competitor} fee for ${r.label}`} onClick={() => onRetire(r.benchmark)}><Trash2 className="w-4 h-4" aria-hidden /></Button></span>],
      ]} />
    </Panel>
  );
}

function RuleDialog({ rule, data, onClose, onSaved }) {
  const [run] = useAction();
  const [needReason, setNeedReason] = useState(false);
  const [preview, setPreview] = useState(null);
  const initial = rule ? {
    ...rule, bill_category: rule.bill_category || "", percent: trim(rule.percent), flat: trim(rule.flat), min_fee: trim(rule.min_fee), max_fee: trim(rule.max_fee), exempt_upto: trim(rule.exempt_upto),
    tax_percent: trim(rule.tax_percent), provider_percent: trim(rule.provider_percent), override_reason: rule.override_reason || "",
    effective_from: rule.state === "SCHEDULED" ? toLocalInput(rule.effective_from) : "", effective_to: toLocalInput(rule.effective_to),
    slabs: (rule.slabs || []).map((s) => ({ upto: trim(s.upto), percent: trim(s.percent), flat: trim(s.flat) })),
  } : { name: "", fee_category: "ALL", bill_category: "", payment_method: "ANY", kind: "PERCENT", percent: "", flat: "", min_fee: "", max_fee: "", exempt_upto: "", tax_percent: "18", provider_percent: "0",
    effective_from: "", effective_to: "", override_reason: "", slabs: [{ upto: "", percent: "", flat: "" }] };
  // Only the fields of the chosen kind are sent, so a hidden leftover value can't change the fee.
  const bodyOf = (v) => ({
    name: v.name, fee_category: v.fee_category, bill_category: v.fee_category === "ALL" ? "" : v.bill_category, payment_method: v.payment_method, kind: v.kind,
    percent: v.kind === "PERCENT" ? v.percent : "", flat: v.kind === "SLAB" ? "" : v.flat, slabs: v.kind === "SLAB" ? v.slabs : undefined,
    min_fee: v.min_fee, max_fee: v.max_fee, exempt_upto: v.exempt_upto, tax_percent: v.tax_percent, provider_percent: v.provider_percent,
    effective_from: v.effective_from, effective_to: v.effective_to, override_reason: v.override_reason,
  });
  const save = async (v) => {
    const r = await run(rule ? `/fees/rules/${rule.id}` : "/fees/rules", { method: rule ? "PUT" : "POST", body: bodyOf(v), done: "Fee rule saved." });
    if (r.code === "ABOVE_BENCHMARK") { setNeedReason(true); return { ok: false, errors: { override_reason: r.message } }; }
    return r;
  };
  const test = async (v, setErr) => {
    const r = await run("/fees/preview", { body: bodyOf({ ...v, name: v.name || "Preview" }) });
    setErr(r.ok ? "" : r.message); setPreview(r.ok ? r.data : null);
  };
  return (
    <FormDialog title={rule ? "Change fee rule" : "Add fee rule"} subtitle={rule ? "Saves a new version. Past payments are not affected." : undefined} initial={initial} save={save} onClose={onClose} onSaved={onSaved} fields={[
      { key: "name", label: "Name", full: true, placeholder: "e.g. Rent standard fee" },
      { key: "fee_category", label: "Payment type", type: "select", options: [["ALL", "All payments"], ...data.categories.map((c) => [c.code, c.label])] },
      { key: "bill_category", label: "Bill type", type: "select", show: (v) => v.fee_category !== "ALL", options: [["", "All of this type"], ...data.bill_types.map((b) => [b.code, b.name])] },
      { key: "kind", label: "Fee", type: "select", options: [["PERCENT", "Percentage"], ["FLAT", "Fixed amount"], ["SLAB", "By amount slabs"]] },
      { key: "percent", label: "Percentage", type: "number", show: (v) => v.kind === "PERCENT" },
      { key: "flat", label: "Fixed amount (₹)", type: "number", optional: true, show: (v) => v.kind !== "SLAB", hint: "Added to a percentage" },
      { key: "min_fee", label: "Minimum fee (₹)", type: "number", optional: true }, { key: "max_fee", label: "Maximum fee (₹)", type: "number", optional: true },
      { key: "exempt_upto", label: "Free up to (₹)", type: "number", optional: true }, { key: "tax_percent", label: "Tax on the fee (%)", type: "number" },
      { key: "provider_percent", label: "Provider charge (%)", type: "number", optional: true, hint: "Passed on to the customer" },
      { key: "effective_from", label: "Starts", type: "datetime-local", optional: true, hint: "Empty starts now (India time)" }, { key: "effective_to", label: "Ends", type: "datetime-local", optional: true },
      ...(needReason || rule?.override_reason ? [{ key: "override_reason", label: "Reason for not being below the competitor", full: true, max: 255 }] : []),
    ]}>
      {(v, set, errors) => (
        <>
          {v.kind === "SLAB" && <Slabs value={v.slabs?.length ? v.slabs : [{ upto: "", percent: "", flat: "" }]} onChange={(s) => set("slabs", s)} error={errors.slabs} />}
          <Preview v={v} preview={preview} onTest={test} />
        </>
      )}
    </FormDialog>
  );
}

function Slabs({ value, onChange }) {
  const set = (i, k, v) => onChange(value.map((s, j) => (j === i ? { ...s, [k]: v.replace(/[^\d.]/g, "") } : s)));
  return (
    <div className="space-y-2">
      <p className="text-sm font-medium text-fg">Amount slabs <span className="text-subtle font-normal">(leave the last upper limit empty)</span></p>
      {value.map((s, i) => (
        <div key={i} className="grid grid-cols-[1fr_1fr_1fr_auto] gap-2 items-end">
          {[["upto", "Up to ₹"], ["percent", "%"], ["flat", "+ ₹"]].map(([k, l]) => (
            <Field key={k} label={l}>{(p) => <input {...p} inputMode="decimal" className={`${inputCls()} !h-10 text-sm`} value={s[k] ?? ""} onChange={(e) => set(i, k, e.target.value)} />}</Field>))}
          <Button size="sm" variant="ghost" className="!h-10" aria-label={`Remove slab ${i + 1}`} disabled={value.length === 1} onClick={() => onChange(value.filter((_, j) => j !== i))}><Trash2 className="w-4 h-4" aria-hidden /></Button>
        </div>
      ))}
      <Button size="sm" variant="secondary" onClick={() => onChange([...value, { upto: "", percent: "", flat: "" }])}><Plus className="w-4 h-4" aria-hidden />Add slab</Button>
    </div>
  );
}

function Preview({ v, preview, onTest }) {
  const [err, setErr] = useState("");
  return (
    <div className="rounded-2xl border border-line bg-surface-2/50 p-4">
      <div className="flex items-center justify-between gap-3"><p className="text-sm font-semibold text-fg">What customers would pay</p><Button size="sm" variant="secondary" onClick={() => onTest(v, setErr)}>Preview</Button></div>
      {err && <p className="text-[13px] text-danger-fg mt-2">{err}</p>}
      {preview && !err && (
        <table className="w-full text-sm mt-3 tabular">
          <thead><tr className="text-left text-xs text-muted"><th scope="col" className="py-1">Amount</th><th scope="col">Fee</th><th scope="col">Tax</th><th scope="col">Charge</th><th scope="col" className="text-right">Total</th></tr></thead>
          <tbody>{preview.rows.map((r) => <tr key={r.amount} className="border-t border-line/60 text-fg"><td className="py-1">{fmtINR(r.amount, { decimals: 0 })}</td><td>{fmtINR(r.fee)}</td><td>{fmtINR(r.tax)}</td><td>{fmtINR(r.provider_charge)}</td><td className="text-right">{fmtINR(r.total)}</td></tr>)}</tbody>
        </table>
      )}
    </div>
  );
}
