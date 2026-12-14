import { useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router";
import { ArrowLeft, Eye, EyeOff, KeyRound } from "lucide-react";
import { publicPost, useAuth } from "../context/AuthContext";
import { Logo } from "../components/Logo";
import { StatusMark } from "../motion/StatusMark";
import { OtpInput } from "../components/OtpInput";
import { Banner, Button, Field, inputCls } from "../components/ui";
import { validateEmail, validatePassword } from "../utils/validation";

const CODE_LENGTH = 6;

function PasswordField({ label, value, onChange, error, autoComplete, hint }) {
  const [show, setShow] = useState(false);
  return (
    <Field label={label} error={error} hint={hint}>
      {(p) => (
        <div className="relative">
          <input {...p} type={show ? "text" : "password"} className={`${inputCls(error)} pr-12`} value={value}
            onChange={onChange} autoComplete={autoComplete} maxLength={128} />
          <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}
            className="absolute right-1.5 top-1/2 -translate-y-1/2 w-9 h-9 rounded-lg flex items-center justify-center text-muted hover:text-fg">
            {show ? <EyeOff className="w-[18px] h-[18px]" aria-hidden /> : <Eye className="w-[18px] h-[18px]" aria-hidden />}
          </button>
        </div>
      )}
    </Field>
  );
}

/** Forgot password: email → 6-digit code + new password → done. Every device is signed out after a reset. */
export function ForgotPasswordPage() {
  const { status } = useAuth();
  const [step, setStep] = useState("email");           // email | reset | done
  const [email, setEmail] = useState("");
  const [req, setReq] = useState(null);                // {reset_id, email, dev_otp?}
  const [otp, setOtp] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [errors, setErrors] = useState({});
  const [note, setNote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const timer = useRef(null);
  useEffect(() => () => clearInterval(timer.current), []);

  if (status === "ready") return <Navigate to="/" replace />;

  const startCooldown = (secs) => {
    clearInterval(timer.current);
    setCooldown(secs);
    if (secs > 0) timer.current = setInterval(() => setCooldown((s) => { if (s <= 1) { clearInterval(timer.current); return 0; } return s - 1; }), 1000);
  };

  const sendCode = async (e) => {
    e?.preventDefault();
    if (busy) return;
    const err = validateEmail(email);
    setErrors(err ? { email: err } : {});
    if (err) return;
    setBusy(true); setNote(null);
    const r = await publicPost("/authentication/password/forgot", { email: email.trim() });
    setBusy(false);
    if (!r.ok) { if (Object.keys(r.errors).length) setErrors(r.errors); else setNote({ tone: "error", text: r.message }); return; }
    setReq(r.data); setStep("reset"); setOtp(""); startCooldown(r.data.resend_after ?? 60);
  };

  const resend = async () => {
    if (busy || cooldown > 0 || !req) return;
    setBusy(true); setNote(null);
    const r = await publicPost("/authentication/password/resend", { reset_id: req.reset_id });
    setBusy(false);
    if (r.ok) { setReq(r.data); setOtp(""); startCooldown(r.data.resend_after ?? 60); setNote({ tone: "success", text: "A new code has been sent. Earlier codes no longer work." }); return; }
    if (r.code === "OTP_COOLDOWN") startCooldown(r.data.retry_after || 60);
    if (r.code === "RESET_INVALID") { setStep("email"); setReq(null); }
    setNote({ tone: "error", text: r.message });
  };

  const reset = async (e) => {
    e.preventDefault();
    if (busy) return;
    const errs = {};
    if (otp.length !== CODE_LENGTH) errs.otp = `Enter the ${CODE_LENGTH}-digit code.`;
    const pe = validatePassword(password);
    if (pe) errs.password = pe;
    if (!errs.password && confirm !== password) errs.confirm_password = "Passwords do not match.";
    setErrors(errs);
    if (Object.keys(errs).length) return;
    setBusy(true); setNote(null);
    const r = await publicPost("/authentication/password/reset", { reset_id: req.reset_id, otp, password, confirm_password: confirm });
    setBusy(false);
    if (r.ok) { setStep("done"); return; }
    if (r.code === "RESET_INVALID") { setStep("email"); setReq(null); setNote({ tone: "warn", text: r.message }); return; }
    if (Object.keys(r.errors).length) setErrors(r.errors);
    else setNote({ tone: r.code === "OTP_EXPIRED" || r.code === "OTP_ATTEMPTS_EXCEEDED" ? "warn" : "error", text: r.message });
    if (r.code === "OTP_INVALID" || r.code === "OTP_EXPIRED" || r.code === "OTP_ATTEMPTS_EXCEEDED") setOtp("");
  };

  return (
    <div className="min-h-dvh bg-page brand-glow flex flex-col">
      <header className="max-w-5xl w-full mx-auto px-4 sm:px-6 h-16 flex items-center justify-between">
        <Link to="/" aria-label="Kredo home"><Logo size="sm" /></Link>
        <Link to="/welcome?mode=signin" className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg">
          <ArrowLeft className="w-4 h-4" aria-hidden /> Back to sign in
        </Link>
      </header>
      <main data-motion-root className="flex-1 flex items-start sm:items-center justify-center px-4 py-8">
        <div className="w-full max-w-[440px] rounded-[var(--radius-card)] bg-surface border border-line shadow-[var(--shadow-card)] p-6 sm:p-8">
          {step === "done" ? (
            <div className="text-center">
              <span className="flex justify-center py-4"><StatusMark state="success" size={72} /></span>
              <h1 className="mt-4 text-2xl font-extrabold tracking-tight text-fg">Password changed</h1>
              <p className="mt-2 text-muted">For your security, every device has been signed out. Sign in with your new password.</p>
              <Link to="/welcome?mode=signin" className="mt-6 inline-flex w-full items-center justify-center h-12 rounded-[var(--radius-control)] bg-mint-600 text-on-primary font-semibold hover:bg-mint-500">
                Sign in
              </Link>
            </div>
          ) : (
            <>
              <span className="w-11 h-11 rounded-xl bg-accent-soft flex items-center justify-center"><KeyRound className="w-5 h-5 text-accent" aria-hidden /></span>
              <h1 className="mt-4 text-2xl font-extrabold tracking-tight text-fg">{step === "email" ? "Forgot your password?" : "Choose a new password"}</h1>
              <p className="mt-1.5 text-sm text-muted">
                {step === "email"
                  ? "Enter the email address of your account and we'll send you a 6-digit code."
                  : <>{req?.message} {req?.email && <span className="font-semibold text-fg">{req.email}</span>}</>}
              </p>

              {note && <div className="mt-5"><Banner tone={note.tone}>{note.text}</Banner></div>}
              {step === "reset" && req?.dev_console_otp && (
                <div className="mt-5"><Banner tone="info">Development mode (no email provider): your code is <span className="font-mono font-bold text-fg">{req.dev_otp}</span>.</Banner></div>
              )}

              {step === "email" ? (
                <form onSubmit={sendCode} noValidate className="mt-6 space-y-4">
                  <Field label="Email address" error={errors.email}>
                    {(p) => <input {...p} type="email" className={inputCls(errors.email)} value={email} inputMode="email" autoComplete="email"
                      placeholder="you@example.com" onChange={(e) => { setEmail(e.target.value); setErrors({}); }} />}
                  </Field>
                  <Button type="submit" size="lg" className="w-full" loading={busy}>Send code</Button>
                </form>
              ) : (
                <form onSubmit={reset} noValidate className="mt-6 space-y-4">
                  <div>
                    <OtpInput value={otp} length={CODE_LENGTH} onChange={(v) => { setOtp(v); setErrors((x) => ({ ...x, otp: "" })); }}
                      disabled={busy} error={errors.otp} autoFocus label={`${CODE_LENGTH}-digit code`} />
                    <p className="min-h-5 mt-1.5 text-[13px] text-danger-fg" role="alert">{errors.otp}</p>
                  </div>
                  <PasswordField label="New password" value={password} error={errors.password} autoComplete="new-password"
                    hint="At least 8 characters, with a letter and a number."
                    onChange={(e) => { setPassword(e.target.value); setErrors((x) => ({ ...x, password: "" })); }} />
                  <PasswordField label="Confirm new password" value={confirm} error={errors.confirm_password} autoComplete="new-password"
                    onChange={(e) => { setConfirm(e.target.value); setErrors((x) => ({ ...x, confirm_password: "" })); }} />
                  <Button type="submit" size="lg" className="w-full" loading={busy}>Change password</Button>
                  <p className="text-sm text-muted text-center" aria-live="polite">
                    Didn't get it? Check your spam folder, or{" "}
                    {cooldown > 0 ? <span className="tabular">resend in {cooldown}s</span>
                      : <Button variant="link" onClick={resend} disabled={busy}>send a new code</Button>}
                  </p>
                </form>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}
