import { useEffect, useRef, useState } from "react";
import { Link, Navigate, useSearchParams } from "react-router";
import { motion } from "motion/react";
import { SPRING } from "../motion/curve";
import { ArrowLeft, CreditCard, Eye, EyeOff, Fingerprint, LayoutDashboard, MailCheck, ShieldCheck, UserRound } from "lucide-react";
import { publicPost, useAuth } from "../context/AuthContext";
import { Logo } from "../components/Logo";
import { OtpInput } from "../components/OtpInput";
import { Banner, Button, Field, inputCls } from "../components/ui";
import { validateEmail, validateLoginOtp, validateMobile, validateName, validatePassword } from "../utils/validation";

const CODE_LENGTH = 6;          // the server also sends code_length; that value wins

const JOURNEY = [
  { icon: UserRound, title: "Create your account", text: "Your details, email and a password." },
  { icon: MailCheck, title: "Verify your email", text: "A 6-digit code, when you sign up and on each new device." },
  { icon: CreditCard, title: "Link your credit card", text: "Choose your bank and confirm your mobile with an OTP." },
  { icon: Fingerprint, title: "Secure the app", text: "4-digit MPIN, plus fingerprint or Face ID." },
  { icon: LayoutDashboard, title: "Pay bills and more", text: "By UPI, net banking or credit card." },
];

const EMPTY = { full_name: "", mobile_number: "", email: "", password: "", confirm_password: "", referral_code: "" };

/** Password field with a show / hide toggle. */
function PasswordInput({ fieldProps, error, value, onChange, autoComplete, placeholder }) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <input {...fieldProps} type={show ? "text" : "password"} className={`${inputCls(error)} pr-12`} value={value}
        onChange={onChange} autoComplete={autoComplete} placeholder={placeholder} maxLength={128} />
      <button type="button" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}
        className="absolute right-1.5 top-1/2 -translate-y-1/2 w-9 h-9 rounded-lg flex items-center justify-center text-muted hover:text-fg">
        {show ? <EyeOff className="w-[18px] h-[18px]" aria-hidden /> : <Eye className="w-[18px] h-[18px]" aria-hidden />}
      </button>
    </div>
  );
}

/** Registration (details + password → 6-digit code sent to the registered email, which verifies it
 *  and signs the user in) and sign-in (email + password, plus an emailed code on a new device). An account that never finished
 *  verifying its email is sent to the code screen when it signs in. */
export function AuthPage() {
  const { status, setSession, notice, clearNotice } = useAuth();
  const [params] = useSearchParams();                 // ?mode=signin|register (links from the landing page)
  const [mode, setMode] = useState(params.get("mode") === "signin" ? "signin" : "register");
  const [step, setStep] = useState("details");        // details | otp
  const [form, setForm] = useState({ ...EMPTY, referral_code: (params.get("ref") || "").toUpperCase().slice(0, 12) });
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState(null);
  const [busy, setBusy] = useState(false);
  const [otp, setOtp] = useState("");
  const [challenge, setChallenge] = useState(null);   // {challenge_id, email, message}
  const [codeNote, setCodeNote] = useState(null);     // banner on the code screen
  const [cooldown, setCooldown] = useState(0);
  const timer = useRef(null);

  useEffect(() => () => clearInterval(timer.current), []);
  useEffect(() => { if (notice) setBanner({ tone: "warn", text: notice }); }, [notice]);

  if (status === "ready") return <Navigate to="/" replace />;

  const startCooldown = (secs) => {
    clearInterval(timer.current);
    setCooldown(secs);
    if (secs <= 0) return;
    timer.current = setInterval(() => setCooldown((s) => { if (s <= 1) { clearInterval(timer.current); return 0; } return s - 1; }), 1000);
  };

  const set = (k) => (e) => { setForm((f) => ({ ...f, [k]: e.target.value })); setErrors((x) => ({ ...x, [k]: "" })); };

  const backToSignIn = (b) => {
    setMode("signin");
    setStep("details"); setChallenge(null); setOtp(""); setErrors({}); setCodeNote(null);
    setForm((f) => ({ ...EMPTY, email: f.email })); startCooldown(0);
    if (b) setBanner(b);
  };

  /** Show the code screen for a sign-up verification (from /register, or /login on an unverified account). */
  const toCodeScreen = (data, note = null) => {
    setChallenge(data); setOtp(""); setErrors({}); setCodeNote(note);
    setStep("otp"); startCooldown(data.resend_after ?? 60);
  };

  /** The password was right but the email didn't go out: stay on the code screen and allow a resend now. */
  const sendFailed = (r) => {
    setChallenge({ challenge_id: r.data.challenge_id }); setOtp(""); setErrors({});
    setCodeNote({ tone: "error", text: r.message });
    setStep("otp"); startCooldown(0);
  };

  const register = async () => {
    const errs = {
      full_name: validateName(form.full_name),
      mobile_number: validateMobile(form.mobile_number),
      email: validateEmail(form.email),
      password: validatePassword(form.password),
      confirm_password: form.confirm_password !== form.password ? "Passwords do not match." : "",
    };
    if (!form.confirm_password) errs.confirm_password = "Confirm your password.";
    Object.keys(errs).forEach((k) => !errs[k] && delete errs[k]);
    setErrors(errs);
    if (Object.keys(errs).length) return;

    setBusy(true); setBanner(null); clearNotice();
    const r = await publicPost("/authentication/register", {
      full_name: form.full_name.trim(), mobile_number: form.mobile_number, email: form.email.trim(),
      password: form.password, confirm_password: form.confirm_password,
      referral_code: form.referral_code.trim() || undefined,
    });
    setBusy(false);
    if (r.ok) { toCodeScreen(r.data); return; }
    if (r.code === "EMAIL_SEND_FAILED" && r.data.challenge_id) { sendFailed(r); return; }
    if (Object.keys(r.errors).length) setErrors(r.errors);
    else setBanner({ tone: "error", text: r.message });
  };

  const signIn = async () => {
    const errs = {};
    if (validateEmail(form.email)) errs.email = validateEmail(form.email);
    if (!form.password) errs.password = "Enter your password.";
    setErrors(errs);
    if (Object.keys(errs).length) return;

    setBusy(true); setBanner(null); clearNotice();
    const r = await publicPost("/authentication/login", { email: form.email.trim(), password: form.password });
    setBusy(false);
    if (r.ok) { setSession(r.data); return; }               // a device confirmed before: email + password is enough
    if (r.code === "NEW_DEVICE" && r.data.challenge_id) { toCodeScreen(r.data); return; }
    if (r.code === "EMAIL_NOT_VERIFIED" && r.data.challenge_id) {
      toCodeScreen(r.data, { tone: "warn", text: r.message });
      return;
    }
    if (r.code === "EMAIL_SEND_FAILED" && r.data.challenge_id) { sendFailed(r); return; }
    if (r.code === "VALIDATION_ERROR") setErrors(r.errors);
    else setBanner({ tone: "error", text: r.message });
  };

  const submitDetails = (e) => {
    e?.preventDefault();
    if (busy) return;
    (mode === "register" ? register : signIn)();
  };

  const verify = async (code = otp) => {
    if (busy || !challenge) return;
    const err = validateLoginOtp(code);
    if (err) { setErrors({ otp: err }); return; }
    setBusy(true); setCodeNote(null);
    const r = await publicPost("/authentication/register/verify", { challenge_id: challenge.challenge_id, otp: code });
    setBusy(false);
    if (r.ok) { setSession(r.data); return; }
    setOtp("");
    if (r.code === "VERIFICATION_RESTART") { backToSignIn({ tone: "warn", text: r.message }); return; }
    if (r.code === "OTP_EXPIRED" || r.code === "OTP_ATTEMPTS_EXCEEDED" || r.code === "OTP_NOT_SENT") {
      setErrors({}); setCodeNote({ tone: "warn", text: r.message });
      return;
    }
    setErrors({ otp: r.message });
  };

  const resend = async () => {
    if (busy || !challenge || cooldown > 0) return;
    setBusy(true); setErrors({}); setCodeNote(null);
    const r = await publicPost("/authentication/register/resend", { challenge_id: challenge.challenge_id });
    setBusy(false);
    setOtp("");
    if (r.ok) {
      setChallenge(r.data);
      setCodeNote({ tone: "success", text: "A new 6-digit code has been sent. Earlier codes no longer work." });
      startCooldown(r.data.resend_after ?? 60);
      return;
    }
    if (r.code === "VERIFICATION_RESTART") { backToSignIn({ tone: "warn", text: r.message }); return; }
    if (r.code === "OTP_COOLDOWN") startCooldown(r.data.retry_after || 60);
    if (r.code === "EMAIL_SEND_FAILED") startCooldown(0);
    setCodeNote({ tone: "error", text: r.message });
  };

  const switchMode = (m) => { setMode(m); setErrors({}); setBanner(null); setForm((f) => ({ ...EMPTY, email: f.email, referral_code: f.referral_code })); };

  return (
    <div className="min-h-dvh grid lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] bg-page">
      {/* Brand panel — journey preview instead of illustrations */}
      <aside data-motion-root className="hidden lg:flex relative overflow-hidden bg-ink-950 text-white p-12 xl:p-16 flex-col justify-between">
        <div aria-hidden className="absolute inset-0 bg-[radial-gradient(60%_50%_at_10%_0%,rgb(0_245_184/0.22),transparent_70%),radial-gradient(50%_40%_at_100%_100%,rgb(0_145_112/0.25),transparent_70%)]" />
        <div className="relative"><Link to="/" aria-label="Kredo home"><Logo inverse /></Link></div>
        <div className="relative max-w-md">
          <h2 className="text-4xl xl:text-[44px] font-extrabold leading-[1.1] tracking-tight">
            Your credit cards,<br /><span className="text-mint-500">linked and secured.</span>
          </h2>
          <p className="text-neutral-400 mt-4 text-[15px] leading-relaxed">
            Verify your account, link your credit cards with an OTP and protect the app with your MPIN.
          </p>
          <ol className="mt-10 space-y-1">
            {JOURNEY.map((j, i) => (
              <li key={j.title} className="flex items-start gap-4 py-2.5">
                <span className="relative flex flex-col items-center">
                  <span className="w-10 h-10 rounded-xl bg-white/[0.06] border border-white/10 flex items-center justify-center">
                    <j.icon className="w-[18px] h-[18px] text-mint-400" aria-hidden />
                  </span>
                </span>
                <span>
                  <span className="text-xs font-mono text-mint-300/80">{String(i + 1).padStart(2, "0")}</span>
                  <span className="block font-semibold -mt-0.5">{j.title}</span>
                  <span className="block text-sm text-neutral-400">{j.text}</span>
                </span>
              </li>
            ))}
          </ol>
        </div>
        <p className="relative text-xs text-neutral-500 flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-mint-600" aria-hidden />
          Passwords and MPINs are never stored in readable form. We never ask for your full card number or CVV.
        </p>
      </aside>

      {/* Form */}
      <main className="flex flex-col px-4 sm:px-8 py-8 sm:py-12 lg:justify-center brand-glow lg:bg-none">
        <div key={step} data-motion-root className="w-full max-w-[440px] mx-auto">
          <Link to="/" aria-label="Kredo home" className="lg:hidden inline-block mb-10"><Logo /></Link>

          {step === "details" ? (
            <>
              <h1 className="text-[28px] sm:text-3xl font-extrabold tracking-tight text-fg">
                {mode === "register" ? "Create your account" : "Welcome back"}
              </h1>
              <p className="text-muted mt-2">
                {mode === "register" ? "Start with a few details and choose a password. We'll email you a 6-digit code to verify your address."
                  : "Sign in with your email and password."}
              </p>

              <div role="tablist" aria-label="Account" className="mt-7 grid grid-cols-2 p-1 rounded-[var(--radius-control)] bg-surface-2 border border-line">
                {[["register", "Create account"], ["signin", "Sign in"]].map(([k, l]) => (
                  <button key={k} role="tab" aria-selected={mode === k} type="button" onClick={() => switchMode(k)}
                    className={`relative h-10 rounded-xl text-sm font-semibold transition-colors ${mode === k ? "text-fg" : "text-muted hover:text-fg"}`}>
                    {mode === k && <motion.span layoutId="auth-mode" aria-hidden className="absolute inset-0 rounded-xl bg-surface shadow-sm" transition={SPRING} />}
                    <span className="relative">{l}</span>
                  </button>
                ))}
              </div>

              {banner && <div className="mt-5"><Banner tone={banner.tone}>{banner.text}</Banner></div>}

              <form onSubmit={submitDetails} noValidate className="mt-6 space-y-4">
                {mode === "register" && (
                  <>
                    <Field label="Full name" error={errors.full_name}>
                      {(p) => <input {...p} className={inputCls(errors.full_name)} value={form.full_name} onChange={set("full_name")}
                        autoComplete="name" placeholder="As on your bank records" />}
                    </Field>
                    <Field label="Mobile number" error={errors.mobile_number} hint="Card-linking codes are sent to this number.">
                      {(p) => (
                        <div className="relative">
                          <span className="absolute left-4 top-1/2 -translate-y-1/2 text-[15px] text-muted font-medium pointer-events-none">+91</span>
                          <input {...p} className={`${inputCls(errors.mobile_number)} pl-13 tabular`} value={form.mobile_number}
                            onChange={(e) => { set("mobile_number")({ target: { value: e.target.value.replace(/[^\d\s+-]/g, "").slice(0, 14) } }); }}
                            inputMode="tel" autoComplete="tel-national" placeholder="98765 43210" />
                        </div>
                      )}
                    </Field>
                  </>
                )}
                <Field label="Email address" error={errors.email}>
                  {(p) => <input {...p} type="email" className={inputCls(errors.email)} value={form.email} onChange={set("email")}
                    autoComplete={mode === "register" ? "email" : "username"} inputMode="email" placeholder="you@example.com" />}
                </Field>
                <Field label="Password" error={errors.password}
                  hint={mode === "register" ? "At least 8 characters, with a letter and a number." : undefined}>
                  {(p) => <PasswordInput fieldProps={p} error={errors.password} value={form.password} onChange={set("password")}
                    autoComplete={mode === "register" ? "new-password" : "current-password"}
                    placeholder={mode === "register" ? "Choose a password" : "Your password"} />}
                </Field>
                {mode === "signin" && (
                  <p className="-mt-2 text-right">
                    <Link to="/forgot-password" className="text-sm font-semibold text-accent hover:underline underline-offset-4">Forgot password?</Link>
                  </p>
                )}
                {mode === "register" && (
                  <Field label="Confirm password" error={errors.confirm_password}>
                    {(p) => <PasswordInput fieldProps={p} error={errors.confirm_password} value={form.confirm_password}
                      onChange={set("confirm_password")} autoComplete="new-password" placeholder="Type it again" />}
                  </Field>
                )}
                {mode === "register" && (
                  <Field label="Referral code" optional error={errors.referral_code}>
                    {(p) => <input {...p} className={`${inputCls(errors.referral_code)} uppercase`} value={form.referral_code} onChange={set("referral_code")} maxLength={12} autoComplete="off" />}
                  </Field>
                )}
                <Button type="submit" size="lg" className="w-full !mt-6" loading={busy}>
                  {mode === "register" ? "Create account" : "Continue"}
                </Button>
              </form>
              <p className="text-xs text-subtle mt-6 leading-relaxed">
                {mode === "register" ? "Already registered? Use the Sign in tab."
                  : "Your email is verified once, when you create your account. After that you only need a code on a new device."}
              </p>
              <p className="text-xs text-subtle mt-3">
                {mode === "register" ? "By creating an account you agree to our " : "See our "}
                <Link to="/terms" className="underline underline-offset-2 hover:text-fg">Terms of Service</Link> and{" "}
                <Link to="/privacy" className="underline underline-offset-2 hover:text-fg">Privacy Policy</Link>.
              </p>
            </>
          ) : (
            <>
              <button type="button" onClick={() => backToSignIn(null)}
                className="touch-link flex w-fit items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg -ml-1 px-1 py-1 rounded-lg">
                <ArrowLeft className="w-4 h-4" aria-hidden /> Back to sign in
              </button>
              <h1 className="text-[28px] sm:text-3xl font-extrabold tracking-tight text-fg mt-5">{challenge?.purpose === "DEVICE" ? "Confirm it's you" : "Verify your email"}</h1>
              <p className="text-muted mt-2">
                {challenge?.purpose === "DEVICE" ? "You're signing in on a new device, so we've emailed a 6-digit code to" : "A 6-digit verification code has been sent to your registered email address"}
                {challenge?.email ? <> <span className="font-semibold text-fg">{challenge.email}</span></> : null}.
                It's valid for 5 minutes. You only need to do this once{challenge?.purpose === "DEVICE" ? " on this device" : ""}.
              </p>

              {codeNote && <div className="mt-5"><Banner tone={codeNote.tone}>{codeNote.text}</Banner></div>}
              {challenge?.dev_console_otp && (
                <div className="mt-5"><Banner tone="info">
                  Development mode (no email provider):{" "}
                  {challenge.dev_otp ? <>your code is <span className="font-mono font-bold text-fg">{challenge.dev_otp}</span>.</> : "check the backend log for the code."}
                </Banner></div>
              )}

              <form onSubmit={(e) => { e.preventDefault(); verify(); }} className="mt-7">
                <OtpInput value={otp} length={challenge?.code_length || CODE_LENGTH} onChange={(v) => { setOtp(v); setErrors({}); }} onComplete={verify}
                  disabled={busy} error={errors.otp} autoFocus label="6-digit verification code" />
                <p className="min-h-6 mt-2 text-[13px] text-danger-fg" role="alert">{errors.otp}</p>
                <Button type="submit" size="lg" className="w-full mt-3" loading={busy} disabled={otp.length !== (challenge?.code_length || CODE_LENGTH)}>
                  Verify and continue
                </Button>
              </form>
              <p className="text-sm text-muted mt-5 text-center" aria-live="polite">
                Didn't get it? Check your spam folder, or{" "}
                {cooldown > 0 ? <span className="tabular">resend in {cooldown}s</span>
                  : <Button variant="link" onClick={resend} disabled={busy}>send a new code</Button>}
              </p>
            </>
          )}
        </div>
      </main>
    </div>
  );
}
