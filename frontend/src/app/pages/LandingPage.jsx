import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { AnimatePresence, motion, useReducedMotion, useScroll, useSpring, useTransform } from "motion/react";
import {
  ArrowRight, BellRing, CalendarClock, Check, ChevronDown, CreditCard, Fingerprint, Headset, History, KeyRound,
  LockKeyhole, MailCheck, Menu, Moon, ScanLine, ShieldCheck, Sun, UserRound, Wallet, X,
} from "lucide-react";
import { Logo } from "../components/Logo";
import { CardPreview } from "../components/CardPreview";
import { useTheme } from "../context/ThemeContext";
import { EASE_CURVE } from "../motion/curve";
import { RisingWords, ScrollWords } from "../motion/ScrollText";

/* What visitors are told must be what works. PAYMENTS_LIVE: set to true once the payment gateway and the
   bill provider are connected; until then in-app payments are described as coming soon. */
const PAYMENTS_LIVE = false;

/* Content mirrors what the app really does (see README): no figures or partners are implied
   beyond the product's own features. */

const NAV = [
  ["Features", "#features"],
  ["How it works", "#how-it-works"],
  ["Security", "#security"],
  ["FAQ", "#faq"],
];

// Bank logos shipped in public/banks (card_providers master data lists 32 banks).
const BANKS = [
  ["sbi", "SBI Card"], ["hdfc", "HDFC Bank"], ["icici", "ICICI Bank"], ["axis", "Axis Bank"], ["kotak", "Kotak"],
  ["amex", "American Express"], ["idfc", "IDFC FIRST"], ["indusind", "IndusInd"], ["yes", "YES Bank"],
  ["au", "AU Bank"], ["rbl", "RBL Bank"], ["hsbc", "HSBC"], ["sc", "Standard Chartered"], ["bob", "BOBCARD"],
];

const FEATURES = [
  { icon: CreditCard, title: "Link your credit cards", text: "Pick your bank, enter the last 4 digits and confirm your mobile with an OTP. We never ask for your full card number or CVV." },
  PAYMENTS_LIVE
    ? { icon: Wallet, title: "Pay your bills", text: "Electricity, mobile, broadband, DTH, FASTag, rent and more, through Cashfree. Every payment is confirmed server-to-server before it shows as paid." }
    : { icon: Wallet, title: "Bill payments, coming soon", text: "Save your billers now and get reminders. Paying them inside Kredo opens once our payment partners are connected." },
  { icon: CalendarClock, title: "Never miss a due date", text: "Save your billers and card bills and get an email reminder before each one is due." },
  { icon: History, title: "Everything in one history", text: "Your payments, scans and loan instalments in one list. Filter by type in a tap." },
  { icon: ScanLine, title: "Scan & pay any UPI QR", text: "Scan a UPI code and hand it straight to your UPI app. Your recent scans stay in one list." },
  { icon: BellRing, title: "Alerts that matter", text: "Optional emails before a bill is due and when your account is signed in on a new device." },
];

const STEPS = [
  { icon: MailCheck, title: "Create your account", text: "Your name, mobile, email and a password. Verify your email once with a 6-digit code." },
  { icon: CreditCard, title: "Link a credit card", text: "Choose your bank, enter the last 4 digits and confirm your mobile with an OTP." },
  { icon: Fingerprint, title: "Secure the app", text: "Set a 4-digit MPIN and, if your device supports it, fingerprint or Face ID." },
  { icon: CalendarClock, title: "Add your bills", text: "Save your billers and card bills, and we'll remind you before each one is due." },
];

const SECURITY = [
  "Passwords and MPINs are stored only as salted, slow hashes — never in readable form.",
  "Only the last 4 digits of a card are ever stored. No full card number, no CVV.",
  "Payments are confirmed with the payment gateway server-to-server; the browser can never mark one as paid.",
  "The app locks itself when idle. Unlock with your MPIN or biometrics.",
  "Signed-in devices are listed in Settings, and you can sign any of them out.",
  "Rotating session tokens: a stolen sign-in token stops working the moment it is reused.",
];

const FAQS = [
  ["Is Kredo a bank or a lender?",
    "No. Kredo helps you keep track of your credit cards, bills and due dates. Your card stays with your bank."],
  ["Do I have to share my card number?",
    "No. To link a card you only enter its last 4 digits and confirm an OTP sent to your registered mobile. For payments, the card details are entered in Cashfree's secure checkout, never in Kredo."],
  ["Which banks are supported?",
    "Credit cards from 32 Indian banks and card issuers can be linked today, including SBI Card, HDFC Bank, ICICI Bank, Axis Bank, Kotak and American Express."],
  ["Do I need a code every time I sign in?",
    "Only on a device you haven't used before. Everywhere else you sign in with your email and password, and the app itself is protected by your MPIN."],
];

function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const dark = theme === "dark" || (theme === "system" && typeof window !== "undefined"
    && window.matchMedia?.("(prefers-color-scheme: dark)").matches);
  return (
    <button type="button" onClick={() => setTheme(dark ? "light" : "dark")}
      aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
      className="w-10 h-10 rounded-xl flex items-center justify-center text-muted hover:text-fg hover:bg-surface-2 transition-colors">
      {dark ? <Sun className="w-[18px] h-[18px]" aria-hidden /> : <Moon className="w-[18px] h-[18px]" aria-hidden />}
    </button>
  );
}

function CtaLink({ to, children, variant = "primary", className = "" }) {
  const styles = variant === "primary"
    ? "btn-shine bg-mint-600 text-on-primary hover:bg-mint-500 active:bg-mint-700 shadow-sm"
    : variant === "dark"
      ? "bg-white/10 text-white border border-white/15 hover:bg-white/15"
      : "bg-surface border border-line-strong text-fg hover:bg-surface-2";
  return (
    <Link to={to} data-magnetic className={`inline-flex items-center justify-center gap-2 h-12 px-5 rounded-[var(--radius-control)] text-sm sm:text-[15px] font-semibold transition-colors ${styles} ${className}`}>
      {children}
    </Link>
  );
}

function SectionHeading({ eyebrow, title, text, center = true, inverse = false }) {
  return (
    <div className={center ? "text-center max-w-2xl mx-auto" : "max-w-xl"}>
      <p className={`text-xs font-bold uppercase tracking-[0.18em] ${inverse ? "text-mint-400" : "text-accent"}`}>{eyebrow}</p>
      <h2 className={`mt-3 text-[28px] sm:text-4xl font-extrabold tracking-tight leading-[1.15] ${inverse ? "text-white" : "text-fg"}`} data-motion="off"><ScrollWords text={title} /></h2>
      {text && <p className={`mt-4 text-[15px] sm:text-base leading-relaxed ${inverse ? "text-neutral-400" : "text-muted"}`}>{text}</p>}
    </div>
  );
}

const PARALLAX_MAX = 40;                      // px: decorative layers only (tokens.js)
const clampPx = (v) => Math.max(-PARALLAX_MAX, Math.min(PARALLAX_MAX, v));
/** Phones and touch screens get no scroll-linked movement. */
const useStill = () => {
  const reduce = useReducedMotion();
  const [small] = useState(() => typeof window !== "undefined" && window.matchMedia("(max-width: 767px), (pointer: coarse)").matches);
  return reduce || small;
};

/** Scroll position of `ref` as a smoothed 0–1 value; stays at 0 when motion is reduced or on phones. */
function useScene(ref, offset) {
  const reduce = useStill();
  const { scrollYProgress } = useScroll({ target: ref, offset });
  const smooth = useSpring(scrollYProgress, { stiffness: 140, damping: 30, mass: 0.4 });
  return { p: smooth, reduce };
}

/** A part of the hero that floats in, then drifts at its own pace as the page scrolls. */
function Drift({ p, reduce, y, rotate = 0, lean = 0, delay, from = 40, className, children }) {
  const ty = useTransform(p, [0, 1], [0, reduce ? 0 : clampPx(y)]);
  const enter = useReducedMotion();
  return (
    <motion.div style={{ y: ty }} className={className}>
      <motion.div initial={enter ? { opacity: 0 } : { opacity: 0, y: Math.min(from, 24), scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: enter ? 0.2 : 0.8, delay: enter ? 0 : delay, ease: EASE_CURVE }}>
        {children}
      </motion.div>
    </motion.div>
  );
}

/** A product preview built from the app's own components (illustrative values). */
function HeroVisual({ scene }) {
  const glow = useTransform(scene.p, [0, 1], [1, 0.4]);
  return (
    <div className="relative mx-auto w-full max-w-[420px] lg:max-w-none">
      <motion.div aria-hidden style={{ opacity: glow }} className="absolute -inset-6 sm:-inset-10 rounded-[40px] bg-[radial-gradient(60%_60%_at_50%_40%,rgb(0_245_184/0.25),transparent_70%)]" />
      <div className="relative">
        <Drift {...scene} y={-40} delay={0.56} from={24}>
          <CardPreview last4="4321" network="VISA" name="Asha Rao" issuer="HDFC Bank" brand="#0F3D7A" className="mx-auto lg:ml-auto lg:mr-0 rotate-[-4deg]" />
        </Drift>
        <Drift {...scene} y={30} delay={0.64} from={24} className="absolute -bottom-14 left-0 sm:-left-4 w-[78%] max-w-[300px]">
        <div data-tilt className="rounded-[var(--radius-card)] bg-surface border border-line shadow-[var(--shadow-pop)] p-4">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold text-muted">Electricity bill</p>
            <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-warning-soft text-warning-fg">Due in 4 days</span>
          </div>
          <p className="mt-2 text-2xl font-extrabold text-fg tabular">₹1,450</p>
          <div className="mt-3 flex items-center gap-2 text-xs text-muted">
            <CreditCard className="w-3.5 h-3.5" aria-hidden /> HDFC card •••• 4321
          </div>
          <div className="mt-3 h-9 rounded-xl bg-mint-600 text-on-primary text-sm font-semibold flex items-center justify-center">View bill</div>
        </div>
        </Drift>
        <Drift {...scene} y={-40} delay={0.72} from={16} className="absolute -top-6 right-2 sm:-right-2">
        <div className="rounded-2xl bg-surface border border-line shadow-[var(--shadow-card)] px-3.5 py-2.5 flex items-center gap-2.5">
          <span className="w-8 h-8 rounded-full bg-accent-soft flex items-center justify-center">
            <Check className="w-4 h-4 text-accent" aria-hidden />
          </span>
          <span>
            <span className="block text-xs font-bold text-fg">Reminder set</span>
            <span className="block text-xs text-muted">We'll email you before it's due</span>
          </span>
        </div>
        </Drift>
      </div>
      <p className="sr-only">Illustration: a linked credit card and a reminder for an upcoming bill.</p>
    </div>
  );
}

function Faq({ q, a }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="border-b border-line">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="w-full flex items-center justify-between gap-4 py-5 text-left text-[15px] sm:text-base font-semibold text-fg">
        {q}
        <ChevronDown className={`w-5 h-5 shrink-0 text-muted transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div data-motion="off" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.34, ease: EASE_CURVE }} className="overflow-hidden">
            <p className="pb-5 -mt-1 text-[15px] leading-relaxed text-muted">{a}</p>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/** The hero: the headline rises word by word, and the scene falls back as you scroll on. */
function Hero() {
  const ref = useRef(null);
  const scene = useScene(ref, ["start start", "end start"]);
  const { p, reduce } = scene;
  const opacity = useTransform(p, [0, 0.85], [1, reduce ? 1 : 0.5]);
  const fade = (delay) => ({ initial: reduce ? false : { opacity: 0, y: 20 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.56, delay, ease: EASE_CURVE } });
  return (
    <section ref={ref} data-motion="off" className="relative overflow-hidden brand-glow">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 pt-14 sm:pt-20 pb-28 sm:pb-32 grid lg:grid-cols-[1.05fr_1fr] gap-16 lg:gap-10 items-center">
        <motion.div style={{ opacity }}>
          <motion.span {...fade(0.05)} className="inline-flex items-center gap-2 rounded-full border border-line bg-surface px-3 py-1.5 text-xs font-semibold text-muted">
            <ShieldCheck className="w-3.5 h-3.5 text-accent" aria-hidden /> Security built in
          </motion.span>
          <h1 className="mt-5 text-[40px] leading-[1.06] sm:text-[56px] font-extrabold tracking-tight text-fg">
            <RisingWords delay={0.12} parts={["Your", { text: "credit cards", className: "text-accent" }, "and bills, in one place."]} />
          </h1>
          <motion.p {...fade(0.32)} className="mt-5 text-base sm:text-lg leading-relaxed text-muted max-w-xl">
            Kredo brings your credit cards and bills together. Link a card, save your billers and get
            reminded before anything is due — all behind your MPIN or fingerprint.
          </motion.p>
          <motion.div {...fade(0.42)} className="mt-8 flex flex-col xs:flex-row gap-3">
            <CtaLink to="/welcome?mode=register">Create your free account <ArrowRight className="w-4 h-4" aria-hidden /></CtaLink>
            <CtaLink to="/welcome?mode=signin" variant="secondary">I already have an account</CtaLink>
          </motion.div>
          <motion.ul {...fade(0.5)} className="mt-8 flex flex-wrap gap-x-6 gap-y-2 text-sm text-muted">
            {["No card number or CVV stored", "32 banks supported", "MPIN + biometric lock"].map((t) => (
              <li key={t} className="flex items-center gap-2"><Check className="w-4 h-4 text-accent" aria-hidden />{t}</li>
            ))}
          </motion.ul>
        </motion.div>
        <HeroVisual scene={scene} />
      </div>
    </section>
  );
}

/** The line above the four steps fills as you read down them. */
function StepsLine() {
  const ref = useRef(null);
  const { scrollYProgress } = useScroll({ target: ref, offset: ["start 0.85", "start 0.35"] });
  return (
    <div ref={ref} aria-hidden data-motion="off" className="hidden lg:block mt-14 -mb-9 h-0.5 rounded-full bg-line overflow-hidden">
      <motion.div style={{ scaleX: scrollYProgress }} className="h-full origin-left bg-gradient-to-r from-mint-700 to-mint-500" />
    </div>
  );
}

/** A dark section that opens from a rounded panel to the full width of the screen. */
function OpeningSection({ children, ...props }) {
  const ref = useRef(null);
  const { p, reduce } = useScene(ref, ["start end", "start 0.25"]);
  const clipPath = useTransform(p, [0, 1], ["inset(3% 5% 0% 5% round 56px)", "inset(0% 0% 0% 0% round 0px)"]);
  return <motion.section ref={ref} {...props} style={reduce ? undefined : { clipPath }}>{children}</motion.section>;
}

/** The last call to action grows into place. */
function ClosingPanel({ children }) {
  const ref = useRef(null);
  const { p, reduce } = useScene(ref, ["start end", "center 0.6"]);
  const scale = useTransform(p, [0, 1], [0.88, 1]);
  const glow = useTransform(p, [0, 1], [0, 1]);
  return (
    <motion.div ref={ref} data-motion="off" style={reduce ? undefined : { scale }} className="relative overflow-hidden max-w-6xl mx-auto rounded-[28px] bg-ink-950 px-6 sm:px-12 py-14 sm:py-16 text-center">
      <motion.div aria-hidden style={reduce ? undefined : { opacity: glow }} className="absolute inset-0 bg-[radial-gradient(50%_70%_at_50%_0%,rgb(0_245_184/0.25),transparent_70%)]" />
      {children}
    </motion.div>
  );
}

/** The three sign-in flows: customers, Customer Support and Admin each have their own login. */
const LOGINS = [
  { to: "/welcome?mode=signin", icon: UserRound, title: "Customer login", text: "Manage your cards and bills" },
  { to: "/support/login", icon: Headset, title: "Customer Support login", text: "For the support team" },
  { to: "/admin/login", icon: ShieldCheck, title: "Admin login", text: "For administrators" },
];

function LoginOption({ to, icon: Icon, title, text, onClick }) {
  return (
    <Link to={to} onClick={onClick} role="menuitem"
      className="flex items-center gap-3 px-3 py-2.5 rounded-xl hover:bg-surface-2 focus:bg-surface-2 outline-none">
      <span className="w-9 h-9 rounded-lg bg-accent-soft flex items-center justify-center shrink-0">
        <Icon className="w-[18px] h-[18px] text-accent" aria-hidden />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-fg">{title}</span>
        <span className="block text-xs text-muted">{text}</span>
      </span>
    </Link>
  );
}

/** "Sign in" button with a menu of the three logins. */
function SignInMenu() {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return (
    <div ref={ref} className="relative hidden sm:block">
      <button type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}
        className="inline-flex h-10 px-4 items-center gap-1.5 rounded-xl text-sm font-semibold text-fg hover:bg-surface-2">
        Sign in <ChevronDown className={`w-4 h-4 text-muted transition-transform ${open ? "rotate-180" : ""}`} aria-hidden />
      </button>
      {open && (
        <div role="menu" aria-label="Choose how to sign in"
          className="absolute right-0 mt-2 w-72 rounded-2xl border border-line bg-surface p-2 shadow-[var(--shadow-pop)] z-50">
          {LOGINS.map((l) => <LoginOption key={l.to} {...l} onClick={() => setOpen(false)} />)}
        </div>
      )}
    </div>
  );
}

export function LandingPage() {
  const [menu, setMenu] = useState(false);
  const year = new Date().getFullYear();
  // The menu's links glide to their section.
  useEffect(() => {
    const root = document.documentElement;
    root.classList.add("smooth-scroll");
    return () => root.classList.remove("smooth-scroll");
  }, []);

  return (
    <div className="min-h-dvh bg-page text-fg">
      {/* ── Header ─────────────────────────────────────────────────────── */}
      <header className="sticky top-0 z-40 bg-page/85 backdrop-blur-md border-b border-line/70">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 h-16 flex items-center justify-between gap-4">
          <Link to="/" aria-label="Kredo home"><Logo size="sm" /></Link>
          <nav aria-label="Primary" className="hidden md:flex items-center gap-1">
            {NAV.map(([label, href]) => (
              <a key={href} href={href} className="nav-line px-3 py-2 rounded-lg text-sm font-medium text-muted hover:text-fg transition-colors">{label}</a>
            ))}
          </nav>
          <div className="flex items-center gap-1 sm:gap-2">
            <ThemeToggle />
            <SignInMenu />
            <span className="hidden sm:block"><CtaLink to="/welcome?mode=register" className="!h-10 !px-4">Get started</CtaLink></span>
            <button type="button" onClick={() => setMenu((m) => !m)} aria-expanded={menu} aria-label="Menu"
              className="md:hidden w-10 h-10 rounded-xl flex items-center justify-center text-fg hover:bg-surface-2">
              {menu ? <X className="w-5 h-5" aria-hidden /> : <Menu className="w-5 h-5" aria-hidden />}
            </button>
          </div>
        </div>
        <span aria-hidden className="scroll-hairline" />
        <AnimatePresence>
        {menu && (
          <motion.nav initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ duration: 0.3, ease: EASE_CURVE }}
            aria-label="Mobile" className="overflow-hidden md:hidden border-t border-line bg-page px-4 py-3 space-y-1">
            {NAV.map(([label, href]) => (
              <a key={href} href={href} onClick={() => setMenu(false)} className="block px-3 py-2.5 rounded-lg text-[15px] font-medium text-fg hover:bg-surface-2">{label}</a>
            ))}
            <p className="px-3 pt-3 pb-1 text-xs font-bold uppercase tracking-wider text-subtle">Sign in</p>
            {LOGINS.map((l) => <LoginOption key={l.to} {...l} onClick={() => setMenu(false)} />)}
            <div className="pt-2">
              <CtaLink to="/welcome?mode=register" className="w-full">Get started</CtaLink>
            </div>
          </motion.nav>
        )}
        </AnimatePresence>
      </header>

      <main data-motion-root>
        {/* ── Hero ───────────────────────────────────────────────────────── */}
        <Hero />

        {/* ── Banks ──────────────────────────────────────────────────────── */}
        <section aria-labelledby="banks-title" className="border-y border-line bg-surface">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 py-10">
            <p id="banks-title" className="text-center text-sm font-semibold text-muted">Link credit cards from 32 Indian banks and card issuers</p>
            <ul className="mt-6 flex flex-wrap justify-center gap-3 sm:gap-4">
              {BANKS.map(([file, name]) => (
                <li key={file} title={name}
                  className="lift w-14 h-14 sm:w-16 sm:h-16 rounded-2xl bg-white border border-line flex items-center justify-center shadow-[var(--shadow-card)]">
                  <img src={`/banks/${file}.png`} alt={name} loading="lazy" className="w-[70%] h-[70%] object-contain" />
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* ── Features ───────────────────────────────────────────────────── */}
        <section id="features" className="scroll-mt-20 max-w-6xl mx-auto px-4 sm:px-6 py-20 sm:py-28">
          <SectionHeading eyebrow="Features" title="Everything for your cards and bills, in one secure app"
            text="Designed around how you actually pay: link once, know what's due, never miss a date." />
          <div className="mt-14 grid sm:grid-cols-2 lg:grid-cols-3 gap-4 sm:gap-5">
            {FEATURES.map((f) => (
              <article key={f.title} data-tilt className="rounded-[var(--radius-card)] bg-surface border border-line p-6 shadow-[var(--shadow-card)] hover:border-line-strong transition-colors">
                <span className="w-11 h-11 rounded-xl bg-accent-soft flex items-center justify-center">
                  <f.icon className="w-5 h-5 text-accent" aria-hidden />
                </span>
                <h3 className="mt-5 text-lg font-bold text-fg">{f.title}</h3>
                <p className="mt-2 text-[15px] leading-relaxed text-muted">{f.text}</p>
              </article>
            ))}
          </div>
        </section>

        {/* ── How it works ───────────────────────────────────────────────── */}
        <section id="how-it-works" className="scroll-mt-20 bg-surface border-y border-line">
          <div className="max-w-6xl mx-auto px-4 sm:px-6 py-20 sm:py-28">
            <SectionHeading eyebrow="How it works" title="Up and running in four steps"
              text="The whole setup takes a few minutes." />
            <StepsLine />
            <ol className="mt-14 grid sm:grid-cols-2 lg:grid-cols-4 gap-5">
              {STEPS.map((s, i) => (
                <li key={s.title} data-spot className="relative rounded-[var(--radius-card)] border border-line bg-page p-6">
                  <span className="font-mono text-xs font-semibold text-accent">{String(i + 1).padStart(2, "0")}</span>
                  <span className="mt-4 w-11 h-11 rounded-xl bg-ink-950 flex items-center justify-center">
                    <s.icon className="w-5 h-5 text-mint-400" aria-hidden />
                  </span>
                  <h3 className="mt-5 text-base font-bold text-fg">{s.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">{s.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ── Security ───────────────────────────────────────────────────── */}
        <OpeningSection id="security" className="scroll-mt-20 relative overflow-hidden bg-ink-950 text-white">
          <div aria-hidden className="absolute inset-0 bg-[radial-gradient(55%_50%_at_0%_0%,rgb(0_245_184/0.18),transparent_70%),radial-gradient(45%_45%_at_100%_100%,rgb(0_145_112/0.22),transparent_70%)]" />
          <div className="relative max-w-6xl mx-auto px-4 sm:px-6 py-20 sm:py-28 grid lg:grid-cols-[0.9fr_1.1fr] gap-12 items-start">
            <div>
              <SectionHeading inverse center={false} eyebrow="Security" title="Your data stays yours."
                text="Security is not a setting in Kredo — it is how every part of the app is built." />
              <div className="mt-8 flex gap-3">
                {[[LockKeyhole, "MPIN lock"], [Fingerprint, "Biometrics"], [KeyRound, "Hashed secrets"]].map(([Icon, label]) => (
                  <span key={label} className="flex-1 rounded-2xl border border-white/10 bg-white/[0.04] p-4 text-center">
                    <Icon className="w-5 h-5 mx-auto text-mint-400" aria-hidden />
                    <span className="mt-2 block text-xs font-semibold text-neutral-300">{label}</span>
                  </span>
                ))}
              </div>
            </div>
            <ul className="grid sm:grid-cols-2 gap-4">
              {SECURITY.map((t) => (
                <li key={t} data-spot className="rounded-2xl border border-white/10 bg-white/[0.04] p-5 flex gap-3">
                  <span className="mt-0.5 w-6 h-6 rounded-full bg-mint-600/20 flex items-center justify-center shrink-0">
                    <Check className="w-3.5 h-3.5 text-mint-400" aria-hidden />
                  </span>
                  <span className="text-sm leading-relaxed text-neutral-300">{t}</span>
                </li>
              ))}
            </ul>
          </div>
        </OpeningSection>

        {/* ── FAQ ────────────────────────────────────────────────────────── */}
        <section id="faq" className="scroll-mt-20 max-w-3xl mx-auto px-4 sm:px-6 py-20 sm:py-28">
          <SectionHeading eyebrow="FAQ" title="Questions, answered" />
          <div className="mt-10 border-t border-line">
            {FAQS.map(([q, a]) => <Faq key={q} q={q} a={a} />)}
          </div>
        </section>

        {/* ── Final CTA ──────────────────────────────────────────────────── */}
        <section className="px-4 sm:px-6 pb-20 sm:pb-28">
          <ClosingPanel>
            <div className="relative">
              <h2 className="text-[28px] sm:text-4xl font-extrabold tracking-tight text-white">Never miss a due date again.</h2>
              <p className="mt-4 text-neutral-400 max-w-xl mx-auto">Create your account, verify your email and link your first card in minutes.</p>
              <div className="mt-8 flex flex-col xs:flex-row gap-3 justify-center">
                <CtaLink to="/welcome?mode=register">Get started — it's free <ArrowRight className="w-4 h-4" aria-hidden /></CtaLink>
                <CtaLink to="/welcome?mode=signin" variant="dark">Sign in</CtaLink>
              </div>
            </div>
          </ClosingPanel>
        </section>
      </main>

      {/* ── Footer ──────────────────────────────────────────────────────── */}
      <footer className="border-t border-line bg-surface">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-10 flex flex-col md:flex-row gap-6 md:items-center md:justify-between">
          <div>
            <Logo size="sm" />
            <p className="mt-3 text-sm text-muted max-w-sm">Your credit cards, bills and due dates — securely in one place.</p>
          </div>
          <nav aria-label="Footer" className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
            {NAV.map(([label, href]) => <a key={href} href={href} className="text-muted hover:text-fg">{label}</a>)}
            <Link to="/welcome?mode=signin" className="text-muted hover:text-fg">Customer login</Link>
            <Link to="/support/login" className="text-muted hover:text-fg">Support login</Link>
            <Link to="/admin/login" className="text-muted hover:text-fg">Admin login</Link>
          </nav>
        </div>
        <div className="border-t border-line">
          <nav aria-label="Legal" className="max-w-6xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap gap-x-5 gap-y-2 text-sm">
            {[["Privacy Policy", "/privacy"], ["Terms of Service", "/terms"], ["Refunds & Cancellations", "/refunds"],
              ["Contact us", "/contact"], ["Delete account", "/delete-account"]].map(([label, to]) => (
              <Link key={to} to={to} className="text-muted hover:text-fg">{label}</Link>
            ))}
          </nav>
        </div>
        <div className="border-t border-line">
          <p className="max-w-6xl mx-auto px-4 sm:px-6 py-5 text-xs text-subtle">
            © {year} Kredo. Kredo is not a bank or a lender. Payments are processed by Cashfree Payments.
          </p>
        </div>
      </footer>
    </div>
  );
}
