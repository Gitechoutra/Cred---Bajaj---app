/** Kredo mark: a "K" on the dark tile — gradient stem, bright mint arms. */
export function LogoMark({ className = "w-9 h-9" }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden>
      <defs>
        {/* userSpaceOnUse: an objectBoundingBox gradient paints nothing on the zero-width vertical stem */}
        <linearGradient id="kr-g" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="64" y2="64">
          <stop offset="0" stopColor="#1FF7C0" />
          <stop offset="1" stopColor="#009170" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="16" fill="#0A0F0D" />
      <path d="M22 14v36" fill="none" stroke="url(#kr-g)" strokeWidth="7" strokeLinecap="round" />
      <path d="M44 14L29 31l15 19" fill="none" stroke="#00F5B8" strokeWidth="7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** The mark drawing itself, while the app is getting ready. */
export function LogoLoader() {
  return (
    <svg viewBox="0 0 64 64" className="w-14 h-14 mark-draw" aria-hidden fill="none" strokeWidth="6" strokeLinecap="round" strokeLinejoin="round">
      <path pathLength="1" d="M22 14v36" stroke="#00A67D" />
      <path pathLength="1" d="M44 14L29 31l15 19" stroke="#00D9A3" />
    </svg>
  );
}

export function Logo({ className = "", size = "md", inverse = false }) {
  const mark = size === "sm" ? "w-8 h-8" : "w-9 h-9";
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <LogoMark className={mark} />
      <span className={`font-extrabold tracking-tight ${inverse ? "text-white" : "text-fg"} ${size === "sm" ? "text-lg" : "text-xl"}`}>
        Kred<span className={inverse ? "text-mint-500" : "text-mint-600"}>o</span>
      </span>
    </span>
  );
}
