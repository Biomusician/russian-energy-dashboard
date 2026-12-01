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

export function CopyLinkButton({ className = "ghost" }: { className?: string }) {
  const [msg, setMsg] = useState("");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const run = async () => {
    const ok = await copyText(window.location.href);
    setMsg(ok ? "Link to this view copied." : "Could not copy. The link to this view is in the address bar.");
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMsg(""), 5000);
  };
  return (
    <span className="copy-link">
      <button className={className} type="button" onClick={run}>Copy view link</button>
      <span className="copy-link-msg small" role="status" aria-live="polite">{msg}</span>
    </span>
  );
}
