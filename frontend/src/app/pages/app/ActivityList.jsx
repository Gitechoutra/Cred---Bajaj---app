import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { ChevronRight, Landmark, ReceiptText, ScanLine, Wallet } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtDateTime, fmtINR } from "../../utils/format";
import { Badge, Banner, Button, EmptyState, Skeleton } from "../../components/ui";

const ICON = { EMI: Landmark, BILL: ReceiptText, RECORDED: Wallet, UPI: ScanLine };

/** One row of the activity feed (GET /activity). */
export function ActivityRow({ item }) {
  const Icon = ICON[item.kind] || ReceiptText;
  const body = (
    <>
      <span className="w-10 h-10 rounded-xl bg-accent-soft flex items-center justify-center shrink-0 text-lg" aria-hidden>
        {item.emoji || <Icon className="w-[18px] h-[18px] text-accent" />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold text-fg truncate">{item.title}</span>
        <span className="block text-xs text-muted truncate">{item.subtitle}</span>
      </span>
      <span className="text-right shrink-0">
        <span className="block text-sm font-semibold text-fg tabular">{item.amount ? fmtINR(item.amount) : "—"}</span>
        <span className="block text-[11px] text-subtle">{item.kind === "RECORDED" ? fmtDate(item.at) : fmtDateTime(item.at)}</span>
      </span>
      {/* Wrapper does the hiding: Badge's own inline-flex would otherwise override `hidden`. */}
      <span className="hidden sm:block shrink-0"><Badge tone={item.tone}>{item.status_label}</Badge></span>
      {item.href && <ChevronRight className="w-4 h-4 text-subtle shrink-0" aria-hidden />}
    </>
  );
  return (
    <li>
      {item.href ? <Link to={item.href} className="flex items-center gap-3 py-3 rounded-xl hover:bg-surface-2/60 -mx-2 px-2 transition-colors">{body}</Link>
        : <div className="flex items-center gap-3 py-3">{body}</div>}
    </li>
  );
}

/** Paged activity feed: every EMI payment, bill payment, recorded loan payment and UPI scan. */
export function ActivityList({ kind = "", version = 0, pageSize = 15, emptyTitle = "No activity yet", emptyText }) {
  const { api } = useAuth();
  const [items, setItems] = useState(null);
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (p) => {
    setBusy(true);
    const r = await api(`/activity?per_page=${pageSize}&page=${p}${kind ? `&kind=${kind}` : ""}`);
    setBusy(false);
    if (!r.ok) { setError(r.message); return; }
    setError("");
    setPages(r.data.pages);
    setPage(p);
    setItems((prev) => (p === 1 ? r.data.items : [...(prev || []), ...r.data.items]));
  }, [api, kind, pageSize]);
  useEffect(() => { setItems(null); load(1); }, [load, version]);

  if (error) return <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={() => load(page)}>Retry</Button>}>{error}</Banner>;
  if (items === null) return <div className="space-y-2.5">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div>;
  if (items.length === 0) return <EmptyState icon={ReceiptText} title={emptyTitle} text={emptyText} />;
  return (
    <>
      <ul className="divide-y divide-line">{items.map((i) => <ActivityRow key={i.id} item={i} />)}</ul>
      {page < pages && (
        <div className="flex justify-center mt-4"><Button variant="secondary" size="sm" loading={busy} onClick={() => load(page + 1)}>Load more</Button></div>
      )}
    </>
  );
}
