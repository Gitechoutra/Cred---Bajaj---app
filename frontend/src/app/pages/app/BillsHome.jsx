import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { motion } from "motion/react";
import { ArrowRight, ChevronRight } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { daysUntil, fmtDate, fmtINR } from "../../utils/format";
import { BILL_STATE, DUE_STATE, dueText } from "../../utils/bills";
import { Badge, ModalShell, Skeleton } from "../../components/ui";
import { useApp } from "./AppContext";
import { item, list } from "./HomeWidgets";
import { categoryHref, useBillCatalogue } from "./billData";

const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** Short status for a group tile: the most urgent saved bill decides. */
function groupStatus(group, saved) {
  const mine = saved.filter((s) => s.group === group.code);
  if (!mine.length) return null;
  const due = mine.filter((s) => s.next_due_date).sort((a, b) => a.next_due_date.localeCompare(b.next_due_date))[0];
  if (due && DUE_STATE[due.due_state]) {
    const st = DUE_STATE[due.due_state];
    const days = daysUntil(due.next_due_date);
    return { tone: st.tone, text: days > 0 ? `Due in ${days}d` : st.label };
  }
  return { tone: "success", text: plural(mine.length, "saved") };
}

function GroupTile({ group, status, onOpen }) {
  const owned = !!status;
  return (
    <motion.li variants={item}>
      <motion.button type="button" onClick={() => onOpen(group)} whileHover="hover" whileTap={{ scale: 0.97 }}
        variants={{ hover: { y: -4 } }} transition={{ type: "spring", stiffness: 320, damping: 22 }}
        className={`group relative w-full h-full flex flex-col items-center text-center gap-2 px-3 pt-5 pb-4 rounded-2xl border transition-[border-color,box-shadow] duration-200
          ${owned ? "bg-[linear-gradient(160deg,var(--le-accent-soft),var(--le-surface)_70%)] border-mint-600/40 shadow-[var(--shadow-card)] hover:shadow-[var(--shadow-pop)]"
            : "bg-surface border-line hover:border-line-strong"}`}>
        {status?.tone === "danger" && (
          <span className="absolute top-3 right-3 flex w-2.5 h-2.5" aria-hidden>
            <span className="absolute inset-0 rounded-full bg-danger animate-ping opacity-75" />
            <span className="relative w-2.5 h-2.5 rounded-full bg-danger" />
          </span>
        )}
        <motion.span aria-hidden variants={{ hover: { rotate: [0, -12, 10, -6, 0], scale: 1.15 } }} transition={{ duration: 0.5 }}
          className={`w-14 h-14 rounded-2xl flex items-center justify-center text-[30px] leading-none
            ${owned ? "bg-surface shadow-[var(--shadow-card)]" : "bg-surface-2 opacity-90 group-hover:opacity-100 transition-opacity"}`}>
          {group.emoji}
        </motion.span>
        <span className={`text-[13px] font-bold leading-tight line-clamp-2 ${owned ? "text-fg" : "text-muted group-hover:text-fg transition-colors"}`}>{group.name}</span>
        {owned ? <Badge tone={status.tone}>{status.text}</Badge>
          : <span className="h-6 inline-flex items-center text-[11px] font-semibold text-subtle">
            {group.categories.length > 1 ? `${group.categories.length} services` : "Pay now"}
          </span>}
      </motion.button>
    </motion.li>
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

/** Home: "Bills & Payments" — the six groups as tiles (same style as Loans / EMIs), then due and
 *  recently paid bills when there are any. */
export function BillsHomeSection() {
  const { api } = useAuth();
  const { version } = useApp();
  const navigate = useNavigate();
  const { data, error } = useBillCatalogue();
  const [ov, setOv] = useState(null);
  const [sheet, setSheet] = useState(null);

  useEffect(() => {
    let live = true;
    api("/bills/overview").then((r) => { if (live) setOv(r.ok ? r.data : { pending: [], upcoming: [], recent_paid: [], counts: {} }); });
    return () => { live = false; };
  }, [api, version]);

  const saved = ov ? [...ov.pending, ...ov.upcoming] : [];
  const open = (g) => (g.categories.length === 1 ? navigate(categoryHref(g.categories[0].code)) : setSheet(g));
  const dueCount = ov ? ov.pending.length : 0;
  const due = ov ? [...ov.pending, ...ov.upcoming].slice(0, 3) : [];

  return (
    <section aria-labelledby="billpay-h" className="mb-10">
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex items-baseline gap-2.5">
          <h2 id="billpay-h" className="text-lg font-bold text-fg">Bills & Payments</h2>
          {dueCount > 0 && <span className="text-xs font-semibold text-danger-fg">{plural(dueCount, "bill")} due</span>}
          {!dueCount && ov?.upcoming.length > 0 && <span className="text-xs font-semibold text-muted">{plural(ov.upcoming.length, "bill")} upcoming</span>}
        </div>
        <span className="flex items-center gap-4">
          <Link to="/dashboard/bill-pay/other" className="text-sm font-semibold text-accent hover:underline underline-offset-4 inline-flex items-center gap-1">
            Other Bills
          </Link>
          <Link to="/dashboard/bill-pay" className="text-sm font-semibold text-accent hover:underline underline-offset-4 inline-flex items-center gap-1">
            All bills <ArrowRight className="w-3.5 h-3.5" aria-hidden />
          </Link>
        </span>
      </div>

      {error ? <p className="text-sm text-muted">Bills are unavailable right now.</p> : !data ? (
        <div className="grid grid-cols-2 xs:grid-cols-3 lg:grid-cols-6 gap-3">{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-36 !rounded-2xl" />)}</div>
      ) : (
        <motion.ul variants={list} initial="hidden" whileInView="show" viewport={{ once: true, amount: 0.1 }}
          className="grid grid-cols-2 xs:grid-cols-3 lg:grid-cols-6 gap-3">
          {data.groups.map((g) => <GroupTile key={g.code} group={g} status={ov ? groupStatus(g, ov.pending.concat(ov.upcoming, [])) : null} onOpen={open} />)}
        </motion.ul>
      )}

      {ov && (due.length > 0 || ov.recent_paid.length > 0) && (
        <div className="grid md:grid-cols-2 gap-4 mt-4">
          {due.length > 0 && (
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted mb-2">Due & upcoming</p>
              <ul className="space-y-2">{due.map((s) => <DueRow key={s.id} s={s} onPay={() => navigate(categoryHref(s.category, `?saved=${s.id}`))} />)}</ul>
            </div>
          )}
          {ov.recent_paid.length > 0 && (
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted mb-2">Recently paid</p>
              <ul className="space-y-2">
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

      {sheet && (
        <ModalShell wide title={`${sheet.emoji}  ${sheet.name}`} subtitle="Choose what you want to pay." onClose={() => setSheet(null)}>
          <CategoryList categories={sheet.categories} onPick={(c) => { setSheet(null); navigate(categoryHref(c.code)); }} />
        </ModalShell>
      )}
    </section>
  );
}
