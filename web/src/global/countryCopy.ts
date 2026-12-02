/** Reader copy that more than one surface must say identically (iteration 21).
 *
 *  One definition per idea, so a badge, its explanation and a caption can never drift apart:
 *  the research-preview definition used to exist in three wordings on three pages, one of them
 *  a hover-only tooltip. No imports, so the Python tests can load this module directly.
 */

export const RESEARCH_PREVIEW_LABEL = "Research preview";

/** A country's name inside a sentence: "How the United States reports", not "How United States
 *  reports". Headings and lists keep the bare name. */
export function inSentence(name: string): string {
  return /^United /.test(name) ? `the ${name}` : name;
}

export const RESEARCH_PREVIEW_DEFINITION =
  "A research preview is a country system whose systematic search is at an earlier stage: some source "
  + "groups have not been fully searched and some sources could not be read at all, so the absence of a record is "
  + "not evidence that no disruption occurred. The Research coverage tab says what was searched.";

/** The same definition as an exported image carries it (iteration 22): cut before the pointer to a
 *  tab the image does not have. Derived from the one definition, so the two cannot drift. */
export const RESEARCH_PREVIEW_EXPORT_LINE = RESEARCH_PREVIEW_DEFINITION.replace(/ The Research coverage tab says what was searched\.$/, "");

/** The first thing an empty country page says. Never a count, never "no disruptions". */
export const EMPTY_CORPUS_LEAD =
  "No qualifying records in the current reviewed corpus — this is not evidence that no disruption occurred.";

/** What one selected first-level unit cannot show where attack and sabotage records are kept for the
 *  country as a whole (`precision_policy.kinetic === "country"`), or null where they are placed like
 *  any other record (iteration 24 red team, M-05 / AB-09). An empty governorate otherwise read "none
 *  were found in the sources monitored", which is not true of attacks: they are never placed there. */
export function attacksNotPlacedText(kinetic: string | undefined, unit: string): string | null {
  return kinetic === "country"
    ? `Attack and sabotage records in this country are kept for the country as a whole and are never placed in a ${unit}, `
      // "Any such record", never "They are": in most of these systems the national list holds no
      // attack or sabotage record at all, and an empty list must not be promised to hold some.
      + `so none can appear here. Any such record is in the national list.`
    : null;
}

/** The plain first paragraph of "Why no score". */
export function noScorePlain(country: string): string {
  return `The exposure index (ESDI) on the Russia, Belarus & Crimea page was designed for one conflict and one energy system. `
    + `Its weights, and its assumptions about how quickly damaged infrastructure comes back, do not transfer to `
    + `${country}. Showing that score here would imply a precision this evidence does not have, so no score is `
    + `calculated for this country.`;
}

export const NO_SCORE_NOT_ZERO =
  "A zero would mean \"measured, and nothing wrong\". Here nothing has been measured on that scale at all, so "
  + "the page shows no number in its place. A blank score is an absence of measurement, not a good result.";

/** What evidence confidence is not (iteration 22). The served method carries this sentence and the
 *  pages show the served one; this copy stands in while that file is loading or if it fails, so the
 *  sentence is never missing beside a confidence category. */
export const CONFIDENCE_IS_NOT =
  "Evidence confidence describes the sources this record cites, not everything published about the event. "
  + "It covers whether the event happened and whether the reported effect is supported; it does not cover the "
  + "cause, or who was responsible. It is not a probability, not a measure of severity, and not a statement about "
  + "how important the infrastructure is.";
