import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { AlertOctagon, AlertTriangle, CheckCircle2, Clock, FileText, Image as ImageIcon, Loader2, Paperclip, Timer } from "lucide-react";
import { useToast } from "../../components/ui";
import { useStaff } from "../StaffAuth";
import { Pill, useAdmin } from "../admin/kit";

/* ── where things live in each portal ───────────────────────────────────── */

const PATHS = {
  admin: {
    home: "/admin/desk", tickets: "/admin/tickets", escalations: "/admin/escalations", customers: "/admin/assist",
    payments: "/admin/issues", notifications: "/admin/notifications", activity: "/admin/desk-activity", sla: "/admin/sla", team: "/admin/team",
  },
  support: {
    home: "/support", tickets: "/support/tickets", escalations: "/support/escalations", customers: "/support/customers",
    payments: "/support/payments", notifications: "/support/notifications", activity: "/support/activity", sla: "/support/sla", team: null,
  },
};
export const deskPaths = (portal) => PATHS[portal] || PATHS.support;

/** GET a desk API path in the current portal ("/tickets" → "/admin/tickets" or "/support/tickets"). */
export function useDesk(path) {
  const { portal } = useStaff();
  return useAdmin(path ? `/${portal}${path}` : null);
}

/** POST/PATCH/PUT in the current portal; shows the error as a toast unless `quiet`. */
export function useDeskAction() {
  const { api, portal } = useStaff();
  const toast = useToast();
  return useCallback(async (path, { method = "POST", body, quiet = false, success } = {}) => {
    const r = await api(`/${portal}${path}`, { method, body: body ?? {} });
    if (!r.ok && !quiet) toast("error", Object.values(r.errors || {})[0] || r.message);
    if (r.ok && (success || (!quiet && r.data?.message))) toast("success", success || r.data.message);
    return r;
  }, [api, portal, toast]);
}

/* ── desk session (me + notifications), shared by the layout and pages ──── */

const DeskCtx = createContext(null);

export function DeskProvider({ children }) {
  const { status } = useStaff();
  const ready = status === "ready";
  const me = useDesk(ready ? "/desk/me" : null);
  const bell = useDesk(ready ? "/notifications/unread-count" : null);
  useEffect(() => {
    if (!ready) return undefined;
    const t = setInterval(() => { if (!document.hidden) bell.reload(); }, 20000);   // new assignments, replies, escalations
    return () => clearInterval(t);
  }, [ready, bell.reload]);   // eslint-disable-line react-hooks/exhaustive-deps
  const value = useMemo(() => ({ me: me.data, reloadMe: me.reload, bell: bell.data, reloadBell: bell.reload }),
    [me.data, me.reload, bell.data, bell.reload]);
  return <DeskCtx.Provider value={value}>{children}</DeskCtx.Provider>;
}

export const useDeskSession = () => useContext(DeskCtx) || { me: null, reloadMe: () => {}, bell: null, reloadBell: () => {} };

/* ── vocabularies ───────────────────────────────────────────────────────── */

export const STATUS = {
  OPEN: { label: "Open", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" },
  ASSIGNED: { label: "Assigned", dot: "bg-[#60A5FA]", cls: "text-[#93C5FD] bg-[#60A5FA]/10 border-[#60A5FA]/30" },
  IN_PROGRESS: { label: "In progress", dot: "bg-[#F59E0B]", cls: "text-warning-fg bg-warning-soft border-warning/30" },
  WAITING_ON_CUSTOMER: { label: "Waiting for customer", dot: "bg-neutral-300", cls: "text-muted bg-surface-2 border-line-strong" },
  ESCALATED: { label: "Escalated", dot: "bg-[#C084FC]", cls: "text-[#D8B4FE] bg-[#C084FC]/10 border-[#C084FC]/30" },
  RESOLVED: { label: "Resolved", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
  CLOSED: { label: "Closed", dot: "bg-neutral-500", cls: "text-subtle bg-surface-2 border-line" },
};
export const LIFECYCLE = ["OPEN", "ASSIGNED", "IN_PROGRESS", "WAITING_ON_CUSTOMER", "ESCALATED", "RESOLVED", "CLOSED"];

export const PRIORITY = {
  CRITICAL: { label: "Critical", level: 4, cls: "text-danger-fg bg-danger-soft border-danger/40", bar: "#EF4444" },
  HIGH: { label: "High", level: 3, cls: "text-[#FDBA74] bg-[#F97316]/10 border-[#F97316]/30", bar: "#F97316" },
  MEDIUM: { label: "Medium", level: 2, cls: "text-warning-fg bg-transparent border-line-strong", bar: "#F59E0B" },
  LOW: { label: "Low", level: 1, cls: "text-muted bg-transparent border-line", bar: "#6B7674" },
};
export const PRIORITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];

export const CATEGORY = { PAYMENT: "Payment", REFUND: "Refund", BILL: "Bills", CARD: "Cards", ACCOUNT: "Account", LOGIN: "Sign-in / OTP", REWARDS: "Rewards", COMPLAINT: "Complaint", OTHER: "Other" };
export const SOURCE = { CUSTOMER: "Customer request", COMPLAINT: "Complaint", PAYMENT_FAILURE: "Payment failure (automatic)", STAFF: "Logged by staff" };
export const LEVEL = { ADMIN: "Admin", SENIOR: "Senior support", AGENT: "Support agent" };
export const ESCALATION_REASONS = [
  ["COMPLEX_ISSUE", "Complex issue needs a senior"], ["PAYMENT_UNRESOLVED", "Payment problem not resolved"],
  ["REFUND_ISSUE", "Refund problem"], ["CUSTOMER_COMPLAINT", "Customer complaint / unhappy customer"],
  ["SLA_RISK", "At risk of missing the SLA"], ["NEEDS_AUTHORISATION", "Needs Admin authorisation"], ["OTHER", "Other"],
];

export const EVENT = {
  CREATED: "Ticket created", ASSIGNED: "Assigned", REASSIGNED: "Reassigned", UNASSIGNED: "Unassigned", ACCEPTED: "Accepted",
  STATUS_CHANGED: "Status changed", PRIORITY_CHANGED: "Priority changed", REPLIED: "Replied to customer", NOTE_ADDED: "Internal note",
  CUSTOMER_REPLIED: "Customer replied", ESCALATED: "Escalated", ESCALATION_RESOLVED: "Escalation reviewed",
  CRITICAL_FLAGGED: "Flagged critical", SLA_RESPONSE_BREACHED: "First-response SLA breached",
  SLA_RESOLUTION_BREACHED: "Resolution SLA breached", UNASSIGNED_ALERT: "Unpicked-ticket alert", SLA_RETIMED: "SLA re-timed",
};

export const NOTIFICATION = {
  NEW_TICKET: "New ticket", ASSIGNED: "Assigned to you", REASSIGNED: "Reassigned", CUSTOMER_REPLY: "Customer reply",
  ESCALATED: "Escalation", ESCALATION_RESOLVED: "Escalation reviewed", CRITICAL_TICKET: "Critical ticket", SLA_BREACH: "SLA breach",
  UNASSIGNED: "Not picked up", NOTE: "Internal note",
};

/* ── badges ─────────────────────────────────────────────────────────────── */

export const StatusPill = ({ status }) => <Pill status={status} map={STATUS} />;

export function PriorityTag({ priority, compact }) {
  const p = PRIORITY[priority] || PRIORITY.MEDIUM;
  // Four rising bars, filled up to the level: readable at a glance and without colour.
  return (
    <span key={priority} className={`pill-in inline-flex items-center gap-1.5 h-6 px-2 rounded-md border text-[11.5px] font-semibold whitespace-nowrap ${p.cls}`}>
      {priority === "CRITICAL" ? <AlertOctagon className="w-3 h-3" aria-hidden /> : (
        <span aria-hidden className="inline-flex items-end gap-[2px] h-3">
          {[1, 2, 3, 4].map((n) => <span key={n} className="w-[3px] rounded-[1px]" style={{ height: `${n * 25}%`, background: n <= p.level ? p.bar : "var(--le-line-strong)" }} />)}
        </span>
      )}{compact ? p.label.slice(0, 4) : p.label}
    </span>
  );
}

/** "2h 05m", "3d 4h", "12m". */
export function fmtMins(m) {
  if (m === null || m === undefined) return "—";
  const a = Math.abs(Math.round(m));
  if (a < 60) return `${a}m`;
  if (a < 1440) return `${Math.floor(a / 60)}h ${String(a % 60).padStart(2, "0")}m`;
  return `${Math.floor(a / 1440)}d ${Math.floor((a % 1440) / 60)}h`;
}

const useNow = (every = 30000) => {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), every); return () => clearInterval(t); }, [every]);
  return now;
};

const SLA_TONE = {
  BREACHED: { label: "Overdue", cls: "text-danger-fg bg-danger-soft border-danger/40", icon: AlertTriangle },
  AT_RISK: { label: "Due soon", cls: "text-warning-fg bg-warning-soft border-warning/40", icon: Timer },
  ON_TRACK: { label: "On track", cls: "text-muted bg-surface-2 border-line-strong", icon: Clock },
  MET: { label: "SLA met", cls: "text-success-fg bg-success-soft border-mint-600/30", icon: CheckCircle2 },
};

/** SLA state with a live countdown to the next deadline (first response, then resolution). */
export function SlaTag({ sla, showTime = true }) {
  const now = useNow();
  if (!sla) return null;
  const tone = SLA_TONE[sla.overall] || SLA_TONE.ON_TRACK;
  const Icon = tone.icon;
  let text = tone.label;
  if (showTime && sla.next_due_at) {
    const mins = (new Date(sla.next_due_at).getTime() - now) / 60000;
    text = mins < 0 ? `Overdue ${fmtMins(mins)}` : `Due in ${fmtMins(mins)}`;
  }
  return (
    <span className={`inline-flex items-center gap-1 h-6 px-2 rounded-md border text-[11px] font-semibold whitespace-nowrap tabular ${tone.cls}`}
      title={sla.next_due_at ? `Next deadline ${new Date(sla.next_due_at).toLocaleString()}` : undefined}>
      <Icon className="w-3 h-3" aria-hidden />{text}
    </span>
  );
}

/** One SLA clock (first response or resolution) for the ticket side panel. */
export function SlaClock({ label, state, due, doneAt, minutes }) {
  const now = useNow();
  const tone = SLA_TONE[state] || SLA_TONE.ON_TRACK;
  const left = due ? (new Date(due).getTime() - now) / 60000 : null;
  return (
    <div className={`rounded-2xl border px-3.5 py-3 ${tone.cls}`}>
      <p className="text-[11px] font-semibold uppercase tracking-wider opacity-80">{label}</p>
      <p className="text-sm font-bold mt-0.5 tabular">
        {doneAt ? `${state === "BREACHED" ? "Missed" : "Met"} · ${fmtMins(minutes)}` : state === "NONE" ? "No deadline"
          : left === null ? tone.label : left < 0 ? `Overdue by ${fmtMins(left)}` : `${fmtMins(left)} left`}
      </p>
      {due && <p className="text-[11px] opacity-75 mt-0.5">Due {new Date(due).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}</p>}
    </div>
  );
}

export function StaffName({ s, me }) {
  if (!s) return <span className="text-subtle">Unassigned</span>;
  return <span>{s.full_name || s.email}{me && s.user_id === me ? " (you)" : ""}</span>;
}

/* ── attachments ────────────────────────────────────────────────────────── */

export const MAX_FILES = 3;
export const MAX_BYTES = 5 * 1024 * 1024;
const OK_TYPES = /^(image\/(png|jpeg|gif)|application\/pdf|text\/(plain|csv))$/;

/** File → { filename, data (base64), size }. Throws a readable message for a file the server would refuse. */
export function readAttachment(file) {
  return new Promise((resolve, reject) => {
    const typeOk = OK_TYPES.test(file.type) || /\.(png|jpe?g|gif|pdf|txt|csv)$/i.test(file.name);
    if (!typeOk) { reject(new Error(`${file.name}: only images (PNG, JPEG, GIF), PDF, TXT and CSV files can be attached.`)); return; }
    if (file.size > MAX_BYTES) { reject(new Error(`${file.name} is larger than 5 MB.`)); return; }
    if (!file.size) { reject(new Error(`${file.name} is empty.`)); return; }
    const fr = new FileReader();
    fr.onload = () => resolve({ filename: file.name, data: String(fr.result).split(",")[1] || "", size: file.size, type: file.type });
    fr.onerror = () => reject(new Error(`${file.name} could not be read.`));
    fr.readAsDataURL(file);
  });
}

export const fmtBytes = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

export function AttachmentChip({ a }) {
  const { download, portal } = useStaff();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const Icon = /^image\//.test(a.content_type) ? ImageIcon : a.content_type === "application/pdf" ? FileText : Paperclip;
  return (
    <button type="button" disabled={busy}
      onClick={async () => { setBusy(true); const r = await download(`/${portal}/attachments/${a.id}`, a.filename); setBusy(false); if (!r.ok) toast("error", r.message); }}
      className="inline-flex items-center gap-2 max-w-full h-8 pl-2 pr-3 rounded-lg border border-line-strong bg-surface/70 text-xs text-fg hover:bg-surface-2 hover:border-mint-600/50"
      title={`Download ${a.filename}`}>
      {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" aria-hidden /> : <Icon className="w-3.5 h-3.5 text-muted shrink-0" aria-hidden />}
      <span className="truncate">{a.filename}</span><span className="text-subtle shrink-0">{fmtBytes(a.size)}</span>
    </button>
  );
}

/* ── small form controls for dialogs ───────────────────────────────────── */

export const fieldCls = (err) =>
  `w-full rounded-xl border ${err ? "border-danger" : "border-line-strong"} bg-surface px-3.5 text-sm text-fg placeholder:text-subtle focus:outline-none focus:border-mint-600 focus:ring-4 focus:ring-mint-500/15`;

export function FormRow({ label, error, hint, children, id }) {
  return (
    <div>
      <label htmlFor={id} className="block text-sm font-medium text-fg mb-1.5">{label}</label>
      {children}
      {error ? <p className="mt-1 text-xs text-danger-fg" role="alert">{error}</p> : hint ? <p className="mt-1 text-xs text-muted">{hint}</p> : null}
    </div>
  );
}
