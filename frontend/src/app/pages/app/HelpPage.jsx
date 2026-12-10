import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { ChevronRight, LifeBuoy, Paperclip, Send } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDateTime } from "../../utils/format";
import { Badge, Banner, Button, Card, EmptyState, Field, Skeleton, inputCls, useToast } from "../../components/ui";
import { PageHeader } from "./AppShell";

export const TICKET_STATUS = {
  OPEN: { label: "Waiting for support", tone: "warning" },
  ASSIGNED: { label: "With an agent", tone: "warning" },
  ESCALATED: { label: "With a senior specialist", tone: "warning" },
  IN_PROGRESS: { label: "In progress", tone: "warning" },
  WAITING_ON_CUSTOMER: { label: "Support replied", tone: "success" },
  RESOLVED: { label: "Resolved", tone: "neutral" },
  CLOSED: { label: "Closed", tone: "neutral" },
};
export const CATEGORY_LABEL = {
  PAYMENT: "Failed or pending payment", REFUND: "Refund", BILL: "Bills & recharges", CARD: "Credit cards", ACCOUNT: "My account",
  LOGIN: "Signing in or OTP", REWARDS: "Rewards & offers", COMPLAINT: "A complaint", OTHER: "Something else",
};

/** A file support attached to a reply; downloaded with the session (it is not a public link). */
function AttachmentLink({ ticketId, a }) {
  const { download } = useAuth();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <button type="button" disabled={busy} title={`Download ${a.filename}`}
      onClick={async () => { setBusy(true); const r = await download(`/help/tickets/${ticketId}/attachments/${a.id}`, a.filename); setBusy(false); if (!r.ok) toast("error", r.message); }}
      className="inline-flex items-center gap-1.5 max-w-full h-8 px-2.5 rounded-lg border border-line-strong bg-surface text-xs text-fg hover:bg-surface-2 disabled:opacity-60">
      <Paperclip className="w-3.5 h-3.5 text-muted shrink-0" aria-hidden /><span className="truncate">{a.filename}</span>
    </button>
  );
}

function NewRequest({ onCreated, initialRef }) {
  const { api } = useAuth();
  const [f, setF] = useState({ category: initialRef ? "PAYMENT" : "", subject: "", message: "", payment_ref: initialRef || "" });
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: "" })); };

  const submit = async (e) => {
    e.preventDefault();
    const errs = {};
    if (!f.category) errs.category = "Choose what this is about.";
    if (f.subject.trim().length < 5) errs.subject = "Add a short subject (at least 5 characters).";
    if (f.message.trim().length < 2) errs.message = "Tell us what happened.";
    setErrors(errs);
    if (Object.keys(errs).length || busy) return;
    setBusy(true); setBanner("");
    const r = await api("/help/tickets", { method: "POST", body: { ...f, payment_ref: f.payment_ref.trim() || undefined } });
    setBusy(false);
    if (r.ok) { onCreated(r.data.ticket, r.data.message); return; }
    if (r.code === "VALIDATION_ERROR") setErrors(r.errors); else setBanner(r.message);
  };

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      {banner && <Banner tone="error">{banner}</Banner>}
      <Field label="What is this about?" error={errors.category}>
        {(p) => (
          <select {...p} className={inputCls(errors.category)} value={f.category} onChange={set("category")}>
            <option value="">Choose</option>
            {Object.entries(CATEGORY_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        )}
      </Field>
      <Field label="Subject" error={errors.subject}>
        {(p) => <input {...p} className={inputCls(errors.subject)} maxLength={120} value={f.subject} onChange={set("subject")}
          placeholder="e.g. Electricity bill paid but still showing due" />}
      </Field>
      <Field label="Transaction ID" optional error={errors.payment_ref} hint="From the payment receipt, if this is about a payment.">
        {(p) => <input {...p} className={`${inputCls(errors.payment_ref)} font-mono uppercase`} maxLength={40} value={f.payment_ref}
          onChange={set("payment_ref")} placeholder="BP26…" />}
      </Field>
      <Field label="Message" error={errors.message}>
        {(p) => <textarea {...p} rows={5} maxLength={2000} className={`${inputCls(errors.message)} !h-auto py-3 leading-relaxed`}
          value={f.message} onChange={set("message")} placeholder="What happened, and what did you expect?" />}
      </Field>
      <Button type="submit" className="w-full" loading={busy}><Send className="w-4 h-4" aria-hidden />Send request</Button>
      <p className="text-xs text-muted">Never share your card number, CVV, OTP, MPIN or password — Kredo support will never ask for them.</p>
    </form>
  );
}

/** /dashboard/help — the customer's support requests and a form to raise a new one. */
export function HelpPage() {
  const { api } = useAuth();
  const navigate = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();
  const [tickets, setTickets] = useState(null);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(params.get("new") === "1");

  const load = useCallback(async () => {
    const r = await api("/help/tickets");
    if (r.ok) { setTickets(r.data.tickets); setError(""); } else setError(r.message);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Help & support"
        text="Raise a request about a payment, bill, card or your account. Our team replies here and by email."
        action={!creating && <Button size="sm" onClick={() => setCreating(true)}>New request</Button>} />
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_400px] gap-6 items-start">
        <Card className="p-4 sm:p-6">
          <h2 className="text-lg font-bold text-fg mb-3">Your requests</h2>
          {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
            : tickets === null ? <div className="space-y-2.5">{[0, 1].map((i) => <Skeleton key={i} className="h-16" />)}</div>
            : tickets.length === 0 ? <EmptyState icon={LifeBuoy} title="No requests yet" text="If something isn't right, raise a request — we'll get back to you." />
            : (
              <ul className="divide-y divide-line">
                {tickets.map((t) => {
                  const st = TICKET_STATUS[t.status] || TICKET_STATUS.OPEN;
                  return (
                    <li key={t.id}>
                      <Link to={`/dashboard/help/${t.id}`} className="flex items-center gap-3 py-3.5 group">
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold text-fg truncate group-hover:text-accent">{t.subject}</span>
                          <span className="block text-xs text-muted truncate">{t.reference} · {CATEGORY_LABEL[t.category]} · {fmtDateTime(t.last_message_at)}</span>
                        </span>
                        <Badge tone={st.tone}>{st.label}</Badge>
                        <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
        </Card>
        {creating && (
          <Card className="p-5 sm:p-6">
            <h2 className="text-lg font-bold text-fg mb-4">New request</h2>
            <NewRequest initialRef={params.get("ref") || ""}
              onCreated={(t, msg) => { toast("success", msg); navigate(`/dashboard/help/${t.id}`); }} />
          </Card>
        )}
      </div>
    </>
  );
}

/** /dashboard/help/:ticketId — the conversation with support. */
export function TicketPage() {
  const { ticketId } = useParams();
  const { api } = useAuth();
  const toast = useToast();
  const [t, setT] = useState(undefined);
  const [reply, setReply] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const end = useRef(null);

  useEffect(() => {
    api(`/help/tickets/${ticketId}`).then((r) => setT(r.ok ? r.data.ticket : null));
  }, [api, ticketId]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [t?.message_count]);

  if (t === null) return <Navigate to="/dashboard/help" replace />;
  const send = async (e) => {
    e.preventDefault();
    if (reply.trim().length < 2) { setErr("Write a message."); return; }
    setBusy("send"); setErr("");
    const r = await api(`/help/tickets/${ticketId}/messages`, { method: "POST", body: { message: reply } });
    setBusy("");
    if (r.ok) { setT(r.data.ticket); setReply(""); } else setErr(r.errors?.message || r.message);
  };
  const close = async () => {
    setBusy("close");
    const r = await api(`/help/tickets/${ticketId}/close`, { method: "POST" });
    setBusy("");
    if (r.ok) { setT(r.data.ticket); toast("success", r.data.message); } else toast("error", r.message);
  };
  const st = t ? TICKET_STATUS[t.status] || TICKET_STATUS.OPEN : null;

  return (
    <>
      <PageHeader back={{ to: "/dashboard/help", label: "Help & support" }} title={t ? t.subject : "Request"}
        text={t ? `${t.reference} · ${CATEGORY_LABEL[t.category]}${t.payment_ref ? ` · ${t.payment_ref}` : ""}` : ""} />
      {t === undefined ? <Skeleton className="h-80" /> : (
        <Card className="p-4 sm:p-6 max-w-3xl">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
            <Badge tone={st.tone}>{st.label}</Badge>
            {t.status !== "CLOSED" && <Button size="sm" variant="ghost" onClick={close} loading={busy === "close"}>Close request</Button>}
          </div>
          <ol className="space-y-3">
            {t.messages.map((m) => {
              const mine = m.author_role === "USER";
              return (
                <li key={m.id} className={`flex ${mine ? "justify-end" : "justify-start"}`}>
                  <div className={`max-w-[85%] rounded-2xl px-4 py-3 ${mine ? "bg-accent-soft border border-mint-600/30" : "bg-surface-2 border border-line"}`}>
                    <p className="text-xs font-semibold text-muted">{m.author_name} · {fmtDateTime(m.created_at)}</p>
                    <p className="text-sm text-fg mt-1 whitespace-pre-wrap break-words">{m.body}</p>
                    {m.attachments?.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 mt-2">
                        {m.attachments.map((a) => <AttachmentLink key={a.id} ticketId={t.id} a={a} />)}
                      </div>
                    )}
                  </div>
                </li>
              );
            })}
          </ol>
          <div ref={end} />
          {t.status === "CLOSED" ? (
            <p className="text-sm text-muted mt-5">This request is closed. <Link to="/dashboard/help?new=1" className="text-accent font-semibold hover:underline">Raise a new one</Link> if you still need help.</p>
          ) : (
            <form onSubmit={send} noValidate className="mt-5 space-y-3">
              <Field label="Reply" error={err}>
                {(p) => <textarea {...p} rows={3} maxLength={2000} className={`${inputCls(err)} !h-auto py-3`} value={reply}
                  onChange={(e) => { setReply(e.target.value); setErr(""); }} placeholder="Write a message to support" />}
              </Field>
              <Button type="submit" loading={busy === "send"}><Send className="w-4 h-4" aria-hidden />Send</Button>
            </form>
          )}
        </Card>
      )}
    </>
  );
}
