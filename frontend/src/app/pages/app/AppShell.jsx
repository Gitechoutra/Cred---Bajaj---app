import { useEffect, useRef, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { AnimatePresence, motion } from "motion/react";
import {
  ArrowLeft, ArrowLeftRight, BarChart3, Bell, ChevronDown, ChevronRight, CreditCard, Gift, History, Home, IndianRupee, Landmark, LifeBuoy, LogOut, Monitor, Moon,
  ReceiptText, ScanLine, Search, Settings, ShieldAlert, ShieldCheck, Sun, UserRound,
} from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { useTheme } from "../../context/ThemeContext";
import { Logo } from "../../components/Logo";
import { ModalShell } from "../../components/ui";
import { RouteProgress } from "../../motion/RouteProgress";
import { AppCtx, useApp } from "./AppContext";

/** Main navigation: Home, Cards, Pay (the raised centre button opens the ways to pay), Rewards, Profile. `match` lists
 *  the routes that keep a tab highlighted. */
export const NAV = [
  { to: "/dashboard", label: "Home", icon: Home,
    match: ["/dashboard", "/dashboard/loans", "/dashboard/tracked", "/dashboard/insights", "/dashboard/history", "/dashboard/search"] },
  { to: "/dashboard/cards", label: "Cards", icon: CreditCard, match: ["/dashboard/cards"] },
  { pay: true, label: "Pay", icon: IndianRupee,
    match: ["/dashboard/scanner", "/dashboard/bill-pay", "/dashboard/self-transfer", "/dashboard/autopay"] },
  { to: "/dashboard/rewards", label: "Rewards", icon: Gift, match: ["/dashboard/rewards"] },
  { to: "/dashboard/settings", label: "Profile", icon: UserRound, match: ["/dashboard/settings", "/dashboard/help", "/dashboard/notifications"] },
];

/** The ways to pay, offered by the centre Pay button. All of them are existing Kredo flows. */
export const PAY_OPTIONS = [
  { to: "/dashboard/scanner", label: "Scan & pay", text: "Scan a UPI QR and pay with your UPI app", icon: ScanLine },
  { to: "/dashboard/cards/pay", label: "Pay card bill", text: "Pay a credit card bill you've added", icon: CreditCard },
  { to: "/dashboard/bill-pay", label: "Pay bills", text: "Mobile, electricity, broadband, DTH and more", icon: ReceiptText },
  { to: "/dashboard/self-transfer", label: "Transfer to self", text: "From your card to your own bank account", icon: ArrowLeftRight },
];

const isActiveTab = (tab, pathname) => {
  const path = pathname.replace(/\/+$/, "") || "/";
  return tab.match.some((m) => (m === "/dashboard" ? path === m : path === m || path.startsWith(`${m}/`)));
};

/**
 * Signed-in app frame: a fixed top bar (brand, security status, account menu) and a
 * fixed floating bottom bar with the main sections. Neither moves while scrolling.
 */
export function AppShell() {
  const { api, status, user } = useAuth();
  const location = useLocation();
  const [version, setVersion] = useState(0);
  const [unread, setUnread] = useState(0);
  const [paying, setPaying] = useState(false);              // the Pay sheet (bottom bar on phones, top bar on desktop)
  useEffect(() => { setPaying(false); }, [location.pathname]);
  const ready = !!user?.onboarding.complete;
  useEffect(() => {
    if (ready) api("/notifications").then((r) => r.ok && setUnread(r.data.unread));
  }, [api, ready, version]);

  // Each section starts at the top.
  useEffect(() => { window.scrollTo({ top: 0 }); }, [location.pathname]);

  if (status === "signed_out") return <Navigate to="/welcome" replace />;
  if (!user) return null;                                   // locked: AppLock overlays this route
  if (!user.onboarding.complete) return <Navigate to={`/onboarding/${user.onboarding.next_step}`} replace />;

  return (
    <AppCtx.Provider value={{ version, reload: () => setVersion((v) => v + 1), unread, setUnread, paying, openPay: () => setPaying(true) }}>
      <div className="min-h-dvh bg-page">
        <RouteProgress />
        <TopBar />
        <main className="pt-16 pb-36 lg:pb-20">
          {/* Entrances only (see motion/reveal.js): an exit animation could be cut short by a quick tap and leave the
              next page invisible. */}
          <div key={location.pathname} data-motion-root className="max-w-6xl mx-auto px-4 sm:px-6 py-6 sm:py-9">
            <Outlet />
          </div>
        </main>
        <BottomBar />
        {paying && <PaySheet onClose={() => setPaying(false)} />}
      </div>
    </AppCtx.Provider>
  );
}

/* ── Fixed top bar: brand, security status, account menu ── */
function TopBar() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const strong = user.has_mpin && user.biometric_enabled;
  return (
    <header className="fixed top-0 inset-x-0 z-50 h-16 bg-surface/90 backdrop-blur-md border-b border-line">
      <div className="max-w-6xl mx-auto h-full px-4 sm:px-6 flex items-center gap-4">
        <Link to="/dashboard" aria-label="Kredo home" className="shrink-0 rounded-xl"><Logo size="sm" /></Link>
        <DesktopNav />
        <div className="ml-auto flex items-center gap-1.5 sm:gap-2 shrink-0">
          <button type="button" onClick={() => navigate("/dashboard/settings#security")}
            className={`hidden sm:inline-flex items-center gap-1.5 h-9 px-3 rounded-full border text-xs font-semibold transition-colors
              ${strong ? "border-mint-600/30 bg-accent-soft text-accent" : "border-warning/40 bg-warning-soft text-warning-fg"}`}>
            {strong ? <ShieldCheck className="w-4 h-4" aria-hidden /> : <ShieldAlert className="w-4 h-4" aria-hidden />}
            {strong ? "MPIN + biometrics" : "MPIN only"}
          </button>
          <TopLink to="/dashboard/search" label="Search" icon={Search} />
          <span className="lg:hidden"><TopLink to="/dashboard/settings" label="Settings" icon={Settings} /></span>
          <BellLink />
          <AccountMenu />
        </div>
      </div>
      <span aria-hidden className="scroll-hairline" />
    </header>
  );
}

function TopLink({ to, label, icon: Icon }) {
  return (
    <NavLink to={to} aria-label={label}
      className={({ isActive }) => `w-10 h-10 rounded-full border flex items-center justify-center transition-colors
        ${isActive ? "border-mint-600/40 bg-accent-soft text-accent" : "border-line bg-surface text-muted hover:text-fg hover:border-line-strong"}`}>
      <Icon className="w-[18px] h-[18px]" aria-hidden />
    </NavLink>
  );
}

function BellLink() {
  const { unread } = useApp();
  return (
    <Link to="/dashboard/notifications" aria-label={unread ? `Notifications, ${unread} new` : "Notifications"}
      className="relative w-10 h-10 rounded-full border border-line bg-surface flex items-center justify-center text-muted hover:text-fg hover:border-line-strong">
      <Bell className="w-[18px] h-[18px]" aria-hidden />
      {unread > 0 && <span key={unread} aria-hidden className="badge-pop absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full bg-danger text-white text-xs font-bold flex items-center justify-center tabular">{unread > 9 ? "9+" : unread}</span>}
    </Link>
  );
}

/* ── Desktop: the main sections live in the top bar, so nothing floats over the page ── */
function DesktopNav() {
  const { pathname } = useLocation();
  const { paying, openPay } = useApp();
  return (
    <nav aria-label="Main" className="hidden lg:flex items-center gap-1 ml-6">
      {NAV.map((n) => {
        const active = isActiveTab(n, pathname);
        const cls = `relative inline-flex items-center gap-2 h-10 px-3.5 rounded-full text-sm font-semibold transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mint-500/50
          ${active ? "text-fg" : "text-muted hover:text-fg"}`;
        const inner = (
          <>
            {active && <motion.span layoutId="top-pill" aria-hidden className="absolute inset-0 rounded-full bg-surface-2 border border-line" transition={{ type: "spring", stiffness: 520, damping: 48 }} />}
            <n.icon className={`relative w-4 h-4 ${active ? "text-accent" : ""}`} aria-hidden />
            <span className="relative">{n.label}</span>
          </>
        );
        if (n.pay) {
          return (
            <button key="pay" type="button" onClick={openPay} aria-haspopup="dialog" aria-expanded={paying} aria-current={active ? "page" : undefined}
              className="ml-1 mr-1 inline-flex items-center gap-2 h-10 px-4 rounded-full bg-mint-600 text-on-primary text-sm font-bold hover:bg-mint-700 transition-colors duration-200 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-mint-500/30">
              <n.icon className="w-4 h-4" strokeWidth={2.4} aria-hidden />Pay
            </button>
          );
        }
        return <Link key={n.to} to={n.to} aria-current={active ? "page" : undefined} className={cls}>{inner}</Link>;
      })}
    </nav>
  );
}

/* ── Phones and tablets: a fixed bottom bar with the raised Pay button ── */
function BottomBar() {
  const { pathname } = useLocation();
  const { paying, openPay } = useApp();
  const item = "group flex flex-col items-center justify-end gap-1 pb-2.5 h-full w-full min-h-[44px] text-xs font-semibold transition-colors focus-visible:outline-none";
  return (
    <>
      <nav aria-label="Main" className="lg:hidden fixed z-50 bottom-0 inset-x-0 sm:bottom-5 sm:inset-x-auto sm:left-1/2 sm:-translate-x-1/2
        pb-[env(safe-area-inset-bottom)] sm:pb-0">
        <ul className="grid grid-cols-5 items-end h-[68px] sm:w-[520px] px-1 sm:px-2 bg-surface/95 backdrop-blur-md
          border-t sm:border border-line sm:rounded-[26px] shadow-[0_-8px_24px_-16px_rgb(10_15_13/0.25)] sm:shadow-[var(--shadow-pop)]">
          {NAV.map((n) => {
            const active = isActiveTab(n, pathname);
            if (n.pay) {
              return (
                <li key="pay" className="relative h-full flex justify-center">
                  <button type="button" onClick={openPay} aria-haspopup="dialog" aria-expanded={paying}
                    aria-current={active ? "page" : undefined} className={`${item} ${active ? "text-accent" : "text-muted hover:text-fg"}`}>
                    {/* Raised above the bar; the label stays on the same line as the others. */}
                    <span className="absolute -top-5 left-1/2 -translate-x-1/2 w-14 h-14 rounded-full bg-mint-600 text-on-primary flex items-center justify-center
                      shadow-[0_10px_24px_-10px_rgb(0_145_112/0.7)] ring-4 ring-surface transition-[translate,box-shadow] duration-200
                      group-hover:-translate-y-px group-active:scale-[0.98] group-focus-visible:ring-mint-500/50" aria-hidden>
                      <n.icon className="w-6 h-6" strokeWidth={2.4} />
                    </span>
                    <span className="leading-none">{n.label}</span>
                  </button>
                </li>
              );
            }
            return (
              <li key={n.to} className="relative h-full flex justify-center">
                {/* Plain Link: NavLink would also mark Home current on every /dashboard/* page. */}
                <Link to={n.to} aria-current={active ? "page" : undefined} className={`${item} ${active ? "text-accent" : "text-muted hover:text-fg"}`}>
                  <span className={`relative flex items-center justify-center w-12 h-8 rounded-2xl transition-colors
                      group-focus-visible:ring-2 group-focus-visible:ring-mint-500/50 ${active ? "text-accent" : ""}`}>
                      {active && (
                        <motion.span layoutId="tab-pill" aria-hidden className="absolute inset-0 rounded-2xl bg-accent-soft"
                          transition={{ type: "spring", stiffness: 500, damping: 46 }} />
                      )}
                      <n.icon className="relative w-[20px] h-[20px]" strokeWidth={active ? 2.4 : 2} aria-hidden />
                    </span>
                  <span className="leading-none">{n.label}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </>
  );
}

/** The centre Pay button's sheet: every way to pay, each opening its existing flow. */
function PaySheet({ onClose }) {
  const navigate = useNavigate();
  return (
    <ModalShell title="Pay" subtitle="Choose how you want to pay" onClose={onClose}>
      <ul className="space-y-2">
        {PAY_OPTIONS.map((o) => (
          <li key={o.to}>
            <button type="button" onClick={() => { onClose(); navigate(o.to); }}
              className="w-full flex items-center gap-3 p-3 min-h-[56px] rounded-2xl border border-line bg-surface text-left transition-[border-color,background-color,translate] duration-200
                hover:border-mint-600/40 hover:bg-accent-soft/40 hover:-translate-y-px focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-mint-500/50">
              <span className="w-11 h-11 rounded-xl bg-accent-soft text-accent flex items-center justify-center shrink-0" aria-hidden><o.icon className="w-5 h-5" /></span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-fg">{o.label}</span>
                <span className="block text-xs text-muted">{o.text}</span>
              </span>
              <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
    </ModalShell>
  );
}

function AccountMenu() {
  const { user, logout } = useAuth();
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const onKey = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", onDoc); document.removeEventListener("keydown", onKey); };
  }, [open]);

  const initials = (user.full_name || "?").split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  return (
    <div className="relative" ref={ref}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open}
        className="flex items-center gap-1.5 h-10 pl-1 pr-1 xs:pr-2 rounded-full border border-line bg-surface hover:border-line-strong">
        <span className="w-8 h-8 rounded-full bg-mint-600 text-on-primary text-xs font-bold flex items-center justify-center">{initials}</span>
        <ChevronDown className="hidden xs:block w-4 h-4 text-muted" aria-hidden />
        <span className="sr-only">Account menu</span>
      </button>
      <AnimatePresence>
        {open && (
          <motion.div role="menu" initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.98 }} transition={{ duration: 0.14 }}
            className="absolute right-0 mt-2 w-72 rounded-2xl border border-line bg-surface shadow-[var(--shadow-pop)] p-2 origin-top-right">
            <div className="px-3 py-2.5">
              <p className="font-semibold text-fg truncate">{user.full_name}</p>
              <p className="text-sm text-muted tabular">{user.mobile_number}</p>
              {user.email && <p className="text-sm text-muted truncate">{user.email}</p>}
            </div>
            <div className="h-px bg-line my-1" />
            <MenuItem icon={UserRound} onClick={() => { setOpen(false); navigate("/dashboard/settings"); }}>Settings</MenuItem>
            {[[History, "History", "history"], [Gift, "Rewards & offers", "rewards"], [BarChart3, "Insights", "insights"], [Landmark, "Loans & EMIs", "loans"]].map(([icon, label, path]) => (
              <MenuItem key={path} icon={icon} onClick={() => { setOpen(false); navigate(`/dashboard/${path}`); }}>{label}</MenuItem>
            ))}
            <MenuItem icon={LifeBuoy} onClick={() => { setOpen(false); navigate("/dashboard/help"); }}>Help & support</MenuItem>
            <div className="px-3 pt-2.5 pb-1 text-xs font-semibold text-muted">Theme</div>
            <div className="grid grid-cols-3 gap-1 px-2 pb-2" role="group" aria-label="Theme">
              {[["system", Monitor, "System"], ["light", Sun, "Light"], ["dark", Moon, "Dark"]].map(([k, Icon, l]) => (
                <button key={k} type="button" onClick={() => setTheme(k)} aria-pressed={theme === k}
                  className={`flex flex-col items-center gap-1 py-2 rounded-xl text-xs font-medium border transition-colors
                    ${theme === k ? "border-mint-600 bg-accent-soft text-accent" : "border-transparent text-muted hover:bg-surface-2"}`}>
                  <Icon className="w-4 h-4" aria-hidden />{l}
                </button>
              ))}
            </div>
            <div className="h-px bg-line my-1" />
            <MenuItem icon={LogOut} onClick={logout} danger>Sign out</MenuItem>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function MenuItem({ icon: Icon, children, onClick, danger }) {
  return (
    <button type="button" role="menuitem" onClick={onClick}
      className={`w-full flex items-center gap-2.5 px-3 h-10 rounded-xl text-sm font-medium hover:bg-surface-2 ${danger ? "text-danger-fg" : "text-fg"}`}>
      <Icon className="w-4 h-4" aria-hidden />{children}
    </button>
  );
}

/** Section heading shared by every page. `back` adds a link to the parent section. */
export function PageHeader({ title, text, action, back }) {
  return (
    <div className="mb-6">
      {back && (
        <Link to={back.to} className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg mb-3 -ml-1 px-1 py-0.5 rounded-lg">
          <ArrowLeft className="w-4 h-4" aria-hidden />{back.label}
        </Link>
      )}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="t-page">{title}</h1>
          {text && <p className="text-sm text-muted mt-1.5 max-w-2xl">{text}</p>}
        </div>
        {action}
      </div>
    </div>
  );
}
