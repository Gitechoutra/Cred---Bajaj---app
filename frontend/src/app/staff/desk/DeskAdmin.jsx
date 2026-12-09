import { useEffect, useState } from "react";
import { KeyRound, Pencil, Plus, Shuffle, Timer, UserCheck, UserX, UsersRound } from "lucide-react";
import { Banner, Button, ConfirmDialog, ModalShell, Skeleton } from "../../components/ui";
import { fmtDateTime, timeAgo } from "../../utils/format";
import { Avatar, Empty, ErrorState, PageTitle, Panel } from "../admin/kit";
import { fieldCls, fmtMins, FormRow, LEVEL, PRIORITIES, PriorityTag, useDesk, useDeskAction } from "./deskKit";

/* ── SLA rules ───────────────────────────────────────────────────────────── */

export function DeskSla() {
  const { data, error, loading, reload } = useDesk("/desk/sla");
  const act = useDeskAction();
  const [rows, setRows] = useState({});
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (data) setRows(Object.fromEntries(data.rules.map((r) => [r.priority, { first: String(r.first_response_minutes), total: String(r.resolution_minutes) }])));
  }, [data]);
  const edit = data?.can_edit;
  const changed = data && data.rules.some((r) => rows[r.priority] && (String(r.first_response_minutes) !== rows[r.priority].first || String(r.resolution_minutes) !== rows[r.priority].total));
  const save = async () => {
    const err = {};
    PRIORITIES.forEach((p) => {
      const a = Number(rows[p]?.first), b = Number(rows[p]?.total);
      if (!Number.isInteger(a) || a < 1 || a > 10080) err[p] = "First response: 1 minute to 7 days.";
      else if (!Number.isInteger(b) || b < a || b > 43200) err[p] = "Resolution: at least the first-response time, at most 30 days.";
    });
    setErrors(err);
    if (Object.keys(err).length) return;
    setBusy(true);
    const r = await act("/desk/sla", { method: "PUT", body: { rules: PRIORITIES.map((p) => ({ priority: p, first_response_minutes: Number(rows[p].first), resolution_minutes: Number(rows[p].total) })) } });
    setBusy(false);
    if (r.ok) reload(); else setErrors(r.errors || {});
  };
  return (
    <>
      <PageTitle eyebrow="Support desk" title="SLA rules"
        text="How fast each priority must get a first response and be resolved. Deadlines are measured from when the ticket was raised; breaches are flagged automatically and Admin is notified."
        actions={edit && <><Button size="sm" variant="secondary" disabled={!changed || busy} onClick={reload}>Discard</Button><Button size="sm" onClick={save} loading={busy} disabled={!changed}>Save rules</Button></>} />
      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <Skeleton className="h-80" /> : (
        <div className="space-y-4">
          {!edit && <Banner tone="info">Only Admin can change SLA rules.</Banner>}
          <Panel bodyClass="p-0">
            <div className="overflow-x-auto">
              <table className="w-full text-sm min-w-[640px]">
                <thead><tr className="text-left text-[11px] uppercase tracking-wider text-subtle border-b border-line">
                  <th scope="col" className="px-5 py-3 font-semibold">Priority</th><th scope="col" className="px-3 py-3 font-semibold">First response (minutes)</th>
                  <th scope="col" className="px-3 py-3 font-semibold">Resolution (minutes)</th><th scope="col" className="px-5 py-3 font-semibold">Last changed</th>
                </tr></thead>
                <tbody>
                  {data.rules.map((r) => {
                    const v = rows[r.priority] || { first: "", total: "" };
                    return (
                      <tr key={r.priority} className="border-b border-line/60 last:border-0 align-top">
                        <td className="px-5 py-4"><PriorityTag priority={r.priority} /></td>
                        {["first", "total"].map((k) => (
                          <td key={k} className="px-3 py-3">
                            {edit ? (
                              <>
                                <input type="number" min={1} inputMode="numeric" aria-label={`${r.priority} ${k === "first" ? "first response" : "resolution"} minutes`} value={v[k]}
                                  onChange={(e) => { setRows((x) => ({ ...x, [r.priority]: { ...x[r.priority], [k]: e.target.value } })); setErrors({}); }}
                                  className={`${fieldCls(errors[r.priority])} h-10 w-32 tabular`} />
                                <span className="block text-xs text-muted mt-1">= {fmtMins(Number(v[k]) || 0)}</span>
                              </>
                            ) : <span className="font-semibold text-fg tabular">{fmtMins(k === "first" ? r.first_response_minutes : r.resolution_minutes)}</span>}
                          </td>
                        ))}
                        <td className="px-5 py-4 text-xs text-muted">{r.custom ? fmtDateTime(r.updated_at) : "Default"}{errors[r.priority] && <span className="block text-danger-fg mt-1" role="alert">{errors[r.priority]}</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Panel>
          <div className="grid sm:grid-cols-3 gap-3">
            {[["Due soon", `When ${Math.round(data.at_risk_share * 100)}% or less of the time is left, the ticket is highlighted amber.`],
              ["Overdue", "When a deadline passes, the ticket is flagged, logged in its history, and Admin and the agent are notified."],
              ["Not picked up", `Tickets with no owner for ${data.unassigned_alert_minutes} minutes alert Admin and senior support.`]].map(([t, d]) => (
              <div key={t} className="rounded-2xl border border-line bg-surface/80 p-4"><p className="font-semibold text-fg flex items-center gap-2"><Timer className="w-4 h-4 text-mint-300" aria-hidden />{t}</p><p className="text-sm text-muted mt-1">{d}</p></div>
            ))}
          </div>
          {edit && <p className="text-xs text-muted">Saving re-times the deadlines of active tickets with the changed priorities.</p>}
        </div>
      )}
    </>
  );
}

/* ── Team & workload ─────────────────────────────────────────────────────── */

function AgentDialog({ agent, onClose, onSaved }) {
  const act = useDeskAction();
  const create = !agent;
  const [f, setF] = useState(agent ? { level: agent.level, max_active_tickets: String(agent.capacity), password: "" } : { full_name: "", email: "", password: "", level: "AGENT", max_active_tickets: "15" });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors({}); };
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    const body = create ? f : { level: f.level, max_active_tickets: f.max_active_tickets, ...(f.password ? { password: f.password } : {}) };
    const r = await act(create ? "/desk/agents" : `/desk/agents/${agent.user_id}`, { method: create ? "POST" : "PATCH", body, quiet: true, success: create ? "Agent added — they can sign in at /support/login." : "Agent updated." });
    setBusy(false);
    if (!r.ok) { setErrors({ ...(r.errors || {}), form: r.message }); return; }
    onSaved();
  };
  return (
    <ModalShell title={create ? "Add support agent" : `Edit ${agent.full_name}`} subtitle={create ? "They sign in at /support/login with this email and password." : agent.email} onClose={onClose} busy={busy}>
      <form onSubmit={submit} noValidate className="space-y-4">
        {create && <>
          <FormRow label="Full name" id="ag-name" error={errors.full_name}><input id="ag-name" value={f.full_name} onChange={set("full_name")} className={`${fieldCls(errors.full_name)} h-11`} autoComplete="off" /></FormRow>
          <FormRow label="Email" id="ag-email" error={errors.email}><input id="ag-email" type="email" value={f.email} onChange={set("email")} className={`${fieldCls(errors.email)} h-11`} autoComplete="off" /></FormRow>
        </>}
        <div className="grid grid-cols-2 gap-3">
          <FormRow label="Level" id="ag-level" error={errors.level}><select id="ag-level" value={f.level} onChange={set("level")} className={`${fieldCls()} h-11`}><option value="AGENT">Support agent</option><option value="SENIOR">Senior support</option></select></FormRow>
          <FormRow label="Capacity" id="ag-cap" error={errors.max_active_tickets} hint="Active tickets at once"><input id="ag-cap" type="number" min={1} max={100} value={f.max_active_tickets} onChange={set("max_active_tickets")} className={`${fieldCls(errors.max_active_tickets)} h-11`} /></FormRow>
        </div>
        <FormRow label={create ? "Initial password" : "New password (optional)"} id="ag-pw" error={errors.password} hint={create ? "At least 8 characters with letters and numbers. Share it securely." : "Setting a new password signs them out everywhere."}>
          <input id="ag-pw" type="password" value={f.password} onChange={set("password")} className={`${fieldCls(errors.password)} h-11`} autoComplete="new-password" />
        </FormRow>
        {errors.form && <p className="text-sm text-danger-fg" role="alert">{errors.form}</p>}
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button><Button type="submit" loading={busy}>{create ? "Add agent" : "Save"}</Button></div>
      </form>
    </ModalShell>
  );
}

export function DeskTeam() {
  const { data, error, loading, reload } = useDesk("/desk/agents");
  const act = useDeskAction();
  const [dialog, setDialog] = useState(null);
  const [confirm, setConfirm] = useState(null);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState(null);
  const patch = async (a, body, msg) => { setBusy(a.user_id); const r = await act(`/desk/agents/${a.user_id}`, { method: "PATCH", body, success: msg }); setBusy(""); if (r.ok) reload(); return r; };
  const distribute = async () => {
    setBusy("dist");
    const r = await act("/desk/distribute", {});
    setBusy("");
    if (r.ok) { setResult(r.data.assigned); reload(); }
  };
  const agents = data?.agents || [];
  const support = agents.filter((a) => a.role === "SUPPORT");
  const available = support.filter((a) => a.status === "ACTIVE" && a.available);
  return (
    <>
      <PageTitle eyebrow="Support desk" title="Team & workload" text="Add agents, promote seniors, set capacity and availability, and spread unassigned tickets across available agents."
        actions={<>
          <Button size="sm" variant="secondary" onClick={distribute} loading={busy === "dist"} disabled={!data?.unassigned}><Shuffle className="w-3.5 h-3.5" aria-hidden />Distribute {data?.unassigned ? `${data.unassigned} unassigned` : "unassigned"}</Button>
          <Button size="sm" onClick={() => setDialog({})}><Plus className="w-4 h-4" aria-hidden />Add agent</Button>
        </>} />
      {result && (
        <div className="mb-4"><Banner tone={result.length ? "success" : "info"} action={<Button size="sm" variant="ghost" onClick={() => setResult(null)}>Dismiss</Button>}>
          {result.length ? <>Assigned {result.length} ticket{result.length === 1 ? "" : "s"}: {result.slice(0, 8).map((x) => `${x.reference} → ${x.to}`).join(" · ")}{result.length > 8 ? " …" : ""}</> : "Nothing to assign."}
        </Banner></div>
      )}
      {error ? <ErrorState error={error} onRetry={reload} /> : loading && !data ? <Skeleton className="h-96" /> : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {[["Support agents", support.filter((a) => a.status === "ACTIVE").length], ["Available now", available.length], ["Active tickets", support.reduce((s, a) => s + a.active_tickets, 0)], ["Unassigned", data.unassigned]].map(([l, v]) => (
              <div key={l} className="rounded-2xl border border-line bg-surface p-4"><p className="text-xs font-semibold uppercase tracking-wider text-muted">{l}</p><p className="text-2xl font-extrabold text-fg tabular mt-1">{v}</p></div>
            ))}
          </div>
          {!available.length && data.unassigned > 0 && <Banner tone="warn">No support agent is available — unassigned tickets cannot be distributed. Set someone to Available or add an agent.</Banner>}
          <Panel title="Team" subtitle="Workload = active tickets against capacity" bodyClass="p-0">
            {!agents.length ? <Empty icon={UsersRound} title="No staff accounts" /> : (
              <ul>
                {agents.map((a) => {
                  const pct = Math.min(100, Math.round((a.active_tickets / Math.max(a.capacity, 1)) * 100));
                  const isSupport = a.role === "SUPPORT";
                  return (
                    <li key={a.user_id} className={`px-5 py-4 border-b border-line/60 last:border-0 flex flex-wrap items-center gap-4 ${a.status !== "ACTIVE" ? "opacity-60" : ""}`}>
                      <div className="flex items-center gap-3 min-w-[220px] flex-1">
                        <Avatar name={a.full_name} email={a.email} size="sm" />
                        <span className="min-w-0">
                          <span className="block font-semibold text-fg truncate">{a.full_name}</span>
                          <span className="block text-xs text-muted truncate">{a.email}</span>
                          <span className="block text-[11px] text-subtle">{LEVEL[a.level]} · {a.status === "ACTIVE" ? (a.available ? "Available" : "Away") : "Suspended"} · last sign-in {a.last_login ? timeAgo(a.last_login) : "never"}</span>
                        </span>
                      </div>
                      <div className="w-full sm:w-48">
                        <span className="flex justify-between text-xs text-muted tabular"><span>{a.active_tickets} / {a.capacity} active</span><span>{a.resolved_total} resolved</span></span>
                        <div className="mt-1 h-2 rounded-full bg-surface-2 overflow-hidden" role="img" aria-label={`${a.active_tickets} of ${a.capacity} tickets`}>
                          <div className={`h-full rounded-full ${pct >= 90 ? "bg-danger" : pct >= 70 ? "bg-warning" : "bg-mint-500"}`} style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                      {isSupport ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          {a.status === "ACTIVE" && <Button size="sm" variant="ghost" disabled={busy === a.user_id} onClick={() => patch(a, { available: !a.available }, a.available ? `${a.full_name} set to Away.` : `${a.full_name} set to Available.`)}>
                            {a.available ? <><UserX className="w-3.5 h-3.5" aria-hidden />Set away</> : <><UserCheck className="w-3.5 h-3.5" aria-hidden />Set available</>}</Button>}
                          <Button size="sm" variant="secondary" onClick={() => setDialog(a)}><Pencil className="w-3.5 h-3.5" aria-hidden />Edit</Button>
                          {a.status === "ACTIVE" ? <Button size="sm" variant="ghost" className="!text-danger-fg" onClick={() => setConfirm(a)}><KeyRound className="w-3.5 h-3.5" aria-hidden />Suspend</Button>
                            : <Button size="sm" variant="ghost" disabled={busy === a.user_id} onClick={() => patch(a, { status: "ACTIVE" }, `${a.full_name} reactivated.`)}>Reactivate</Button>}
                        </div>
                      ) : <span className="text-xs text-muted">Admin account</span>}
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
        </div>
      )}
      {dialog && <AgentDialog agent={dialog.user_id ? dialog : null} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); reload(); }} />}
      {confirm && <ConfirmDialog danger title={`Suspend ${confirm.full_name}?`} busy={busy === confirm.user_id}
        message={`They are signed out at once and their ${confirm.active_tickets} active ticket${confirm.active_tickets === 1 ? "" : "s"} go back to the unassigned queue.`}
        confirmLabel="Suspend" onClose={() => setConfirm(null)} onConfirm={async () => { await patch(confirm, { status: "SUSPENDED" }, `${confirm.full_name} suspended.`); setConfirm(null); }} />}
    </>
  );
}
