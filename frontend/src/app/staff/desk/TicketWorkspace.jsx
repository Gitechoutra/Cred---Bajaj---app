import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { motion } from "motion/react";
import { SPRING } from "../../motion/curve";
import {
  ArrowUpRight, CheckCircle2, Hand, History, Lock, MessageSquare, Paperclip, RotateCcw, Send, ShieldAlert, ShieldCheck, StickyNote, UserPlus, X,
} from "lucide-react";
import { Button, ModalShell, Skeleton, useToast } from "../../components/ui";
import { fmtDateTime, fmtINR, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { Avatar, ErrorState, KV, Panel, Pill, TXN_STATUS } from "../admin/kit";
import {
  AttachmentChip, CATEGORY, deskPaths, ESCALATION_REASONS, EVENT, fieldCls, fmtBytes, FormRow, LEVEL, MAX_FILES, PRIORITIES, PRIORITY,
  PriorityTag, readAttachment, SlaClock, SlaTag, SOURCE, STATUS, StatusPill, useDesk, useDeskAction, useDeskSession,
} from "./deskKit";

const selCls = "h-9 pl-3 pr-8 rounded-xl border border-line-strong bg-surface text-fg text-sm disabled:opacity-50 max-w-full";

/* ── dialogs ─────────────────────────────────────────────────────────────── */

function EscalateDialog({ t, onClose, onDone }) {
  const act = useDeskAction();
  const { me } = useDeskSession();
  const [f, setF] = useState({ level: me?.level === "SENIOR" ? "ADMIN" : "SENIOR", reason: "", details: "" });
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    const err = {};
    if (!f.reason) err.reason = "Choose the reason.";
    if (f.details.trim().length < 10) err.details = "Explain what has been tried and what is needed (at least 10 characters).";
    if (Object.keys(err).length) { setErrors(err); return; }
    setBusy(true);
    const r = await act(`/tickets/${t.id}/escalate`, { body: f, quiet: true });
    setBusy(false);
    if (!r.ok) { setErrors({ ...(r.errors || {}), form: r.message }); return; }
    onDone(r.data.ticket, r.data.message);
  };
  return (
    <ModalShell title={`Escalate ${t.reference}`} subtitle="Senior support or Admin is notified straight away and can take it over." onClose={onClose} busy={busy}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <fieldset>
          <legend className="text-sm font-medium text-fg mb-1.5">Escalate to</legend>
          <div className="grid grid-cols-2 gap-2">
            {[["SENIOR", "Senior support", "Complex cases, refunds, unhappy customers"], ["ADMIN", "Admin", "Authorisation, policy, account actions"]].map(([k, l, d]) => (
              <label key={k} className={`cursor-pointer rounded-xl border p-3 ${f.level === k ? "border-mint-600 bg-mint-500/10" : "border-line-strong hover:bg-surface-2"}`}>
                <input type="radio" name="level" value={k} checked={f.level === k} onChange={() => setF((x) => ({ ...x, level: k }))} className="sr-only" />
                <span className="block text-sm font-semibold text-fg">{l}</span><span className="block text-xs text-muted mt-0.5">{d}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <FormRow label="Reason" id="esc-reason" error={errors.reason}>
          <select id="esc-reason" value={f.reason} onChange={(e) => { setF((x) => ({ ...x, reason: e.target.value })); setErrors({}); }} className={`${fieldCls(errors.reason)} h-11`}>
            <option value="">Choose…</option>
            {ESCALATION_REASONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </FormRow>
        <FormRow label="Details" id="esc-details" error={errors.details} hint="What you checked, what the customer needs, and what you are asking for.">
          <textarea id="esc-details" rows={4} maxLength={4000} value={f.details} onChange={(e) => { setF((x) => ({ ...x, details: e.target.value })); setErrors({}); }} className={`${fieldCls(errors.details)} py-3`} />
        </FormRow>
        {errors.form && <p className="text-sm text-danger-fg" role="alert">{errors.form}</p>}
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button><Button type="submit" loading={busy}><ShieldAlert className="w-4 h-4" aria-hidden />Escalate</Button></div>
      </form>
    </ModalShell>
  );
}

function ReviewDialog({ t, esc, onClose, onDone }) {
  const act = useDeskAction();
  const [outcome, setOutcome] = useState("TAKE_OVER");
  const [resolution, setResolution] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (resolution.trim().length < 5) { setErr("Write what was decided (at least 5 characters)."); return; }
    setBusy(true);
    const r = await act(`/tickets/${t.id}/escalation/resolve`, { body: { outcome, resolution }, quiet: true });
    setBusy(false);
    if (!r.ok) { setErr(Object.values(r.errors || {})[0] || r.message); return; }
    onDone(r.data.ticket, "Escalation reviewed.");
  };
  return (
    <ModalShell title="Review escalation" subtitle={`${esc.reason_label} — raised by ${esc.raised_by?.full_name || "the system"} ${timeAgo(esc.raised_at)}`} onClose={onClose} busy={busy}>
      <form onSubmit={submit} noValidate className="space-y-4">
        <p className="text-sm text-fg rounded-xl bg-surface-2/60 border border-line p-3 whitespace-pre-wrap">{esc.details}</p>
        <fieldset>
          <legend className="text-sm font-medium text-fg mb-1.5">Outcome</legend>
          <div className="space-y-2">
            {[["TAKE_OVER", "Take it over", "Assign the ticket to me and handle it"], ["RETURN", "Return to the agent", "Give guidance; the agent continues"], ["RESOLVE", "Resolve the ticket", "The issue is settled"]].map(([k, l, d]) => (
              <label key={k} className={`flex items-start gap-3 cursor-pointer rounded-xl border p-3 ${outcome === k ? "border-mint-600 bg-mint-500/10" : "border-line-strong hover:bg-surface-2"}`}>
                <input type="radio" name="outcome" value={k} checked={outcome === k} onChange={() => setOutcome(k)} className="mt-1 accent-[#00C594]" />
                <span><span className="block text-sm font-semibold text-fg">{l}</span><span className="block text-xs text-muted">{d}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
        <FormRow label="Decision / guidance" id="rv-res" error={err}>
          <textarea id="rv-res" rows={3} maxLength={4000} value={resolution} onChange={(e) => { setResolution(e.target.value); setErr(""); }} className={`${fieldCls(err)} py-3`} />
        </FormRow>
        <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose} disabled={busy}>Cancel</Button><Button type="submit" loading={busy}>Save review</Button></div>
      </form>
    </ModalShell>
  );
}

/* ── conversation & composer ─────────────────────────────────────────────── */

function Message({ m }) {
  const fromCustomer = m.author_role === "USER";
  const system = m.author_role === "SYSTEM";
  const cls = m.internal ? "bg-warning/[0.08] border-warning/35 border-dashed" : fromCustomer ? "bg-surface-2 border-line rounded-bl-md" : system ? "bg-surface-2/50 border-line" : "bg-accent-soft border-mint-600/30 rounded-br-md";
  return (
    <li className={`flex ${fromCustomer ? "justify-start" : "justify-end"}`}>
      <div className={`max-w-[88%] min-w-0 rounded-2xl px-4 py-3 border ${cls}`}>
        <p className="text-[11px] font-semibold text-muted flex flex-wrap items-center gap-x-1.5">
          {m.internal && <span className="inline-flex items-center gap-1 text-warning-fg"><Lock className="w-3 h-3" aria-hidden />Internal note ·</span>}
          {m.author_name || "—"}{!fromCustomer && !system ? ` · ${m.author_role === "ADMIN" ? "Admin" : "Support"}` : fromCustomer ? " · Customer" : ""} · {fmtDateTime(m.created_at)}
        </p>
        <p className="text-sm text-fg mt-1 whitespace-pre-wrap break-words">{m.body}</p>
        {m.attachments?.length > 0 && <div className="flex flex-wrap gap-1.5 mt-2">{m.attachments.map((a) => <AttachmentChip key={a.id} a={{ ...a, created_at: m.created_at }} />)}</div>}
      </div>
    </li>
  );
}

function Composer({ t, perms, onSent, onAccept, busyAccept }) {
  const act = useDeskAction();
  const [mode, setMode] = useState(perms.reply ? "reply" : "note");
  const [text, setText] = useState("");
  const [then, setThen] = useState("WAITING_ON_CUSTOMER");
  const [files, setFiles] = useState([]);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef(null);
  const note = mode === "note";
  useEffect(() => { if (!perms.reply && mode === "reply") setMode("note"); }, [perms.reply, mode]);

  const addFiles = async (list) => {
    setErr("");
    const picked = Array.from(list || []);
    if (files.length + picked.length > MAX_FILES) { setErr(`Attach up to ${MAX_FILES} files.`); return; }
    try {
      const read = await Promise.all(picked.map(readAttachment));
      setFiles((f) => [...f, ...read]);
    } catch (e) { setErr(e.message); }
    if (input.current) input.current.value = "";
  };
  const send = async (e) => {
    e.preventDefault();
    if (text.trim().length < 2) { setErr(note ? "Write the note." : "Write a reply."); return; }
    setBusy(true); setErr("");
    const r = await act(`/tickets/${t.id}/messages`, {
      body: { message: text, internal: note, status: note ? undefined : then, attachments: files.map(({ filename, data }) => ({ filename, data })) }, quiet: true,
    });
    setBusy(false);
    if (!r.ok) { setErr(Object.values(r.errors || {})[0] || r.message); return; }
    setText(""); setFiles([]);
    onSent(r.data.ticket, note ? "Internal note added — only staff can see it." : "Reply sent — the customer is notified by email.");
  };

  if (t.status === "CLOSED" && !note) {
    return <div className="p-5 border-t border-line/70 text-sm text-muted">This ticket is closed. Reopen it to reply, or <button type="button" className="text-accent font-semibold hover:underline" onClick={() => setMode("note")}>add an internal note</button>.</div>;
  }
  return (
    <form onSubmit={send} noValidate className={`p-4 sm:p-5 border-t ${note ? "border-warning/30 bg-warning/[0.03]" : "border-line/70"}`}>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <div role="tablist" aria-label="Message type" className="inline-flex p-1 rounded-xl bg-surface-2/80 border border-line">
          <button type="button" role="tab" aria-selected={!note} disabled={!perms.reply} onClick={() => setMode("reply")}
            className={`h-8 px-3 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 disabled:opacity-40 ${!note ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg"}`}><MessageSquare className="w-3.5 h-3.5" aria-hidden />Reply to customer</button>
          <button type="button" role="tab" aria-selected={note} disabled={!perms.note} onClick={() => setMode("note")}
            className={`h-8 px-3 rounded-lg text-xs font-semibold inline-flex items-center gap-1.5 ${note ? "bg-surface text-warning-fg shadow-sm" : "text-muted hover:text-fg"}`}><StickyNote className="w-3.5 h-3.5" aria-hidden />Internal note</button>
        </div>
        {!perms.reply && t.status !== "CLOSED" && (
          <span className="text-xs text-muted">
            {perms.accept ? <>Accept the ticket to reply. <button type="button" disabled={busyAccept} onClick={onAccept} className="text-accent font-semibold hover:underline">Accept now</button></> : "Only the assigned agent, senior support or Admin can reply."}
          </span>
        )}
      </div>
      <label htmlFor="composer" className="sr-only">{note ? "Internal note" : "Reply to the customer"}</label>
      <textarea id="composer" rows={4} maxLength={2000} value={text} onChange={(e) => { setText(e.target.value); setErr(""); }}
        placeholder={note ? "Note for the team — the customer never sees this" : "Write a reply — the customer gets it in the app and by email"}
        className={`w-full rounded-2xl border ${err ? "border-danger" : note ? "border-warning/40" : "border-line-strong"} bg-surface px-4 py-3 text-sm text-fg placeholder:text-subtle focus:outline-none focus:border-mint-600 focus:ring-4 focus:ring-mint-500/15`} />
      {files.length > 0 && (
        <ul className="flex flex-wrap gap-1.5 mt-2" aria-label="Files to attach">
          {files.map((f, i) => (
            <li key={`${f.filename}-${i}`} className="inline-flex items-center gap-1.5 h-8 pl-2.5 pr-1 rounded-lg border border-line-strong bg-surface-2/60 text-xs text-fg max-w-full">
              <Paperclip className="w-3.5 h-3.5 text-muted shrink-0" aria-hidden /><span className="truncate max-w-[180px]">{f.filename}</span><span className="text-subtle">{fmtBytes(f.size)}</span>
              <button type="button" aria-label={`Remove ${f.filename}`} onClick={() => setFiles((x) => x.filter((_, j) => j !== i))} className="w-6 h-6 rounded-md flex items-center justify-center text-muted hover:text-fg hover:bg-surface-2"><X className="w-3.5 h-3.5" /></button>
            </li>
          ))}
        </ul>
      )}
      {err && <p className="text-xs text-danger-fg mt-1.5" role="alert">{err}</p>}
      <div className="flex flex-wrap items-center justify-between gap-2 mt-3">
        <div className="flex flex-wrap items-center gap-2">
          <input ref={input} type="file" multiple accept=".png,.jpg,.jpeg,.gif,.pdf,.txt,.csv,image/png,image/jpeg,image/gif,application/pdf,text/plain,text/csv"
            onChange={(e) => addFiles(e.target.files)} className="sr-only" id="composer-files" />
          <label htmlFor="composer-files" className={`inline-flex items-center gap-1.5 h-9 px-3 rounded-xl border border-line-strong text-sm font-semibold cursor-pointer hover:bg-surface-2 ${files.length >= MAX_FILES ? "opacity-40 pointer-events-none" : "text-fg"}`}>
            <Paperclip className="w-4 h-4" aria-hidden />Attach
          </label>
          <span className="text-[11px] text-subtle">PNG, JPEG, GIF, PDF, TXT, CSV · 5 MB · max {MAX_FILES}</span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {!note && (
            <label className="inline-flex items-center gap-2 text-sm"><span className="text-muted">Then</span>
              <select value={then} onChange={(e) => setThen(e.target.value)} className={selCls}>
                <option value="WAITING_ON_CUSTOMER">Waiting for customer</option><option value="IN_PROGRESS">In progress</option><option value="RESOLVED">Resolved</option>
              </select>
            </label>
          )}
          <Button type="submit" size="sm" loading={busy} className="h-9">{note ? <><StickyNote className="w-4 h-4" aria-hidden />Add note</> : <><Send className="w-4 h-4" aria-hidden />Send reply</>}</Button>
        </div>
      </div>
    </form>
  );
}

/* ── side panels ─────────────────────────────────────────────────────────── */

function CustomerCard({ c, ticket }) {
  const { portal } = useStaff();
  if (!c) return <Panel title="Customer"><p className="text-sm text-muted">This customer's account was deleted.</p></Panel>;
  return (
    <Panel title="Customer" actions={<Link to={`${deskPaths(portal).customers}/${c.user_id}`} className="inline-flex items-center gap-1 text-sm font-semibold text-accent hover:underline">Full profile<ArrowUpRight className="w-3.5 h-3.5" aria-hidden /></Link>}>
      <div className="flex items-center gap-3 mb-3">
        <Avatar name={c.full_name} email={c.email} />
        <span className="min-w-0"><span className="block font-semibold text-fg truncate">{c.full_name || "—"}</span><span className="block text-xs text-muted truncate">{c.email}</span></span>
      </div>
      <KV k="Phone" v={c.mobile_number ? `${c.mobile_number}${c.mobile_verified ? " · verified" : ""}` : "—"} />
      <KV k="Account" v={<Pill status={c.status} map={{ ACTIVE: { label: "Active", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" }, SUSPENDED: { label: "Suspended", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" } }} />} />
      <KV k="Linked cards" v={c.cards} />
      <KV k="Tickets (all time)" v={c.other_tickets} />
      {ticket.payment_ref && <KV k="Transaction" v={<Link className="text-accent hover:underline font-mono text-xs" to={`${deskPaths(portal).payments}?type=DISPUTED&q=${encodeURIComponent(ticket.payment_ref)}`}>{ticket.payment_ref}</Link>} />}
      {c.recent_payments?.length > 0 && (
        <div className="mt-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-subtle mb-1.5">Recent bill payments</p>
          <ul className="space-y-1.5">
            {c.recent_payments.map((p) => (
              <li key={p.id} className={`flex items-center justify-between gap-2 text-xs rounded-lg px-2 py-1.5 ${p.transaction_id === ticket.payment_ref ? "bg-accent-soft border border-mint-600/30" : ""}`}>
                <span className="min-w-0"><span className="block text-fg truncate">{p.title}</span><span className="block text-subtle font-mono truncate">{p.transaction_id}</span></span>
                <span className="text-right shrink-0"><span className="block text-fg tabular">{fmtINR(p.total)}</span><Pill status={p.status} map={TXN_STATUS} /></span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}

function Timeline({ events }) {
  return (
    <ol className="relative space-y-3 before:absolute before:left-[5px] before:top-1 before:bottom-1 before:w-px before:bg-line">
      {events.map((e) => {
        const d = e.details || {};
        const extra = e.kind === "STATUS_CHANGED" ? `${STATUS[d.from]?.label || d.from || "—"} → ${STATUS[d.to]?.label || d.to}`
          : e.kind === "PRIORITY_CHANGED" ? `${PRIORITY[d.from]?.label || d.from} → ${PRIORITY[d.to]?.label || d.to}`
          : ["ASSIGNED", "REASSIGNED"].includes(e.kind) ? `to ${d.to}${d.previous ? ` (was ${d.previous})` : ""}`
          : e.kind === "ESCALATED" ? `to ${d.level === "ADMIN" ? "Admin" : "Senior support"}`
          : e.kind === "ESCALATION_RESOLVED" ? `${(d.outcome || "").replace("_", " ").toLowerCase()}${d.resolution ? ` — ${d.resolution}` : ""}`
          : e.kind === "CREATED" ? `${SOURCE[d.source] || ""}` : d.files ? `${d.files} file(s)` : "";
        const alert = /BREACHED|CRITICAL|ALERT/.test(e.kind);
        return (
          <li key={e.id} className="relative pl-6 text-sm">
            <span aria-hidden className={`absolute left-0 top-1.5 w-[11px] h-[11px] rounded-full border-2 border-page ${alert ? "bg-danger" : e.kind === "ESCALATED" ? "bg-[#C084FC]" : "bg-mint-500"}`} />
            <p className="text-fg"><b className="font-semibold">{EVENT[e.kind] || e.kind}</b>{extra && <span className="text-muted"> · {extra}</span>}</p>
            <p className="text-xs text-subtle">{e.actor?.full_name || "System"} · {fmtDateTime(e.created_at)}</p>
          </li>
        );
      })}
    </ol>
  );
}

/* ── workspace ───────────────────────────────────────────────────────────── */

export function TicketWorkspace({ id, onChanged }) {
  const { me, reloadBell } = useDeskSession();
  const push = useToast();
  const toast = (msg) => push("success", msg);
  const act = useDeskAction();
  const { data, error, loading, reload } = useDesk(`/tickets/${id}`);
  const [t, setT] = useState(null);
  const staff = useDesk(t?.permissions?.assign ? "/assignees" : null);
  const [busy, setBusy] = useState("");
  const [dialog, setDialog] = useState(null);
  const [sideTab, setSideTab] = useState("details");
  const end = useRef(null);
  useEffect(() => { if (data?.ticket) setT(data.ticket); }, [data]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [t?.messages?.length]);
  useEffect(() => {
    const iv = setInterval(() => { if (!document.hidden && !busy) reload(); }, 30000);    // customer replies appear without a refresh
    return () => clearInterval(iv);
  }, [reload, busy]);

  const updated = (ticket, msg) => { setT(ticket); setDialog(null); if (msg) toast(msg); onChanged?.(); reloadBell(); };
  const run = async (key, path, opts, msg) => {
    setBusy(key);
    const r = await act(path, { ...opts, quiet: false, success: msg || undefined });
    setBusy("");
    if (r.ok) { setT(r.data.ticket); onChanged?.(); reloadBell(); } else reload();
    return r;
  };
  const patch = (key, body, msg) => run(key, `/tickets/${id}`, { method: "PATCH", body }, msg);
  const accept = () => run("accept", `/tickets/${id}/accept`, {});

  if (error && !t) return <ErrorState error={error} onRetry={reload} />;
  if (!t) return <div className="grid xl:grid-cols-[minmax(0,1fr)_360px] gap-4"><Skeleton className="h-[560px]" /><Skeleton className="h-[560px]" /></div>;
  const perms = t.permissions;
  const esc = t.open_escalation;
  const closed = t.status === "CLOSED";
  const done = t.status === "RESOLVED" || closed;
  const customer = data?.customer;
  const staffList = staff.data?.staff || [];

  return (
    <div className="grid xl:grid-cols-[minmax(0,1fr)_360px] gap-4 items-start">
      <div className="space-y-4 min-w-0">
        <Panel bodyClass="p-0">
          <div className="p-5 border-b border-line/70">
            <div className="flex flex-wrap items-center gap-2 mb-2">
              <span className="font-mono text-xs text-muted">{t.reference}</span><PriorityTag priority={t.priority} /><StatusPill status={t.status} /><SlaTag sla={t.sla} />
              {t.source !== "CUSTOMER" && <span className="text-[11px] font-semibold text-muted border border-line rounded-md px-2 h-6 inline-flex items-center">{SOURCE[t.source]}</span>}
            </div>
            <h2 className="text-lg sm:text-xl font-bold text-fg break-words">{t.subject}</h2>
            <p className="text-xs text-muted mt-1">{CATEGORY[t.category] || t.category} · opened {fmtDateTime(t.created_at)} · {t.message_count} message{t.message_count === 1 ? "" : "s"}{t.note_count ? ` · ${t.note_count} note${t.note_count === 1 ? "" : "s"}` : ""}</p>

            <div className="flex flex-wrap items-center gap-2 mt-4">
              {perms.accept && <Button size="sm" onClick={accept} loading={busy === "accept"}><Hand className="w-3.5 h-3.5" aria-hidden />{t.assignee?.user_id === me?.user_id ? "Accept ticket" : t.assignee ? "Take over" : "Accept ticket"}</Button>}
              {perms.assign && (
                <label className="inline-flex items-center gap-1.5 text-sm">
                  <UserPlus className="w-4 h-4 text-muted" aria-hidden /><span className="sr-only">Assign to</span>
                  <select aria-label="Assign to" value={t.assignee?.user_id || ""} disabled={!!busy || !staff.data} className={selCls}
                    onChange={(e) => patch("assignee", { assignee: e.target.value || null }, e.target.value ? "Ticket assigned — they have been notified." : "Ticket returned to the unassigned queue.")}>
                    <option value="">Unassigned</option>
                    {staffList.map((s) => <option key={s.user_id} value={s.user_id}>{s.full_name} · {LEVEL[s.level]} · {s.active_tickets}/{s.capacity}{s.available ? "" : " · away"}{s.is_me ? " (me)" : ""}</option>)}
                  </select>
                </label>
              )}
              {perms.status && (
                <select aria-label="Status" value={t.status} disabled={!!busy} className={selCls} onChange={(e) => patch("status", { status: e.target.value }, "Status updated.")}>
                  {Object.entries(STATUS).filter(([k]) => k !== "ESCALATED" || t.status === "ESCALATED").filter(([k]) => k !== "ASSIGNED" || t.assignee).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
                </select>
              )}
              {perms.priority && (
                <select aria-label="Priority" value={t.priority} disabled={!!busy} className={selCls} onChange={(e) => patch("priority", { priority: e.target.value }, `Priority set to ${PRIORITY[e.target.value].label}.`)}>
                  {PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY[p].label} priority</option>)}
                </select>
              )}
              {perms.escalate && <Button size="sm" variant="secondary" onClick={() => setDialog("escalate")}><ShieldAlert className="w-3.5 h-3.5" aria-hidden />Escalate</Button>}
              {perms.handle_escalation && <Button size="sm" variant="secondary" onClick={() => setDialog("review")} className="!border-[#C084FC]/50"><ShieldCheck className="w-3.5 h-3.5" aria-hidden />Review escalation</Button>}
              {perms.status && !done && <Button size="sm" variant="secondary" loading={busy === "resolve"} onClick={() => run("resolve", `/tickets/${id}`, { method: "PATCH", body: { status: "RESOLVED" } }, "Ticket resolved.")}><CheckCircle2 className="w-3.5 h-3.5" aria-hidden />Resolve</Button>}
              {perms.status && t.status === "RESOLVED" && <Button size="sm" variant="ghost" onClick={() => patch("status", { status: "CLOSED" }, "Ticket closed.")}><Lock className="w-3.5 h-3.5" aria-hidden />Close</Button>}
              {perms.status && done && <Button size="sm" variant="ghost" onClick={() => patch("status", { status: t.assignee ? "IN_PROGRESS" : "OPEN" }, "Ticket reopened.")}><RotateCcw className="w-3.5 h-3.5" aria-hidden />Reopen</Button>}
            </div>
            {!perms.status && !perms.accept && !done && (
              <p className="text-xs text-muted mt-3">{t.status === "ESCALATED" ? "This ticket is with senior support / Admin. You can still add internal notes." : "This ticket belongs to another agent. You can add internal notes."}</p>
            )}
          </div>

          {esc && (
            <div className="mx-5 mt-4 rounded-2xl border border-[#C084FC]/40 bg-[#C084FC]/[0.07] p-4 text-sm">
              <p className="font-semibold text-fg flex items-center gap-2"><ShieldAlert className="w-4 h-4 text-[#D8B4FE]" aria-hidden />Escalated to {esc.level === "ADMIN" ? "Admin" : "Senior support"} · {esc.reason_label}</p>
              <p className="text-muted mt-1 whitespace-pre-wrap">{esc.details}</p>
              <p className="text-xs text-subtle mt-1.5">{esc.automatic ? "Raised automatically" : `By ${esc.raised_by?.full_name || "—"}`} · {timeAgo(esc.raised_at)}</p>
            </div>
          )}

          <ol className="p-4 sm:p-5 space-y-3 max-h-[62vh] overflow-y-auto" aria-label="Conversation">
            {t.messages.map((m) => <Message key={m.id} m={m} />)}
            <li ref={end} aria-hidden />
          </ol>
          <Composer key={t.id} t={t} perms={perms} onSent={updated} onAccept={accept} busyAccept={busy === "accept"} />
        </Panel>
      </div>

      <div className="space-y-4 min-w-0">
        <Panel title="SLA" subtitle={`${PRIORITY[t.priority].label} priority deadlines`}>
          <div className="grid grid-cols-2 xl:grid-cols-1 gap-2">
            <SlaClock label="First response" state={t.sla.response} due={t.sla.response_due_at} doneAt={t.sla.first_response_at} minutes={t.sla.first_response_minutes} />
            <SlaClock label="Resolution" state={t.sla.resolution} due={t.sla.resolution_due_at} doneAt={t.sla.resolved_at} minutes={t.sla.resolution_minutes} />
          </div>
        </Panel>
        <Panel title="Assignment">
          <KV k="Agent" v={t.assignee ? `${t.assignee.full_name} · ${LEVEL[t.assignee.level]}` : "Unassigned"} />
          <KV k="Assigned" v={t.assigned_at ? fmtDateTime(t.assigned_at) : "—"} />
          <KV k="Accepted" v={t.accepted_at ? fmtDateTime(t.accepted_at) : t.assignee ? <span className="text-warning-fg">Waiting for the agent</span> : "—"} />
          <KV k="Source" v={SOURCE[t.source]} />
          {t.created_by && <KV k="Logged by" v={t.created_by.full_name} />}
        </Panel>
        <div>
          <div role="tablist" aria-label="Ticket details" className="flex p-1 rounded-2xl bg-surface-2/80 border border-line mb-3">
            {[["details", "Customer"], ["history", `History · ${t.events.length}`], ["files", `Files · ${t.attachments.length}`]].map(([k, l]) => (
              <button key={k} type="button" role="tab" aria-selected={sideTab === k} onClick={() => setSideTab(k)}
                className={`relative flex-1 h-9 rounded-xl text-xs font-semibold whitespace-nowrap transition-colors ${sideTab === k ? "text-fg" : "text-muted hover:text-fg"}`}>
                {sideTab === k && <motion.span layoutId="ticket-side" aria-hidden className="absolute inset-0 rounded-xl bg-surface border border-line-strong" transition={SPRING} />}
                <span className="relative">{l}</span></button>
            ))}
          </div>
          {sideTab === "details" && <CustomerCard c={customer} ticket={t} />}
          {sideTab === "history" && (
            <Panel title="Ticket history" subtitle="Every change, with who made it">
              {t.events.length ? <Timeline events={t.events} /> : <p className="text-sm text-muted">No history yet.</p>}
              {t.escalations.length > 0 && (
                <div className="mt-5 pt-4 border-t border-line">
                  <p className="text-[11px] font-semibold uppercase tracking-wider text-subtle mb-2 flex items-center gap-1.5"><History className="w-3.5 h-3.5" aria-hidden />Escalations</p>
                  <ul className="space-y-2">
                    {t.escalations.map((e) => (
                      <li key={e.id} className="rounded-xl border border-line p-3 text-sm">
                        <p className="font-semibold text-fg">{LEVEL[e.level] || e.level} · {e.reason_label} <span className={`ml-1 text-[11px] ${e.status === "OPEN" ? "text-[#D8B4FE]" : "text-success-fg"}`}>{e.status === "OPEN" ? "Open" : "Reviewed"}</span></p>
                        <p className="text-xs text-muted mt-0.5">{e.details}</p>
                        {e.resolution && <p className="text-xs text-fg mt-1">→ {e.resolution} <span className="text-subtle">({e.handled_by?.full_name})</span></p>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </Panel>
          )}
          {sideTab === "files" && (
            <Panel title="Files">
              {t.attachments.length ? <div className="flex flex-col items-start gap-2">{t.attachments.map((a) => <AttachmentChip key={a.id} a={a} />)}</div>
                : <p className="text-sm text-muted">No files on this ticket. Attach files from the reply box.</p>}
            </Panel>
          )}
        </div>
      </div>

      {dialog === "escalate" && <EscalateDialog t={t} onClose={() => setDialog(null)} onDone={updated} />}
      {dialog === "review" && esc && <ReviewDialog t={t} esc={esc} onClose={() => setDialog(null)} onDone={updated} />}
      {loading && <span className="sr-only" role="status">Refreshing</span>}
    </div>
  );
}

