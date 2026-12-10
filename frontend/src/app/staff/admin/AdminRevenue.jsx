import { Banknote, CalendarDays, Percent, TrendingUp } from "lucide-react";
import { fmtINR } from "../../utils/format";
import { AreaChart, BarList, ChartFrame } from "./charts";
import { Empty, ErrorState, Kpi, PageTitle, Panel, Tabs, TableSkeleton, downloadCsv, useAdmin, useFilters } from "./kit";
import { Button } from "../../components/ui";

const change = (now, before) => (Number(before) > 0 ? Math.round(((now - before) / before) * 1000) / 10 : null);
const inr = (v) => fmtINR(v, { decimals: 0 });

/** Fee revenue: what Kredo earned from payments that went through, after discounts. */
export function AdminRevenue() {
  const [f, setF] = useFilters({ days: "30" });
  const { data: d, error, loading, reload } = useAdmin(`/admin/reports/revenue?days=${f.days}`);
  return (
    <>
      <PageTitle eyebrow="Money" title="Revenue" text="Platform fees from successful payments, after discounts. Tax and provider charges are not counted."
        actions={<>
          <Tabs id="rev" label="Period" value={f.days} onChange={(v) => setF({ days: v })} tabs={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"]].map(([key, label]) => ({ key, label }))} />
          <Button size="sm" variant="secondary" className="!h-10" disabled={!d} onClick={() => downloadCsv(`kredo-revenue-${f.days}d.csv`,
            [["date", "Date"], ["count", "Payments"], ["amount", "Amount"], ["fee", "Platform fees"], ["discount", "Discounts"], ["net", "Net revenue"], ["tax", "Tax collected"]], d.series)}>Export CSV</Button></>} />
      {error ? <ErrorState error={error} onRetry={reload} /> : (
        <>
          <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-5">
            <Kpi label="Today" icon={Banknote} loading={!d} value={d && inr(d.today.net)} hint={d && `${d.today.count} payments`} />
            <Kpi label="Last 7 days" icon={CalendarDays} loading={!d} value={d && inr(d.week.net)} delta={d && change(d.week.net, d.previous_week.net)} />
            <Kpi label="This month" icon={TrendingUp} loading={!d} value={d && inr(d.month.net)} hint={d && `${inr(d.previous_month.net)} last month`} />
            <Kpi label={`Discounts · ${f.days} days`} icon={Percent} tone="gold" loading={!d} value={d && inr(d.period.discount)} hint={d && `${inr(d.period.tax)} tax collected`} />
          </div>
          {loading && !d ? <TableSkeleton /> : d && (
            <div className="grid lg:grid-cols-3 gap-4">
              <Panel className="lg:col-span-2" title="Net revenue per day" subtitle={`${inr(d.period.net)} from ${d.period.count} payments`}>
                {d.period.count === 0 ? <Empty icon={Banknote} title="No revenue in this period" /> : (
                  <ChartFrame rows={d.series} caption="Net revenue per day" columns={[["date", "Date"], ["count", "Payments"], ["fee", "Fees", fmtINR], ["discount", "Discounts", fmtINR], ["net", "Net", fmtINR]]}>
                    <AreaChart data={d.series} valueKey="net" valueLabel="Net revenue" />
                  </ChartFrame>)}
              </Panel>
              <Panel title="By type"><BarList items={d.categories.map((c) => ({ label: c.name, value: c.net, display: inr(c.net), sub: `${c.count}` }))} /></Panel>
            </div>
          )}
        </>
      )}
    </>
  );
}
