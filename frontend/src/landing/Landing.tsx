import { useEffect, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { useGSAP } from "@gsap/react";
import { mountSeam } from "./seamScene";
import "./landing.css";

gsap.registerPlugin(ScrollTrigger, useGSAP);

const BEATS = [
  { h: "Read both sides of the contract.", p: "Python models and TypeScript types are parsed and compared field by field. Every red tear is a real disagreement.", c: "price: str   vs   price: number" },
  { h: "Patch only what is safe.", p: "Type and field-name fixes are proposed as diffs. Nothing changes until you approve it.", c: "- price: str   + price: float" },
  { h: "Run the check again. Say what is left.", p: "Fixed mismatches stitch closed. Anything without a safe fix stays open for a person to decide.", c: "rating: no matching backend field" },
];

export default function Landing({ onEnter }: { onEnter: () => void }) {
  const root = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const prog = useRef({ v: 0 });
  const reduced = typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    if (!canvas.current) return;
    if (reduced) prog.current.v = 0.92;
    try {
      return mountSeam(canvas.current, prog.current, reduced);
    } catch {
      return undefined; // no WebGL: the page still reads fine on the gradient background
    }
  }, [reduced]);

  useGSAP(
    () => {
      if (reduced) return;
      gsap.from(".lp-hero > *", { y: 28, opacity: 0, stagger: 0.09, duration: 0.9, ease: "power3.out" });
      ScrollTrigger.create({
        trigger: ".lp-story",
        start: "top 80%",
        end: "bottom bottom",
        scrub: 0.6,
        onUpdate: (s) => { prog.current.v = s.progress; },
      });
    },
    { scope: root },
  );

  return (
    <div className="lp" ref={root}>
      <canvas className="lp-canvas" ref={canvas} aria-hidden="true" />
      <header className="lp-nav">
        <span className="lp-logo">ContractMedic</span>
        <button className="lp-btn ghost" onClick={onEnter}>Open workspace</button>
      </header>

      <section className="lp-hero">
        <h1>Find where your API and frontend disagree. Repair it. Check the repair.</h1>
        <p>An agent that compares your FastAPI backend with your TypeScript frontend, proposes patches, waits for your approval, then verifies the result.</p>
        <p className="cm-positioning-note">Why ContractMedic over schema-drift alerts or raw codegen: deterministic AST/route contract diffs, bounded patches with a human approval gate, and reproducible before/after verification.</p>
        <div className="lp-row">
          <button className="lp-btn" onClick={onEnter}>Open workspace</button>
          <a className="lp-link" href="#story">See how it works</a>
        </div>
      </section>

      <section className="lp-story" id="story">
        {BEATS.map((b, i) => (
          <article className="lp-beat" key={b.h}>
            <span className="lp-step">{i + 1}</span>
            <h2>{b.h}</h2>
            <p>{b.p}</p>
            <code>{b.c}</code>
          </article>
        ))}
      </section>

      <section className="lp-end">
        <h2>Bring a repository. Keep the final say.</h2>
        <p>Needs the FastAPI backend running. When deployed, set VITE_API_BASE_URL.</p>
        <button className="lp-btn" onClick={onEnter}>Open workspace</button>
      </section>
    </div>
  );
}
