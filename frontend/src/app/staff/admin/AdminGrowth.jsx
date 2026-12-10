import { useState } from "react";
import { BadgePercent, Megaphone, Plus, Sparkles, Ticket, Users } from "lucide-react";
import { Badge, Button, Field, ModalShell, Skeleton, inputCls } from "../../components/ui";
import { fmtDate, fmtDateTime, fmtINR } from "../../utils/format";
import { Empty, ErrorState, Kpi, PageTitle, Panel, Pill, TableSkeleton, Tabs, useAdmin, useFilters } from "./kit";
import { FormDialog, STATE, Table, toLocalInput, useAction } from "./platformKit";
import { newIdempotencyKey } from "../../utils/validation";

const KINDS = [["FEE_PERCENT", "Percent off the fee"], ["FEE_FLAT", "Amount off the fee"], ["BONUS_POINTS", "Bonus points"], ["INFO", "Information only (no code)"]];
const trim = (v) => (v === null || v === undefined ? "" : String(Number(v)));
const worth = (o) => ({ FEE_PERCENT: `${Number(o.value)}% off the fee`, FEE_FLAT: `${fmtINR(o.value, { decimals: 0 })} off the fee`, BONUS_POINTS: `${Number(o.value)} points`, INFO: "Information" }[o.kind]);

/** Offers & rewards: coupons, reward points and referrals. */
export function AdminGrowth() {
  const [f, setF] = useFilters({ tab: "offers" });
  return (
    <>
      <PageTitle eyebrow="Growth" title="Offers & rewards" text="Coupons and points reduce Kredo's own fee. They never reduce what a biller receives." />
      <div className="mb-4"><Tabs id="growth" label="Section" value={f.tab} onChange={(tab) => setF({ tab })} tabs={[{ key: "offers", label: "Offers" }, { key: "rewards", label: "Points & referrals" }]} /></div>
      {f.tab === "rewards" ? <Rewards /> : <Offers />}
    </>
  );
}

function Offers() {
  const { data, error, reload } = useAdmin("/admin/offers");
  const [editing, setEditing] = useState(null);        // offer | {}
  const [viewing, setViewing] = useState(null);
  const [run, busy] = useAction();
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <TableSkeleton />;
  const toggle = async (o) => { const r = await run(`/offers/${o.id}`, { method: "PATCH", key: o.id, body: { is_active: !o.is_active }, done: o.is_active ? "Offer turned off." : "Offer turned on." }); if (r.ok) reload(); };
  const initial = (o) => ({ kind: "FEE_PERCENT", fee_category: "ALL", audience: "ALL", is_active: true, ...o, value: trim(o.value), max_discount: trim(o.max_discount), min_amount: trim(o.min_amount),
    per_user_limit: o.per_user_limit ?? 1, total_limit: o.total_limit ?? "", starts_at: toLocalInput(o.starts_at), ends_at: toLocalInput(o.ends_at) });
  const send = (v) => run(editing.id ? `/offers/${editing.id}` : "/offers", { method: editing.id ? "PATCH" : "POST", done: "Offer saved.",
    body: Object.fromEntries(["title", "description", "merchant", "terms", "kind", "url", "code", "value", "max_discount", "min_amount", "fee_category", "audience", "starts_at", "ends_at", "total_limit", "per_user_limit", "is_active"].map((k) => [k, v[k]])) });
  const coupon = (v) => v.kind !== "INFO";
  return (
    <Panel bodyClass="p-0" title="Offers" actions={<Button size="sm" onClick={() => setEditing({})}><Plus className="w-4 h-4" aria-hidden />Add offer</Button>}>
      {!data.offers.length ? <Empty icon={BadgePercent} title="No offers yet" text="Add a coupon or an announcement." /> : (
        <Table rows={data.offers} rowKey={(o) => o.id} cols={[
          ["Offer", (o) => <><b className="block">{o.title}</b>{o.code && <span className="font-mono text-xs text-accent">{o.code}</span>}<span className="block text-xs text-muted">{worth(o)}{o.audience === "NEW" && " · first payment only"}</span></>],
          ["Used", (o) => <button type="button" className="tabular hover:text-accent underline underline-offset-4 disabled:no-underline" disabled={!o.used} onClick={() => setViewing(o)}>{o.used}{o.total_limit ? ` / ${o.total_limit}` : ""}</button>],
          ["Until", (o) => <span className="text-muted">{o.ends_at ? fmtDate(o.ends_at.slice(0, 10)) : "No end"}</span>, "hidden md:table-cell"],
          ["Status", (o) => <Pill status={o.state} map={STATE} />],
          ["", (o) => <span className="flex justify-end gap-1"><Button size="sm" variant="ghost" onClick={() => setEditing(o)}>Edit</Button><Button size="sm" variant="ghost" loading={busy === o.id} onClick={() => toggle(o)}>{o.is_active ? "Turn off" : "Turn on"}</Button></span>],
        ]} />)}
      {editing && (
        <FormDialog title={editing.id ? "Edit offer" : "Add offer"} initial={initial(editing)} save={send} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} fields={[
          { key: "title", label: "Title", full: true, max: 100 }, { key: "kind", label: "Type", type: "select", options: KINDS },
          { key: "code", label: "Coupon code", upper: true, max: 20, show: coupon }, { key: "value", label: "Value", type: "number", show: coupon, hint: "%, ₹ or points" },
          { key: "max_discount", label: "Maximum discount (₹)", type: "number", optional: true, show: (v) => v.kind === "FEE_PERCENT" }, { key: "min_amount", label: "Minimum payment (₹)", type: "number", optional: true, show: coupon },
          { key: "fee_category", label: "Applies to", type: "select", show: coupon, options: [["ALL", "All payments"], ...data.categories.filter((c) => c.code !== "BENEFICIARY").map((c) => [c.code, c.label])] },
          { key: "audience", label: "Who can use it", type: "select", show: coupon, options: [["ALL", "Everyone"], ["NEW", "First payment only"]] },
          { key: "per_user_limit", label: "Uses per customer", type: "number", show: coupon }, { key: "total_limit", label: "Total uses", type: "number", optional: true, show: coupon },
          { key: "starts_at", label: "Starts", type: "datetime-local", optional: true }, { key: "ends_at", label: "Ends", type: "datetime-local", optional: true },
          { key: "merchant", label: "Merchant", optional: true }, { key: "url", label: "Link", optional: true, max: 300, placeholder: "https://" },
          { key: "description", label: "Description", type: "area", rows: 2, max: 400, optional: true }, { key: "terms", label: "Terms", type: "area", max: 4000, optional: true }, { key: "is_active", label: "On", type: "check" }]} />
      )}
      {viewing && <Redemptions o={viewing} onClose={() => setViewing(null)} />}
    </Panel>
  );
}

function Redemptions({ o, onClose }) {
  const [page, setPage] = useState(1);
  const { data, error } = useAdmin(`/admin/offers/${o.id}/redemptions?page=${page}`);
  return (
    <ModalShell wide title={o.title} subtitle="Customers who used it" onClose={onClose}>
      {error ? <ErrorState error={error} /> : !data ? <Skeleton className="h-32" /> : (
        <>
          <ul className="divide-y divide-line">{data.redemptions.map((r) => (
            <li key={r.transaction_id} className="flex justify-between gap-3 py-2.5 text-sm"><span className="min-w-0"><span className="block text-fg font-semibold truncate">{r.customer.full_name || r.customer.email}</span><span className="block text-xs text-muted font-mono">{r.transaction_id}</span></span>
              <span className="text-right shrink-0"><span className="block text-fg tabular">{r.points ? `${r.points} points` : fmtINR(r.discount)}</span><span className="block text-xs text-muted">{fmtDateTime(r.used_at)}</span></span></li>))}</ul>
          {data.pages > 1 && <div className="flex justify-between mt-3"><Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><Button size="sm" variant="secondary" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>Next</Button></div>}
        </>)}
    </ModalShell>
  );
}

const REWARD_FIELDS = [["points_per_100", "Points per ₹100"], ["max_points_per_payment", "Most points per payment"], ["point_value_inr", "Value of one point (₹)"], ["min_redeem_points", "Fewest points to use"], ["expiry_days", "Days until points expire", "0 means never"]];
const REFERRAL_FIELDS = [["referrer_points", "Points for the inviter"], ["referee_points", "Points for the friend"], ["referral_min_amount", "Smallest first payment (₹)"], ["referral_window_days", "Days a new customer can add a code"]];

function Rewards() {
  const { data, error, reload } = useAdmin("/admin/rewards");
  if (error) return <ErrorState error={error} onRetry={reload} />;
  if (!data) return <TableSkeleton />;
  const t = data.totals;
  return (
    <>
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-4 mb-5">
        <Kpi label="Points held" icon={Sparkles} value={t.outstanding_points.toLocaleString("en-IN")} hint={`Worth ${fmtINR(t.outstanding_value)}`} />
        <Kpi label="Points used" icon={Ticket} value={t.used.toLocaleString("en-IN")} hint={`${t.earned.toLocaleString("en-IN")} earned`} />
        <Kpi label="Coupon discounts" icon={BadgePercent} tone="gold" value={fmtINR(t.coupon_discounts, { decimals: 0 })} />
        <Kpi label="Referrals" icon={Users} value={t.referrals} hint={`${t.referrals_rewarded} rewarded`} />
      </div>
      <RewardSettings key={JSON.stringify(data.settings)} s={data.settings} onSaved={reload} />
    </>
  );
}

function RewardSettings({ s, onSaved }) {
  const [v, setV] = useState(s);
  const [errors, setErrors] = useState({});
  const [run, busy] = useAction();
  const save = async (e) => {
    e.preventDefault();
    const r = await run("/rewards", { method: "PUT", body: v, done: "Reward settings saved." });
    if (r.ok) onSaved(); else setErrors(r.errors);
  };
  const check = (k, label) => <label className="flex items-center gap-3 text-sm font-semibold text-fg mb-4 cursor-pointer"><input type="checkbox" className="w-4 h-4 accent-[var(--le-accent)]" checked={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.checked })} />{label}</label>;
  const grid = (fields) => <div className="grid sm:grid-cols-2 gap-4">{fields.map(([k, label, hint]) => <Field key={k} label={label} hint={hint} error={errors[k]}>{(p) => <input {...p} inputMode="decimal" className={inputCls(errors[k])} value={v[k]} onChange={(e) => { setV({ ...v, [k]: e.target.value.replace(/[^\d.]/g, "") }); setErrors({ ...errors, [k]: "" }); }} />}</Field>)}</div>;
  return (
    <form onSubmit={save} noValidate className="grid lg:grid-cols-2 gap-4 items-start">
      <Panel title="Points" subtitle="Applies to payments from now on.">{check("enabled", "Customers earn and use points")}{grid(REWARD_FIELDS)}</Panel>
      <Panel title="Referrals">{check("referral_enabled", "Customers can invite friends")}{grid(REFERRAL_FIELDS)}</Panel>
      <div className="lg:col-span-2"><Button type="submit" loading={!!busy}>Save settings</Button></div>
    </form>
  );
}

/** Give or take back points, from a customer's page. */
export function PointsButton({ customer }) {
  const [key, setKey] = useState("");                 // also makes a double click or a retry count once
  const [run] = useAction();
  return (
    <>
      <Button size="sm" variant="secondary" onClick={() => setKey(newIdempotencyKey())}><Sparkles className="w-4 h-4" aria-hidden />Adjust points</Button>
      {key && <FormDialog wide={false} title="Adjust points" subtitle={customer.full_name} initial={{ points: "", reason: "" }} onClose={() => setKey("")}
        save={(v) => run(`/customers/${customer.user_id}/points`, { body: { ...v, idempotency_key: key }, done: "Points updated." })} onSaved={() => setKey("")}
        fields={[{ key: "points", label: "Points", full: true, hint: "Use a minus sign to take points back." }, { key: "reason", label: "Reason", full: true, max: 120, hint: "The customer sees this." }]} />}
    </>
  );
}

/** Notices: messages shown under the bell in the customer app. */
export function AdminNotices() {
  const { data, error, reload } = useAdmin("/admin/broadcasts");
  const [open, setOpen] = useState(false);
  const [run] = useAction();
  return (
    <>
      <PageTitle eyebrow="Growth" title="Notices" text="Send a message to customers. It appears under the bell in the app, not by email or SMS."
        actions={<Button size="sm" className="!h-10" disabled={!data} onClick={() => setOpen(true)}><Plus className="w-4 h-4" aria-hidden />New notice</Button>} />
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <TableSkeleton /> : (
        <Panel bodyClass="p-0">
          {!data.broadcasts.length ? <Empty icon={Megaphone} title="No notices sent" /> : <Table rows={data.broadcasts} rowKey={(b) => b.id} cols={[
            ["Notice", (b) => <><b className="block">{b.title}</b><span className="text-muted">{b.body}</span>{b.path && <span className="block text-xs text-subtle font-mono">{b.path}</span>}</>, "max-w-lg"],
            ["Sent to", (b) => <Badge>{b.recipients} {b.audience === "ONBOARDED" ? "set-up customers" : "customers"}</Badge>], ["Sent", (b) => <span className="text-muted">{fmtDateTime(b.sent_at)}<span className="block text-xs">{b.sent_by}</span></span>]]} />}
        </Panel>)}
      {open && <FormDialog title="New notice" saveLabel="Send now" subtitle="It can't be taken back once sent." initial={{ title: "", body: "", path: "", audience: "ALL" }} onClose={() => setOpen(false)}
        save={(v) => run("/broadcasts", { body: v, done: "Notice sent." })} onSaved={() => { setOpen(false); reload(); }} fields={[
          { key: "title", label: "Title", full: true, max: 120 }, { key: "body", label: "Message", type: "area", max: 400 },
          { key: "audience", label: "Send to", type: "select", options: [["ALL", `Every customer (${data.audiences.ALL})`], ["ONBOARDED", `Finished setting up (${data.audiences.ONBOARDED})`]] },
          { key: "path", label: "Page to open", optional: true, max: 160, placeholder: "/dashboard/rewards" }]} />}
    </>
  );
}
