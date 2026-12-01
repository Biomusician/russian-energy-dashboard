import { useEffect, useState } from "react";
import { impactAnchor, recordFromAnchor } from "./model";

/** A link to one impact record (iteration 24): `#impact-<id>` on the Impact Atlas or a country's
 *  impact tab, as the Gulf overview already wrote it. The page holding the list decides what to do
 *  with it (clear a filter that hides the record, show more of the list); these two helpers only
 *  read the address and bring the card into view. */

/** The record the address's fragment names, kept in step with the fragment. `done()` marks it handled,
 *  so a later filter change is never undone to show it again. */
export function useLinkedImpact(): { linked: string | null; done: () => void } {
  // No window when the component tests render on the server.
  const [linked, setLinked] = useState<string | null>(() => (typeof window === "undefined" ? null : recordFromAnchor(window.location.hash)));
  useEffect(() => {
    const read = () => setLinked(recordFromAnchor(window.location.hash));
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  return { linked, done: () => setLinked(null) };
}

/** Scroll the record's list item into view and focus it, opening a closed disclosure that holds it
 *  (the atlas's attempts). False when it is not on the page. */
export function showImpact(impactId: string): boolean {
  const el = document.getElementById(impactAnchor(impactId));
  if (!el) return false;
  const fold = el.closest("details");
  if (fold && !fold.open) fold.open = true;
  el.scrollIntoView({ block: "start" });
  el.focus({ preventScroll: true });
  return true;
}
