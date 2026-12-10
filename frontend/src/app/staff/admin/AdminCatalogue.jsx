import { useState } from "react";
import { ArrowLeft, Store } from "lucide-react";
import { Badge, Button } from "../../components/ui";
import { Empty, ErrorState, PageTitle, Panel, Pill, SearchBox, TableSkeleton, useAdmin, useFilters } from "./kit";
import { FormDialog, STATE, Table, useAction } from "./platformKit";

function Switch({ on, busy, label, onChange }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} disabled={busy} onClick={onChange} className={`relative w-11 h-6 rounded-full transition-colors disabled:opacity-50 ${on ? "bg-mint-600" : "bg-line-strong"}`}>
      <span className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white shadow transition-transform ${on ? "translate-x-5" : ""}`} />
    </button>
  );
}

/** Bill types and billers: turn each on or off, and map billers to the provider's IDs. */
export function AdminCatalogue() {
  const [f, setF] = useFilters({ category: "", q: "" });
  const { data, error, reload } = useAdmin(`/admin/catalogue?category=${f.category}&q=${encodeURIComponent(f.q)}`);
  const [mapping, setMapping] = useState(null);
  const [run, busy] = useAction();
  const toggle = async (kind, x) => { const r = await run(`/catalogue/${kind}/${encodeURIComponent(x.code)}`, { method: "PATCH", key: x.code, body: { is_active: !x.is_active }, done: `${x.name} turned ${x.is_active ? "off" : "on"}.` }); if (r.ok) reload(); };
  const cat = data?.billers && data.categories.find((c) => c.code === f.category);      // billers arrive a moment after the URL changes
  return (
    <>
      {cat && <button type="button" onClick={() => setF({ category: "", q: "" })} className="inline-flex items-center gap-1.5 text-sm font-semibold text-muted hover:text-fg mb-4"><ArrowLeft className="w-4 h-4" aria-hidden />Bill types</button>}
      <PageTitle eyebrow="Configuration" title={cat ? `${cat.emoji} ${cat.name}` : "Bill types"} text={cat ? "Billers customers can choose. The provider ID links a biller to your bill payment provider." : "What customers can pay. Turning a type off hides it from the app."} />
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <TableSkeleton /> : (
        <Panel bodyClass="p-0" actions={cat && <SearchBox className="w-64" label="Search billers" value={f.q} onChange={(q) => setF({ q })} placeholder="Biller name" />}>
          {!cat ? <Table rows={data.categories} rowKey={(c) => c.code} cols={[
            ["Bill type", (c) => <><b>{c.emoji} {c.name}</b><span className="block text-xs text-muted">{c.fee_category}</span></>],
            ["Billers", (c) => <button type="button" onClick={() => setF({ category: c.code })} className="text-accent font-semibold hover:underline underline-offset-4">{c.billers_active} of {c.billers} on</button>],
            ["Payments", (c) => <Badge tone={c.provider ? "success" : "neutral"}>{c.provider ? "Provider connected" : "No provider yet"}</Badge>, "hidden sm:table-cell"],
            ["On", (c) => <Switch on={c.is_active} busy={busy === c.code} label={c.name} onChange={() => toggle("categories", c)} />]]} />
            : !data.billers.length ? <Empty icon={Store} title="No billers found" /> : <Table rows={data.billers} rowKey={(b) => b.code} cols={[
              ["Biller", (b) => <><b>{b.name}</b>{b.state && <span className="block text-xs text-muted">{b.state}</span>}</>],
              ["Provider ID", (b) => <span className="flex items-center gap-2"><span className="font-mono text-xs text-muted">{b.provider_biller_id || "Not set"}</span><Button size="sm" variant="ghost" onClick={() => setMapping(b)}>Edit</Button></span>],
              ["On", (b) => <Switch on={b.is_active} busy={busy === b.code} label={b.name} onChange={() => toggle("billers", b)} />]]} />}
        </Panel>)}
      {mapping && <FormDialog wide={false} title="Provider ID" subtitle={mapping.name} initial={{ provider_biller_id: mapping.provider_biller_id || "" }} onClose={() => setMapping(null)} onSaved={() => { setMapping(null); reload(); }}
        save={(v) => run(`/catalogue/billers/${encodeURIComponent(mapping.code)}`, { method: "PATCH", body: v, done: "Saved." })} fields={[{ key: "provider_biller_id", label: "Biller ID at your provider", full: true, optional: true }]} />}
    </>
  );
}

/** Integrations: every outside service and whether it is working. */
export function AdminIntegrations() {
  const { data, error, reload } = useAdmin("/admin/integrations");
  return (
    <>
      <PageTitle eyebrow="Configuration" title="Integrations" text="Outside services Kredo uses or can use. Keys are set in the server's environment and are never shown here." />
      {error ? <ErrorState error={error} onRetry={reload} /> : !data ? <TableSkeleton /> : (
        <Panel bodyClass="p-0"><Table rows={data.integrations} rowKey={(r) => r.key} cols={[
          ["Service", (r) => <><b>{r.name}</b><span className="block text-sm text-muted max-w-md">{r.note}</span></>], ["Status", (r) => <Pill status={r.status} map={STATE} />],
          ["Settings", (r) => <span className="font-mono text-xs text-muted">{r.env.join(", ") || "—"}</span>, "hidden md:table-cell"], ["Code", (r) => <span className="font-mono text-xs text-subtle">{r.where}</span>, "hidden lg:table-cell"]]} /></Panel>)}
    </>
  );
}
