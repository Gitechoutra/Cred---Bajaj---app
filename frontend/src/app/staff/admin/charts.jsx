import { useEffect, useMemo, useRef, useState } from "react";
import { BarChart3, Table2 } from "lucide-react";

/* Charts for the admin console — plain SVG, one axis, thin marks, recessive grid, a hover layer on every chart,
   a legend whenever there is more than one series, and a table view of the same numbers.
   Colours: one mint series; status colours (success / pending / failed) only for status, always labelled. */

export const SERIES = "#00C594";
export const STATUS_COLOR = { SUCCESS: "#00C594", PENDING: "#F59E0B", FAILED: "#EF4444", CANCELLED: "#6B7674" };

const short = (d) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
const long = (d) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    if (!ref.current) return undefined;
    const ro = new ResizeObserver(([e]) => setW(Math.floor(e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

function niceMax(v) {
  if (!v || v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}

const compactINR = (v) => {
  const n = Number(v) || 0;
  if (n >= 1e7) return `₹${(n / 1e7).toFixed(n >= 1e8 ? 0 : 1)}Cr`;
  if (n >= 1e5) return `₹${(n / 1e5).toFixed(n >= 1e6 ? 0 : 1)}L`;
  if (n >= 1e3) return `₹${(n / 1e3).toFixed(n >= 1e4 ? 0 : 1)}k`;
  return `₹${Math.round(n)}`;
};
export const fmtAxis = { inr: compactINR, count: (v) => `${Math.round(v)}` };

function xTicks(n, w) {
  const want = Math.max(2, Math.min(n, Math.floor(w / 80)));
  if (n <= want) return [...Array(n).keys()];
  const step = (n - 1) / (want - 1);
  return Array.from({ length: want }, (_, i) => Math.round(i * step));
}

const PAD = { l: 52, r: 14, t: 14, b: 28 };

function Tooltip({ x, w, children }) {
  const left = Math.min(Math.max(x - 90, 0), Math.max(w - 180, 0));
  return (
    <div role="status" className="pointer-events-none absolute top-1 z-10 w-[180px] rounded-xl border border-line-strong bg-ink-950/95 px-3 py-2 text-xs shadow-[var(--shadow-pop)]"
      style={{ left }}>{children}</div>
  );
}

/** Area/line chart of one series over days, with a crosshair and tooltip. */
export function AreaChart({ data, valueKey, format = "inr", valueLabel, height = 230 }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState(null);
  const values = data.map((d) => Number(d[valueKey]) || 0);
  const max = niceMax(Math.max(...values, 0));
  const iw = Math.max(w - PAD.l - PAD.r, 10), ih = height - PAD.t - PAD.b;
  const x = (i) => PAD.l + (data.length <= 1 ? iw / 2 : (i / (data.length - 1)) * iw);
  const y = (v) => PAD.t + ih - (v / max) * ih;
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const area = `${line}L${x(values.length - 1).toFixed(1)},${PAD.t + ih}L${x(0).toFixed(1)},${PAD.t + ih}Z`;
  const fmt = fmtAxis[format];
  const move = (e) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = e.clientX - r.left;
    const i = Math.round(((px - PAD.l) / iw) * (data.length - 1));
    setHover(Math.min(Math.max(i, 0), data.length - 1));
  };
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {w > 0 && (
        <svg width={w} height={height} role="img" aria-label={`${valueLabel} per day`} onPointerMove={move} onPointerLeave={() => setHover(null)}>
          <defs>
            <linearGradient id={`ag-${valueKey}`} x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor={SERIES} stopOpacity="0.28" /><stop offset="100%" stopColor={SERIES} stopOpacity="0" />
            </linearGradient>
          </defs>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => (
            <g key={t}>
              <line x1={PAD.l} x2={PAD.l + iw} y1={y(max * t)} y2={y(max * t)} stroke="var(--le-line)" strokeDasharray={t ? "3 4" : undefined} />
              <text x={PAD.l - 8} y={y(max * t) + 4} textAnchor="end" fontSize="11" fill="var(--le-subtle)" className="tabular">{fmt(max * t)}</text>
            </g>
          ))}
          {xTicks(data.length, iw).map((i) => (
            <text key={i} x={x(i)} y={height - 8} textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"} fontSize="11" fill="var(--le-subtle)">{short(data[i].date)}</text>
          ))}
          <path key={`a${data.length}${data[0]?.date}`} className="fade-area" d={area} fill={`url(#ag-${valueKey})`} />
          <path key={`l${data.length}${data[0]?.date}`} className="draw-line" pathLength="1" d={line} fill="none" stroke={SERIES} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {hover !== null && (
            <g>
              <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={PAD.t + ih} stroke="var(--le-line-strong)" />
              <circle cx={x(hover)} cy={y(values[hover])} r="5" fill={SERIES} stroke="var(--le-surface)" strokeWidth="2" />
            </g>
          )}
        </svg>
      )}
      {hover !== null && (
        <Tooltip x={x(hover)} w={w}>
          <p className="text-muted">{long(data[hover].date)}</p>
          <p className="mt-0.5 flex items-center justify-between gap-2 text-fg"><span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: SERIES }} />{valueLabel}</span>
            <span className="font-semibold tabular">{format === "inr" ? `₹${Number(values[hover]).toLocaleString("en-IN", { maximumFractionDigits: 2 })}` : values[hover]}</span></p>
        </Tooltip>
      )}
    </div>
  );
}

/** Daily bars; several keys stack (2px gap between segments). keys = [[key, label, colour]]. */
export function StackedBars({ data, keys, height = 230 }) {
  const [ref, w] = useWidth();
  const [hover, setHover] = useState(null);
  const totals = data.map((d) => keys.reduce((s, [k]) => s + (Number(d[k]) || 0), 0));
  const max = niceMax(Math.max(...totals, 0));
  const iw = Math.max(w - PAD.l - PAD.r, 10), ih = height - PAD.t - PAD.b;
  const slot = iw / Math.max(data.length, 1);
  const bw = Math.max(Math.min(slot * 0.62, 22), 2);
  const y = (v) => (v / max) * ih;
  return (
    <div ref={ref} className="relative w-full" style={{ height }}>
      {w > 0 && (
        <svg width={w} height={height} role="img" aria-label="Per day" onPointerLeave={() => setHover(null)}>
          {[0, 0.5, 1].map((t) => (
            <g key={t}>
              <line x1={PAD.l} x2={PAD.l + iw} y1={PAD.t + ih - y(max * t)} y2={PAD.t + ih - y(max * t)} stroke="var(--le-line)" strokeDasharray={t ? "3 4" : undefined} />
              <text x={PAD.l - 8} y={PAD.t + ih - y(max * t) + 4} textAnchor="end" fontSize="11" fill="var(--le-subtle)" className="tabular">{Math.round(max * t)}</text>
            </g>
          ))}
          {data.map((d, i) => {
            let acc = 0;
            const cx = PAD.l + slot * i + slot / 2;
            const segs = keys.map(([k, , color]) => {
              const v = Number(d[k]) || 0;
              if (!v) return null;
              const h = y(v);
              const below = acc;                         // stacked height under this segment
              acc += h;
              const gap = below > 0 ? 2 : 0;             // 2px surface gap between segments
              return <rect key={k} x={cx - bw / 2} y={PAD.t + ih - below - h} width={bw} height={Math.max(h - gap, 1)}
                rx={Math.min(3, bw / 2)} fill={color} opacity={hover === null || hover === i ? 1 : 0.45} />;
            });
            return (
              <g key={`${data.length}${d.date}`}>
                <g className="grow-y" style={{ transformOrigin: `0 ${PAD.t + ih}px`, animationDelay: `${Math.min(i * 14, 500)}ms` }}>{segs}</g>
                <rect x={PAD.l + slot * i} y={PAD.t} width={slot} height={ih} fill="transparent" onPointerEnter={() => setHover(i)} />
              </g>
            );
          })}
          {xTicks(data.length, iw).map((i) => (
            <text key={i} x={PAD.l + slot * i + slot / 2} y={height - 8} textAnchor="middle" fontSize="11" fill="var(--le-subtle)">{short(data[i].date)}</text>
          ))}
        </svg>
      )}
      {hover !== null && (
        <Tooltip x={PAD.l + slot * hover + slot / 2} w={w}>
          <p className="text-muted mb-1">{long(data[hover].date)}</p>
          {keys.map(([k, label, color]) => (
            <p key={k} className="flex items-center justify-between gap-2 text-fg">
              <span className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-sm" style={{ background: color }} />{label}</span>
              <span className="font-semibold tabular">{data[hover][k]}</span>
            </p>
          ))}
        </Tooltip>
      )}
    </div>
  );
}

export function Legend({ items }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted" aria-label="Legend">
      {items.map(([label, color]) => (
        <li key={label} className="flex items-center gap-1.5"><span aria-hidden className="w-2.5 h-2.5 rounded-sm" style={{ background: color }} />{label}</li>
      ))}
    </ul>
  );
}

/** Chart + "Table" toggle showing the same numbers. columns = [[key, header, format?]]. */
export function ChartFrame({ children, rows, columns, caption }) {
  const [table, setTable] = useState(false);
  return (
    <div>
      <div className="flex justify-end -mt-1 mb-1">
        <button type="button" onClick={() => setTable((t) => !t)} aria-pressed={table}
          className="inline-flex items-center gap-1.5 h-7 px-2.5 rounded-lg text-xs font-semibold text-muted hover:text-fg hover:bg-surface-2">
          {table ? <><BarChart3 className="w-3.5 h-3.5" aria-hidden />Chart</> : <><Table2 className="w-3.5 h-3.5" aria-hidden />Table</>}
        </button>
      </div>
      {table ? (
        <div className="max-h-[230px] overflow-auto rounded-xl border border-line">
          <table className="w-full text-xs">
            <caption className="sr-only">{caption}</caption>
            <thead className="sticky top-0 bg-surface-2"><tr>{columns.map(([k, h]) => <th key={k} scope="col" className="px-3 py-2 text-left font-semibold text-muted">{h}</th>)}</tr></thead>
            <tbody>{rows.map((r, i) => (
              <tr key={i} className="border-t border-line">{columns.map(([k, , f]) => <td key={k} className="px-3 py-1.5 tabular text-fg">{f ? f(r[k], r) : r[k]}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
      ) : children}
    </div>
  );
}

/** Horizontal magnitude bars (one hue), value labels in text colour. items = [{label, value, display, sub, emoji}] */
export function BarList({ items, empty = "No data for this period." }) {
  const max = useMemo(() => Math.max(...items.map((i) => Number(i.value) || 0), 0), [items]);
  if (!items.length) return <p className="text-sm text-muted py-6 text-center">{empty}</p>;
  return (
    <ul className="space-y-3">
      {items.map((it) => (
        <li key={it.label}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="text-fg font-medium truncate">{it.emoji && <span aria-hidden className="mr-1.5">{it.emoji}</span>}{it.label}</span>
            <span className="text-fg font-semibold tabular shrink-0">{it.display}{it.sub && <span className="text-muted font-normal"> · {it.sub}</span>}</span>
          </div>
          <div className="mt-1.5 h-2 rounded-full bg-surface-2 overflow-hidden" aria-hidden>
            <div className="grow-x h-full rounded-full bg-gradient-to-r from-mint-700 to-mint-500 transition-[width] duration-700" style={{ width: `${max ? Math.max((Number(it.value) / max) * 100, 2) : 0}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One stacked bar of the status mix, with labelled counts (never colour alone). */
export function StatusBar({ mix }) {
  const order = [["SUCCESS", "Successful"], ["PENDING", "Pending"], ["FAILED", "Failed"], ["CANCELLED", "Cancelled"]];
  const total = order.reduce((s, [k]) => s + (mix[k] || 0), 0);
  return (
    <div>
      <div className="rounded-full overflow-hidden bg-surface-2"><div className="grow-x flex h-3 rounded-full overflow-hidden gap-[2px]" role="img"
        aria-label={order.map(([k, l]) => `${l} ${mix[k] || 0}`).join(", ")}>
        {total > 0 && order.map(([k]) => (mix[k] ? <span key={k} style={{ width: `${(mix[k] / total) * 100}%`, background: STATUS_COLOR[k] }} className="transition-[width] duration-700" /> : null))}
      </div></div>
      <ul className="mt-4 grid grid-cols-2 gap-3">
        {order.map(([k, l]) => (
          <li key={k} className="rounded-xl border border-line bg-surface-2/50 px-3 py-2.5">
            <span className="flex items-center gap-1.5 text-xs text-muted"><span aria-hidden className="w-2 h-2 rounded-full" style={{ background: STATUS_COLOR[k] }} />{l}</span>
            <span className="block text-lg font-bold text-fg tabular mt-0.5">{mix[k] || 0}
              <span className="text-xs font-medium text-muted ml-1.5">{total ? `${Math.round(((mix[k] || 0) / total) * 100)}%` : ""}</span></span>
          </li>
        ))}
      </ul>
    </div>
  );
}
