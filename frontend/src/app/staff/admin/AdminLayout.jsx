import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { AnimatePresence, motion } from "motion/react";
import {
  Activity, ArrowRight, BellRing, CreditCard, Gauge, Gift, Headset, LayoutDashboard, LifeBuoy, LogOut, Megaphone, Menu, PanelLeftClose, PanelLeftOpen, Percent, Plug, ScrollText, Search, Settings,
  ShieldAlert, ShieldCheck, Store, Timer, TrendingUp, Undo2, UserSearch, Users, UsersRound, Wallet, X,
} from "lucide-react";
import { Logo, LogoLoader, LogoMark } from "../../components/Logo";
import { RouteProgress } from "../../motion/RouteProgress";
import { useStaff } from "../StaffAuth";
import { AvailabilityToggle, NotificationBell } from "../desk/DeskChrome";
import { DeskProvider, LEVEL, useDesk, useDeskSession } from "../desk/deskKit";
import { Avatar, useAdmin } from "./kit";

/* Navigation: sections of items; `badge` names a key in the layout's badges. */
const ADMIN_NAV = [
  { title: "Console", items: [
    { to: "/admin", end: true, label: "Overview", icon: LayoutDashboard },
    { to: "/admin/customers", label: "Customers", icon: Users },
    { to: "/admin/payments", label: "Payments", icon: CreditCard, badge: "stuck" },
  ] },
  { title: "Support desk", items: [
    { to: "/admin/desk", label: "Desk dashboard", icon: Gauge },
    { to: "/admin/tickets", label: "Tickets", icon: Headset, badge: "unassigned" },
    { to: "/admin/escalations", label: "Escalations", icon: ShieldAlert, badge: "escalations" },
    { to: "/admin/assist", label: "Customer assist", icon: UserSearch },
    { to: "/admin/issues", label: "Payment issues", icon: Wallet },
    { to: "/admin/team", label: "Team & workload", icon: UsersRound },
    { to: "/admin/sla", label: "SLA rules", icon: Timer },
    { to: "/admin/notifications", label: "Notifications", icon: BellRing, badge: "unread" },
    { to: "/admin/desk-activity", label: "Desk activity", icon: Activity },
  ] },
  { title: "Money", items: [
    { to: "/admin/revenue", label: "Revenue", icon: TrendingUp },
    { to: "/admin/fees", label: "Fees", icon: Percent },
    { to: "/admin/operations", label: "Refunds & checks", icon: Undo2 },
    { to: "/admin/growth", label: "Offers & rewards", icon: Gift },
    { to: "/admin/notices", label: "Notices", icon: Megaphone },
    { to: "/admin/catalogue", label: "Bill types", icon: Store },
    { to: "/admin/integrations", label: "Integrations", icon: Plug },
  ] },
  { title: "Governance", items: [
    { to: "/admin/audit", label: "Audit logs", icon: ScrollText },
    { to: "/admin/settings", label: "Settings", icon: Settings },
  ] },
];

const SUPPORT_NAV = [
  { title: "Support desk", items: [
    { to: "/support", end: true, label: "Dashboard", icon: Gauge },
    { to: "/support/tickets", label: "Tickets", icon: Headset, badge: "mine" },
    { to: "/support/escalations", label: "Escalations", icon: ShieldAlert, badge: "escalations" },
    { to: "/support/customers", label: "Customers", icon: UserSearch },
    { to: "/support/payments", label: "Payment issues", icon: Wallet },
    { to: "/support/notifications", label: "Notifications", icon: BellRing, badge: "unread" },
    { to: "/support/activity", label: "Activity", icon: Activity },
    { to: "/support/sla", label: "SLA rules", icon: Timer },
  ] },
];

const BADGE_TONE = { stuck: "bg-warning/20 text-warning-fg", unassigned: "bg-warning/20 text-warning-fg", mine: "bg-mint-500/20 text-mint-200",
  escalations: "bg-[#C084FC]/20 text-[#D8B4FE]", unread: "bg-danger/20 text-danger-fg" };
const BADGE_SR = { stuck: "stuck payments", unassigned: "unassigned tickets", mine: "active tickets assigned to you",
  escalations: "open escalations", unread: "unread notifications" };

function NavItems({ nav, badges, onNavigate, id, mini }) {
  return (
    <nav aria-label="Main" className="space-y-5">
      {nav.map((sec) => (
        <div key={sec.title}>
          {mini ? <span aria-hidden className="block h-px mx-2 mb-3 bg-line" /> : <p className="px-3 pb-2 text-[10.5px] font-bold uppercase tracking-[0.18em] text-subtle whitespace-nowrap">{sec.title}</p>}
          <div className="space-y-0.5">
            {sec.items.map(({ to, end, label, icon: Icon, badge }) => (
              <NavLink key={to} to={to} end={end} onClick={onNavigate} title={mini ? label : undefined} aria-label={mini ? label : undefined}
                className={({ isActive }) => `group relative flex items-center gap-3 h-10 ${mini ? "justify-center px-0" : "px-3"} rounded-xl text-sm font-semibold transition-colors ${isActive ? "text-fg" : "text-muted hover:text-fg hover:bg-surface-2/60"}`}>
                {({ isActive }) => (
                  <>
                    {isActive && <motion.span layoutId={`nav-${id}`} aria-hidden className="absolute inset-0 rounded-xl bg-gradient-to-r from-mint-500/15 to-transparent border border-mint-600/25"
                      transition={{ type: "spring", stiffness: 450, damping: 36 }} />}
                    {isActive && <span aria-hidden className="absolute left-0 top-2.5 bottom-2.5 w-[3px] rounded-full bg-mint-400" />}
                    <Icon className={`relative w-[18px] h-[18px] shrink-0 ${isActive ? "text-mint-300" : ""}`} aria-hidden />
                    {!mini && <span className="relative flex-1 truncate">{label}</span>}
                    {mini && badge && badges[badge] > 0 && <span aria-hidden className="absolute top-1.5 right-2.5 w-2 h-2 rounded-full bg-warning" />}
                    {!mini && badge && badges[badge] > 0 && (
                      <span key={badges[badge]} className={`badge-pop relative min-w-6 h-6 px-1.5 rounded-lg text-[11px] font-bold tabular flex items-center justify-center ${BADGE_TONE[badge]}`}>
                        {badges[badge] > 99 ? "99+" : badges[badge]}<span className="sr-only"> {BADGE_SR[badge]}</span>
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        </div>
      ))}
    </nav>
  );
}

function GlobalSearch({ targets, id }) {
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const go = (to) => { navigate(to); setQ(""); setOpen(false); };
  const looksLikeTxn = /^(bp|ct|kr-)?[a-z0-9-]{8,}$/i.test(q.trim()) && /\d/.test(q);
  const looksLikeTicket = /^KR-[A-Z0-9]{6}$/i.test(q.trim());
  const pick = () => (looksLikeTicket ? targets.find((t) => t.kind === "ticket") : looksLikeTxn ? targets.find((t) => t.kind === "txn") : null) || targets[0];
  return (
    <div className="relative w-full max-w-md">
      <form role="search" onSubmit={(e) => { e.preventDefault(); if (q.trim()) go(`${pick().base}${encodeURIComponent(q.trim())}`); }}>
        <label htmlFor={`gs-${id}`} className="sr-only">Search</label>
        <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-subtle" aria-hidden />
        <input id={`gs-${id}`} value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 150)} placeholder="Search customers, tickets, transactions…" autoComplete="off"
          className="w-full h-10 pl-10 pr-3 rounded-xl border border-line bg-surface-2/60 text-sm text-fg placeholder:text-subtle focus:outline-none focus:border-mint-600 focus:ring-4 focus:ring-mint-500/15" />
      </form>
      {open && q.trim() && (
        <div className="pill-in absolute left-0 right-0 top-12 z-40 rounded-2xl border border-line-strong bg-surface shadow-[var(--shadow-pop)] p-1.5">
          {targets.map(({ label, base, icon: Icon }) => (
            <button key={label} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => go(`${base}${encodeURIComponent(q.trim())}`)}
              className="w-full flex items-center gap-3 px-3 h-10 rounded-xl text-sm text-left text-fg hover:bg-surface-2">
              <Icon className="w-4 h-4 text-muted shrink-0" aria-hidden /><span className="flex-1 truncate">Search {label.toLowerCase()} for “{q.trim()}”</span><ArrowRight className="w-3.5 h-3.5 text-subtle shrink-0" aria-hidden />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Sidebar({ nav, badges, user, logout, onNavigate, tag, roleLabel, id, mini }) {
  return (
    <div className="h-full flex flex-col">
      <div className={`h-16 shrink-0 flex items-center gap-2.5 border-b border-line/70 ${mini ? "justify-center" : "px-5"}`}>
        {mini ? <LogoMark className="w-8 h-8" /> : <Logo inverse size="sm" />}
        <span className={`ml-auto ${mini ? "hidden" : "inline-flex"} items-center gap-1 rounded-full border border-gold-300/30 bg-gold-300/10 px-2 py-0.5 text-[10.5px] font-bold uppercase tracking-wider text-gold-150`}>
          {tag.icon}{tag.label}
        </span>
      </div>
      <div className={`flex-1 overflow-y-auto overflow-x-hidden p-3 pt-4 ${mini ? "[scrollbar-width:none]" : "[scrollbar-width:thin] [scrollbar-color:var(--le-line-strong,#2a3a35)_transparent]"}`}>
        <NavItems nav={nav} badges={badges} onNavigate={onNavigate} id={id} mini={mini} />
      </div>
      <div className="p-3 border-t border-line/70">
        <div className={`flex items-center rounded-2xl border border-line bg-surface-2/50 ${mini ? "flex-col gap-1.5 p-1.5" : "gap-3 p-3"}`}>
          <Avatar name={user.full_name} email={user.email} size="sm" />
          <span className={`min-w-0 flex-1 ${mini ? "sr-only" : ""}`}>
            <span className="block text-sm font-semibold text-fg truncate">{user.full_name}</span>
            <span className="block text-[11px] text-muted truncate">{roleLabel || user.email}</span>
          </span>
          <button type="button" onClick={logout} aria-label="Sign out" title="Sign out"
            className="w-9 h-9 rounded-xl flex items-center justify-center text-muted hover:text-fg hover:bg-surface-2"><LogOut className="w-4 h-4" /></button>
        </div>
      </div>
    </div>
  );
}

/** Dark console chrome shared by the Admin console and the Support desk. */
function ConsoleShell({ nav, badges, tag, title, home, searchTargets, extras, roleLabel }) {
  const { user, logout } = useStaff();
  const [drawer, setDrawer] = useState(false);
  const [mini, setMini] = useState(() => { try { return localStorage.getItem("kredo_console_mini") === "1"; } catch { return false; } });
  const toggleMini = () => setMini((m) => { try { localStorage.setItem("kredo_console_mini", m ? "0" : "1"); } catch { /* storage blocked */ } return !m; });
  const loc = useLocation();
  useEffect(() => { setDrawer(false); }, [loc.pathname]);
  useEffect(() => {
    const prev = document.title;
    document.title = title;
    return () => { document.title = prev; };
  }, [title]);
  return (
    <div className="admin-theme admin-glow min-h-dvh" style={{ "--side": mini ? "76px" : "260px" }}>
      <RouteProgress />
      <a href="#console-main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[70] focus:px-3 focus:py-2 focus:rounded-lg focus:bg-surface">Skip to content</a>
      <aside className="hidden lg:block fixed inset-y-0 left-0 w-[var(--side)] overflow-hidden transition-[width] duration-300 ease-out-soft border-r border-line/70 bg-surface/70 backdrop-blur-xl z-30">
        <Sidebar nav={nav} badges={badges} user={user} logout={logout} tag={tag} roleLabel={roleLabel} id="side" mini={mini} />
      </aside>
      <AnimatePresence>
        {drawer && (
          <>
            <motion.div key="scrim" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setDrawer(false)}
              className="lg:hidden fixed inset-0 z-40 bg-black/60 backdrop-blur-sm" />
            <motion.aside key="drawer" initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }} transition={{ type: "spring", stiffness: 380, damping: 38 }}
              className="lg:hidden fixed inset-y-0 left-0 z-50 w-[270px] bg-surface border-r border-line" aria-label="Menu">
              <button type="button" aria-label="Close menu" onClick={() => setDrawer(false)}
                className="absolute right-3 top-3.5 w-9 h-9 rounded-xl flex items-center justify-center text-muted hover:text-fg hover:bg-surface-2 z-10"><X className="w-5 h-5" /></button>
              <Sidebar nav={nav} badges={badges} user={user} logout={logout} tag={tag} roleLabel={roleLabel} id="drawer" onNavigate={() => setDrawer(false)} />
            </motion.aside>
          </>
        )}
      </AnimatePresence>
      <div className="lg:pl-[var(--side)] transition-[padding] duration-300 ease-out-soft">
        <header className="sticky top-0 z-20 h-16 border-b border-line/70 bg-page/75 backdrop-blur-xl">
          <div className="h-full max-w-[1400px] mx-auto px-4 sm:px-6 lg:px-8 flex items-center gap-2 sm:gap-3">
            <button type="button" aria-label="Open menu" onClick={() => setDrawer(true)}
              className="lg:hidden w-10 h-10 -ml-1 shrink-0 rounded-xl flex items-center justify-center text-fg hover:bg-surface-2"><Menu className="w-5 h-5" /></button>
            <button type="button" onClick={toggleMini} aria-expanded={!mini} aria-label={mini ? "Expand the menu" : "Collapse the menu"} title={mini ? "Expand the menu" : "Collapse the menu"}
              className="hidden lg:flex w-10 h-10 -ml-2 shrink-0 rounded-xl items-center justify-center text-muted hover:text-fg hover:bg-surface-2">
              {mini ? <PanelLeftOpen className="w-[18px] h-[18px]" /> : <PanelLeftClose className="w-[18px] h-[18px]" />}</button>
            <Link to={home} className="hidden sm:block lg:hidden shrink-0" aria-label="Home"><LogoMark className="w-8 h-8" /></Link>
            <div className="flex-1 min-w-0 flex justify-center lg:justify-start"><GlobalSearch targets={searchTargets} id={tag.label} /></div>
            <span className="hidden xl:inline-flex items-center gap-2 text-xs text-muted">
              <span className="relative flex w-2 h-2"><span className="absolute inset-0 rounded-full bg-mint-500 animate-ping opacity-60" /><span className="relative w-2 h-2 rounded-full bg-mint-500" /></span>
              Live data
            </span>
            {extras}
          </div>
        </header>
        <main id="console-main" data-motion-root className="max-w-[1400px] mx-auto px-4 sm:px-6 lg:px-8 py-7">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

function useNavBadges(ready, extra = {}) {
  const loc = useLocation();
  const { bell } = useDeskSession();
  const tickets = useDesk(ready ? "/tickets?per_page=1" : null);
  const esc = useDesk(ready ? "/escalations?status=OPEN" : null);
  useEffect(() => { if (ready) { tickets.reload(); esc.reload(); } }, [loc.pathname]);   // eslint-disable-line react-hooks/exhaustive-deps
  return { unassigned: tickets.data?.unassigned || 0, mine: tickets.data?.mine || 0, escalations: esc.data?.total || 0, unread: bell?.unread || 0, ...extra };
}

function Guard({ children }) {
  const { status, meta } = useStaff();
  if (status === "loading") return <div className="admin-theme min-h-dvh flex items-center justify-center"><LogoLoader /></div>;
  if (status !== "ready") return <Navigate to={meta.login} replace />;
  return <DeskProvider>{children}</DeskProvider>;
}

function AdminChrome() {
  const issues = useAdmin("/admin/payments/overview");
  const loc = useLocation();
  useEffect(() => { issues.reload(); }, [loc.pathname]);   // eslint-disable-line react-hooks/exhaustive-deps
  const badges = useNavBadges(true, { stuck: issues.data?.issues?.stuck || 0 });
  return (
    <ConsoleShell nav={ADMIN_NAV} badges={badges} title="Kredo Admin" home="/admin"
      tag={{ label: "Admin", icon: <ShieldCheck className="w-3 h-3" aria-hidden /> }} extras={<NotificationBell />}
      searchTargets={[
        { label: "Customers", base: "/admin/customers?q=", icon: Users }, { label: "Transactions", base: "/admin/payments?q=", icon: CreditCard, kind: "txn" },
        { label: "Support tickets", base: "/admin/tickets?status=ALL&q=", icon: Headset, kind: "ticket" }, { label: "Audit logs", base: "/admin/audit?q=", icon: ScrollText },
      ]} />
  );
}

function SupportChrome() {
  const { me } = useDeskSession();
  const badges = useNavBadges(true);
  return (
    <ConsoleShell nav={SUPPORT_NAV} badges={badges} title="Kredo Support desk" home="/support" roleLabel={me ? LEVEL[me.level] : undefined}
      tag={{ label: me?.level === "SENIOR" ? "Senior" : "Support", icon: <LifeBuoy className="w-3 h-3" aria-hidden /> }}
      extras={<><AvailabilityToggle /><NotificationBell /></>}
      searchTargets={[
        { label: "Customers", base: "/support/customers?q=", icon: UserSearch }, { label: "Support tickets", base: "/support/tickets?status=ALL&q=", icon: Headset, kind: "ticket" },
        { label: "Payment issues", base: "/support/payments?type=FAILED&q=", icon: Wallet, kind: "txn" },
      ]} />
  );
}

/** Route guard + chrome for the admin console. */
export function AdminLayout() {
  return <Guard><AdminChrome /></Guard>;
}

/** Route guard + chrome for the support desk. */
export function SupportLayout() {
  return <Guard><SupportChrome /></Guard>;
}
