import { useEffect, useRef } from "react";
import { mountSeam } from "../landing/seamScene";

// Maps the live agent session state onto the seam: the further the work, the more stitched.
const level = (s?: string | null) => {
  const t = (s || "").toLowerCase();
  if (/complete|done|verified|success/.test(t)) return 0.95;
  if (/approv|await|pending/.test(t)) return 0.62;
  if (/run|exec|plan|analy|start/.test(t)) return 0.38;
  if (/fail|error|cancel/.test(t)) return 0.22;
  return 0.08;
};

export function SeamBand({ state, repo }: { state?: string | null; repo?: string | null }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const prog = useRef({ v: level(state) });
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => { prog.current.v = level(state); }, [state]);
  useEffect(() => {
    if (!ref.current) return;
    try { return mountSeam(ref.current, prog.current, reduced, { z: 7.2, x: 3.4 }); } catch { return undefined; }
  }, [reduced]);

  return (
    <section className="cm-band" aria-label="Session overview">
      <canvas ref={ref} aria-hidden="true" />
      <div className="cm-band__text" role="status">
        <span className="cm-band__k">Session</span>
        <strong className="cm-band__v">{state || "Idle"}</strong>
        <span className="cm-band__r">{repo || "No repository selected"}</span>
      </div>
    </section>
  );
}
