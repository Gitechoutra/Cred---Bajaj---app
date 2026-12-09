/**
 * Staff (Admin / Support) session — separate from the customer AuthContext.
 *
 * Each portal has its own API family and refresh cookie:
 *   admin   → /v1/admin/auth/*   (le_admin_refresh)
 *   support → /v1/support/auth/* (le_support_refresh)
 * The access token lives only in memory; on load the portal silently refreshes from its cookie.
 * The server enforces the role on every call — this context only drives the UI.
 */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";

const CSRF = { "X-Requested-With": "lendease" };
const NETWORK_ERROR = { ok: false, status: 0, data: {}, message: "Network error. Check your connection and try again.", errors: {} };
const REFRESH_EVERY_MS = 12 * 60 * 1000;

async function parse(res) {
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON */ }
  return {
    ok: res.ok && body?.bool !== false, status: res.status, data: body?.response ?? {},
    message: body?.response?.message || (res.ok ? "" : "Something went wrong. Please try again."),
    code: body?.response?.code, errors: body?.response?.errors || {},
  };
}

async function post(path, body) {
  try {
    return parse(await fetch(`/v1${path}`, {
      method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...CSRF }, body: JSON.stringify(body || {}),
    }));
  } catch { return NETWORK_ERROR; }
}

const StaffCtx = createContext(null);

export const PORTALS = {
  admin: { name: "Admin", title: "Admin console", home: "/admin", login: "/admin/login" },
  support: { name: "Support", title: "Support desk", home: "/support", login: "/support/login" },
};

export function StaffAuthProvider({ portal, children }) {
  const [status, setStatus] = useState("loading");          // loading | signed_out | ready
  const [user, setUser] = useState(null);
  const [notice, setNotice] = useState(null);
  const token = useRef(null);
  const refreshing = useRef(null);

  const signedOut = useCallback((message = null) => {
    token.current = null; setUser(null); setStatus("signed_out"); setNotice(message);
  }, []);

  const accept = useCallback((data) => {
    token.current = data.access_token; setUser(data.user); setStatus("ready"); setNotice(null);
  }, []);

  const refresh = useCallback(async () => {
    if (!refreshing.current) {
      refreshing.current = post(`/${portal}/auth/refresh`).then((r) => {
        refreshing.current = null;
        if (r.ok) { accept(r.data); return true; }
        return false;
      });
    }
    return refreshing.current;
  }, [portal, accept]);

  // On load: ask whether this device has a session (always 200) before refreshing, so a signed-out
  // visit does not produce a failed request.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      let has = false;
      try {
        const r = await parse(await fetch(`/v1/${portal}/auth/session`, { credentials: "same-origin", headers: CSRF }));
        has = r.ok && r.data.has_session;
      } catch { /* network error: treat as signed out */ }
      if (cancelled) return;
      if (!has) { signedOut(); return; }
      const ok = await refresh();
      if (!cancelled && !ok) signedOut();
    })();
    return () => { cancelled = true; };
  }, [portal, refresh, signedOut]);

  useEffect(() => {
    if (status !== "ready") return undefined;
    const t = setInterval(() => { refresh().then((ok) => { if (!ok) signedOut("Your session ended. Please sign in again."); }); }, REFRESH_EVERY_MS);
    return () => clearInterval(t);
  }, [status, refresh, signedOut]);

  const api = useCallback(async (path, { method = "GET", body } = {}, retried = false) => {
    let r;
    try {
      r = await parse(await fetch(`/v1${path}`, {
        method, credentials: "same-origin",
        headers: { ...(body ? { "Content-Type": "application/json" } : {}), ...CSRF,
          ...(token.current ? { Authorization: `Bearer ${token.current}` } : {}) },
        body: body ? JSON.stringify(body) : undefined,
      }));
    } catch { return NETWORK_ERROR; }
    if (!retried && ["TOKEN_EXPIRED", "AUTH_REQUIRED", "TOKEN_INVALID"].includes(r.code) && (await refresh())) {
      return api(path, { method, body }, true);
    }
    if (r.code === "SESSION_ENDED" || r.code === "FORBIDDEN" || r.code === "ACCOUNT_INACTIVE") {
      signedOut(r.message);
    }
    return r;
  }, [refresh, signedOut]);

  /** Download a protected file (ticket attachment) with the session token and save it. */
  const download = useCallback(async (path, filename, retried = false) => {
    let res;
    try {
      res = await fetch(`/v1${path}`, { credentials: "same-origin",
        headers: { ...CSRF, ...(token.current ? { Authorization: `Bearer ${token.current}` } : {}) } });
    } catch { return NETWORK_ERROR; }
    if (!res.ok) {
      const r = await parse(res);
      if (!retried && ["TOKEN_EXPIRED", "AUTH_REQUIRED", "TOKEN_INVALID"].includes(r.code) && (await refresh())) {
        return download(path, filename, true);
      }
      return r;
    }
    const url = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = url; a.download = filename || "attachment"; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    return { ok: true };
  }, [refresh]);

  const login = useCallback(async (email, password) => {
    const r = await post(`/${portal}/auth/login`, { email, password });
    if (r.ok) accept(r.data);
    return r;
  }, [portal, accept]);

  const logout = useCallback(async () => {
    await post(`/${portal}/auth/logout`);
    signedOut(null);
  }, [portal, signedOut]);

  const value = useMemo(() => ({ portal, meta: PORTALS[portal], status, user, notice, api, download, login, logout }),
    [portal, status, user, notice, api, download, login, logout]);
  return <StaffCtx.Provider value={value}>{children}</StaffCtx.Provider>;
}

export function useStaff() {
  const ctx = useContext(StaffCtx);
  if (!ctx) throw new Error("useStaff must be used inside StaffAuthProvider");
  return ctx;
}
