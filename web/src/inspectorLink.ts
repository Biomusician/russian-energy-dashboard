import type { Bundle } from "./types";
import type { InspectTarget } from "./components/Inspector";
import { has } from "./urlState";

/** The open Evidence Inspector in a shareable link (iteration 24, UX-06).
 *
 *  Help says "Copy view link" reopens the current view; on the theatre an open "Why this number?"
 *  was lost, because the panel lived only in memory. A link now carries where the panel was opened
 *  from (the first entry of its drill-down), never the trail the reader walked inside it: a trail
 *  of facility and event ids would make addresses long and fragile across rebuilds, and the panel
 *  reopens one tap from any step of it.
 *
 *  "index" stands for both the headline and a past date's decomposition: the link's own `d=` says
 *  which, the same way the "Why this number?" button decides (Ribbon.tsx). */

export function inspectorLink(stack: InspectTarget[] | null): string | null {
  const root = stack?.[0];
  if (!root) return null;
  switch (root.kind) {
    case "headline":
    case "historical": return "index";
    case "build": return "build";
    case "quality": return "quality";
    case "sector": return `sector:${root.sector}`;
    case "region": return `region:${root.code}`;
    // Opened straight on a facility or an event: not carried (see above).
    default: return null;
  }
}

/** The Inspector a link opens, or null when it names something this build does not have (a renamed
 *  sector, a region that left the area, a mistyped address): a panel about nothing is worse than
 *  none. `step` is the series step the page opened at. */
export function inspectorFromLink(why: string | undefined, bundle: Bundle, step: number): InspectTarget | null {
  if (!why) return null;
  const isLatest = step === bundle.national.dates.length - 1;
  if (why === "index") return isLatest ? { kind: "headline" } : { kind: "historical", step };
  if (why === "build") return { kind: "build" };
  if (why === "quality") return { kind: "quality" };
  const [kind, key] = why.split(":", 2);
  if (kind === "sector" && key && has(bundle.snapshot.explanations?.sectors ?? {}, key)) return { kind: "sector", sector: key };
  if (kind === "region" && key && has(bundle.snapshot.regions, key)) return { kind: "region", code: key };
  return null;
}
