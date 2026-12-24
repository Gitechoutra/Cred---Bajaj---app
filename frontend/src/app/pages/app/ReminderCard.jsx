import { useState } from "react";
import { Link } from "react-router";
import { BellRing, X } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../components/ui";

const KEYS = [
  ["reminders_enabled", "Due-date reminders", "5 days and 1 day before, on the day, and if a date is missed"],
  ["remind_cards", "Credit card bills", "Bills you've added on the Cards page"],
  ["remind_bills", "Saved bills", "Electricity, mobile, rent and other saved billers"],
];
const dismissKey = (uid) => `kredo.reminder-card.dismissed.${uid}`;

/** "Never miss a due date": the reminder switches from Settings → Notifications, where people pay bills.
 *  Reminders are sent by the existing reminder service (email) and due bills also show in the app. */
export function ReminderCard() {
  const { api, user, refreshUser } = useAuth();
  const toast = useToast();
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(dismissKey(user.user_id)) === "1"; } catch { return false; } });
  const [busy, setBusy] = useState(null);
  const prefs = user.notifications || {};
  if (hidden) return null;

  const dismiss = () => { try { localStorage.setItem(dismissKey(user.user_id), "1"); } catch { /* private mode */ } setHidden(true); };
  const toggle = async (key) => {
    setBusy(key);
    const r = await api("/authentication/preferences", { method: "PATCH", body: { [key]: !prefs[key] } });
    if (r.ok) { await refreshUser(); toast("success", "Reminder settings saved."); } else toast("error", r.message);
    setBusy(null);
  };
  const on = !!prefs.reminders_enabled;
  // A plain function, not a component: a component made inside render would remount and drop keyboard focus.
  const sw = (k, label, small) => (
    <button type="button" role="switch" aria-checked={!!prefs[k]} aria-label={label} onClick={() => toggle(k)} disabled={!!busy}
      className={`relative shrink-0 rounded-full transition-colors duration-200 disabled:opacity-60 ${small ? "w-10 h-6" : "w-12 h-7"} ${prefs[k] ? "bg-mint-600" : "bg-line-strong"}`}>
      <span className={`absolute top-0.5 left-0.5 rounded-full bg-white shadow-sm transition-transform duration-200 ${small ? "w-5 h-5" : "w-6 h-6"} ${prefs[k] ? (small ? "translate-x-4" : "translate-x-5") : ""}`} />
    </button>
  );

  return (
    <section aria-labelledby="remind-h" className="mt-4 rounded-[var(--radius-card)] border border-line bg-surface">
      <div className="flex items-center gap-3 p-4">
        <span className="w-10 h-10 rounded-xl bg-accent-soft text-accent flex items-center justify-center shrink-0" aria-hidden><BellRing className="w-5 h-5" /></span>
        <div className="min-w-0 flex-1">
          <h3 id="remind-h" className="text-sm font-bold text-fg">Never miss a due date</h3>
          <p className="text-xs text-muted mt-0.5">
            {prefs.email_available ? `${KEYS[0][2]}. Sent to ${user.email || "your verified email"}.` : "Verify your email in Settings to receive reminders. Your choices are saved now."}
          </p>
        </div>
        {sw("reminders_enabled", KEYS[0][1])}
        <button type="button" onClick={dismiss} aria-label="Dismiss reminders card"
          className="w-10 h-10 -mr-1 rounded-full flex items-center justify-center text-subtle hover:text-fg hover:bg-surface-2 shrink-0">
          <X className="w-4 h-4" aria-hidden /></button>
      </div>
      {on && (
        <div className="grid sm:grid-cols-2 gap-px bg-line border-t border-line rounded-b-[var(--radius-card)] overflow-hidden">
          {KEYS.slice(1).map(([key, label, text]) => (
            <div key={key} className="flex items-center justify-between gap-3 px-4 py-3 bg-surface">
              <span className="min-w-0">
                <span className="block text-[13px] font-semibold text-fg">{label}</span>
                <span className="block text-xs text-muted truncate">{text}</span>
              </span>
              {sw(key, label, true)}
            </div>
          ))}
        </div>
      )}
      <div className="px-4 border-t border-line">
        <Link to="/dashboard/settings#notifications" className="inline-flex items-center min-h-[40px] text-xs font-semibold text-accent hover:underline underline-offset-4">All notification settings</Link>
      </div>
    </section>
  );
}
