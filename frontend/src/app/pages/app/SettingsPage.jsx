import { useCallback, useEffect, useState } from "react";
import { useLocation } from "react-router";
import { Bell, Clock, Fingerprint, KeyRound, LogOut, Monitor, Moon, Smartphone, Sun, Trash2, UserRound, Wrench } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { useTheme } from "../../context/ThemeContext";
import { BiometricSetup } from "../../components/BiometricSetup";
import { MpinCreator } from "../../components/MpinCreator";
import { fmtDate, fmtDateTime, timeAgo } from "../../utils/format";
import { validateEmail, validateName, validatePassword } from "../../utils/validation";
import { Badge, Banner, Button, Card, ConfirmDialog, Field, ModalShell, Row, Skeleton, inputCls, useToast } from "../../components/ui";
import { PageHeader } from "./AppShell";
import { OtpInput } from "../../components/OtpInput";

const SECTIONS = [
  { id: "profile", label: "Profile", icon: UserRound },
  { id: "security", label: "Security", icon: KeyRound },
  { id: "notifications", label: "Notifications", icon: Bell },
  { id: "account", label: "Account", icon: Wrench },
];

/** Settings: profile, security, notifications and account. */
export function SettingsPage() {
  const { hash } = useLocation();
  const [active, setActive] = useState(hash.slice(1) || "profile");

  useEffect(() => {
    const id = hash.slice(1);
    if (id) setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" }), 60);
  }, [hash]);

  // Highlight the section in view.
  useEffect(() => {
    const obs = new IntersectionObserver((entries) => {
      const vis = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0];
      if (vis) setActive(vis.target.id);
    }, { rootMargin: "-80px 0px -60% 0px" });
    SECTIONS.forEach((s) => { const el = document.getElementById(s.id); if (el) obs.observe(el); });
    return () => obs.disconnect();
  }, []);

  return (
    <>
      <PageHeader title="Settings" text="Manage your profile, security, notifications and account." />
      <div className="grid grid-cols-[minmax(0,1fr)] lg:grid-cols-[200px_minmax(0,1fr)] gap-6 items-start">
        <nav aria-label="Settings sections" className="min-w-0 lg:sticky lg:top-24">
          <ul className="flex lg:flex-col gap-1 overflow-x-auto -mx-1 px-1 pb-1">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`} onClick={(e) => { e.preventDefault(); document.getElementById(s.id)?.scrollIntoView({ behavior: "smooth", block: "start" }); setActive(s.id); }}
                  aria-current={active === s.id ? "true" : undefined}
                  className={`flex items-center gap-2.5 h-10 px-3 rounded-xl text-sm font-semibold whitespace-nowrap transition-colors
                    ${active === s.id ? "bg-accent-soft text-accent" : "text-muted hover:text-fg hover:bg-surface-2"}`}>
                  <s.icon className="w-4 h-4" aria-hidden />{s.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="space-y-6 min-w-0">
          <ProfileSection />
          <SecuritySection />
          <NotificationsSection />
          <AccountSection />
        </div>
      </div>
    </>
  );
}

function Section({ id, title, text, children }) {
  return (
    <Card as="section" id={id} aria-labelledby={`${id}-h`} className="p-5 sm:p-6 scroll-mt-24">
      <h2 id={`${id}-h`} className="text-lg font-bold text-fg">{title}</h2>
      {text && <p className="text-sm text-muted mt-0.5">{text}</p>}
      <div className="mt-5">{children}</div>
    </Card>
  );
}

/* ── Profile ── */
function ProfileSection() {
  const { api, user, refreshUser } = useAuth();
  const [mobile, setMobile] = useState(null);          // null | "verify" | "change"
  const toast = useToast();
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState({ full_name: user.full_name || "", email: "" });
  const [errors, setErrors] = useState({});
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  const validate = () => {
    const e = { full_name: validateName(form.full_name), email: form.email ? validateEmail(form.email) : "" };
    Object.keys(e).forEach((k) => !e[k] && delete e[k]);
    setErrors(e);
    return !Object.keys(e).length;
  };

  const save = async () => {
    setBusy(true);
    // Omitting email keeps the current (verified) address.
    const body = { full_name: form.full_name.trim(), ...(form.email.trim() ? { email: form.email.trim() } : {}) };
    const r = await api("/authentication/me", { method: "PATCH", body });
    setBusy(false); setConfirm(false);
    if (!r.ok) { if (Object.keys(r.errors).length) setErrors(r.errors); else toast("error", r.message); return; }
    toast("success", body.email ? "Saved. Verify your new email to continue." : "Profile updated.");
    setEditing(false);
    await refreshUser();
  };

  const submit = (e) => {
    e.preventDefault();
    if (!validate()) return;
    if (form.email.trim()) setConfirm(true); else save();
  };

  return (
    <Section id="profile" title="Profile" text="Your name, mobile number and email.">
      {!editing ? (
        <>
          <Row k="Name" v={user.full_name} />
          <Row k="Mobile" v={
            <span className="inline-flex flex-wrap items-center justify-end gap-1.5">
              <span className="tabular">{user.mobile_number || "Not added"}</span>
              {user.mobile_number && (user.mobile_verified ? <Badge tone="success">Verified</Badge> : <Badge tone="warning">Not verified</Badge>)}
              {user.mobile_number && !user.mobile_verified && <Button variant="link" onClick={() => setMobile("verify")}>Verify</Button>}
              <Button variant="link" onClick={() => setMobile("change")}>{user.mobile_number ? "Change" : "Add"}</Button>
            </span>} />
          <Row k="Email" v={<span>{user.email || "—"} {user.email_verified && <Badge tone="success" className="ml-1">Verified</Badge>}</span>} />
          <Row k="Member since" v={fmtDate(user.created_on)} />
          <Button variant="secondary" size="sm" className="mt-4" onClick={() => { setEditing(true); setForm({ full_name: user.full_name || "", email: "" }); }}>Edit profile</Button>
        </>
      ) : (
        <form onSubmit={submit} noValidate className="space-y-4 max-w-md">
          <Field label="Full name" error={errors.full_name}>
            {(p) => <input {...p} className={inputCls(errors.full_name)} value={form.full_name} autoComplete="name"
              onChange={(e) => { setForm((f) => ({ ...f, full_name: e.target.value })); setErrors({}); }} />}
          </Field>
          <Field label="New email address" optional error={errors.email} hint={`Current: ${user.email}. Leave empty to keep it.`}>
            {(p) => <input {...p} type="email" className={inputCls(errors.email)} value={form.email} autoComplete="email" inputMode="email"
              onChange={(e) => { setForm((f) => ({ ...f, email: e.target.value })); setErrors({}); }} />}
          </Field>
          <p className="text-xs text-muted">To change your mobile number, use Change next to it — the new number is verified with an SMS code.</p>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={() => setEditing(false)} disabled={busy}>Cancel</Button>
            <Button type="submit" loading={busy}>Save</Button>
          </div>
        </form>
      )}
      {confirm && (
        <ConfirmDialog title="Change your email?" confirmLabel="Change email" busy={busy}
          message="You'll need to verify the new address with a code before you can use the dashboard again."
          onConfirm={save} onClose={() => setConfirm(false)} />
      )}
      {mobile && <MobileDialog mode={mobile} onClose={() => setMobile(null)} />}
    </Section>
  );
}

/* ── Security ── */
function SecuritySection() {
  const { api, user, refreshUser } = useAuth();
  const toast = useToast();
  const [settings, setSettings] = useState(null);
  const [changing, setChanging] = useState(false);
  const [revoking, setRevoking] = useState(false);

  const load = useCallback(async () => {
    const r = await api("/security/settings");
    if (r.ok) setSettings(r.data);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  const removeBio = async (id) => {
    const r = await api(`/security/webauthn/${id}`, { method: "DELETE" });
    if (r.ok) { toast("success", "Biometric device removed."); await Promise.all([load(), refreshUser()]); }
    else toast("error", r.message);
  };
  const signOutDevice = async (id) => {
    const r = await api(`/security/sessions/${id}`, { method: "DELETE" });
    if (r.ok) { toast("success", "Device signed out."); load(); } else toast("error", r.message);
  };
  const signOutOthers = async () => {
    setRevoking(true);
    const r = await api("/security/sessions/revoke-others", { method: "POST" });
    setRevoking(false);
    if (r.ok) { toast("success", r.data.message); load(); } else toast("error", r.message);
  };

  return (
    <Section id="security" title="Security"
      text={`The app locks after ${settings?.idle_lock_minutes ?? 15} minutes of inactivity and asks for your MPIN or biometrics.`}>
      <div className="space-y-6">
        <div>
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="font-semibold text-fg flex items-center gap-2"><KeyRound className="w-4 h-4 text-accent" aria-hidden />MPIN</p>
              <p className="text-sm text-muted">Set {settings ? fmtDate(settings.mpin_set_at) : "—"}</p>
            </div>
            {!changing && <Button variant="secondary" size="sm" onClick={() => setChanging(true)}>Change MPIN</Button>}
          </div>
          {changing && (
            <div className="mt-4 p-4 rounded-2xl border border-line bg-surface-2 max-w-md">
              <MpinCreator change compact onSaved={() => { setChanging(false); toast("success", "MPIN changed."); load(); }} />
              <div className="text-center mt-2"><Button variant="ghost" size="sm" onClick={() => setChanging(false)}>Cancel</Button></div>
            </div>
          )}
        </div>

        <div className="h-px bg-line" />

        <PasswordRow onChanged={load} />

        <div className="h-px bg-line" />

        <div>
          <p className="font-semibold text-fg flex items-center gap-2 mb-3"><Fingerprint className="w-4 h-4 text-accent" aria-hidden />Biometric unlock</p>
          {settings === null ? <Skeleton className="h-20" /> : (
            <>
              {settings.biometrics.length > 0 && (
                <ul className="mb-4 space-y-2">
                  {settings.biometrics.map((b) => (
                    <li key={b.id} className="flex items-center gap-3 p-3 rounded-2xl border border-line">
                      <Fingerprint className="w-5 h-5 text-accent" aria-hidden />
                      <span className="flex-1 min-w-0">
                        <span className="block text-sm font-semibold text-fg truncate">{b.label}</span>
                        <span className="block text-xs text-muted">Added {fmtDate(b.created_on)}{b.last_used_on ? ` · last used ${fmtDate(b.last_used_on)}` : ""}</span>
                      </span>
                      <button type="button" onClick={() => removeBio(b.id)} aria-label={`Remove ${b.label}`}
                        className="touch-target p-2 rounded-xl text-muted hover:text-danger-fg hover:bg-danger-soft"><Trash2 className="w-4 h-4" aria-hidden /></button>
                    </li>
                  ))}
                </ul>
              )}
              <BiometricSetup enabled={false} onEnabled={() => { load(); refreshUser(); }} />
              {user.biometric_enabled && <p className="text-xs text-muted mt-2">Add this device too if it isn't listed above.</p>}
            </>
          )}
        </div>

        <div className="h-px bg-line" />

        <div>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <p className="font-semibold text-fg flex items-center gap-2"><Smartphone className="w-4 h-4 text-accent" aria-hidden />Signed-in devices</p>
            {settings?.sessions.length > 1 && (
              <Button variant="secondary" size="sm" onClick={signOutOthers} loading={revoking}>Sign out all other devices</Button>
            )}
          </div>
          {settings === null ? <Skeleton className="h-16" /> : (
            <ul className="space-y-2">
              {settings.sessions.map((s) => (
                <li key={s.session_id} className="flex items-center gap-3 p-3 rounded-2xl border border-line">
                  <Monitor className="w-5 h-5 text-muted shrink-0" aria-hidden />
                  <span className="flex-1 min-w-0">
                    <span className="block text-sm font-semibold text-fg truncate">{deviceName(s.user_agent)}
                      {s.current && <Badge tone="success" className="ml-2">This device</Badge>}</span>
                    <span className="block text-xs text-muted">Signed in {fmtDateTime(s.created_on)} · active {timeAgo(s.last_active_at)}</span>
                  </span>
                  {!s.current && <Button size="sm" variant="ghost" onClick={() => signOutDevice(s.session_id)}>Sign out</Button>}
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="h-px bg-line" />

        <AccountActivity />
      </div>
    </Section>
  );
}

/** Change password: asks for the current one; signs out every other device. */
function PasswordRow({ onChanged }) {
  const { api } = useAuth();
  const toast = useToast();
  const EMPTY = { current_password: "", new_password: "", confirm_password: "" };
  const [open, setOpen] = useState(false);
  const [f, setF] = useState(EMPTY);
  const [errors, setErrors] = useState({});
  const [busy, setBusy] = useState(false);
  const close = () => { setOpen(false); setF(EMPTY); setErrors({}); };
  const submit = async (e) => {
    e.preventDefault();
    const errs = {};
    if (!f.current_password) errs.current_password = "Enter your current password.";
    const bad = validatePassword(f.new_password);
    if (bad) errs.new_password = bad;
    if (f.confirm_password !== f.new_password) errs.confirm_password = "Passwords do not match.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true);
    const r = await api("/authentication/password/change", { method: "POST", body: f });
    setBusy(false);
    if (r.ok) { close(); toast("success", r.data.message); onChanged(); }
    else setErrors(Object.keys(r.errors).length ? r.errors : { current_password: r.message });
  };
  const field = (k, label, auto, hint) => (
    <Field label={label} error={errors[k]} hint={hint}>
      {(p) => <input {...p} type="password" autoComplete={auto} maxLength={128} className={inputCls(errors[k])} value={f[k]}
        onChange={(e) => { setF((x) => ({ ...x, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: "" })); }} />}
    </Field>
  );
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-semibold text-fg flex items-center gap-2"><KeyRound className="w-4 h-4 text-accent" aria-hidden />Password</p>
          <p className="text-sm text-muted">Used to sign in with your email.</p>
        </div>
        {!open && <Button variant="secondary" size="sm" onClick={() => setOpen(true)}>Change password</Button>}
      </div>
      {open && (
        <form onSubmit={submit} noValidate className="mt-4 p-4 rounded-2xl border border-line bg-surface-2 max-w-md space-y-4">
          {field("current_password", "Current password", "current-password")}
          {field("new_password", "New password", "new-password", "At least 8 characters, with a letter and a number.")}
          {field("confirm_password", "Confirm new password", "new-password")}
          <div className="flex gap-2">
            <Button variant="secondary" onClick={close} disabled={busy}>Cancel</Button>
            <Button type="submit" loading={busy}>Change password</Button>
          </div>
        </form>
      )}
    </div>
  );
}

/** Sign-ins and security changes on this account. */
function AccountActivity() {
  const { api } = useAuth();
  const toast = useToast();
  const [d, setD] = useState(null);
  const [rows, setRows] = useState([]);
  const load = async (page) => {
    const r = await api(`/security/activity?page=${page}`);
    if (!r.ok) { toast("error", r.message); return; }
    setD(r.data); setRows((x) => (page === 1 ? r.data.items : [...x, ...r.data.items]));
  };
  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="font-semibold text-fg flex items-center gap-2"><Clock className="w-4 h-4 text-accent" aria-hidden />Account activity</p>
          <p className="text-sm text-muted">Sign-ins and changes to your account.</p>
        </div>
        {!d && <Button variant="secondary" size="sm" onClick={() => load(1)}>View</Button>}
      </div>
      {d && (
        <>
          <ul className="divide-y divide-line mt-3 max-h-96 overflow-y-auto">
            {rows.map((a) => (
              <li key={a.id} className="flex items-start justify-between gap-3 py-2.5 text-sm">
                <span className="min-w-0"><span className={`block font-semibold ${a.ok ? "text-fg" : "text-danger-fg"}`}>{a.label}</span>
                  <span className="block text-xs text-muted truncate">{deviceName(a.user_agent || "")}{a.ip_address ? ` · ${a.ip_address}` : ""}</span></span>
                <span className="text-xs text-muted shrink-0">{fmtDateTime(a.at)}</span>
              </li>
            ))}
          </ul>
          {d.page < d.pages && <Button variant="link" className="mt-2" onClick={() => load(d.page + 1)}>Show more</Button>}
        </>
      )}
    </div>
  );
}

const deviceName = (ua = "") => {
  const os = /Windows/i.test(ua) ? "Windows" : /Android/i.test(ua) ? "Android" : /iPhone|iPad/i.test(ua) ? "iOS" : /Mac/i.test(ua) ? "macOS" : /Linux/i.test(ua) ? "Linux" : "Device";
  const br = /KredoApp\//.test(ua) ? "Kredo app" : /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Browser";
  return `${br} on ${os}`;
};

/* ── Notifications ── */
function NotificationsSection() {
  const { api, user, refreshUser } = useAuth();
  const toast = useToast();
  const prefs = user.notifications || {};
  const [busy, setBusy] = useState(null);

  const toggle = async (key) => {
    setBusy(key);
    const r = await api("/authentication/preferences", { method: "PATCH", body: { [key]: !prefs[key] } });
    setBusy(null);
    if (r.ok) { await refreshUser(); toast("success", "Notification preferences saved."); } else toast("error", r.message);
  };

  return (
    <Section id="notifications" title="Notifications" text={`Email alerts are sent to ${user.email || "your verified email"}.`}>
      {!prefs.email_available && (
        <div className="mb-4"><Banner tone="warn">Email delivery isn't configured on the server yet, so alerts can't be sent. Your choices are still saved.</Banner></div>
      )}
      <ul className="divide-y divide-line">
        <ToggleRow label="Sign-in alerts" text="When someone signs in to your account." checked={!!prefs.login_alerts}
          busy={busy === "login_alerts"} onChange={() => toggle("login_alerts")} />
        <ToggleRow label="Due-date reminders" text="An email 5 days and 1 day before a due date, on the day, and if it's missed."
          checked={!!prefs.reminders_enabled} busy={busy === "reminders_enabled"} onChange={() => toggle("reminders_enabled")} />
      </ul>
      {prefs.reminders_enabled && (
        <ul className="divide-y divide-line ml-4 pl-4 border-l-2 border-line">
          <ToggleRow label="Credit card bills" text="Bills you've added on the Cards page." checked={!!prefs.remind_cards}
            busy={busy === "remind_cards"} onChange={() => toggle("remind_cards")} />
          <ToggleRow label="Saved bills" text="Electricity, mobile, rent, subscriptions and other saved billers." checked={!!prefs.remind_bills}
            busy={busy === "remind_bills"} onChange={() => toggle("remind_bills")} />
          <ToggleRow label="Loan EMIs" text="Loans and EMIs you track." checked={!!prefs.remind_loans}
            busy={busy === "remind_loans"} onChange={() => toggle("remind_loans")} />
        </ul>
      )}
    </Section>
  );
}

function ToggleRow({ label, text, checked, busy, onChange }) {
  const id = `t-${label.replace(/\s/g, "")}`;
  return (
    <li className="flex items-center justify-between gap-4 py-3.5">
      <span>
        <label htmlFor={id} className="block text-sm font-semibold text-fg cursor-pointer">{label}</label>
        <span className="block text-xs text-muted">{text}</span>
      </span>
      <button id={id} type="button" role="switch" aria-checked={checked} onClick={onChange} disabled={busy}
        className={`relative w-12 h-7 rounded-full transition-colors shrink-0 disabled:opacity-60 ${checked ? "bg-mint-600" : "bg-line-strong"}`}>
        <span className={`absolute top-0.5 left-0.5 w-6 h-6 rounded-full bg-white shadow transition-transform ${checked ? "translate-x-5" : ""}`} />
      </button>
    </li>
  );
}

/* ── Account ── */
function AccountSection() {
  const { logout } = useAuth();
  const { theme, setTheme } = useTheme();
  const [confirm, setConfirm] = useState(false);
  return (
    <Section id="account" title="Account" text="Appearance, sign-out and closing your account.">
      <p className="text-sm font-semibold text-fg mb-2">Theme</p>
      <div className="grid grid-cols-3 gap-2 max-w-sm" role="group" aria-label="Theme">
        {[["system", Monitor, "System"], ["light", Sun, "Light"], ["dark", Moon, "Dark"]].map(([k, Icon, l]) => (
          <button key={k} type="button" onClick={() => setTheme(k)} aria-pressed={theme === k}
            className={`flex flex-col items-center gap-1.5 py-3 rounded-2xl text-sm font-semibold border transition-colors
              ${theme === k ? "border-mint-600 bg-accent-soft text-accent" : "border-line text-muted hover:bg-surface-2"}`}>
            <Icon className="w-5 h-5" aria-hidden />{l}
          </button>
        ))}
      </div>
      <div className="h-px bg-line my-6" />
      <Button variant="secondary" onClick={() => setConfirm(true)}><LogOut className="w-4 h-4" aria-hidden />Sign out of this device</Button>
      {confirm && (
        <ConfirmDialog title="Sign out?" confirmLabel="Sign out" message="You'll need your email and password to sign in again."
          onConfirm={logout} onClose={() => setConfirm(false)} />
      )}
      <div className="h-px bg-line my-6" />
      <DeleteAccount />
    </Section>
  );
}

/** Close the account: erases personal data on the server; payment records are kept as the law requires. */
function DeleteAccount() {
  const { api, logout } = useAuth();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const close = () => { if (!busy) { setOpen(false); setPassword(""); setConfirm(""); setErrors({}); setError(""); } };

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const errs = {};
    if (!password) errs.password = "Enter your password.";
    if (confirm.trim() !== "DELETE") errs.confirm = "Type DELETE to confirm.";
    setErrors(errs); setError("");
    if (Object.keys(errs).length) return;
    setBusy(true);
    const r = await api("/authentication/account/delete", { method: "POST", body: { password, confirm: confirm.trim() } });
    setBusy(false);
    if (r.ok) { toast("success", "Your account has been deleted."); await logout(); return; }
    if (Object.keys(r.errors || {}).length) setErrors(r.errors); else setError(r.message);
  };

  return (
    <div>
      <p className="text-sm font-semibold text-fg">Delete account</p>
      <p className="text-sm text-muted mt-1 max-w-xl">
        Permanently closes your account and erases your name, email, mobile number, password, MPIN, biometrics,
        linked cards and scan history. Records of past payments are kept only for as long as the law requires.
      </p>
      <Button variant="danger" className="mt-3" onClick={() => setOpen(true)}><Trash2 className="w-4 h-4" aria-hidden />Delete my account</Button>
      {open && (
        <ModalShell title="Delete your account?" subtitle="This cannot be undone." onClose={close} busy={busy}>
          <form onSubmit={submit} noValidate className="space-y-4">
            {error && <Banner tone="error">{error}</Banner>}
            <Field label="Password" error={errors.password}>
              {(p) => <input {...p} type="password" className={inputCls(errors.password)} value={password} autoComplete="current-password"
                onChange={(e) => { setPassword(e.target.value); setErrors((x) => ({ ...x, password: "" })); }} />}
            </Field>
            <Field label="Type DELETE to confirm" error={errors.confirm}>
              {(p) => <input {...p} className={inputCls(errors.confirm)} value={confirm} autoComplete="off"
                onChange={(e) => { setConfirm(e.target.value); setErrors((x) => ({ ...x, confirm: "" })); }} />}
            </Field>
            <div className="flex gap-2 pt-1">
              <Button variant="secondary" className="flex-1" onClick={close} disabled={busy}>Cancel</Button>
              <Button type="submit" variant="danger" className="flex-1" loading={busy}>Delete account</Button>
            </div>
          </form>
        </ModalShell>
      )}
    </div>
  );
}


/** Verify the mobile number on file, or add / change it — always with an SMS code to the number. */
function MobileDialog({ mode, onClose }) {
  const { api, user, refreshUser } = useAuth();
  const toast = useToast();
  const [number, setNumber] = useState("");
  const [sent, setSent] = useState(null);
  const [otp, setOtp] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const send = async (e) => {
    e?.preventDefault();
    if (mode === "change" && !/^(\+?91)?[6-9]\d{9}$/.test(number.replace(/[\s-]/g, ""))) { setError("Enter a valid 10-digit mobile number."); return; }
    setBusy(true); setError("");
    const r = await api("/authentication/mobile/send", { method: "POST", body: mode === "change" ? { mobile_number: number } : {} });
    setBusy(false);
    if (!r.ok) { setError(r.errors?.mobile_number || r.message); return; }
    if (r.data.already_verified) { toast("success", r.data.message); onClose(); return; }
    setSent(r.data); setOtp("");
  };
  const verify = async (code = otp) => {
    if (busy || code.length !== (sent?.code_length || 6)) return;
    setBusy(true); setError("");
    const r = await api("/authentication/mobile/verify", { method: "POST", body: { otp: code } });
    setBusy(false);
    if (!r.ok) { setError(r.errors?.otp || r.message); setOtp(""); return; }
    toast("success", r.data.message);
    await refreshUser();
    onClose();
  };

  return (
    <ModalShell title={mode === "change" ? (user.mobile_number ? "Change mobile number" : "Add mobile number") : "Verify mobile number"}
      subtitle={sent ? sent.message : mode === "change" ? "We'll send a 6-digit code to the new number." : `We'll send a 6-digit code to ${user.mobile_number}.`}
      onClose={onClose} busy={busy}>
      {error && <div className="mb-4"><Banner tone="error">{error}</Banner></div>}
      {!sent ? (
        <form onSubmit={send} noValidate className="space-y-4">
          {mode === "change" && (
            <Field label="New mobile number">
              {(p) => <input {...p} className={inputCls(error)} inputMode="numeric" autoComplete="tel" maxLength={14}
                placeholder="98765 43210" value={number} onChange={(e) => { setNumber(e.target.value); setError(""); }} autoFocus />}
            </Field>
          )}
          <Button type="submit" className="w-full" loading={busy}>Send code</Button>
        </form>
      ) : (
        <div className="space-y-4">
          <OtpInput value={otp} length={sent.code_length || 6} onChange={(v) => { setOtp(v); setError(""); }} onComplete={verify} autoFocus />
          {sent.dev_otp && <p className="text-xs text-muted">Development code: <span className="font-mono font-bold">{sent.dev_otp}</span></p>}
          <Button className="w-full" loading={busy} disabled={otp.length !== (sent.code_length || 6)} onClick={() => verify()}>Verify</Button>
          <Button variant="link" className="mx-auto block" onClick={() => send()} disabled={busy}>Send a new code</Button>
        </div>
      )}
    </ModalShell>
  );
}
