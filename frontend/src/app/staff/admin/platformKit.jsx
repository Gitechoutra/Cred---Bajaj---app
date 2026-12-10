import { useState } from "react";
import { Button, Field, ModalShell, inputCls, useToast } from "../../components/ui";
import { useStaff } from "../StaffAuth";

/* Shared by the money-platform admin pages. */

const GOOD = { dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" };
const WAIT = { dot: "bg-[#F59E0B]", cls: "text-warning-fg bg-warning-soft border-warning/30" };
const BAD = { dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" };
const OFF = { dot: "bg-neutral-500", cls: "text-muted bg-surface-2 border-line-strong" };
export const STATE = {
  ACTIVE: { label: "Active", ...GOOD }, LIVE: { label: "Live", ...GOOD }, SCHEDULED: { label: "Scheduled", ...WAIT }, ENDED: { label: "Ended", ...OFF }, OFF: { label: "Off", ...OFF },
  SUCCESS: { label: "Refunded", ...GOOD }, PENDING: { label: "On its way", ...WAIT }, FAILED: { label: "Failed", ...BAD },
  READY: { label: "Working", ...GOOD }, SANDBOX: { label: "Test mode", ...WAIT }, INTEGRATION_PENDING: { label: "Needs a provider", ...OFF }, UNSUPPORTED: { label: "Not possible", ...OFF },
  PROCESSED: { label: "Processed", ...GOOD }, RECEIVED: { label: "Received", ...WAIT }, IGNORED: { label: "Ignored", ...OFF }, ERROR: { label: "Error", ...BAD },
};

/** Table with the console's look. cols = [[header, cell(row), className?]]. */
export function Table({ cols, rows, rowKey, caption }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead><tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line/70">
          {cols.map(([h, , cls = ""]) => <th key={h} scope="col" className={`px-5 py-3 font-semibold ${cls}`}>{h || <span className="sr-only">Actions</span>}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => (
          <tr key={rowKey ? rowKey(r) : i} className="border-b border-line/60 last:border-0 align-top">
            {cols.map(([h, cell, cls = ""]) => <td key={h} className={`px-5 py-3 text-fg ${cls}`}>{cell(r)}</td>)}
          </tr>))}
        </tbody>
      </table>
    </div>
  );
}

/** Calls an admin API, shows the outcome as a toast, and resolves to the response. */
export function useAction() {
  const { api } = useStaff();
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const run = async (path, { method = "POST", body, key = path, done } = {}) => {
    setBusy(key);
    const r = await api(`/admin${path}`, { method, body });
    setBusy("");
    if (r.ok) { if (done) toast("success", done); } else if (r.code !== "VALIDATION_ERROR" && !Object.keys(r.errors).length) toast("error", r.message);
    return r;
  };
  return [run, busy];
}

/** A dialog form. fields = [{key, label, type?, options?, hint?, optional?, show?(values), rows?}]; `save(values)` resolves to the API response. */
export function FormDialog({ title, subtitle, fields, initial, save, saveLabel = "Save", onClose, onSaved, children, wide = true }) {
  const [f, setF] = useState(initial);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: "" })); };
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    const r = await save(f);
    setBusy(false);
    if (r.ok) onSaved(r); else setErrors(Object.keys(r.errors || {}).length ? r.errors : { _: r.message });
  };
  const shown = fields.filter((x) => !x.show || x.show(f));
  const known = new Set(shown.map((x) => x.key));
  const other = Object.entries(errors).filter(([k, v]) => v && !known.has(k)).map(([, v]) => v);
  return (
    <ModalShell wide={wide} title={title} subtitle={subtitle} busy={busy} onClose={onClose}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <div className="grid sm:grid-cols-2 gap-4">
          {shown.map((x) => x.type === "check" ? (
            <label key={x.key} className="flex items-center gap-3 text-sm text-fg sm:col-span-2 cursor-pointer">
              <input type="checkbox" className="w-4 h-4 accent-[var(--le-accent)]" checked={!!f[x.key]} onChange={(e) => set(x.key, e.target.checked)} />{x.label}</label>
          ) : (
            <Field key={x.key} label={x.label} hint={x.hint} error={errors[x.key]} optional={x.optional} className={x.full || x.type === "area" ? "sm:col-span-2" : ""}>
              {(p) => {
                const cls = inputCls(errors[x.key]);
                const common = { ...p, value: f[x.key] ?? "", onChange: (e) => set(x.key, x.upper ? e.target.value.toUpperCase() : e.target.value) };
                if (x.type === "select") return <select {...common} className={cls}>{x.options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>;
                if (x.type === "area") return <textarea {...common} rows={x.rows || 3} maxLength={x.max} className={`${cls} !h-auto py-3`} />;
                if (x.type === "date" || x.type === "datetime-local") return <input {...common} type={x.type} className={`${cls} [color-scheme:dark]`} />;
                return <input {...common} inputMode={x.type === "number" ? "decimal" : undefined} maxLength={x.max || 80} autoComplete="off" placeholder={x.placeholder} className={cls} />;
              }}
            </Field>
          ))}
        </div>
        {typeof children === "function" ? children(f, set, errors) : children}
        {other.length > 0 && <p className="text-[13px] text-danger-fg" role="alert">{other[0]}</p>}
        <div className="flex gap-2">
          <Button variant="secondary" className="flex-1" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" className="flex-1" loading={busy}>{saveLabel}</Button>
        </div>
      </form>
    </ModalShell>
  );
}

/** UTC ISO → the value of a datetime-local input, in India time (which is how the server reads it back). */
export const toLocalInput = (s) => (s ? new Date(new Date(s).getTime() + 330 * 60000).toISOString().slice(0, 16) : "");
