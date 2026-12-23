import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "motion/react";
import {
  AlertTriangle, CameraOff, CheckCircle2, Copy, ExternalLink, ImageUp, Info, Link2, ScanLine, ShieldCheck, Smartphone, Star, Zap, ZapOff,
} from "lucide-react";
import jsQR from "jsqr";
import { useAuth } from "../../context/AuthContext";
import { fmtDateTime, fmtINR } from "../../utils/format";
import { buildUpiLink, classifyQr, isValidUpiAmount, isValidVpa, upiFromId } from "../../utils/upi";
import { Badge, Banner, Button, Card, Field, inputCls, useToast } from "../../components/ui";
import { PageHeader } from "./AppShell";

/**
 * Scanner: reads a UPI QR (camera or image), shows who is being paid, and hands the
 * payment to a UPI app on the device. Kredo does not move UPI money itself — that
 * needs NPCI approval as a UPI app — so it records the hand-off, never a result.
 */
export function ScannerPage() {
  const toast = useToast();
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const streamRef = useRef(null);
  const rafRef = useRef(null);
  const detectorRef = useRef(null);
  const [camState, setCamState] = useState("idle");   // idle | starting | scanning | denied | unavailable | insecure
  const [result, setResult] = useState(null);
  const [torch, setTorch] = useState({ supported: false, on: false });
  const [historyVersion, setHistoryVersion] = useState(0);

  const stop = useCallback(() => {
    cancelAnimationFrame(rafRef.current);
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  const onDecoded = useCallback((text) => {
    stop();
    if (navigator.vibrate) navigator.vibrate(40);
    setResult(classifyQr(text));
    setCamState("idle");
  }, [stop]);

  const tick = useCallback(async () => {
    const v = videoRef.current;
    if (!v || !streamRef.current) return;
    if (v.readyState >= 2) {
      try {
        if (detectorRef.current) {
          const codes = await detectorRef.current.detect(v);
          if (codes[0]?.rawValue) return onDecoded(codes[0].rawValue);
        } else {
          const c = canvasRef.current;
          const w = Math.min(v.videoWidth, 720), h = Math.round((v.videoHeight / v.videoWidth) * w);
          c.width = w; c.height = h;
          const ctx = c.getContext("2d", { willReadFrequently: true });
          ctx.drawImage(v, 0, 0, w, h);
          const code = jsQR(ctx.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: "dontInvert" });
          if (code?.data) return onDecoded(code.data);
        }
      } catch { /* keep scanning */ }
    }
    rafRef.current = requestAnimationFrame(tick);
  }, [onDecoded]);

  const start = useCallback(async () => {
    setResult(null);
    if (!window.isSecureContext) { setCamState("insecure"); return; }
    if (!navigator.mediaDevices?.getUserMedia) { setCamState("unavailable"); return; }
    setCamState("starting");
    for (let i = 0; i < 30 && !videoRef.current; i++) await new Promise((r) => setTimeout(r, 50));
    if (!videoRef.current) { setCamState("idle"); return; }
    try {
      if ("BarcodeDetector" in window) {
        const formats = await window.BarcodeDetector.getSupportedFormats?.();
        if (!formats || formats.includes("qr_code")) detectorRef.current = new window.BarcodeDetector({ formats: ["qr_code"] });
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } }, audio: false,
      });
      streamRef.current = stream;
      const track = stream.getVideoTracks()[0];
      setTorch({ supported: !!track.getCapabilities?.().torch, on: false });
      videoRef.current.srcObject = stream;
      await videoRef.current.play();
      setCamState("scanning");
      rafRef.current = requestAnimationFrame(tick);
    } catch (e) {
      stop();
      setCamState(e?.name === "NotAllowedError" ? "denied" : "unavailable");
    }
  }, [tick, stop]);

  useEffect(() => stop, [stop]);
  useEffect(() => {
    const onHide = () => { if (document.hidden) { stop(); setCamState("idle"); } };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, [stop]);

  const toggleTorch = async () => {
    const track = streamRef.current?.getVideoTracks()[0];
    if (!track) return;
    try { await track.applyConstraints({ advanced: [{ torch: !torch.on }] }); setTorch((t) => ({ ...t, on: !t.on })); }
    catch { toast("error", "Torch isn't available on this camera."); }
  };

  const fromImage = async (file) => {
    if (!file) return;
    if (!file.type.startsWith("image/") || file.size > 8 * 1024 * 1024) { toast("error", "Choose an image under 8 MB."); return; }
    stop();
    try {
      const bmp = await createImageBitmap(file);
      const scale = Math.min(1, 1280 / Math.max(bmp.width, bmp.height));
      const w = Math.round(bmp.width * scale), h = Math.round(bmp.height * scale);
      const c = canvasRef.current; c.width = w; c.height = h;
      const ctx = c.getContext("2d", { willReadFrequently: true });
      ctx.drawImage(bmp, 0, 0, w, h);
      const code = jsQR(ctx.getImageData(0, 0, w, h).data, w, h, { inversionAttempts: "attemptBoth" });
      if (code?.data) onDecoded(code.data);
      else { toast("error", "No QR code found in that image."); setCamState("idle"); }
    } catch { toast("error", "Couldn't read that image."); }
  };

  return (
    <>
      <PageHeader title="Scan & pay" text="Scan a UPI QR code, or enter a UPI ID, and pay from your UPI app." />
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_380px] gap-6 items-start">
        <Card className="p-4 sm:p-6">
          <>
            {!result ? (
              <motion.div key="cam" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="space-y-4">
                <div className="relative aspect-square w-full max-w-sm mx-auto rounded-3xl overflow-hidden bg-ink-950 ring-1 ring-line">
                  <video ref={videoRef} playsInline muted className={`w-full h-full object-cover ${camState === "scanning" ? "" : "opacity-0"}`} />
                  {camState === "scanning" && (
                    <>
                      <div className="absolute inset-[14%] pointer-events-none">
                        <div className="absolute inset-0 rounded-2xl" style={{ boxShadow: "0 0 0 9999px rgba(10,15,13,0.5)" }} />
                        {["top-0 left-0 border-t-4 border-l-4 rounded-tl-2xl", "top-0 right-0 border-t-4 border-r-4 rounded-tr-2xl",
                          "bottom-0 left-0 border-b-4 border-l-4 rounded-bl-2xl", "bottom-0 right-0 border-b-4 border-r-4 rounded-br-2xl"]
                          .map((c) => <span key={c} className={`absolute w-10 h-10 border-mint-500 ${c}`} />)}
                        <motion.div className="absolute left-3 right-3 h-0.5 rounded-full bg-mint-400/80"
                          initial={{ top: "6%" }} animate={{ top: ["6%", "94%", "6%"] }} transition={{ duration: 2.4, repeat: Infinity, ease: [0.65, 0, 0.35, 1] }} />
                      </div>
                      {torch.supported && (
                        <button type="button" onClick={toggleTorch} aria-label={torch.on ? "Turn torch off" : "Turn torch on"}
                          className="absolute bottom-4 right-4 w-11 h-11 rounded-full bg-black/60 border border-white/20 flex items-center justify-center text-white">
                          {torch.on ? <ZapOff className="w-5 h-5" /> : <Zap className="w-5 h-5" />}
                        </button>
                      )}
                      <button type="button" onClick={() => { stop(); setCamState("idle"); }}
                        className="absolute bottom-4 left-4 h-11 px-4 rounded-full bg-black/60 border border-white/20 text-white text-sm font-semibold">Stop</button>
                    </>
                  )}
                  {camState !== "scanning" && <CameraMessage state={camState} onStart={start} />}
                </div>
                <p className="text-center text-xs text-muted">Point the camera at a UPI QR code — it scans automatically.</p>
                <label className="flex items-center justify-center gap-2 w-full max-w-sm mx-auto h-12 px-4 rounded-[var(--radius-control)] border border-line-strong bg-surface text-sm font-semibold text-fg hover:bg-surface-2 cursor-pointer">
                  <ImageUp className="w-4 h-4" aria-hidden /> Upload QR image
                  <input type="file" accept="image/*" className="sr-only" onChange={(e) => { fromImage(e.target.files?.[0]); e.target.value = ""; }} />
                </label>
                <UpiIdForm onSubmit={(r) => { stop(); setCamState("idle"); setResult(r); }} />
              </motion.div>
            ) : (
              <motion.div key="res" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
                <ScanResult result={result} onScanAgain={() => { const manual = result.manual; setResult(null); if (!manual) start(); }}
                  onHandedOff={() => setHistoryVersion((v) => v + 1)} />
              </motion.div>
            )}
          </>
          <canvas ref={canvasRef} className="hidden" />
        </Card>

        <div className="space-y-4">
          <RecentPayees version={historyVersion} onPay={(r) => { stop(); setCamState("idle"); setResult(r); }} />
          <div className="flex items-start gap-2 text-xs text-muted leading-relaxed">
            <Info className="w-4 h-4 mt-0.5 shrink-0" aria-hidden />
            <span>Kredo reads the QR and opens your UPI app (Google Pay, PhonePe, BHIM…) to complete the payment. UPI
              payments inside Kredo would need NPCI approval as a UPI app and aren't enabled.</span>
          </div>
        </div>
      </div>
    </>
  );
}

/** Pay to a UPI ID typed by hand. The format is checked here; the UPI app shows the real name before paying. */
function UpiIdForm({ onSubmit }) {
  const [f, setF] = useState({ vpa: "", amount: "", note: "" });
  const [errors, setErrors] = useState({});
  const set = (k, v) => { setF((x) => ({ ...x, [k]: v })); setErrors((e) => ({ ...e, [k]: "" })); };
  const submit = (e) => {
    e.preventDefault();
    const errs = {};
    if (!isValidVpa(f.vpa)) errs.vpa = "Enter a UPI ID like name@bank.";
    if (!isValidUpiAmount(f.amount)) errs.amount = "Enter an amount (up to 2 decimals).";
    setErrors(errs);
    if (!Object.keys(errs).length) onSubmit(upiFromId(f.vpa, f.amount, f.note));
  };
  return (
    <form onSubmit={submit} noValidate className="w-full max-w-sm mx-auto pt-4 mt-2 border-t border-line space-y-3">
      <p className="text-sm font-semibold text-fg">Or pay to a UPI ID</p>
      <Field label="UPI ID" error={errors.vpa}>
        {(p) => <input {...p} className={inputCls(errors.vpa)} value={f.vpa} placeholder="name@bank" autoCapitalize="none" autoComplete="off" spellCheck={false}
          inputMode="email" maxLength={120} onChange={(e) => set("vpa", e.target.value.trim())} />}
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Amount (₹)" error={errors.amount}>
          {(p) => <input {...p} className={`${inputCls(errors.amount)} tabular`} value={f.amount} inputMode="decimal" placeholder="0"
            onChange={(e) => set("amount", e.target.value.replace(/[^\d.]/g, ""))} />}
        </Field>
        <Field label="Note" optional>
          {(p) => <input {...p} className={inputCls()} value={f.note} maxLength={60} onChange={(e) => set("note", e.target.value)} />}
        </Field>
      </div>
      <Button type="submit" variant="secondary" className="w-full">Review payment</Button>
    </form>
  );
}

function CameraMessage({ state, onStart }) {
  const msg = {
    idle: ["Ready to scan", "Start the camera, or upload a photo of the QR code."],
    starting: ["Starting camera…", "Allow camera access when your browser asks."],
    denied: ["Camera permission denied", "Allow camera access in your browser's site settings, or upload a QR image."],
    unavailable: ["No camera available", "This device or browser can't open a camera. Upload a QR image instead."],
    insecure: ["Camera needs HTTPS", "Open the app over https:// (or localhost) to use the camera."],
  }[state] || ["", ""];
  return (
    <div className="absolute inset-0 flex flex-col items-center justify-center text-center p-6 text-white">
      {state === "starting" ? <ScanLine className="w-9 h-9 text-mint-400 animate-pulse" aria-hidden />
        : state === "idle" ? <ScanLine className="w-9 h-9 text-mint-400" aria-hidden /> : <CameraOff className="w-9 h-9 text-neutral-400" aria-hidden />}
      <p className="text-sm font-semibold mt-3">{msg[0]}</p>
      <p className="text-xs text-neutral-400 mt-1 max-w-[16rem]">{msg[1]}</p>
      {state !== "starting" && state !== "insecure" && <Button size="sm" className="mt-4" onClick={onStart}>Start camera</Button>}
    </div>
  );
}

function ScanResult({ result, onScanAgain, onHandedOff }) {
  const toast = useToast();
  const { api } = useAuth();
  const [amount, setAmount] = useState("");
  const [err, setErr] = useState("");
  const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);

  if (result.kind === "upi") {
    const p = result.payee;
    const pay = () => {
      if (!p.amount && !isValidUpiAmount(amount)) { setErr("Enter a valid amount (up to 2 decimals)."); return; }
      const link = buildUpiLink(result, p.amount ? null : amount);
      if (!link) { setErr("Couldn't prepare this payment."); return; }
      // Open the UPI app first, in this same tap: phones (iPhone Safari especially) refuse to open another app once
      // the page has waited for something. The note for history is sent alongside and is saved as Unconfirmed —
      // Kredo never learns the result, so it never shows the payment as successful and gives no coins for it.
      window.location.href = link;
      Promise.resolve(api("/scan/payments", { method: "POST", body: { payee_vpa: p.vpa, payee_name: p.name, merchant_code: p.merchantCode,
        amount: p.amount || amount || null, note: p.note } })).catch(() => {}).finally(onHandedOff);
    };
    const initials = (p.name || p.vpa).split(/[\s@.]/).filter(Boolean).slice(0, 2).map((s) => s[0]).join("").toUpperCase();
    return (
      <div className="space-y-4 max-w-md mx-auto">
        <div className="rounded-3xl border border-line bg-surface-2 p-6 text-center">
          <div className="w-16 h-16 mx-auto rounded-full bg-mint-600 text-on-primary flex items-center justify-center text-lg font-bold">{initials}</div>
          <p className="text-xs text-muted mt-4">Paying</p>
          <p className="text-lg font-bold text-fg break-words">{p.name || (result.manual ? "UPI ID" : "Unnamed payee")}</p>
          <p className="text-sm text-muted font-mono break-all">{p.vpa}</p>
          <div className="flex items-center justify-center gap-2 mt-2">
            <FavouriteToggle vpa={p.vpa} name={p.name} />
            {p.merchantCode && <Badge tone="success">Merchant</Badge>}
            {!p.name && <Badge tone="warning">{result.manual ? "Check the name in your UPI app" : "No name in QR"}</Badge>}
          </div>
          {p.amount ? (
            <p className="text-3xl font-extrabold text-fg mt-5 tabular">{fmtINR(p.amount)}</p>
          ) : (
            <div className="mt-5 text-left">
              <Field label="Amount (₹)" error={err}>
                {(fp) => <input {...fp} className={`${inputCls(err)} text-2xl font-bold text-center tabular`} inputMode="decimal" autoFocus placeholder="0"
                  value={amount} onChange={(e) => { setAmount(e.target.value.replace(/[^\d.]/g, "")); setErr(""); }} />}
              </Field>
            </div>
          )}
          {p.note && <p className="text-xs text-muted mt-3">Note: {p.note}</p>}
        </div>
        <Banner tone="warn" icon={ShieldCheck}>Check the payee name and UPI ID before paying. Your UPI app asks for your UPI PIN — never share it, and never scan a QR to <i>receive</i> money.</Banner>
        {isMobile ? (
          <Button className="w-full" size="lg" onClick={pay}><Smartphone className="w-4 h-4" aria-hidden /> Pay with UPI app</Button>
        ) : (
          <div className="space-y-2">
            <Banner icon={Smartphone}>UPI apps open on your phone. Scan this code with your phone's UPI app, or copy the UPI ID.</Banner>
            <Button variant="secondary" className="w-full" onClick={() => navigator.clipboard?.writeText(p.vpa).then(() => toast("success", "UPI ID copied."))}>
              <Copy className="w-4 h-4" aria-hidden /> Copy UPI ID
            </Button>
          </div>
        )}
        <Button variant="ghost" className="w-full" onClick={onScanAgain}><ScanLine className="w-4 h-4" aria-hidden /> {result.manual ? "Pay someone else" : "Scan another code"}</Button>
      </div>
    );
  }

  return (
    <div className="space-y-4 max-w-md mx-auto">
      <div className="rounded-3xl border border-line bg-surface-2 p-6">
        {result.kind === "invalid-upi" ? (
          <div className="text-center">
            <AlertTriangle className="w-10 h-10 text-warning mx-auto" aria-hidden />
            <p className="font-bold text-fg mt-3">Not a valid UPI payment code</p>
            <p className="text-sm text-muted mt-1">{result.reason} Don't pay using this code.</p>
          </div>
        ) : result.kind === "url" ? (
          <div className="space-y-3">
            <p className="flex items-center gap-2 font-bold text-fg"><Link2 className="w-4 h-4 text-accent" aria-hidden /> This QR contains a link</p>
            <p className="text-sm text-fg break-all font-mono bg-surface rounded-xl p-3 border border-line">{result.url}</p>
            <Banner tone="warn" icon={AlertTriangle}>Only open links you trust. Kredo never asks for your MPIN, OTP or card details on other sites.</Banner>
            <a href={result.url} target="_blank" rel="noopener noreferrer nofollow"
              className="flex items-center justify-center gap-2 w-full h-12 rounded-[var(--radius-control)] border border-line-strong bg-surface text-sm font-semibold text-fg hover:bg-surface-2">
              Open {result.host} <ExternalLink className="w-3.5 h-3.5" aria-hidden />
            </a>
          </div>
        ) : (
          <div className="space-y-3">
            <p className="flex items-center gap-2 font-bold text-fg"><CheckCircle2 className="w-4 h-4 text-accent" aria-hidden /> QR scanned</p>
            <p className="text-sm text-fg break-words whitespace-pre-wrap bg-surface rounded-xl p-3 border border-line">{result.text || "(empty)"}</p>
            <p className="text-xs text-muted">This isn't a UPI payment code.</p>
            <Button variant="secondary" size="sm" onClick={() => navigator.clipboard?.writeText(result.text).then(() => toast("success", "Copied."))}>
              <Copy className="w-3.5 h-3.5" aria-hidden /> Copy text
            </Button>
          </div>
        )}
      </div>
      <Button className="w-full" onClick={onScanAgain}><ScanLine className="w-4 h-4" aria-hidden /> Scan again</Button>
    </div>
  );
}

/* Starred UPI IDs, shared by the payee card and the side panel (one list per page visit). */
const favStore = { list: null, listeners: new Set() };
const setFavs = (list) => { favStore.list = list; favStore.listeners.forEach((f) => f(list)); };
function useFavourites() {
  const { api } = useAuth();
  const toast = useToast();
  const [list, setList] = useState(favStore.list);
  useEffect(() => {
    favStore.listeners.add(setList);
    if (favStore.list === null) api("/scan/favourites").then((r) => setFavs(r.ok ? r.data.favourites : []));
    return () => favStore.listeners.delete(setList);
  }, [api]);
  const toggle = async (vpa, name) => {
    const had = (favStore.list || []).find((f) => f.payee_vpa === vpa);
    const r = had ? await api(`/scan/favourites/${had.id}`, { method: "DELETE" })
      : await api("/scan/favourites", { method: "POST", body: { payee_vpa: vpa, payee_name: name || null } });
    if (!r.ok) { toast("error", r.message); return; }
    setFavs(had ? favStore.list.filter((f) => f.id !== had.id) : [r.data.favourite, ...(favStore.list || []).filter((f) => f.payee_vpa !== vpa)]);
  };
  return { list, toggle, isFav: (vpa) => !!(list || []).find((f) => f.payee_vpa === vpa) };
}

function FavouriteToggle({ vpa, name, className = "" }) {
  const { isFav, toggle } = useFavourites();
  const on = isFav(vpa);
  return (
    <button type="button" onClick={() => toggle(vpa, name)} aria-pressed={on} aria-label={on ? `Remove ${name || vpa} from favourites` : `Add ${name || vpa} to favourites`}
      className={`inline-flex items-center justify-center w-11 h-11 -m-1.5 rounded-full hover:bg-surface-2 ${className}`}>
      <Star className={`w-[18px] h-[18px] transition-colors ${on ? "fill-gold-300 text-gold-300" : "text-subtle"}`} aria-hidden />
    </button>
  );
}

const initialsOf = (name, vpa) => (name || vpa).split(/[\s@.]/).filter(Boolean).slice(0, 2).map((x) => x[0]).join("").toUpperCase();

/** Favourites and recent contacts. Tapping one fills in a new payment to them (the amount is asked again). */
function RecentPayees({ version, onPay }) {
  const { api } = useAuth();
  const { list: favs } = useFavourites();
  const [rows, setRows] = useState(null);
  useEffect(() => { api("/scan/payments?limit=30").then((r) => setRows(r.ok ? r.data.payments : [])); }, [api, version]);
  // One row per UPI ID: the latest hand-off to it.
  const recent = (rows || []).filter((r, i, all) => all.findIndex((x) => x.payee_vpa === r.payee_vpa) === i).slice(0, 6);
  const payTo = (vpa) => onPay(upiFromId(vpa, "", ""));
  const Row = ({ vpa, name, right }) => (
    <li className="py-2 flex items-center gap-3">
      <button type="button" onClick={() => payTo(vpa)} aria-label={`Pay ${name || vpa}`}
        className="flex-1 min-w-0 flex items-center gap-3 text-left min-h-[44px] rounded-xl -mx-1 px-1 hover:bg-surface-2/60">
        <span className="w-9 h-9 rounded-full bg-accent-soft text-accent text-xs font-bold flex items-center justify-center shrink-0" aria-hidden>{initialsOf(name, vpa)}</span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold text-fg truncate">{name || vpa}</span>
          <span className="block text-xs text-muted font-mono truncate">{vpa}</span>
        </span>
        {right}
      </button>
      <FavouriteToggle vpa={vpa} name={name} />
    </li>
  );
  return (
    <Card className="p-5 space-y-5">
      <div>
        <h2 className="font-bold text-fg">Favourites</h2>
        {favs === null ? <p className="text-sm text-muted mt-2">Loading…</p> : favs.length === 0 ? (
          <p className="text-sm text-muted mt-2">Tap the star next to a payee to keep them here.</p>
        ) : <ul className="divide-y divide-line mt-1">{favs.map((f) => <Row key={f.id} vpa={f.payee_vpa} name={f.payee_name} />)}</ul>}
      </div>
      <div>
        <h2 className="font-bold text-fg">Recent</h2>
        {rows === null ? <p className="text-sm text-muted mt-2">Loading…</p> : recent.length === 0 ? (
          <p className="text-sm text-muted mt-2">Payees you scan will appear here.</p>
        ) : (
          <ul className="divide-y divide-line mt-1">
            {recent.map((r) => (
              <Row key={r.id} vpa={r.payee_vpa} name={r.payee_name} right={
                <span className="text-right shrink-0">
                  <span className="block text-sm text-fg tabular">{r.amount ? fmtINR(r.amount) : "—"}</span>
                  <span className="block text-xs text-subtle" title={fmtDateTime(r.created_at)}>Unconfirmed</span>
                </span>} />
            ))}
          </ul>
        )}
        <p className="text-xs text-muted mt-3">Payments finish in your UPI app, so Kredo can't confirm them. They stay marked Unconfirmed and earn no coins.</p>
      </div>
    </Card>
  );
}
