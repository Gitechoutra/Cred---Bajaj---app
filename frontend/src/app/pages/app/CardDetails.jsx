import { useState } from "react";
import { useAuth } from "../../context/AuthContext";
import { Banner, Button, Field, ModalShell, inputCls } from "../../components/ui";

const NETWORKS = [["VISA", "Visa"], ["MASTERCARD", "Mastercard"], ["RUPAY", "RuPay"], ["AMEX", "American Express"], ["DINERS", "Diners Club"]];
const KEYS = ["nickname", "network", "holder_name", "expiry_month", "expiry_year", "credit_limit", "statement_day", "due_day"];

/** Card details the customer fills in (never the card number or CVV). */
export function CardDetailsDialog({ card, onClose, onSaved }) {
  const { api } = useAuth();
  const [f, setF] = useState(Object.fromEntries(KEYS.map((k) => [k, card[k] ?? ""])));
  const [errors, setErrors] = useState({});
  const [banner, setBanner] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k, clean = (v) => v) => (e) => { const v = clean(e.target.value); setF((x) => ({ ...x, [k]: v })); setErrors((x) => ({ ...x, [k]: "" })); };
  const digits = (n) => (v) => v.replace(/\D/g, "").slice(0, n);
  const year = new Date().getFullYear();

  const save = async (e) => {
    e.preventDefault();
    // Only what changed is sent, so an untouched field can't be rejected.
    const body = Object.fromEntries(KEYS.filter((k) => String(f[k] ?? "") !== String(card[k] ?? "")).map((k) => [k, String(f[k]).trim() || null]));
    if (body.credit_limit) body.credit_limit = body.credit_limit.replace(/,/g, "");
    if (!Object.keys(body).length) { onClose(); return; }
    setBusy(true); setBanner("");
    const r = await api(`/cards/${card.card_id}`, { method: "PATCH", body });
    setBusy(false);
    if (r.ok) onSaved("Card details saved.");
    else if (r.code === "VALIDATION_ERROR" && Object.keys(r.errors).length) setErrors(r.errors);
    else setBanner(r.message);
  };
  const input = (k, label, props = {}, clean, hint) => (
    <Field label={label} error={errors[k]} hint={hint} optional>
      {(p) => <input {...p} {...props} className={inputCls(errors[k])} value={f[k]} onChange={set(k, clean)} />}
    </Field>
  );
  const select = (k, label, opts) => (
    <Field label={label} error={errors[k]} optional>
      {(p) => <select {...p} className={inputCls(errors[k])} value={f[k]} onChange={set(k)}>
        <option value="">—</option>{opts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>}
    </Field>
  );
  return (
    <ModalShell wide title="Card details" subtitle={`${card.provider.name} ${card.masked_number}`} busy={busy} onClose={onClose}>
      <form onSubmit={save} noValidate className="space-y-4">
        {banner && <Banner tone="error">{banner}</Banner>}
        <div className="grid sm:grid-cols-2 gap-4">
          {input("nickname", "Nickname", { maxLength: 40, placeholder: "e.g. Travel card" })}
          {select("network", "Network", NETWORKS)}
          {input("holder_name", "Name on card", { maxLength: 80, autoComplete: "off" })}
          {input("credit_limit", "Credit limit (₹)", { inputMode: "decimal", placeholder: "2,00,000" }, (v) => v.replace(/[^\d.,]/g, ""))}
          {select("expiry_month", "Expiry month", Array.from({ length: 12 }, (_, i) => [i + 1, String(i + 1).padStart(2, "0")]))}
          {select("expiry_year", "Expiry year", Array.from({ length: 21 }, (_, i) => [year + i, year + i]))}
          {input("statement_day", "Statement day", { inputMode: "numeric", placeholder: "1 to 31" }, digits(2), "Day of the month")}
          {input("due_day", "Due day", { inputMode: "numeric", placeholder: "1 to 31" }, digits(2), "Day of the month")}
        </div>
        <p className="text-xs text-muted">Don't enter your card number or CVV anywhere in Kredo.</p>
        <div className="flex gap-2">
          <Button variant="secondary" className="flex-1" onClick={onClose} disabled={busy}>Cancel</Button>
          <Button type="submit" className="flex-1" loading={busy}>Save</Button>
        </div>
      </form>
    </ModalShell>
  );
}
