import { createContext, useCallback, useContext, useEffect, useState } from "react";

/** Dark unless the customer chooses otherwise; "system" follows prefers-color-scheme. The choice is a
 *  per-browser convenience, so it lives in localStorage (guarded). */
const ThemeCtx = createContext({ theme: "dark", setTheme: () => {} });

function read() {
  try {
    const t = localStorage.getItem("le_theme");
    return t === "light" || t === "system" ? t : "dark";
  } catch {
    return "dark";
  }
}

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState(read);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "system") delete root.dataset.theme;
    else root.dataset.theme = theme;
  }, [theme]);

  const setTheme = useCallback((t) => {
    const root = document.documentElement;
    root.classList.add("theme-fade");
    setTimeout(() => root.classList.remove("theme-fade"), 450);
    setThemeState(t);
    try {
      localStorage.setItem("le_theme", t);
    } catch { /* storage blocked — the choice still applies for this visit */ }
  }, []);

  return <ThemeCtx.Provider value={{ theme, setTheme }}>{children}</ThemeCtx.Provider>;
}

export const useTheme = () => useContext(ThemeCtx);
