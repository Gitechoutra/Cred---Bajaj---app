import { useState } from "react";
import { useSearchParams } from "react-router";
import { AlertCircle, Check, CheckCircle2, KeyRound, Laptop, LogOut, Minus, ShieldCheck, Smartphone } from "lucide-react";
import { Banner, Button, Skeleton, useToast } from "../../components/ui";
import { fmtDateTime, timeAgo } from "../../utils/format";
import { useStaff } from "../StaffAuth";
import { Avatar, ErrorState, KV, Panel, PageTitle, Pill, Tabs, useAdmin } from "./kit";

const ROLE = { ADMIN: "Admin", SUPPORT: "Support", USER: "Customer" };
const ACCOUNT = {
  ACTIVE: { label: "Active", dot: "bg-[#00C594]", cls: "text-success-fg bg-success-soft border-mint-600/30" },
  SUSPENDED: { label: "Suspended", dot: "bg-[#EF4444]", cls: "text-danger-fg bg-danger-soft border-danger/30" },
};

function device(ua = "") {
  const s = String(ua);
  const os = /iPhone|iPad/.test(s) ? "iOS" : /Android/.test(s) ? "Android" : /Windows/.test(s) ? "Windows" : /Mac OS/.test(s) ? "macOS" : /Linux/.test(s) ? "Linux" : "Unknown OS";
  const br = /Edg\//.test(s) ? "Edge" : /Chrome\//.test(s) ? "Chrome" : /Firefox\//.test(s) ? "Firefox" : /Safari\//.test(s) ? "Safari" : "Browser";
  return { label: `${br} on ${os}`, mobile: /Mobile|iPhone|Android/.test(s) };
}

function Profile({ data, reload }) {
  const { api } = useStaff();
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const p = data.profile;
  const others = data.sessions.filter((s) => !s.current).length;
  const revoke = async (path, key, msg) => {
    setBusy(key);
    const r = await api(path, { method: "POST" });
    setBusy("");
    if (!r.ok) { toast("error", r.message); return; }
    toast("success", msg(r.data.revoked));
    reload();
  };
  return (
    <div className="grid xl:grid-cols-[380px_minmax(0,1fr)] gap-4 items-start">
      <Panel title="Your profile">
        <div className="flex items-center gap-3 mb-4">
          <Avatar name={p.full_name} email={p.email} size="lg" />
          <div className="min-w-0"><p className="font-bold text-fg truncate">{p.full_name}</p><p className="text-sm text-muted truncate">{p.email}</p></div>
        </div>
        <KV k="Role" v={ROLE[p.role]} />
        <KV k="Status" v={<Pill status={p.status} map={ACCOUNT} />} />
        <KV k="Last sign-in" v={p.last_login ? fmtDateTime(p.last_login) : "—"} />
        <KV k="Password last set" v={p.password_set_at ? fmtDateTime(p.password_set_at) : "—"} />
        <KV k="Account created" v={fmtDateTime(p.created_on)} />
        <div className="mt-4 rounded-2xl border border-line bg-surface-2/60 p-3.5 text-xs text-muted flex gap-2.5">
          <KeyRound className="w-4 h-4 shrink-0 text-gold-fg" aria-hidden />
          <span>Name, email and password for staff accounts are managed on the server in <span className="font-mono text-fg">{p.managed_by}</span> and applied on restart, so they can't be changed here.</span>
        </div>
      </Panel>
      <Panel title="Signed-in devices" subtitle="Admin sessions that are active right now." actions={
        <Button size="sm" variant="secondary" disabled={!others || !!busy} loading={busy === "others"}
          onClick={() => revoke("/admin/settings/sessions/revoke-others", "others", (n) => `Signed out ${n} other device${n === 1 ? "" : "s"}.`)}>
          <LogOut className="w-3.5 h-3.5" aria-hidden />Sign out other devices
        </Button>
      } bodyClass="p-0">
        <ul>
          {data.sessions.map((s) => {
            const d = device(s.user_agent);
            const Icon = d.mobile ? Smartphone : Laptop;
            return (
              <li key={s.id} className="flex items-center gap-3 px-5 py-4 border-b border-line/60 last:border-0">
                <span className="w-10 h-10 rounded-xl bg-surface-2 border border-line flex items-center justify-center text-muted shrink-0"><Icon className="w-4 h-4" aria-hidden /></span>
                <div className="min-w-0 flex-1">
                  <p className="font-semibold text-fg">{d.label}{s.current && <span className="ml-2 text-[11px] font-semibold text-accent bg-accent-soft px-1.5 py-0.5 rounded-md">This device</span>}</p>
                  <p className="text-xs text-muted truncate">{s.ip_address || "Unknown IP"} · active {timeAgo(s.last_active_at)} · signed in {fmtDateTime(s.created_on)}</p>
                </div>
                {!s.current && (
                  <Button size="sm" variant="ghost" disabled={!!busy} loading={busy === s.id}
                    onClick={() => revoke(`/admin/settings/sessions/${s.id}/revoke`, s.id, () => "Device signed out.")}>Sign out</Button>
                )}
              </li>
            );
          })}
        </ul>
      </Panel>
    </div>
  );
}

function Roles({ data }) {
  const roles = data.roles;
  return (
    <div className="space-y-4">
      <Panel title="Roles & permissions" subtitle="What each role can do. Enforced by the server on every request — the console only hides what a role can't use." bodyClass="p-0">
        <div className="overflow-x-auto">
          <table className="w-full text-sm min-w-[620px]">
            <thead><tr className="text-left text-[11px] uppercase tracking-wider text-muted border-b border-line">
              <th scope="col" className="px-5 py-3 font-semibold">Area</th><th scope="col" className="px-3 py-3 font-semibold">Permission</th>
              {roles.map((r) => <th key={r.key} scope="col" className="px-3 py-3 font-semibold text-center">{r.label}</th>)}
            </tr></thead>
            <tbody>
              {data.permissions.map((p, i) => (
                <tr key={i} className="border-b border-line/60 last:border-0">
                  <td className="px-5 py-3 font-semibold text-fg whitespace-nowrap">{p.area}</td>
                  <td className="px-3 py-3 text-muted">{p.what}</td>
                  {roles.map((r) => (
                    <td key={r.key} className="px-3 py-3 text-center">
                      {p[r.key] ? <Check className="w-4 h-4 text-success-fg inline" aria-label="Allowed" /> : <Minus className="w-4 h-4 text-subtle inline" aria-label="Not allowed" />}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Staff accounts" subtitle="Admin and Support accounts. Add or change them in the backend .env (ADMIN_* / SUPPORT_*) and restart." bodyClass="p-0">
        <ul>
          {data.staff.map((s) => (
            <li key={s.user_id} className="flex items-center gap-3 px-5 py-3.5 border-b border-line/60 last:border-0">
              <Avatar name={s.full_name} email={s.email} size="sm" />
              <div className="min-w-0 flex-1"><p className="font-semibold text-fg truncate">{s.full_name}</p><p className="text-xs text-muted truncate">{s.email}</p></div>
              <span className="text-xs font-semibold text-muted bg-surface-2 border border-line px-2 py-1 rounded-lg">{ROLE[s.role]}</span>
              <span className="hidden sm:block text-xs text-muted w-36 text-right">{s.last_login ? `Seen ${timeAgo(s.last_login)}` : "Never signed in"}</span>
              <Pill status={s.status} map={ACCOUNT} />
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

function System({ data }) {
  const bad = data.system.filter((s) => !s.ok).length;
  return (
    <div className="space-y-4">
      {bad > 0 && <Banner tone="warn">{bad} integration{bad === 1 ? " is" : "s are"} not configured. Those features stay unavailable to customers until it's set up — nothing is simulated.</Banner>}
      <Panel title="System configuration" subtitle="Read from the server's environment. Secrets are never sent to the browser — only whether each one is set." bodyClass="p-0">
        <ul>
          {data.system.map((s) => (
            <li key={s.key} className="flex items-start gap-3 px-5 py-4 border-b border-line/60 last:border-0">
              {s.ok ? <CheckCircle2 className="w-5 h-5 text-success-fg shrink-0 mt-0.5" aria-label="Configured" /> : <AlertCircle className="w-5 h-5 text-warning-fg shrink-0 mt-0.5" aria-label="Not configured" />}
              <div className="min-w-0 flex-1">
                <p className="font-semibold text-fg">{s.label}</p>
                <p className="text-xs text-subtle font-mono mt-0.5 break-all">{s.hint}</p>
              </div>
              <span className={`text-sm text-right max-w-[50%] break-words ${s.ok ? "text-fg" : "text-warning-fg"}`}>{s.value || "—"}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}

export function AdminSettings() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "profile";
  const { data, error, loading, reload } = useAdmin("/admin/settings");
  return (
    <>
      <PageTitle eyebrow="Admin" title="Settings" text="Your account and devices, who can do what, and how the platform is configured." />
      <div className="mb-5">
        <Tabs id="settings" label="Settings sections" value={tab} onChange={(t) => setParams(t === "profile" ? {} : { tab: t }, { replace: true })} tabs={[
          { key: "profile", label: "Profile & security" }, { key: "roles", label: "Roles & permissions" }, { key: "system", label: "System" },
        ]} />
      </div>
      {error ? <ErrorState error={error} onRetry={reload} />
        : loading && !data ? <Skeleton className="h-96 rounded-[22px]" />
        : tab === "roles" ? <Roles data={data} />
        : tab === "system" ? <System data={data} />
        : <Profile data={data} reload={reload} />}
      <p className="mt-6 text-xs text-subtle flex items-center gap-1.5"><ShieldCheck className="w-3.5 h-3.5" aria-hidden />Every change made in the console is written to the audit log.</p>
    </>
  );
}
