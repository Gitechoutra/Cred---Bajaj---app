import { useNavigation } from "react-router";

/** A hairline at the top while the next page's code downloads. CSS holds it back, so quick changes don't flash it. */
export function RouteProgress() {
  return useNavigation().state === "idle" ? null : <div className="route-progress" role="progressbar" aria-label="Loading page" />;
}
