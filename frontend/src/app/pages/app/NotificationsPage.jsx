import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { Bell, CalendarClock, ChevronRight } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate, fmtINR, timeAgo } from "../../utils/format";
import { dueLabel } from "../../utils/loans";
import { Badge, Banner, Button, Card, EmptyState, Skeleton } from "../../components/ui";
import { PageHeader } from "./AppShell";
import { useApp } from "./AppContext";

/** Notifications: what is due soon, then payments, refunds and notices. Opening the page marks them read. */
export function NotificationsPage() {
  const { api } = useAuth();
  const { setUnread } = useApp();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const r = await api("/notifications");
    if (!r.ok) { setError(r.message); return; }
    setError(""); setD(r.data);                         // keeps the "new" dots from this load
    if (r.data.unread) await api("/notifications/read", { method: "POST", body: { all: true } });
    setUnread(0);
  }, [api, setUnread]);
  useEffect(() => { load(); }, [load]);

  return (
    <>
      <PageHeader back={{ to: "/dashboard", label: "Home" }} title="Notifications" />
      {error ? <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>
        : !d ? <Skeleton className="h-64" />
        : !d.dues.length && !d.notifications.length ? <EmptyState icon={Bell} title="You're all caught up" text="Payments, refunds and due dates appear here." />
        : (
          <div className="space-y-6 max-w-3xl">
            {d.dues.length > 0 && <Card className="p-4 sm:p-5"><h2 className="text-lg font-bold text-fg mb-1">Due soon</h2><DueList dues={d.dues} /></Card>}
            {d.notifications.length > 0 && (
              <Card className="p-4 sm:p-5">
                <h2 className="text-lg font-bold text-fg mb-1">Recent</h2>
                <ul className="divide-y divide-line">
                  {d.notifications.map((n) => {
                    const body = (
                      <>
                        <span className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${n.read ? "bg-transparent" : "bg-mint-600"}`} aria-hidden />
                        <span className="min-w-0 flex-1">
                          <span className="block text-sm font-semibold text-fg">{n.title}{!n.read && <span className="sr-only"> (new)</span>}</span>
                          {n.body && <span className="block text-sm text-muted">{n.body}</span>}
                          <span className="block text-[11px] text-subtle mt-0.5">{timeAgo(n.created_at)}</span>
                        </span>
                        {n.path && <ChevronRight className="w-4 h-4 text-subtle mt-1 shrink-0" aria-hidden />}
                      </>
                    );
                    const cls = "flex items-start gap-3 py-3";
                    return <li key={n.id}>{n.path ? <Link to={n.path} className={`${cls} -mx-2 px-2 rounded-xl hover:bg-surface-2/60`}>{body}</Link> : <div className={cls}>{body}</div>}</li>;
                  })}
                </ul>
              </Card>
            )}
          </div>
        )}
    </>
  );
}

/** Bills, card bills and EMIs by due date. */
export function DueList({ dues }) {
  return (
    <ul className="divide-y divide-line">
      {dues.map((x, i) => (
        <li key={x.path + x.title + i}>
          <Link to={x.path} className="flex items-center gap-3 py-3 -mx-2 px-2 rounded-xl hover:bg-surface-2/60">
            <span className="w-10 h-10 rounded-xl bg-accent-soft flex items-center justify-center shrink-0"><CalendarClock className="w-[18px] h-[18px] text-accent" aria-hidden /></span>
            <span className="min-w-0 flex-1">
              <span className="block text-sm font-semibold text-fg truncate">{x.title}</span>
              <span className="block text-xs text-muted truncate">{x.kind} · {fmtDate(x.due_date)}</span>
            </span>
            <span className="text-right shrink-0">
              {x.amount && <span className="block text-sm font-semibold text-fg tabular mb-0.5">{fmtINR(x.amount)}</span>}
              <Badge tone={x.days_left <= 0 ? "danger" : x.days_left <= 5 ? "warning" : "neutral"}>{dueLabel(x.days_left)}</Badge>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
