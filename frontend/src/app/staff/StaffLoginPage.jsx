import { useState } from "react";
import { Link, Navigate } from "react-router";
import { ArrowLeft, Eye, EyeOff, Headset, ShieldCheck } from "lucide-react";
import { Logo, LogoMark } from "../components/Logo";
import { Banner, Button, Field, inputCls } from "../components/ui";
import { validateEmail } from "../utils/validation";
import { useStaff } from "./StaffAuth";

/** Sign-in for one staff portal. The server only accepts this portal's own account here —
 *  customers and the other portal's account get "Incorrect email or password." */
export function StaffLoginPage() {
  const { portal, meta, status, notice, login } = useStaff();
  const [form, setForm] = useState({ email: "", password: "" });
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState(null);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);

  if (status === "ready") return <Navigate to={meta.home} replace />;
  if (status === "loading") {
    return <div className="min-h-dvh flex items-center justify-center bg-ink-950"><LogoMark className="w-12 h-12 animate-pulse" /></div>;
  }

  const Icon = portal === "admin" ? ShieldCheck : Headset;
  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: "" })); };

  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    const errs = {};
    if (validateEmail(form.email)) errs.email = validateEmail(form.email);
    if (!form.password) errs.password = "Enter your password.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true); setBanner(null);
    const r = await login(form.email.trim(), form.password);
    setBusy(false);
    if (r.ok) return;
    setForm((f) => ({ ...f, password: "" }));
    if (r.code === "VALIDATION_ERROR") setErrors(r.errors);
    else setBanner(r.message);
  };

  return (
    <div className="min-h-dvh relative overflow-hidden bg-ink-950 flex flex-col">
      <div aria-hidden className="absolute inset-0 bg-[radial-gradient(55%_45%_at_15%_0%,rgb(0_245_184/0.18),transparent_70%),radial-gradient(45%_40%_at_100%_100%,rgb(0_145_112/0.22),transparent_70%)]" />
      <header className="relative max-w-5xl w-full mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
        <Link to="/" aria-label="LendEase home"><Logo inverse size="sm" /></Link>
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm font-semibold text-neutral-400 hover:text-white">
          <ArrowLeft className="w-4 h-4" aria-hidden /> Back to site
        </Link>
      </header>
      <main className="relative flex-1 flex items-center justify-center px-4 py-10">
        <div className="w-full max-w-[420px] rounded-[var(--radius-card)] bg-surface border border-line shadow-[var(--shadow-pop)] p-6 sm:p-8">
          <span className="inline-flex items-center gap-2 rounded-full bg-accent-soft text-accent text-xs font-bold uppercase tracking-[0.14em] px-3 py-1.5">
            <Icon className="w-3.5 h-3.5" aria-hidden /> {meta.title}
          </span>
          <h1 className="mt-4 text-2xl font-extrabold tracking-tight text-fg">{meta.name} sign in</h1>
          <p className="mt-1.5 text-sm text-muted">For authorised {meta.name.toLowerCase()} staff only. Customers sign in on the main app.</p>

          {(banner || notice) && <div className="mt-5"><Banner tone={banner ? "error" : "warn"}>{banner || notice}</Banner></div>}

          <form onSubmit={submit} noValidate className="mt-6 space-y-4">
            <Field label="Work email" error={errors.email}>
              {(p) => <input {...p} type="email" className={inputCls(errors.email)} value={form.email} onChange={set("email")}
                autoComplete="username" inputMode="email" placeholder="you@company.com" />}
            </Field>
            <Field label="Password" error={errors.password}>
              {(p) => (
                <div className="relative">
                  <input {...p} type={show ? "text" : "password"} className={`${inputCls(errors.password)} pr-12`} value={form.password}
                    onChange={set("password")} autoComplete="current-password" maxLength={128} />
                  <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}
                    className="absolute right-1.5 top-1/2 -translate-y-1/2 w-9 h-9 rounded-lg flex items-center justify-center text-muted hover:text-fg">
                    {show ? <EyeOff className="w-[18px] h-[18px]" aria-hidden /> : <Eye className="w-[18px] h-[18px]" aria-hidden />}
                  </button>
                </div>
              )}
            </Field>
            <Button type="submit" size="lg" className="w-full !mt-6" loading={busy}>Sign in to {meta.title}</Button>
          </form>
          <p className="mt-5 text-xs text-subtle leading-relaxed">
            This account is managed in the server's <span className="font-mono">.env</span>. Sessions end after
            30 minutes of inactivity.
          </p>
        </div>
      </main>
    </div>
  );
}
