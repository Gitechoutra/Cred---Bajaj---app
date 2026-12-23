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
  const shown = prefs.reminders_enabled ? KEYS : KEYS.slice(0, 1);

  return (
    <section aria-labelledby="remind-h" className="relative rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:p-5 mb-4">
      <button type="button" onClick={dismiss} aria-label="Dismiss reminders card"
        className="absolute top-2 right-2 w-11 h-11 rounded-full flex items-center justify-center text-muted hover:text-fg hover:bg-surface-2">
        <X className="w-4 h-4" aria-hidden /></button>
      <div className="flex items-start gap-3 pr-10">
        <span className="w-10 h-10 rounded-xl bg-accent-soft text-accent flex items-center justify-center shrink-0" aria-hidden><BellRing className="w-5 h-5" /></span>
        <div className="min-w-0">
          <h3 id="remind-h" className="text-sm font-bold text-fg">Never miss a due date</h3>
          <p className="text-xs text-muted mt-0.5">
            {prefs.email_available ? `Reminders go to ${user.email || "your verified email"}.` : "Verify your email in Settings to receive reminders. Your choices are saved now."}
          </p>
        </div>
      </div>
      <ul className="mt-3 divide-y divide-line">
        {shown.map(([key, label, text]) => (
          <li key={key} className="flex items-center justify-between gap-4 py-2.5">
            <span className="min-w-0">
              <span className="block text-sm font-semibold text-fg">{label}</span>
              <span className="block text-xs text-muted">{text}</span>
            </span>
            <button type="button" role="switch" aria-checked={!!prefs[key]} aria-label={label} onClick={() => toggle(key)} disabled={!!busy}
              className={`relative w-12 h-7 rounded-full transition-colors shrink-0 disabled:opacity-60 ${prefs[key] ? "bg-mint-600" : "bg-line-strong"}`}>
              <span className={`absolute top-0.5 left-0.5 w-6 h-6 rounded-full bg-white shadow transition-transform ${prefs[key] ? "translate-x-5" : ""}`} />
            </button>
          </li>
        ))}
      </ul>
      <Link to="/dashboard/settings#notifications" className="inline-flex items-center min-h-[44px] text-xs font-semibold text-accent hover:underline underline-offset-4">All notification settings</Link>
    </section>
  );
}
