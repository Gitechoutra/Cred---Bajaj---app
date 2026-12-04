import { useEffect, useState } from "react";
import { useAuth } from "../../context/AuthContext";

/** The bill catalogue (groups → categories → form fields) from GET /bills/catalogue, loaded once
 *  per session and shared by the Home section, the Bills page and every bill form. */
let cache = null;

export function useBillCatalogue() {
  const { api } = useAuth();
  const [state, setState] = useState(cache ? { data: cache, error: "" } : { data: null, error: "" });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (cache) return undefined;
    let live = true;
    api("/bills/catalogue").then((r) => {
      if (!live) return;
      if (r.ok) { cache = r.data; setState({ data: r.data, error: "" }); }
      else setState({ data: null, error: r.message });
    });
    return () => { live = false; };
  }, [api, tick]);
  const categories = state.data ? state.data.groups.flatMap((g) => g.categories) : [];
  return { ...state, categories, retry: () => { cache = null; setState({ data: null, error: "" }); setTick((t) => t + 1); } };
}

export const categoryHref = (code, params = "") => `/dashboard/bill-pay/${code.toLowerCase()}${params}`;
