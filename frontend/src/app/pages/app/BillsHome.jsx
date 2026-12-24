import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { motion } from "motion/react";
import { ArrowRight, ChevronRight, LayoutGrid, Lock, Pencil, Plus, Search } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { daysUntil, fmtDate, fmtINR } from "../../utils/format";
import { BILL_STATE, DUE_STATE, dueText } from "../../utils/bills";
import { Badge, Button, ModalShell, Skeleton, inputCls } from "../../components/ui";
import { useApp } from "./AppContext";
import { item, list } from "./HomeWidgets";
import { categoryHref, useBillCatalogue } from "./billData";
import { ReminderCard } from "./ReminderCard";

const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
// The most-paid bills plus "More": 7 + More on phones (2 rows of 4), 9 + More elsewhere (2 rows of 5, or 1 of 10).
const GRID = "grid grid-cols-4 sm:grid-cols-5 lg:grid-cols-10 gap-2 sm:gap-2.5";
const SHOWN = 9;
const SHOWN_PHONE = 7;

/** Short status for a category tile: its most urgent saved bill decides. */
function tileStatus(code, saved) {
  const mine = saved.filter((s) => s.category === code);
  if (!mine.length) return null;
  const due = mine.filter((s) => s.next_due_date && DUE_STATE[s.due_state]).sort((a, b) => a.next_due_date.localeCompare(b.next_due_date))[0];
  if (due && ["OVERDUE", "DUE_TODAY", "DUE_SOON"].includes(due.due_state)) {
    const days = daysUntil(due.next_due_date);
    return { tone: DUE_STATE[due.due_state].tone, text: days > 0 ? `Due in ${days}d` : DUE_STATE[due.due_state].label };
  }
  return { tone: "success", text: "Saved" };
}

/* Pointer/keyboard highlight shared by the bill tiles: the tile lifts and glows mint, the icon pops; a press squeezes it. */
const TILE = "group relative w-full h-full flex flex-col items-center text-center gap-1.5 px-1.5 pt-3 pb-2.5 rounded-2xl border overflow-hidden outline-none "
  + "transition-[border-color,box-shadow,background-color] duration-200 "
  + "hover:border-mint-600/70 hover:shadow-[0_10px_24px_-10px_rgba(0,197,148,0.45)] "
  + "active:border-mint-600/80 active:shadow-[0_6px_18px_-8px_rgba(0,197,148,0.55)] "
  + "focus-visible:ring-2 focus-visible:ring-mint-600 focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--le-page,transparent)]";
const SHINE = "pointer-events-none absolute inset-0 opacity-0 group-hover:opacity-100 group-active:opacity-100 transition-opacity duration-300 "
  + "bg-[radial-gradient(120%_80%_at_50%_0%,var(--le-accent-soft),transparent_70%)]";
const ICON = "relative w-9 h-9 sm:w-10 sm:h-10 rounded-xl flex items-center justify-center leading-none "
  + "transition-[background,box-shadow] duration-200 group-hover:shadow-[0_0_0_1px_rgba(0,197,148,0.45),0_6px_14px_-6px_rgba(0,197,148,0.6)] "
  + "group-active:shadow-[0_0_0_1px_rgba(0,197,148,0.6)]";
const tileMotion = { whileHover: "hover", whileFocus: "hover", whileTap: "tap", variants: { hover: { y: -3 }, tap: { scale: 0.98, y: 0 } }, transition: { type: "spring", stiffness: 420, damping: 42 } };
const iconMotion = { variants: { hover: { scale: 1.06, y: -1 }, tap: { scale: 1, y: 0 } }, transition: { type: "spring", stiffness: 380, damping: 40 } };

function CategoryTile({ cat, status, onOpen, className = "" }) {
  return (
    <motion.li variants={item} className={`min-w-0 ${className}`}>
      <motion.button type="button" onClick={() => onOpen(cat)} {...tileMotion}
        aria-label={`${cat.name}${status ? ` · ${status.text}` : ""}`}
        className={`${TILE} ${status ? "bg-[linear-gradient(160deg,var(--le-accent-soft),var(--le-surface)_75%)] border-mint-600/40 shadow-[var(--shadow-card)]" : "bg-surface border-line"}`}>
        <span aria-hidden className={SHINE} />
        {status && status.tone !== "success" && (
          <span className="absolute top-2 right-2 flex w-2 h-2" aria-hidden>
            <span className={`relative w-2 h-2 rounded-full ${status.tone === "danger" ? "bg-danger" : "bg-gold-300"}`} />
          </span>
        )}
        <motion.span aria-hidden {...iconMotion}
          className={`${ICON} text-[18px] sm:text-[20px] ${status ? "bg-surface shadow-[var(--shadow-card)]" : "bg-surface-2 group-hover:bg-accent-soft"}`}>
          {cat.emoji}
        </motion.span>
        <span className="relative text-[12px] sm:text-[12.5px] font-semibold leading-tight text-fg line-clamp-2 min-h-[2lh]">{cat.short_name || cat.name}</span>
        {status && <span className={`relative text-xs font-semibold leading-none ${status.tone === "danger" ? "text-danger-fg" : status.tone === "success" ? "text-mint-700" : "text-gold-fg"}`}>{status.text}</span>}
      </motion.button>
    </motion.li>
  );
}

/** Opening a category that already has saved details: continue with them, edit them, or start afresh. */
function SavedChooser({ cat, saved, onClose }) {
  const navigate = useNavigate();
  const go = (to) => { onClose(); navigate(to); };
  const verb = cat.payee ? "transfer" : "payment";
  return (
    <ModalShell wide title={`${cat.emoji}  ${cat.name}`} onClose={onClose}
      subtitle={cat.payee ? "Use your saved payee details, or change them." : "Use your saved details, or change them."}>
      <ul className="space-y-3">
        {saved.map((s) => (
          <li key={s.id} className="rounded-2xl border border-line bg-surface-2/60 p-4">
            <div className="flex items-start gap-3">
              <span aria-hidden className="w-10 h-10 rounded-xl bg-surface flex items-center justify-center text-xl shrink-0 shadow-[var(--shadow-card)]">{cat.emoji}</span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-bold text-fg truncate">{s.nickname || s.biller_name}</span>
                <span className="block text-xs text-muted truncate">{s.account_label}</span>
                {(s.amount || s.next_due_date) && (
                  <span className="block text-xs text-muted truncate tabular">
                    {s.amount ? `Last set ${fmtINR(s.amount)}` : ""}{s.amount && s.next_due_date ? " · " : ""}{s.next_due_date ? `Next due ${fmtDate(s.next_due_date)}` : ""}
                  </span>
                )}
              </span>
              <span className="inline-flex items-center gap-1 text-xs font-semibold text-mint-700 shrink-0"><Lock className="w-3 h-3" aria-hidden />Saved securely</span>
            </div>
            <div className="grid grid-cols-2 gap-2 mt-3">
              <Button variant="secondary" className="w-full" onClick={() => go(categoryHref(cat.code, `?saved=${s.id}&edit=1`))}>
                <Pencil className="w-4 h-4" aria-hidden />Edit details
              </Button>
              <Button className="w-full whitespace-nowrap" onClick={() => go(categoryHref(cat.code, `?saved=${s.id}`))}>
                Continue {verb}<ArrowRight className="w-4 h-4" aria-hidden />
              </Button>
            </div>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => go(categoryHref(cat.code))}
        className="mt-4 w-full flex items-center justify-center gap-2 h-11 rounded-[var(--radius-control)] border border-dashed border-line-strong text-sm font-semibold text-fg hover:border-mint-600/60 hover:bg-surface-2">
        <Plus className="w-4 h-4" aria-hidden />{cat.payee ? "Pay a different account" : "Pay a different bill"}
      </button>
    </ModalShell>
  );
}

/** Every bill category, group by group (Utilities, Education, Telecom, …) — the layout of the Bills & Payments
 *  page, also used by Home → More. "Other Bills" (pay / transfer to your own saved bills) sits in Other Payments. */
export const OTHER_BILLS = { code: "OTHER_BILLS", name: "Other Bills", emoji: "🧾" };
export function BillGroups({ groups, onPick, withOtherBills = true }) {
  const navigate = useNavigate();
  const all = withOtherBills && !groups.some((g) => g.code === "OTHER")
    ? [...groups, { code: "OTHER", name: "Other", emoji: "🧾", categories: [] }] : groups;
  return (
    <div className="space-y-6">
      {all.map((g) => {
        const cats = withOtherBills && g.code === "OTHER" ? [...g.categories, OTHER_BILLS] : g.categories;
        if (!cats.length) return null;
        return (
          <section key={g.code} aria-labelledby={`grp-${g.code}`}>
            <h2 id={`grp-${g.code}`} className="text-sm font-bold text-fg mb-2.5 flex items-center gap-2"><span aria-hidden>{g.emoji}</span>{g.name}</h2>
            <CategoryList categories={cats} cols="grid-cols-3 sm:grid-cols-4 lg:grid-cols-6"
              onPick={(c) => (c === OTHER_BILLS ? navigate("/dashboard/bill-pay/other") : onPick(c))} />
          </section>
        );
      })}
    </div>
  );
}

/** Home → More: every bill and payment, in the same category-wise layout as the Bills & Payments page, with search. */
function AllBillsSheet({ groups, onOpen, onClose }) {
  const [q, setQ] = useState("");
  const needle = q.trim().toLowerCase();
  const shown = needle ? groups.map((g) => ({
    ...g,
    categories: g.categories.filter((c) => `${c.name} ${c.short_name || ""} ${g.name}`.toLowerCase().includes(needle)),
  })).filter((g) => g.categories.length) : groups;
  return (
    <ModalShell wide="xl" title="Bills & Payments" subtitle="Recharges, utilities, rent, fees and more — choose a bill to pay." onClose={onClose}>
      <label className="relative block mb-6">
        <span className="sr-only">Search bills</span>
        <Search className="w-4 h-4 text-subtle absolute left-3.5 top-1/2 -translate-y-1/2" aria-hidden />
        <input autoFocus className={`${inputCls()} pl-10`} placeholder="Search — electricity, rent, school fees…" value={q} onChange={(e) => setQ(e.target.value)} />
      </label>
      {shown.length === 0 ? <p className="text-sm text-muted py-6 text-center">No bills match “{q}”.</p>
        : <BillGroups groups={shown} withOtherBills={!needle} onPick={(c) => { onClose(); onOpen(c); }} />}
    </ModalShell>
  );
}

/** Category picker inside a group (Telecom, Utilities, Vehicle). */
export function CategoryList({ categories, onPick, cols = "grid-cols-2 sm:grid-cols-3" }) {
  return (
    <motion.ul variants={list} initial="hidden" animate="show" className={`grid ${cols} gap-2.5`}>
      {categories.map((c) => (
        <motion.li key={c.code} variants={item}>
          <button type="button" onClick={() => onPick(c)}
            className="group w-full h-full flex flex-col items-center text-center gap-2 p-3.5 rounded-2xl border border-line bg-surface hover:border-mint-600/50 hover:shadow-[var(--shadow-card)] transition-[border-color,box-shadow]">
            <span aria-hidden className="w-12 h-12 rounded-2xl bg-surface-2 flex items-center justify-center text-[26px] group-hover:scale-110 transition-transform">{c.emoji}</span>
            <span className="text-[13px] font-bold text-fg leading-tight">{c.name}</span>
          </button>
        </motion.li>
      ))}
    </motion.ul>
  );
}

function DueRow({ s, onPay }) {
  const st = DUE_STATE[s.due_state] || DUE_STATE.UPCOMING;
  return (
    <li>
      <button type="button" onClick={() => onPay(s)}
        className="w-full flex items-center gap-3 p-3 rounded-2xl border border-line bg-surface hover:border-mint-600/50 text-left transition-colors">
        <span aria-hidden className="w-10 h-10 rounded-xl bg-surface-2 flex items-center justify-center text-xl shrink-0">{s.emoji}</span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-bold text-fg truncate">{s.nickname || s.biller_name}</span>
          <span className="block text-xs text-muted truncate">{s.account_label} · {fmtDate(s.next_due_date)}{s.amount ? ` · ${fmtINR(s.amount)}` : ""}</span>
        </span>
        <Badge tone={st.tone}>{s.due_state === "OVERDUE" ? "Overdue" : dueText(s.next_due_date)}</Badge>
      </button>
    </li>
  );
}

/** Home: "Bills & Payments" — every bill category in one grid, then due and recently paid bills when there
 *  are any. A category with saved details offers "Continue" (use them) or "Edit details". */
export function BillsHomeSection() {
  const { api } = useAuth();
  const { version } = useApp();
  const navigate = useNavigate();
  const { data, error, categories } = useBillCatalogue();
  const [ov, setOv] = useState(null);
  const [saved, setSaved] = useState([]);
  const [chooser, setChooser] = useState(null);
  const [more, setMore] = useState(false);

  useEffect(() => {
    let live = true;
    api("/bills/overview").then((r) => { if (live) setOv(r.ok ? r.data : { pending: [], upcoming: [], recent_paid: [], counts: {} }); });
    api("/bills/saved").then((r) => { if (live && r.ok) setSaved(r.data.billers); });
    return () => { live = false; };
  }, [api, version]);

  const tiles = [...categories].sort((a, b) => (a.tile ?? 99) - (b.tile ?? 99));
  const savedFor = (code) => saved.filter((s) => s.category === code);
  const open = (c) => (savedFor(c.code).length ? setChooser(c) : navigate(categoryHref(c.code)));
  const dueCount = ov ? ov.pending.length : 0;
  const due = ov ? [...ov.pending, ...ov.upcoming].slice(0, 3) : [];

  return (
    <section aria-labelledby="billpay-h" className="mb-10">
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex items-baseline gap-2.5">
          <h2 id="billpay-h" className="t-section">Bills & Payments</h2>
          {dueCount > 0 && <span className="text-xs font-semibold text-danger-fg">{plural(dueCount, "bill")} due</span>}
          {!dueCount && ov?.upcoming.length > 0 && <span className="text-xs font-semibold text-muted">{plural(ov.upcoming.length, "bill")} upcoming</span>}
        </div>
      </div>

      {error ? <p className="text-sm text-muted">Bills are unavailable right now.</p> : !data ? (
        <div className={GRID}>{Array.from({ length: 10 }, (_, i) => <Skeleton key={i} className="h-[92px] !rounded-2xl" />)}</div>
      ) : (
        <motion.ul data-motion="off" variants={list} initial="hidden" whileInView="show" viewport={{ once: true, amount: 0.05 }} className={GRID}>
          {tiles.slice(0, SHOWN).map((c, i) => (
            <CategoryTile key={c.code} cat={c} status={tileStatus(c.code, saved)} onOpen={open} className={i >= SHOWN_PHONE ? "hidden sm:block" : ""} />
          ))}
          <motion.li variants={item} className="min-w-0">
            <motion.button type="button" onClick={() => setMore(true)} aria-label={`More — all ${tiles.length} bills and payments`} {...tileMotion}
              className={`${TILE} border-dashed border-line-strong bg-surface`}>
              <span aria-hidden className={SHINE} />
              <motion.span aria-hidden {...iconMotion} className={`${ICON} bg-accent-soft text-accent`}><LayoutGrid className="w-[18px] h-[18px] sm:w-5 sm:h-5" /></motion.span>
              <span className="relative text-[12px] sm:text-[12.5px] font-semibold leading-tight text-fg min-h-[2lh]">More</span>
            </motion.button>
          </motion.li>
        </motion.ul>
      )}

      {ov && (due.length > 0 || ov.recent_paid.length > 0) && (
        <div className="grid md:grid-cols-2 gap-4 mt-5">
          {due.length > 0 && (
            <div className={`min-w-0 ${ov.recent_paid.length ? "" : "md:col-span-2"}`}>
              <p className="t-eyebrow mb-2">Due & upcoming</p>
              <ul className="space-y-2">{due.map((s) => <DueRow key={s.id} s={s} onPay={() => navigate(categoryHref(s.category, `?saved=${s.id}`))} />)}</ul>
            </div>
          )}
          {ov.recent_paid.length > 0 && (
            <div className={`min-w-0 ${due.length ? "" : "md:col-span-2"}`}>
              <p className="t-eyebrow mb-2">Recently paid</p>
              {/* Alone, the list spreads across the row instead of leaving half of it empty. */}
              <ul className={due.length ? "space-y-2" : "grid gap-2 md:grid-cols-3"}>
                {ov.recent_paid.slice(0, 3).map((p) => (
                  <li key={p.payment_id}>
                    <Link to={`/dashboard/bill-pay/payments/${p.payment_id}`}
                      className="flex items-center gap-3 p-3 rounded-2xl border border-line bg-surface hover:border-mint-600/50 transition-colors">
                      <span aria-hidden className="w-10 h-10 rounded-xl bg-surface-2 flex items-center justify-center text-xl shrink-0">{p.emoji}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-bold text-fg truncate tabular">{fmtINR(p.total)} · {p.biller_name}</span>
                        <span className="block text-xs text-muted truncate">{p.account_label} · {fmtDate(p.completed_at || p.created_at)}</span>
                      </span>
                      <Badge tone={BILL_STATE.PAID.tone}>Paid</Badge>
                      <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <ReminderCard />

      {more && data && <AllBillsSheet groups={data.groups} onOpen={open} onClose={() => setMore(false)} />}
      {chooser && <SavedChooser cat={chooser} saved={savedFor(chooser.code)} onClose={() => setChooser(null)} />}
    </section>
  );
}
