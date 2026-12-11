import { useState } from "react";
import { ModalShell, Spinner } from "./ui";
import { PinPad } from "./PinPad";

/** Asks for the MPIN before money moves. `onSubmit(mpin)` resolves to an error message (asks again) or
 *  nothing (the parent closes the dialog). The MPIN is never kept. */
export function MpinDialog({ title = "Enter your MPIN", subtitle, onSubmit, onClose }) {
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (value) => {
    setBusy(true); setError("");
    const message = await onSubmit(value);
    setPin(""); setBusy(false);
    if (message) setError(message);
  };
  return (
    <ModalShell title={title} subtitle={subtitle} onClose={onClose} busy={busy}>
      <PinPad compact value={pin} onChange={(v) => { setPin(v); if (v) setError(""); }} onComplete={submit} disabled={busy} error={error} />
      <div className="min-h-6 mt-4 text-sm text-center" aria-live="assertive">
        {busy ? <Spinner label="Checking" /> : error ? <span className="text-danger-fg font-medium">{error}</span> : <span className="text-muted">This approves the payment.</span>}
      </div>
    </ModalShell>
  );
}
