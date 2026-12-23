import { useCallback, useEffect, useRef, useState } from "react";
import { Gift, Hourglass, Loader2, Sparkles } from "lucide-react";
import { useAuth } from "../../context/AuthContext";
import { fmtDate } from "../../utils/format";
import { Badge, Banner, Button, Card, EmptyState, Skeleton, useToast } from "../../components/ui";

const pts = (n) => `${Number(n).toLocaleString("en-IN")} Kredo Coin${Math.abs(n) === 1 ? "" : "s"}`;
const day = (iso) => fmtDate(iso.slice(0, 10));
const STATUS = { EXPIRED: ["neutral", "Expired"], VOID: ["neutral", "Payment refunded"] };

/** Scratch cards earned on paid bills. What a card holds comes from the server, only when it is scratched. */
export function ScratchCards({ onChange }) {
  const { api } = useAuth();
  const [d, setD] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    const r = await api("/rewards/cards");
    if (!r.ok) { setError(r.message); return; }
    setError(""); setD(r.data);
  }, [api]);
  useEffect(() => { load(); }, [load]);

  if (error) return <Banner tone="error" action={<Button size="sm" variant="secondary" onClick={load}>Retry</Button>}>{error}</Banner>;
  if (!d) return <Skeleton className="h-48" />;
  if (!d.cards.length) return <EmptyState icon={Gift} title="No scratch cards yet" text="When a scratch card offer is running, a paid bill can earn you one." />;
  const done = (card) => { setD((x) => ({ ...x, cards: x.cards.map((c) => (c.id === card.id ? card : c)), to_scratch: Math.max(0, x.to_scratch - 1) })); onChange?.(); };
  return (
    <div className="space-y-4">
      {d.points_won > 0 && <p className="text-sm text-muted">You have won {pts(d.points_won)} from scratch cards.</p>}
      <ul className="grid grid-cols-1 xs:grid-cols-2 lg:grid-cols-3 gap-4">
        {d.cards.map((c) => <li key={c.id}><ScratchCard card={c} onScratched={done} /></li>)}
      </ul>
    </div>
  );
}

function ScratchCard({ card, onScratched }) {
  const { api } = useAuth();
  const toast = useToast();
  const canvas = useRef(null);
  const asked = useRef(false);
  const [result, setResult] = useState(null);         // the server's answer
  const [busy, setBusy] = useState(false);
  const [cleared, setCleared] = useState(false);

  const reveal = useCallback(async () => {
    if (asked.current) return;
    asked.current = true;
    setBusy(true);
    const r = await api(`/rewards/cards/${card.id}/scratch`, { method: "POST" });
    setBusy(false);
    if (!r.ok) { asked.current = false; toast("error", r.message); return; }
    setResult(r.data.card);
  }, [api, card.id, toast]);

  // Paint the cover once.
  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext?.("2d");
    if (!ctx) return;
    const { width, height } = el.getBoundingClientRect();
    el.width = Math.max(1, Math.round(width));
    el.height = Math.max(1, Math.round(height));
    const g = ctx.createLinearGradient(0, 0, el.width, el.height);
    g.addColorStop(0, "#0E5F49"); g.addColorStop(1, "#1C8A6A");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, el.width, el.height);
    ctx.fillStyle = "rgba(255,255,255,0.9)";
    ctx.font = "600 15px system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("Scratch here", el.width / 2, el.height / 2 + 5);
  }, []);

  // Uncover the card once the server has answered and enough is scratched.
  const scratched = useRef(0);
  const rub = (e) => {
    if (e.buttons === 0 && e.pointerType === "mouse") return;
    const el = canvas.current;
    const ctx = el?.getContext?.("2d");
    if (!ctx) return;
    reveal();
    const box = el.getBoundingClientRect();
    ctx.globalCompositeOperation = "destination-out";
    ctx.beginPath();
    ctx.arc((e.clientX - box.left) * (el.width / box.width), (e.clientY - box.top) * (el.height / box.height), 22, 0, Math.PI * 2);
    ctx.fill();
    scratched.current += 1;
    if (scratched.current % 8 === 0) {
      const px = ctx.getImageData(0, 0, el.width, el.height).data;
      let clear = 0;
      for (let i = 3; i < px.length; i += 16) if (px[i] === 0) clear += 1;
      if (clear / (px.length / 16) > 0.45) setCleared(true);
    }
  };

  const told = useRef(false);
  useEffect(() => {
    if (result && cleared && !told.current) { told.current = true; onScratched(result); }
  }, [result, cleared, onScratched]);

  const shown = result || (card.status === "SCRATCHED" ? card : null);
  if (card.status !== "UNSCRATCHED") {
    const [tone, label] = STATUS[card.status] || [];
    return (
      <Card className="p-5 h-full flex flex-col">
        <Face card={card} shown={shown} />
        <div className="mt-auto pt-3 flex items-center justify-between gap-2 text-xs text-muted">
          <span>{card.scratched_at ? `Scratched ${day(card.scratched_at)}` : `Earned ${day(card.created_at)}`}</span>
          {label && <Badge tone={tone}>{label}</Badge>}
        </div>
      </Card>
    );
  }
  return (
    <Card className="p-5 h-full flex flex-col">
      <div className="relative rounded-2xl overflow-hidden min-h-[132px] select-none">
        <div className="absolute inset-0 grid place-items-center bg-accent-soft text-center px-3">
          {shown ? <Face card={card} shown={shown} bare /> : busy ? <Loader2 className="w-6 h-6 text-accent animate-spin" aria-label="Checking your card" /> : <span className="text-sm text-muted">Keep scratching</span>}
        </div>
        {!(result && cleared) && (
          <canvas ref={canvas} aria-hidden className="absolute inset-0 w-full h-full touch-none cursor-pointer" onPointerDown={rub} onPointerMove={rub} />
        )}
      </div>
      <p className="font-bold text-fg mt-3">{card.title}</p>
      <p className="text-xs text-muted flex items-center gap-1.5 mt-0.5"><Hourglass className="w-3.5 h-3.5" aria-hidden />Scratch by {day(card.expires_at)}</p>
      <div className="mt-auto pt-3">
        {!(result && cleared) && (
          <Button size="sm" variant="secondary" loading={busy} onClick={async () => { await reveal(); setCleared(true); }}>Reveal without scratching</Button>
        )}
      </div>
    </Card>
  );
}

function Face({ card, shown, bare }) {
  const body = !shown ? (
    <span className="text-sm text-muted">{card.status === "VOID" ? "This card ended when the payment was refunded." : "Not scratched in time."}</span>
  ) : shown.won ? (
    <><Sparkles className="w-6 h-6 text-accent mx-auto" aria-hidden /><span className="block text-2xl font-extrabold text-fg tabular mt-1">{pts(shown.points)}</span><span className="block text-xs text-muted">added to your balance</span></>
  ) : (
    <span className="text-sm text-muted">No coins on this card.<br />Better luck next time.</span>
  );
  if (bare) return <div role="status">{body}</div>;
  return (
    <>
      <div className="rounded-2xl bg-surface-2 border border-line min-h-[132px] grid place-items-center text-center px-3" role="status">{body}</div>
      <p className="font-bold text-fg mt-3">{card.title}</p>
      {card.description && <p className="text-xs text-muted mt-0.5">{card.description}</p>}
    </>
  );
}
