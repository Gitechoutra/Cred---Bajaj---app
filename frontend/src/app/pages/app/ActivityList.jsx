import { Link } from "react-router";
import { ArrowLeftRight, ChevronRight, ReceiptText, ScanLine } from "lucide-react";
import { fmtDateTime, fmtINR } from "../../utils/format";
import { Badge } from "../../components/ui";

const ICON = { BILL: ReceiptText, TRANSFER: ArrowLeftRight, UPI: ScanLine };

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
        <span className="block text-[11px] text-subtle">{fmtDateTime(item.at)}</span>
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
