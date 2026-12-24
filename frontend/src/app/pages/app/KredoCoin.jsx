/** The Kredo Coin mark: a forest-green coin with a mint rim and a K. Pure SVG, no animation, scales with font size. */
export function KredoCoin({ className = "w-5 h-5", title }) {
  return (
    <svg viewBox="0 0 32 32" className={className} role={title ? "img" : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
      <circle cx="16" cy="16" r="15" fill="#0F4433" />
      <circle cx="16" cy="16" r="15" fill="none" stroke="#1FF7C0" strokeWidth="2" />
      <circle cx="16" cy="16" r="11" fill="none" stroke="#1FF7C0" strokeOpacity=".35" strokeWidth="1" />
      <path d="M12.5 9.5v13M12.5 16.4l6.4-6.9M14.6 14.2l4.6 8.3" fill="none" stroke="#E9FFF6" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export const coinWord = (n) => `Kredo Coin${Math.abs(Number(n)) === 1 ? "" : "s"}`;
