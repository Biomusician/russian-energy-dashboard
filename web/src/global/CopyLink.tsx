import { useEffect, useRef, useState } from "react";
import "../styles/copylink.css";

/** "Copy view link": copies the address bar, which every view keeps equal to what is on screen.
 *
 *  A module of its own (iteration 24, UX-06) so the theatre's header can carry the same control as
 *  the site bar without loading the site bar's search and its styles. */

function fallbackCopy(text: string): boolean {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch { ok = false; }
  ta.remove();
  return ok;
}

export async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Permission refused or no focus: fall through to the older route.
  }
  return fallbackCopy(text);
}

export function CopyLinkButton({
  className = "ghost", label = "Copy view link", ariaLabel, copied = "Link to this view copied.",
  failed = "Could not copy. The link to this view is in the address bar.", floating = false,
}: {
  className?: string;
  label?: string;
  /** Only where the visible label is shorter than what the control does; it must contain the label. */
  ariaLabel?: string;
  copied?: string;
  failed?: string;
  /** The confirmation floats under the button instead of taking room beside it. In a bar that only
   *  just fits on one row, a message placed inline wrapped the bar for as long as it showed, and
   *  the map below resized twice per copy (iteration 24 review). */
  floating?: boolean;
}) {
  const [msg, setMsg] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const run = async () => {
    const ok = await copyText(window.location.href);
    setMsg(ok ? copied : failed);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMsg(""), 5000);
  };
  return (
    <span className={floating ? "copy-link floating" : "copy-link"}>
      <button className={className} type="button" onClick={run} aria-label={ariaLabel}>{label}</button>
      <span className="copy-link-msg small" role="status" aria-live="polite">{msg}</span>
    </span>
  );
}
