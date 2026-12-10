import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { motion } from "motion/react";
import { ArrowDownRight, ArrowUpRight, ChevronLeft, ChevronRight, Minus, Search, X } from "lucide-react";
import { Banner, Button, Skeleton } from "../../components/ui";
import { useStaff } from "../StaffAuth";

/* ── data ───────────────────────────────────────────────────────────────── */

/** GET an admin API path. Re-fetches when the path changes; `reload()` refreshes; keeps the last data while loading. */
export function useAdmin(path) {
  const { api } = useStaff();
  const [state, setState] = useState({ loading: !!path, data: null, error: null });
  const seq = useRef(0);
  const load = useCallback(async () => {
    if (!path) return;
    const n = ++seq.current;
    setState((s) => ({ ...s, loading: true, error: null }));
    const r = await api(path);
    if (n !== seq.current) return;                  // a newer request won
    setState({ loading: false, data: r.ok ? r.data : null, error: r.ok ? null : r.message });
  }, [api, path]);
  useEffect(() => { load(); }, [load]);
  return { ...state, reload: load };
}

/** Filters kept in the URL (?status=…&q=…), so every view can be linked, refreshed and navigated back to. */
export function useFilters(defaults) {
  const [params, setParams] = useSearchParams();
  const values = Object.fromEntries(Object.entries(defaults).map(([k, d]) => [k, params.get(k) ?? d]));
  const set = useCallback((patch, { keepPage = false } = {}) => {
    setParams((p) => {
      const next = new URLSearchParams(p);
      Object.entries(patch).forEach(([k, v]) => {
        if (v === "" || v === null || v === undefined || v === defaults[k]) next.delete(k); else next.set(k, String(v));
      });
      if (!keepPage && !("page" in patch)) next.delete("page");
      return next;
    }, { replace: true });
  }, [setParams]);   // eslint-disable-line react-hooks/exhaustive-deps
  const query = (extra = {}) => new URLSearchParams(Object.entries({ ...values, ...extra }).filter(([, v]) => v !== "" && v !== null && v !== undefined)).toString();
  return [values, set, query];
}

/** Same API as useFilters, kept in component state (for tables embedded in another page). */
export function useLocalFilters(defaults) {
  const [values, setValues] = useState(defaults);
  const set = useCallback((patch) => {
    setValues((v) => ({ ...v, ...Object.fromEntries(Object.entries(patch).map(([k, x]) => [k, x ?? ""])), ...("page" in patch ? {} : { page: "1" }) }));
  }, []);
  const query = (extra = {}) => new URLSearchParams(Object.entries({ ...values, ...extra }).filter(([, v]) => v !== "" && v !== null && v !== undefined)).toString();
  return [values, set, query];
}

/* ── layout pieces ──────────────────────────────────────────────────────── */

export function PageTitle({ title, text, actions, eyebrow }) {
  return (
    <div className="flex flex-col lg:flex-row lg:items-end lg:justify-between gap-4 mb-6">
      <div className="min-w-0">
        {eyebrow && <p className="text-xs font-semibold uppercase tracking-[0.18em] text-gold-fg mb-1.5">{eyebrow}</p>}
        <h1 className="text-2xl sm:text-[28px] font-extrabold tracking-tight text-fg">{title}</h1>
        {text && <p className="text-sm text-muted mt-1 max-w-2xl">{text}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Panel({ title, subtitle, actions, children, className = "", bodyClass = "p-5", as: Tag = "section" }) {
  return (
    <Tag className={`rounded-[22px] border border-line bg-surface/90 backdrop-blur shadow-[var(--shadow-card)] overflow-hidden ${className}`}>
      {(title || actions) && (
        <div className="px-5 pt-4 pb-3 flex flex-wrap items-start justify-between gap-3 border-b border-line/70">
          <div className="min-w-0">
            {title && <h2 className="text-[15px] font-bold text-fg">{title}</h2>}
            {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
          </div>
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </div>
      )}
      <div className={bodyClass}>{children}</div>
    </Tag>
  );
}

/** Change vs the previous period. `points` = percentage points (for rates). */
export function Delta({ value, points, invert = false }) {
  if (value === null || value === undefined) return <span className="text-xs text-subtle whitespace-nowrap">No earlier data</span>;
  const up = value > 0, flat = value === 0;
  const good = flat ? null : invert ? !up : up;
  const Icon = flat ? Minus : up ? ArrowUpRight : ArrowDownRight;
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-semibold tabular ${good === null ? "text-muted" : good ? "text-success-fg" : "text-danger-fg"}`}>
      <Icon className="w-3.5 h-3.5" aria-hidden />{Math.abs(value)}{points ? " pts" : "%"}
      <span className="sr-only">{up ? "up" : flat ? "unchanged" : "down"} vs the previous period</span>
    </span>
  );
}

export function Kpi({ label, value, delta, points, hint, icon: Icon, tone = "mint", loading }) {
  const ring = { mint: "from-mint-500/20 text-mint-300", gold: "from-gold-300/20 text-gold-150", red: "from-danger/20 text-danger-fg", blue: "from-navy-700/40 text-neutral-200" }[tone];
  return (
    <motion.div initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
      className="relative rounded-[22px] border border-line bg-surface p-5 shadow-[var(--shadow-card)] overflow-hidden">
      <div aria-hidden className="absolute -top-16 -right-16 w-40 h-40 rounded-full bg-mint-500/[0.04] blur-2xl" />
      <div className="flex items-start justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted">{label}</p>
        {Icon && <span className={`w-9 h-9 rounded-xl bg-gradient-to-br ${ring} to-transparent border border-line flex items-center justify-center`}><Icon className="w-4 h-4" aria-hidden /></span>}
      </div>
      {loading ? <Skeleton className="h-8 w-32 mt-3" /> : <p className="mt-2 text-[26px] leading-tight font-extrabold tabular text-fg">{value}</p>}
      <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 min-h-5">
        {delta !== undefined && !loading && <Delta value={delta} points={points} />}
        {hint && <span className="text-xs text-muted">{hint}</span>}
      </div>
    </motion.div>
  );
}

/** Pill tabs with counts. */
export function Tabs({ tabs, value, onChange, label, id, wrap = false }) {
  return (
    <div role="tablist" aria-label={label} className={`${wrap ? "flex flex-wrap" : "inline-flex shrink-0 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"} p-1 rounded-2xl bg-surface-2/80 border border-line max-w-full`}>
      {tabs.map((t) => {
        const active = t.key === value;
        return (
          <button key={t.key} role="tab" type="button" aria-selected={active} onClick={() => onChange(t.key)}
            className={`relative h-9 px-3.5 rounded-xl text-sm font-semibold whitespace-nowrap transition-colors ${active ? "text-fg" : "text-muted hover:text-fg"}`}>
            {active && <motion.span layoutId={`admtab-${id}`} aria-hidden className="absolute inset-0 rounded-xl bg-surface border border-line-strong shadow-sm"
              transition={{ type: "spring", stiffness: 500, damping: 38 }} />}
            <span className="relative inline-flex items-center gap-1.5">{t.label}
              {t.count !== undefined && t.count !== null && <span className={`text-[11px] tabular px-1.5 rounded-md ${active ? "bg-accent-soft text-accent" : "bg-surface text-muted"}`}>{t.count}</span>}
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** Search that applies on Enter (or after a short pause) and can be cleared. */
export function SearchBox({ value, onChange, placeholder, label = "Search", className = "" }) {
  const [v, setV] = useState(value || "");
  useEffect(() => { setV(value || ""); }, [value]);
  useEffect(() => {
    if ((v || "") === (value || "")) return undefined;
    const t = setTimeout(() => onChange(v.trim()), 450);
    return () => clearTimeout(t);
  }, [v]);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <form role="search" onSubmit={(e) => { e.preventDefault(); onChange(v.trim()); }} className={`relative ${className}`}>
      <label className="sr-only" htmlFor={`s-${label}`}>{label}</label>
      <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-subtle" aria-hidden />
      <input id={`s-${label}`} type="search" value={v} onChange={(e) => setV(e.target.value)} placeholder={placeholder}
        className="w-full h-10 pl-10 pr-9 rounded-xl border border-line-strong bg-surface text-fg placeholder:text-subtle text-sm focus:outline-none focus:border-mint-600 focus:ring-4 focus:ring-mint-500/15" />
      {v && (
        <button type="button" aria-label="Clear search" onClick={() => { setV(""); onChange(""); }}
          className="absolute right-2 top-1/2 -translate-y-1/2 w-7 h-7 rounded-lg flex items-center justify-center text-muted hover:text-fg hover:bg-surface-2">
          <X className="w-3.5 h-3.5" />
        </button>
      )}
    </form>
  );
}

export function Select({ label, value, onChange, options, className = "" }) {
  return (
    <label className={`inline-flex items-center gap-2 text-sm ${className}`}>
      <span className="text-muted whitespace-nowrap">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}
        className="h-10 pl-3 pr-8 rounded-xl border border-line-strong bg-surface text-fg text-sm focus:outline-none focus:border-mint-600 max-w-[220px]">
        {options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
      </select>
    </label>
  );
}

const iso = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };

/** From / to dates with quick presets. Dates are India calendar days on the server. */
export function DateRange({ from, to, onChange }) {
  const presets = [["Today", 0], ["7 days", 6], ["30 days", 29], ["90 days", 89]];
  const active = presets.find(([, n]) => from === daysAgo(n) && (!to || to === iso(new Date())));
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="inline-flex rounded-xl border border-line-strong overflow-hidden" role="group" aria-label="Date presets">
        {presets.map(([l, n]) => (
          <button key={l} type="button" onClick={() => onChange({ from: daysAgo(n), to: "" })}
            className={`h-10 px-3 text-xs font-semibold border-r border-line last:border-r-0 ${active?.[0] === l ? "bg-accent-soft text-accent" : "text-muted hover:text-fg hover:bg-surface-2"}`}>{l}</button>
        ))}
        <button type="button" onClick={() => onChange({ from: "", to: "" })}
          className={`h-10 px-3 text-xs font-semibold ${!from && !to ? "bg-accent-soft text-accent" : "text-muted hover:text-fg hover:bg-surface-2"}`}>All time</button>
      </div>
      <label className="inline-flex items-center gap-1.5 text-xs text-muted">From
        <input type="date" value={from} max={to || undefined} onChange={(e) => onChange({ from: e.target.value, to })}
          className="h-10 px-2.5 rounded-xl border border-line-strong bg-surface text-fg text-sm [color-scheme:dark]" />
      </label>
      <label className="inline-flex items-center gap-1.5 text-xs text-muted">To
        <input type="date" value={to} min={from || undefined} onChange={(e) => onChange({ from, to: e.target.value })}
          className="h-10 px-2.5 rounded-xl border border-line-strong bg-surface text-fg text-sm [color-scheme:dark]" />
      </label>
    </div>
  );
}

export function Pager({ page, pages, total, noun, onPage }) {
  const p = Number(page) || 1;
  return (
    <div className="px-5 py-3 border-t border-line flex items-center justify-between gap-3 text-sm text-muted">
      <span className="tabular">{total} {noun}{total === 1 ? "" : "s"}</span>
      <span className="flex items-center gap-1">
        <button type="button" aria-label="Previous page" disabled={p <= 1} onClick={() => onPage(p - 1)}
          className="w-9 h-9 rounded-xl flex items-center justify-center hover:bg-surface-2 disabled:opacity-30"><ChevronLeft className="w-4 h-4" /></button>
        <span className="tabular px-1">Page {p} of {Math.max(pages || 0, 1)}</span>
        <button type="button" aria-label="Next page" disabled={p >= (pages || 0)} onClick={() => onPage(p + 1)}
          className="w-9 h-9 rounded-xl flex items-center justify-center hover:bg-surface-2 disabled:opacity-30"><ChevronRight className="w-4 h-4" /></button>
      </span>
    </div>
  );
}

export const TXN_STATUS = {
  SUCCESS: { label: "Successful", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
  FAILED: { label: "Failed", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" },
  PENDING: { label: "Pending", dot: "bg-[#F59E0B]", cls: "text-warning-fg bg-warning-soft border-warning/30" },
  CANCELLED: { label: "Cancelled", dot: "bg-neutral-500", cls: "text-muted bg-surface-2 border-line-strong" },
  HANDED_OFF: { label: "Sent to UPI app", dot: "bg-neutral-300", cls: "text-muted bg-surface-2 border-line-strong" },
};

/** A bill payment's refund, in words. */
export const REFUND_LABEL = { REQUESTED: "Refund on its way", PARTIAL: "Partly refunded", REFUNDED: "Refunded", FAILED: "Refund failed" };

export function Pill({ status, map = TXN_STATUS, children }) {
  const s = map[status] || { label: status, dot: "bg-neutral-400", cls: "text-muted bg-surface-2 border-line-strong" };
  return (
    <span className={`inline-flex items-center gap-1.5 h-6 px-2.5 rounded-full border text-[11.5px] font-semibold whitespace-nowrap ${s.cls}`}>
      <span aria-hidden className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />{children || s.label}
    </span>
  );
}

export function ErrorState({ error, onRetry }) {
  return <Banner tone="error" action={onRetry && <Button size="sm" variant="secondary" onClick={onRetry}>Retry</Button>}>{error}</Banner>;
}

export function Empty({ icon: Icon, title, text, action }) {
  return (
    <div className="py-14 px-6 text-center">
      {Icon && <span className="mx-auto mb-3 w-12 h-12 rounded-2xl bg-surface-2 border border-line flex items-center justify-center text-muted"><Icon className="w-5 h-5" aria-hidden /></span>}
      <p className="font-semibold text-fg">{title}</p>
      {text && <p className="text-sm text-muted mt-1 max-w-sm mx-auto">{text}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function TableSkeleton({ rows = 6 }) {
  return <div className="p-5 space-y-2.5">{Array.from({ length: rows }, (_, i) => <Skeleton key={i} className="h-12" />)}</div>;
}

/** Key/value row for detail panes. */
export function KV({ k, v, mono }) {
  return (
    <div className="flex items-start justify-between gap-4 py-2.5 border-b border-line/70 last:border-0 text-sm">
      <span className="text-muted shrink-0">{k}</span>
      <span className={`text-fg font-medium text-right break-all ${mono ? "font-mono text-xs" : ""}`}>{v ?? "—"}</span>
    </div>
  );
}

export function Avatar({ name, email, size = "md" }) {
  const initials = String(name || email || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  const s = size === "lg" ? "w-14 h-14 text-lg" : size === "sm" ? "w-8 h-8 text-[11px]" : "w-10 h-10 text-sm";
  return <span aria-hidden className={`${s} shrink-0 rounded-2xl bg-gradient-to-br from-mint-700 to-ink-green border border-mint-600/30 text-mint-100 font-bold flex items-center justify-center`}>{initials}</span>;
}

/** Download rows as a CSV file (values are quoted; formulas are neutralised). */
export function downloadCsv(filename, columns, rows) {
  const cell = (v) => {
    let s = v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
    if (/^[=+\-@]/.test(s)) s = `'${s}`;
    return `"${s.replace(/"/g, '""')}"`;
  };
  const csv = [columns.map(([, h]) => cell(h)).join(","), ...rows.map((r) => columns.map(([k]) => cell(typeof k === "function" ? k(r) : r[k])).join(","))].join("\r\n");
  const url = URL.createObjectURL(new Blob([`﻿${csv}`], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url; a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
