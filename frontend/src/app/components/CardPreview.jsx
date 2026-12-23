import { Nfc } from "lucide-react";

/** Network mark. Mastercard's interlocking circles use the network's own colours;
 *  others are typeset — no bank or network logos are implied beyond the network name. */
export function NetworkMark({ network, className = "" }) {
  if (network === "MASTERCARD") {
    return (
      <span className={`inline-flex items-center ${className}`} aria-label="Mastercard" role="img">
        <span className="w-7 h-7 rounded-full bg-mc-red/95" />
        <span className="w-7 h-7 rounded-full bg-mc-orange/90 -ml-3 mix-blend-normal" />
      </span>
    );
  }
  const text = { VISA: "VISA", RUPAY: "RuPay", AMEX: "AMEX" }[network];
  return text ? <span className={`font-extrabold italic tracking-wide text-lg ${className}`}>{text}</span> : null;
}

/** Relative luminance of a #rrggbb colour (0 = black, 1 = white). */
function luminance(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return 0;
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** A card's background in its bank's own colour: a lighter top corner, the brand colour, then a deep shade of it.
 *  Light brand colours are deepened first so white text stays readable. */
export function cardBackground(brand) {
  const b = brand || "#00614B";
  const c = luminance(b) > 0.22 ? `color-mix(in srgb, ${b} 72%, #000)` : b;
  return `linear-gradient(135deg, color-mix(in srgb, ${c} 86%, #fff) 0%, ${c} 45%, color-mix(in srgb, ${c} 38%, #000) 100%)`;
}

/** Card preview in the issuer's brand colour. Only ever shows the last 4 digits. */
export function CardPreview({ last4, network, name, expiry, issuer, brand, peek = false, className = "" }) {
  const c = brand || "#00614B";
  return (
    <div data-tilt="strong" className={`relative w-full max-w-[360px] aspect-[1.586] rounded-[22px] p-5 sm:p-6 overflow-hidden text-white border-t border-white/25 ${className}`}
      style={{
        background: cardBackground(c),
        boxShadow: `0 24px 48px -20px color-mix(in srgb, ${c} 65%, transparent)`,
      }}
      role="img" aria-label={`Card ending ${last4 || "unknown"}${network ? `, ${network}` : ""}`}>
      <div aria-hidden className="tilt-far absolute -right-16 -top-16 w-56 h-56 rounded-full bg-white/15 blur-2xl" />
      <div aria-hidden className="absolute inset-0 bg-[repeating-radial-gradient(circle_at_110%_120%,rgb(255_255_255/0.06)_0_1px,transparent_1px_11px)]" />
      <div className="relative h-full flex flex-col justify-between">
        <div className="flex items-start justify-between">
          <div>
            <p className="text-[15px] font-bold text-white">{issuer || "Payment card"}</p>
          </div>
          {peek ? <span className="font-mono text-sm tabular text-white/85">•••• {last4}</span> : <Nfc className="w-6 h-6 text-white/70" aria-hidden />}
        </div>
        <div aria-hidden className="tilt-near w-11 h-8 rounded-md bg-[linear-gradient(135deg,#F2DFA8,#C9B37A_55%,#9C8650)] opacity-95" />
        <p className="tilt-near font-mono text-[17px] sm:text-xl tracking-[0.14em] tabular">•••• •••• •••• {last4 || "••••"}</p>
        <div className="flex items-end justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs uppercase tracking-widest text-white/70">Card holder</p>
            <p className="text-sm font-semibold truncate uppercase">{name || "Your name"}</p>
          </div>
          {expiry && (
            <div className="shrink-0">
              <p className="text-xs uppercase tracking-widest text-white/70">Expires</p>
              <p className="text-sm font-semibold tabular">{expiry}</p>
            </div>
          )}
          <NetworkMark network={network} className="shrink-0" />
        </div>
      </div>
    </div>
  );
}
