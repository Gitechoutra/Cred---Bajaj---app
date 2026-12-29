import { useCallback, useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Link } from "react-router";
import { ArrowLeftRight, ChevronDown, ChevronRight, Download, FileDown, FileSpreadsheet, FileText, Landmark, ReceiptText, ScanLine, Search, SlidersHorizontal } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDateTime, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, EmptyState, Skeleton, inputCls, useToast } from "../../components/ui";
import { Segmented } from "./Segmented";

const ICON = { BILL: ReceiptText, TRANSFER: ArrowLeftRight, UPI: ScanLine, LOAN: Landmark };
const EMPTY = { q: "", status: "", category: "", from: "", to: "", min: "", max: "" };
/** All · Spent (money that reached the payee) · Refunds. A Status filter, when chosen, takes over. */
const VIEWS = [
  { key: "all", label: "All", status: "" },
  { key: "spent", label: "Spent", status: "SUCCESSFUL" },
  { key: "refunds", label: "Refunds", status: "REFUND_INITIATED,PARTIALLY_REFUNDED,REFUNDED" },
];
const LAYOUTS = [{ key: "list", label: "List" }, { key: "groups", label: "By category" }];

/** Downloads a transaction's PDF receipt. `id` is the transactions API id (bill-… / transfer-…). */
export function ReceiptButton({ id, name, label = "Download receipt", size }) {
  const { download } = useAuth();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const get = async () => {
    setBusy(true);
    const r = await download(`/transactions/${id}/receipt`, `kredo-${name || id}.pdf`);
    setBusy(false);
    if (!r.ok) toast("error", r.message);
  };
  return <Button variant="secondary" size={size} className={size ? "" : "!h-11"} loading={busy} onClick={get}>{!busy && <FileDown className="w-4 h-4" aria-hidden />}{label}</Button>;
}

/** Every transaction with search, filters, Excel/CSV download and paging. `kind` limits it to one type, `cardId` to one card. */
export function Transactions({ kind = "", cardId = "", version = 0, emptyTitle = "No transactions yet", emptyText }) {
  const { api } = useAuth();
  const [f, setF] = useState(EMPTY);
  const [open, setOpen] = useState(false);
  const [data, setData] = useState(null);
  const [rows, setRows] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [view, setView] = useState("all");
  const [layout, setLayout] = useState("list");

  const status = f.status || VIEWS.find((v) => v.key === view).status;
  const query = new URLSearchParams(Object.entries({ kind, card_id: cardId, ...f, status, q: f.q.trim() }).filter(([, v]) => v)).toString();
  const load = useCallback(async (page, live = () => true) => {
    const r = await api(`/transactions?per_page=20&page=${page}${query ? `&${query}` : ""}`);
    if (!live()) return;
    if (!r.ok) { setError(r.message); return; }
    setError(""); setData(r.data);
    setRows((prev) => (page === 1 ? r.data.transactions : [...prev, ...r.data.transactions]));
  }, [api, query]);
  useEffect(() => {
    let live = true;
    const t = setTimeout(() => load(1, () => live), 250);
    return () => { live = false; clearTimeout(t); };
  }, [load, version]);

  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const active = Object.entries(f).filter(([k, v]) => v && k !== "q").length;
  const small = `${inputCls()} !h-10 text-sm`;

  return (
    <>
      <div className="flex flex-wrap gap-2 mb-4">
        <label className="relative flex-1 min-w-48">
          <span className="sr-only">Search transactions</span>
          <Search className="w-4 h-4 text-subtle absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden />
          <input type="search" className={`${small} pl-10`} placeholder="Search merchant, category or amount" value={f.q} onChange={set("q")} />
        </label>
        <Button variant="secondary" size="sm" className="!h-10" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          <SlidersHorizontal className="w-4 h-4" aria-hidden />Filters{active > 0 && ` (${active})`}</Button>
        <ExportMenu query={query} count={data?.total || 0} filtered={active > 0 || !!f.q || view !== "all" || !!kind || !!cardId} />
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <Segmented id={`txn-view-${cardId || kind || "all"}`} label="Show" tabs={VIEWS} value={view} onChange={(v) => { setView(v); setF((x) => ({ ...x, status: "" })); }} />
        <Segmented id={`txn-layout-${cardId || kind || "all"}`} label="Layout" tabs={LAYOUTS} value={layout} onChange={setLayout} />
      </div>
      {open && (
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-4 rounded-2xl border border-line bg-surface-2/60 p-3">
          <Filter label="Status"><select className={small} value={f.status} onChange={set("status")}>
            <option value="">Any</option>{data?.statuses.map((s) => <option key={s.code} value={s.code}>{s.label}</option>)}</select></Filter>
          <Filter label="Type"><select className={small} value={f.category} onChange={set("category")}>
            <option value="">Any</option>{data?.categories.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</select></Filter>
          <Filter label="From"><input type="date" className={small} value={f.from} max={f.to || undefined} onChange={set("from")} /></Filter>
          <Filter label="To"><input type="date" className={small} value={f.to} min={f.from || undefined} onChange={set("to")} /></Filter>
          <Filter label="Min ₹"><input inputMode="decimal" className={small} value={f.min} onChange={(e) => setF((x) => ({ ...x, min: e.target.value.replace(/[^\d.]/g, "") }))} /></Filter>
          <Filter label="Max ₹"><input inputMode="decimal" className={small} value={f.max} onChange={(e) => setF((x) => ({ ...x, max: e.target.value.replace(/[^\d.]/g, "") }))} /></Filter>
          {active > 0 && <Button variant="link" className="col-span-full justify-self-start" onClick={() => setF({ ...EMPTY, q: f.q })}>Clear filters</Button>}
        </div>
      )}
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={() => load(1)}>Retry</Button>}>{error}</Banner>
        : data === null ? <div className="space-y-2.5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>
        : rows.length === 0 ? (
          active || f.q || view !== "all" ? <EmptyState icon={Search} title="No transactions match" text="Try different words or clear the filters." />
            : <EmptyState icon={ReceiptText} title={emptyTitle} text={emptyText} />
        ) : (
          <>
            <p className="text-xs text-muted mb-1 tabular">{data.total} transaction{data.total === 1 ? "" : "s"}{Number(data.successful_total) > 0 && ` · ${fmtINR(data.successful_total)} successful`}</p>
            {layout === "groups" ? <Groups rows={rows} /> : <ul className="divide-y divide-line">{rows.map((t) => <Item key={t.id} t={t} />)}</ul>}
            {data.page < data.pages && (
              <div className="flex justify-center mt-4"><Button variant="secondary" size="sm" loading={busy === "more"}
                onClick={async () => { setBusy("more"); await load(data.page + 1); setBusy(""); }}>Load more</Button></div>
            )}
          </>
        )}
    </>
  );
}

const FORMATS = [
  { key: "xlsx", label: "Excel (.xlsx)", text: "Formatted report with dates and ₹\u00a0amounts", icon: FileSpreadsheet },
  { key: "csv", label: "CSV (.csv)", text: "Plain data for Excel, Google Sheets or any app", icon: FileText },
];
const today = () => new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Kolkata" });

/** One Download button that opens a small menu: Excel or CSV of exactly the transactions the history is showing (same filters). */
function ExportMenu({ query, count, filtered }) {
  const { download } = useAuth();
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState("");
  const [side, setSide] = useState("right");
  const box = useRef(null);
  const items = useRef([]);
  const toggle = () => {
    // Open towards the side with room: on a phone the button can sit at the left edge.
    const r = box.current?.getBoundingClientRect();
    setSide(r && r.right < Math.min(288, window.innerWidth - 32) + 8 ? "left" : "right");
    setOpen((o) => !o);
  };

  useEffect(() => {
    if (!open) return;
    items.current[0]?.focus();
    const onDoc = (e) => { if (!box.current?.contains(e.target)) setOpen(false); };
    const onKey = (e) => {
      if (e.key === "Escape") { setOpen(false); box.current?.querySelector("button")?.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const list = items.current.filter(Boolean);
        const i = list.indexOf(document.activeElement);
        list[(i + (e.key === "ArrowDown" ? 1 : list.length - 1)) % list.length]?.focus();
      }
    };
    document.addEventListener("pointerdown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", onDoc); document.removeEventListener("keydown", onKey); };
  }, [open]);

  const get = async (fmt) => {
    setBusy(fmt.key);
    const r = await download(`/transactions/export?format=${fmt.key}${query ? `&${query}` : ""}`, `kredo-transactions-${today()}.${fmt.key}`);
    setBusy("");
    if (!r.ok) { toast("error", r.message || "The download didn't work. Please try again."); return; }
    setOpen(false);
    toast("success", `${fmt.key === "xlsx" ? "Excel" : "CSV"} file downloaded with ${count} transaction${count === 1 ? "" : "s"}.`);
  };

  return (
    <div className="relative" ref={box}>
      <Button variant="secondary" size="sm" className="!h-10" disabled={!count} loading={!!busy}
        aria-haspopup="menu" aria-expanded={open} onClick={toggle}>
        {!busy && <Download className="w-4 h-4" aria-hidden />}Download
        <ChevronDown className={`w-3.5 h-3.5 -mr-0.5 text-subtle transition-transform duration-200 ${open ? "rotate-180" : ""}`} aria-hidden />
      </Button>
      <AnimatePresence>
        {open && (
          <motion.div role="menu" aria-label="Download transactions" initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -6, scale: 0.98 }} transition={{ duration: 0.14 }}
            className={`absolute z-30 mt-2 w-[min(18rem,calc(100vw-2rem))] rounded-2xl border border-line bg-surface shadow-[var(--shadow-pop)] p-1.5 ${side === "left" ? "left-0 origin-top-left" : "right-0 origin-top-right"}`}>
            <p className="px-3 pt-2 pb-1.5 text-xs text-muted tabular">
              {count} transaction{count === 1 ? "" : "s"}{filtered ? " · matching what's shown" : " · your full history"}</p>
            {FORMATS.map((fmt, i) => {
              const Icon = fmt.icon;
              return (
                <button key={fmt.key} type="button" role="menuitem" ref={(el) => { items.current[i] = el; }} disabled={!!busy}
                  onClick={() => get(fmt)}
                  className="group w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-left transition-colors hover:bg-surface-2 focus-visible:bg-surface-2 outline-none disabled:opacity-60">
                  <span className="w-9 h-9 rounded-xl bg-accent-soft flex items-center justify-center shrink-0 transition-transform duration-200 group-hover:scale-105" aria-hidden>
                    {busy === fmt.key ? <span className="ring-spin" /> : <Icon className="w-[18px] h-[18px] text-accent" />}
                  </span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-fg">{fmt.label}</span>
                    <span className="block text-xs text-muted">{busy === fmt.key ? "Preparing your file…" : fmt.text}</span>
                  </span>
                </button>
              );
            })}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/** Loaded transactions grouped by category; each group opens and closes. */
function Groups({ rows }) {
  const groups = Object.values(rows.reduce((acc, t) => {
    const k = t.category || "OTHER";
    (acc[k] ||= { key: k, name: t.category_name || "Other", emoji: t.emoji, items: [] }).items.push(t);
    return acc;
  }, {})).sort((a, b) => b.items.length - a.items.length);
  const [shut, setShut] = useState({});
  return (
    <ul className="space-y-2">
      {groups.map((g) => {
        const open = !shut[g.key];
        const id = `grp-${g.key}`;
        return (
          <li key={g.key} className="rounded-2xl border border-line">
            <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setShut((x) => ({ ...x, [g.key]: open }))}
              className="w-full flex items-center gap-3 px-3 min-h-[48px] text-left rounded-2xl hover:bg-surface-2/60">
              <span aria-hidden className="text-lg">{g.emoji || "•"}</span>
              <span className="flex-1 text-sm font-semibold text-fg">{g.name}</span>
              <span className="text-xs text-muted tabular">{g.items.length}</span>
              <ChevronDown className={`w-4 h-4 text-subtle transition-transform duration-200 ${open ? "rotate-180" : ""}`} aria-hidden />
            </button>
            <div id={id} className={`grid transition-[grid-template-rows] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${open ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}>
              <ul className="overflow-hidden divide-y divide-line px-3" inert={open ? undefined : ""}>{g.items.map((t) => <Item key={t.id} t={t} />)}</ul>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function Filter({ label, children }) {
  return <label className="block min-w-0"><span className="block text-xs font-medium text-muted mb-1">{label}</span>{children}</label>;
}

function Item({ t }) {
  const Icon = ICON[t.kind] || ReceiptText;
  const body = (
    <>
      <span className="w-10 h-10 rounded-xl bg-accent-soft flex items-center justify-center shrink-0 text-lg" aria-hidden>
        {t.emoji || <Icon className="w-[18px] h-[18px] text-accent" />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-fg truncate">{t.title}</span>
        <span className="block text-xs text-muted truncate">{t.subtitle}</span>
        <span className="sm:hidden block mt-1"><Badge tone={t.tone}>{t.status_label}</Badge></span>
      </span>
      <span className="text-right shrink-0">
        <span className="block text-sm font-semibold text-fg tabular">{t.total ? fmtINR(t.total) : "—"}</span>
        <span className="block text-xs text-subtle">{fmtDateTime(t.created_at)}</span>
      </span>
      <span className="hidden sm:block shrink-0"><Badge tone={t.tone}>{t.status_label}</Badge></span>
      <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
    </>
  );
  return <li><Link to={t.href} className="flex items-center gap-3 py-3 rounded-xl hover:bg-surface-2/60 -mx-2 px-2 transition-colors">{body}</Link></li>;
}
