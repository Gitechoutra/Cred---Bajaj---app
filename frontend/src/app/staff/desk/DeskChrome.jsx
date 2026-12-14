import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { AnimatePresence, motion } from "motion/react";
import { Bell, CheckCheck, Circle } from "lucide-react";
import { timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { deskPaths, NOTIFICATION, useDeskAction, useDeskSession } from "./deskKit";

const KIND_TONE = {
  CRITICAL_TICKET: "bg-danger", SLA_BREACH: "bg-danger", ESCALATED: "bg-[#C084FC]", UNASSIGNED: "bg-warning",
  ASSIGNED: "bg-mint-500", CUSTOMER_REPLY: "bg-[#60A5FA]",
};

/** Bell with unread count and the five latest notifications. Polls (see DeskProvider). */
export function NotificationBell() {
  const { portal } = useStaff();
  const { bell, reloadBell } = useDeskSession();
  const act = useDeskAction();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const unread = bell?.unread || 0;
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const openOne = async (n) => {
    setOpen(false);
    if (!n.read) { await act("/notifications/read", { body: { ids: [n.id] }, quiet: true }); reloadBell(); }
    if (n.link) navigate(n.link.replace(/^\/(admin|support)/, `/${portal}`));
  };
  const markAll = async () => { await act("/notifications/read", { body: { all: true }, quiet: true }); reloadBell(); };

  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => { setOpen((o) => !o); if (!open) reloadBell(); }} aria-expanded={open} aria-haspopup="true"
        aria-label={unread ? `Notifications, ${unread} unread` : "Notifications"}
        className="relative w-10 h-10 rounded-xl flex items-center justify-center text-fg border border-line bg-surface-2/50 hover:bg-surface-2">
        <Bell className="w-[18px] h-[18px]" aria-hidden />
        {unread > 0 && (
          <span key={unread} className="badge-pop absolute -top-1.5 -right-1.5 min-w-5 h-5 px-1 rounded-full bg-danger text-white text-[10.5px] font-bold tabular flex items-center justify-center ring-2 ring-page">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -6 }} transition={{ duration: 0.15 }}
            className="absolute right-0 top-12 z-50 w-[min(360px,calc(100vw-24px))] rounded-2xl border border-line-strong bg-surface shadow-[var(--shadow-pop)] overflow-hidden">
            <div className="px-4 py-3 flex items-center justify-between border-b border-line">
              <p className="font-bold text-fg text-sm">Notifications</p>
              {unread > 0 && <button type="button" onClick={markAll} className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline"><CheckCheck className="w-3.5 h-3.5" aria-hidden />Mark all read</button>}
            </div>
            {!bell?.latest?.length ? <p className="px-4 py-8 text-center text-sm text-muted">You're all caught up.</p> : (
              <ul className="max-h-[360px] overflow-y-auto">
                {bell.latest.map((n) => (
                  <li key={n.id}>
                    <button type="button" onClick={() => openOne(n)} className="w-full text-left px-4 py-3 flex gap-3 hover:bg-surface-2/70 border-b border-line/60 last:border-0">
                      <span aria-hidden className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${n.read ? "bg-transparent" : KIND_TONE[n.kind] || "bg-mint-500"}`} />
                      <span className="min-w-0 flex-1">
                        <span className="block text-[11px] font-semibold uppercase tracking-wider text-subtle">{NOTIFICATION[n.kind] || n.kind}</span>
                        <span className="block text-sm font-semibold text-fg leading-snug">{n.title}</span>
                        {n.body && <span className="block text-xs text-muted truncate">{n.body}</span>}
                        <span className="block text-[11px] text-subtle mt-0.5">{timeAgo(n.created_at)}</span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <Link to={deskPaths(portal).notifications} onClick={() => setOpen(false)}
              className="block text-center text-sm font-semibold text-accent py-3 border-t border-line hover:bg-surface-2/60">View all notifications</Link>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/** Available / away switch. Agents who are away get no new tickets from automatic distribution. */
export function AvailabilityToggle() {
  const { me, reloadMe } = useDeskSession();
  const act = useDeskAction();
  const [busy, setBusy] = useState(false);
  if (!me) return null;
  const on = me.available;
  const flip = async () => {
    setBusy(true);
    const r = await act("/desk/me", { method: "PATCH", body: { available: !on }, success: on ? "You're set to Away — no new tickets will be distributed to you." : "You're Available for new tickets." });
    setBusy(false);
    if (r.ok) reloadMe();
  };
  return (
    <button type="button" role="switch" aria-checked={on} disabled={busy} onClick={flip}
      title={on ? "Available for new tickets — click to set Away" : "Away — click to become Available"}
      className={`inline-flex items-center gap-2 h-10 px-3 rounded-xl border text-xs font-semibold transition-colors disabled:opacity-60 ${on ? "border-mint-600/40 bg-mint-500/10 text-mint-200" : "border-line-strong bg-surface-2/60 text-muted"}`}>
      <Circle className={`w-2.5 h-2.5 ${on ? "fill-mint-400 text-mint-400" : "fill-neutral-500 text-neutral-500"}`} aria-hidden />
      <span className="hidden sm:inline">{on ? "Available" : "Away"}</span>
    </button>
  );
}
