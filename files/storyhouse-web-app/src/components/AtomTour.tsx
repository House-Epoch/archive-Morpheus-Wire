"use client";
// Story Atom — scroll-driven motion-graphics tour of the pitch deck.
// One component, three purpose-built arrangements: d (desktop), t (tablet), m (mobile).
import { animate, motion, MotionValue, useInView, useMotionValue, useMotionValueEvent, useTransform, AnimatePresence } from "motion/react";
import { useState as useStateD } from "react";
import { useMotionValueEvent as useMVE, useAnimationFrame } from "motion/react";
import { ToolLockup, ToolLogo } from "./Mark";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

export type Dev = "d" | "t" | "m";
const A = "#F6AD55", B = "#ED64A6";
const LV = [
  { k: "L1", name: "Root atoms", c: "#86DBD3", atoms: ["Time", "Space", "Genre", "Theme"] },
  { k: "L2", name: "Foundations", c: "#5A99FF", atoms: ["Setting", "Era", "Principles", "Tone", "Story Time", "Progression"] },
  { k: "L3", name: "World & events", c: "#8C6BFF", atoms: ["World", "Culture", "Existence", "Advancements", "Events"] },
  { k: "L4", name: "Entities", c: "#ED64A6", atoms: ["Characters", "Locations", "Props", "Factions", "Narratives", "Information"] },
  { k: "L5", name: "Development", c: "#F6AD55", atoms: ["Goals", "Conflicts", "Arcs", "Plot", "Perspective", "Narrator", "Relationships", "Motifs", "Interior"] },
  { k: "L6", name: "Expression", c: "#FFBF4D", atoms: ["Color", "Media Style", "Sound", "Ambience", "Wardrobe", "Camera", "Movement", "Dialogue", "Voice"] },
];
const SOURCE = "Ben pushes through the door of the bar, scanning for Julie. She's at the counter, glass in hand, laughing. \"Yay!\" she says. Ben grins. \"Mr. Waters, the usual?\" Ben nods and takes the glass. Julie slips out to the street. The door opens — \"Ben, your father called. Mr. Waters wants you home.\"";
const T = ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"];
const CLASSES: [string, string[]][] = [
  ["Cast", ["YES", "YES", "NO", "YES", "YES"]],
  ["Location", ["YES", "NO", "NO", "YES", "NO"]],
  ["Prop", ["NO", "YES", "NO", "NO", "YES"]],
  ["Action", ["YES", "YES", "YES", "NO", "YES"]],
  ["Dialogue", ["NO", "YES", "YES", "YES", "NULL"]],
];
const SCORE = [["L6", 0.95, 51, "Walking"], ["L5", 0.9, 25, "Find Julie"], ["L4", 1, 13, "Ben"], ["L3", 0.4, 6, "Arrival → Search"], ["L2", 0.85, 3, "Tense"], ["L1", 1, 2, "Bar"]] as const;

// ── scene scaffolding ─────────────────────────────────────────
export function Scene({ d, n, eyebrow, title, body, len = 2.4, loop = false, accent = A, children }: { d: Dev; n: number; eyebrow: string; title: string; body: string; len?: number; loop?: boolean; accent?: string; children: (p: MotionValue<number>) => React.ReactNode }) {
  // Timer-driven, scroll-aware: scrolling down into view plays forward → holds for reading → loops.
  // Scrolling up rewinds what you've seen. Leaving downward parks at the end; leaving upward parks at the start.
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { amount: 0.3 }); // start the scene earlier
  const seen = useInView(ref, { amount: 0.12 }); // text solidifies as soon as the section arrives
  const p = useMotionValue(0);
  const [dir, setDir] = useState<1 | -1>(1);
  useEffect(() => {
    let last = window.scrollY;
    const on = () => { const y = window.scrollY; if (document.documentElement.classList.contains("snapping")) { last = y; return; } if (Math.abs(y - last) > 4) { setDir(y > last ? 1 : -1); last = y; } };
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  useEffect(() => {
    if (!inView) { const r = ref.current?.getBoundingClientRect(); p.set(r && r.bottom < 0 ? 1 : 0); return; } // above the screen = already seen → end; below = not yet → start
    let stop = false;
    let c: ReturnType<typeof animate> | undefined;
    const play = len * 2.6, hold = 4500;
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    (async () => {
      if (dir === -1) { c = animate(p, 0, { duration: Math.max(0.4, p.get() * play * 0.45), ease: [0.4, 0, 0.2, 1] }); return; }
      if (p.get() >= 0.999 && (ref.current?.getBoundingClientRect().top ?? 0) > 0) p.set(0);
      while (!stop) {
        c = animate(p, 1, { duration: (1 - p.get()) * play, ease: "linear" });
        await c; if (stop) break;
        await wait(hold); if (stop) break;
        c = animate(p, 0, { duration: 0.9, ease: [0.4, 0, 0.2, 1] });
        await c; if (stop) break;
        await wait(500);
      }
    })();
    return () => { stop = true; c?.stop(); };
  }, [inView, dir, len, p]);
  return (
    <section ref={ref} className="relative flex min-h-[100svh] overflow-hidden" style={{ paddingTop: "var(--nav-h)" }}>
        <div className={d === "d" ? "mx-auto grid w-full max-w-[1400px] grid-cols-[minmax(320px,0.8fr)_1.4fr] items-center gap-14 px-14" : d === "t" ? "flex w-full flex-col gap-6 px-10 pt-6 pb-10" : "flex w-full flex-col gap-4 px-5 pt-4 pb-24"}>
          <motion.div initial={false} animate={{ opacity: seen ? 1 : 0.35, y: seen ? 0 : 12 }} transition={{ duration: 0.35, ease: [0.2, 0, 0, 1] }} className={d === "d" ? "" : "shrink-0"}>
            <p className="font-mono text-xs tracking-[0.25em] uppercase" style={{ color: accent }}>{String(n).padStart(2, "0")} · {eyebrow}</p>
            <h3 className={`display mt-3 ${d === "d" ? "text-[clamp(40px,3.6vw,60px)]" : d === "t" ? "text-[44px]" : "text-[30px] leading-[1.05]"}`}>{title}</h3>
            <p className={`mt-3 text-muted ${d === "m" ? "text-[15px]" : "text-lg"} max-w-xl`}>{body}</p>
            {d === "d" && <Progress p={p} />}
          </motion.div>
          <div data-snap className={`relative ${d === "d" ? "h-[min(640px,72svh)]" : d === "t" ? "h-[min(620px,58svh)]" : "h-[min(520px,62svh)]"}`}>{children(p)}</div>
        </div>
    </section>
  );
}function Progress({ p }: { p: MotionValue<number> }) {
  const w = useTransform(p, [0, 1], ["0%", "100%"]);
  return <div className="mt-8 h-1 w-40 overflow-hidden rounded-full bg-line"><motion.div className="h-full" style={{ width: w, background: `linear-gradient(90deg,${A},${B})` }} /></div>;
}
export function useStep(p: MotionValue<number>, steps: number) {
  const [s, setS] = useState(0);
  useMotionValueEvent(p, "change", (v) => setS(Math.min(steps, Math.max(0, Math.floor(v * (steps + 0.6))))));
  return s;
}
export const Panel = ({ children, className = "" }: { children: React.ReactNode; className?: string }) => <div className={`rounded-3xl border border-line bg-surface/70 backdrop-blur ${className}`}>{children}</div>;

// ── 01 What a Story Atom is: text dissolves into atoms, atoms into a graph ──
function S1({ d }: { d: Dev }) {
  const words = SOURCE.split(" ").slice(0, d === "m" ? 26 : 44);
  return (
    <Scene d={d} n={1} eyebrow="What it is" title="Your story, atomised." body="Story Atom dissects unstructured story into a structured, time-anchored graph — so an AI can work on your story with full knowledge of it." len={2.6} loop>
      {(p) => <Atomise p={p} words={words} d={d} />}
    </Scene>
  );
}
function Atomise({ p, words, d }: { p: MotionValue<number>; words: string[]; d: Dev }) {
  const cols = d === "m" ? 6 : 9;
  return (
    <div className="absolute inset-0">
      {words.map((w, i) => {
        const r = Math.floor(i / cols), c = i % cols, lv = LV[i % 6];
        return <Word key={i} p={p} w={w} i={i} n={words.length} x={(c + 0.5) / cols} y={0.1 + r * (0.8 / Math.ceil(words.length / cols))} gx={0.5 + 0.38 * Math.cos((i / words.length) * Math.PI * 2)} gy={0.5 + 0.4 * Math.sin((i / words.length) * Math.PI * 2)} color={lv.c} />;
      })}
      <Core p={p} />
    </div>
  );
}
function Word({ p, w, i, n, x, y, gx, gy, color }: { p: MotionValue<number>; w: string; i: number; n: number; x: number; y: number; gx: number; gy: number; color: string }) {
  const t0 = 0.15 + (i / n) * 0.25;
  const left = useTransform(p, [t0, t0 + 0.3], [`${x * 100}%`, `${gx * 100}%`]);
  const top = useTransform(p, [t0, t0 + 0.3], [`${y * 100}%`, `${gy * 100}%`]);
  const pill = useTransform(p, [t0 + 0.2, t0 + 0.3], [0, 1]);
  const bg = useTransform(pill, (v) => `color-mix(in oklab, ${color} ${v * 85}%, transparent)`);
  const scale = useTransform(pill, [0, 1], [1, 0.42]);
  return <motion.span style={{ left, top, background: bg, scale }} className="absolute -translate-x-1/2 -translate-y-1/2 rounded-full px-1.5 py-0.5 text-[13px] whitespace-nowrap text-fg/80">{w}</motion.span>;
}
function Core({ p }: { p: MotionValue<number> }) {
  const o = useTransform(p, [0.6, 0.8], [0, 1]);
  const s = useTransform(p, [0.6, 0.85], [0.6, 1]);
  return (
    <motion.div style={{ opacity: o, scale: s }} className="absolute inset-0 grid place-items-center">
      <svg viewBox="0 0 200 200" className="absolute size-[86%] max-h-full">
        {Array.from({ length: 24 }, (_, i) => { const a = (i / 24) * Math.PI * 2; return <line key={i} x1={100} y1={100} x2={100 + 78 * Math.cos(a)} y2={100 + 80 * Math.sin(a)} stroke={LV[i % 6].c} strokeOpacity={0.35} strokeWidth={0.6} />; })}
      </svg>
      <div className="relative"><ToolLockup slug="story-atom" size={96} stack /></div>
    </motion.div>
  );
}

// ── 02 Six levels: stack builds from L1 up ──
function S2({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={2} eyebrow="The six levels" title="Six levels of DNA." body="Four irreducible roots - Time, Space, Genre, Theme - sit at the top. Everything else branches from them, level by level, down to Expression: how the story is finally seen and heard. 35 atom types, each built on what came before." len={3.6}>
      {(p) => <DnaTree p={p} d={d} />}
    </Scene>
  );
}
// Tiers top-down (L1 roots -> L6 expression); each node lists the parents it builds on.
const TREE: [string, string[]][][] = [
  [["Time", []], ["Space", []], ["Genre", []], ["Theme", []]],
  [["Setting", ["Time", "Space"]], ["Era", ["Time"]], ["Principles", ["Genre", "Theme"]], ["Tone", ["Genre", "Theme"]], ["Story Time", ["Time"]], ["Progression", ["Time", "Genre"]]],
  [["World", ["Setting", "Principles"]], ["Culture", ["Setting", "Era"]], ["Existence", ["Principles"]], ["Advancements", ["Era", "Setting"]], ["Events", ["Story Time", "Progression"]]],
  [["Characters", ["Culture", "Existence"]], ["Locations", ["World"]], ["Props", ["Advancements", "World"]], ["Factions", ["Culture"]], ["Narratives", ["Events"]], ["Information", ["Events", "World"]]],
  [["Goals", ["Characters"]], ["Conflicts", ["Characters", "Factions"]], ["Arcs", ["Characters", "Narratives"]], ["Plot", ["Narratives"]], ["Perspective", ["Characters", "Information"]], ["Narrator", ["Narratives"]], ["Relationships", ["Characters", "Factions"]], ["Motifs", ["Props", "Narratives"]], ["Interior", ["Characters", "Information"]]],
  [["Color", ["Motifs"]], ["Media Style", ["Perspective"]], ["Sound", ["Motifs"]], ["Ambience", ["Locations"]], ["Wardrobe", ["Characters", "Relationships"]], ["Camera", ["Perspective"]], ["Movement", ["Plot"]], ["Dialogue", ["Relationships", "Interior"]], ["Voice", ["Narrator"]]],
];
function DnaTree({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const [v, setV] = useStateD(0);
  useMVE(p, "change", setV);
  const W = 1000, H = 720, top = 60, gap = 122;
  const pos: Record<string, [number, number]> = {};
  TREE.forEach((tier, k) => tier.forEach(([name], i) => { pos[name] = [((i + 0.5) / tier.length) * (W - 120) + 110, top + k * gap]; }));
  const a = (k: number) => Math.max(0, Math.min(1, (v - (0.04 + k * 0.13)) / 0.11)); // tier k grows in
  const small = d === "m";
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-full w-full overflow-visible">
      {TREE.map((tier, k) => (
        <g key={k}>
          <text x={8} y={top + k * gap + 5} fontSize={small ? 30 : 17} fontWeight={800} fill={LV[k].c} opacity={0.25 + a(k) * 0.75}>L{k + 1}</text>
          {tier.flatMap(([name, parents]) => parents.map((pa) => {
            const [x1, y1] = pos[pa], [x2, y2] = pos[name], my = (y1 + y2) / 2;
            return <path key={pa + name} d={`M${x1} ${y1} C${x1} ${my} ${x2} ${my} ${x2} ${y2}`} fill="none" stroke={LV[k].c} strokeOpacity={0.55} strokeWidth={1.6} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - a(k)} />;
          }))}
        </g>
      ))}
      {TREE.map((tier, k) => tier.map(([name], i) => {
        const [x, y] = pos[name], s = a(k), root = k === 0;
        return (
          <g key={name} opacity={s} transform={`translate(${x} ${y}) scale(${0.6 + s * 0.4})`}>
            <circle r={root ? 26 : 9} fill={LV[k].c} fillOpacity={root ? 0.95 : 0.85} />
            {root && <circle r={26 + 10 * Math.max(0, Math.sin(v * 18))} fill="none" stroke={LV[k].c} strokeOpacity={0.35} />}
            {(root || !small) && <text y={root ? 50 : 28} textAnchor="middle" fontSize={root ? (small ? 34 : 22) : 13} fontWeight={root ? 900 : 600} fill="currentColor" className="text-fg">{name}</text>}
          </g>
        );
      }))}
    </svg>
  );
}// ── 03 Time by consumption: cut every 25 tokens ──
function S3({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={3} eyebrow="Getting a story in" title="Time is measured by reading." body="The source is cut every 25 tokens — ignoring lines, sentences and scenes. Each slice becomes a point in time: T1, T2, T3…" len={2.4}>
      {(p) => <Slicer p={p} d={d} />}
    </Scene>
  );
}
function Slicer({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const s = useStep(p, 8);
  const chunks = chunk(SOURCE, 8);
  return (
    <div className="flex h-full flex-col justify-center gap-5">
      <Panel className={`${d === "m" ? "p-4 text-[13px]" : "p-6 text-base"} leading-relaxed`}>
        {chunks.map((c, i) => (
          <motion.span key={i} initial={false} animate={{ backgroundColor: s > i ? (i % 2 ? `${A}33` : `${B}33`) : "rgba(0,0,0,0)" }} className="relative rounded px-0.5">
            {s > i && <motion.sup initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} className="mr-1 font-mono text-[10px] font-bold" style={{ color: i % 2 ? A : B }}>{T[i]}</motion.sup>}
            {c}{" "}
          </motion.span>
        ))}
      </Panel>
      <div className="flex items-center">
        {T.map((t, i) => (
          <div key={t} className="flex flex-1 items-center">
            <motion.span initial={false} animate={{ scale: s > i ? 1 : 0.4, opacity: s > i ? 1 : 0.2 }} className="grid size-9 shrink-0 place-items-center rounded-full font-mono text-[11px] font-bold text-black" style={{ background: i % 2 ? A : B }}>{t}</motion.span>
            {i < 7 && <motion.span initial={false} animate={{ scaleX: s > i + 1 ? 1 : 0 }} className="h-0.5 flex-1 origin-left bg-fg/30" />}
          </div>
        ))}
      </div>
      <p className="text-center font-mono text-xs text-muted">25 tokens · 25 tokens · 25 tokens · …</p>
    </div>
  );
}
function chunk(s: string, n: number) { const w = s.split(" "), k = Math.ceil(w.length / n); return Array.from({ length: n }, (_, i) => w.slice(i * k, i * k + k).join(" ")); }

// ── 04 First touch: tiny decisions, in parallel ──
function S4({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={4} eyebrow="Decisions, not writing" title="Thousands of tiny yes-or-no calls." body="Every slice is checked on its own, in parallel. A decision model doesn't write — it only decides. Smaller and far faster than an LLM." len={3.85}>
      {(p) => <Decide p={p} d={d} />}
    </Scene>
  );
}
function Decide({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const [v, setV] = useStateD(0);
  useMVE(p, "change", setV);
  const tone = (x: string) => (x === "YES" ? "#48BB78" : x === "NO" ? "#F56565" : "#86A9A5");
  // Three runs on a fresh grid each: LLM slow, Laya faster, fine-tuned fastest.
  const RUNS: [string, string, number, number][] = [["LLM", "1x", 0, 0.5], ["Laya", "~20x faster", 0.52, 0.82], ["Laya, fine-tuned", "~80x faster", 0.84, 0.97]];
  const ph = v < 0.51 ? 0 : v < 0.83 ? 1 : 2;
  const prog = (i: number) => Math.max(0, Math.min(1, (v - RUNS[i][2]) / (RUNS[i][3] - RUNS[i][2]))) * (i === 0 ? 0.15 : 1); // LLM never finishes: cut off ~30% in
  const cells = CLASSES.length * 5;
  const filled = Math.floor(prog(ph) * cells);
  const col = ph === 0 ? "#86A9A5" : A;
  return (
    <div className={`flex h-full flex-col justify-center ${d === "m" ? "gap-4" : "gap-6"}`}>
      <Panel className={d === "m" ? "p-3" : "p-5"}>
        <p className="mb-2 flex items-center gap-2 text-xs font-bold tracking-widest uppercase" style={{ color: col }}>
          <span className="size-2 animate-pulse rounded-full" style={{ background: col }} />
          {RUNS[ph][0]} {ph === 0 ? "still deciding…" : prog(ph) < 1 ? "deciding…" : "done"}
        </p>
        <div key={ph} className="grid grid-cols-[auto_repeat(5,1fr)] gap-1.5 text-center font-mono text-[11px]">
          <span />
          {T.slice(0, 5).map((x) => <span key={x} className="font-bold text-muted">{x}</span>)}
          {CLASSES.map(([c, vals], r) => (
            <Row key={c} c={c} vals={vals} on={(k: number) => r * 5 + k < filled} tone={tone} />
          ))}
        </div>
      </Panel>
      <div className="space-y-2">
        <p className="text-xs font-bold tracking-widest text-muted uppercase">Time to judge the grid</p>
        {RUNS.map(([n, l], i) => {
          const on = i === ph;
          return (
            <motion.div key={n} initial={false} animate={{ opacity: on ? 1 : i < ph ? 0.55 : 0.3 }} className="flex items-center gap-3 rounded-lg px-2 py-1 text-sm" style={{ background: on ? (i ? A : "#86A9A5") + "1f" : "transparent", boxShadow: on ? `inset 0 0 0 1px ${i ? A : "#86A9A5"}66` : "none" }}>
              <span className={`w-32 shrink-0 ${on ? "font-bold text-fg" : "text-muted"}`}>{n}</span>
              <div className="h-3 flex-1 overflow-hidden rounded-full bg-line">
                <div className="h-full rounded-full" style={{ width: `${prog(i) * 100}%`, background: i ? `linear-gradient(90deg,${A},${B})` : "#86A9A5" }} />
              </div>
              <span className="w-24 shrink-0 text-right font-bold">{l}</span>
            </motion.div>
          );
        })}
        <p className="text-[11px] text-muted">Laya by Convai Innovations. Speeds as reported in early tests; animation not to scale.</p>
      </div>
    </div>
  );
}
function Row({ c, vals, on, tone }: { c: string; vals: string[]; on: (k: number) => boolean; tone: (v: string) => string }) {
  return (
    <>
      <span className="pr-2 text-left font-sans text-xs font-bold">{c}</span>
      {vals.map((x, i) => (
        <motion.span key={i} initial={false} animate={{ opacity: on(i) ? 1 : 0.08, rotateX: on(i) ? 0 : 90 }} transition={{ duration: 0.2 }} className="rounded-md py-1 font-bold" style={{ background: tone(x) + "26", color: tone(x) }}>{x}</motion.span>
      ))}
    </>
  );
}
// ── 05 Investigators: same name, different person ──
function S5({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={5} eyebrow="Identity" title="Same name. Different person." body="An investigator reads a wider window and answers one narrow question: is the Mr. Waters at T12 the same person as Ben? The clues say no." len={2.4}>
      {(p) => <Investigate p={p} d={d} />}
    </Scene>
  );
}
function Investigate({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const s = useStep(p, 4);
  const merged = s < 3;
  return (
    <div className="flex h-full flex-col justify-center gap-5">
      <div className="flex flex-wrap justify-center gap-2">
        {[["T3", "Ben"], ["T7", "Mr. Waters"], ["T12", "Mr. Waters"], ["T15", "Ben Waters"]].map(([t, n], i) => (
          <motion.span key={t} initial={false} animate={{ opacity: s >= 1 ? 1 : 0.2, y: s >= 1 ? 0 : 10 }} transition={{ delay: i * 0.08 }} className="rounded-full border border-line bg-surface px-3 py-1.5 text-sm"><b className="font-mono" style={{ color: A }}>{t}</b> · {n}</motion.span>
        ))}
      </div>
      <Panel className={`${d === "m" ? "p-4 text-sm" : "p-5"} space-y-2`}>
        <p className="font-mono text-[11px] text-muted">INVESTIGATOR WINDOW — much wider than one slice</p>
        <p><b className="font-mono text-xs" style={{ color: A }}>T7</b> “Mr. Waters, the usual?” Ben nods and takes the glass.</p>
        <p><b className="font-mono text-xs" style={{ color: A }}>T12</b> “Ben — <motion.mark initial={false} animate={{ backgroundColor: s >= 2 ? `${B}55` : "rgba(0,0,0,0)" }} className="rounded px-0.5 text-fg">your father</motion.mark> called. Mr. Waters <motion.mark initial={false} animate={{ backgroundColor: s >= 2 ? `${B}55` : "rgba(0,0,0,0)" }} className="rounded px-0.5 text-fg">wants you home</motion.mark>.”</p>
      </Panel>
      <div className="relative flex h-32 items-center justify-center gap-6">
        <motion.div layout transition={{ type: "spring", stiffness: 140, damping: 18 }} className="rounded-2xl border-2 p-3 text-center" style={{ borderColor: A }}>
          <p className="font-black">Ben Waters</p>
          <p className="text-xs text-muted">aka Ben · {merged ? "Mr. Waters?" : "T3 · T15"}</p>
        </motion.div>
        <AnimatePresence>
          {!merged && (
            <>
              <motion.span initial={{ opacity: 0, scaleX: 0 }} animate={{ opacity: 1, scaleX: 1 }} exit={{ opacity: 0 }} className="h-0.5 w-12 origin-left" style={{ background: B }} />
              <motion.div initial={{ opacity: 0, x: -40 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: -40 }} transition={{ type: "spring", stiffness: 140, damping: 18 }} className="rounded-2xl border-2 p-3 text-center" style={{ borderColor: B }}>
                <p className="font-black">Mr. Waters</p>
                <p className="text-xs text-muted">Ben&apos;s father · T7 · T12</p>
              </motion.div>
            </>
          )}
        </AnimatePresence>
        {!merged && <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="absolute -bottom-1 rounded-full px-3 py-1 text-xs font-bold text-black" style={{ background: B }}>verdict: NO · two people</motion.span>}
      </div>
    </div>
  );
}

// ── 06 Beats: neighbours score, code stacks ──
function S6({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={6} eyebrow="Time points become beats" title="Neighbours vote. Beats form." body="Each pair of neighbouring time points is scored level by level. Strong evidence keeps them together; when the core changes, the beat ends." len={2.3}>
      {(p) => <Beats p={p} d={d} />}
    </Scene>
  );
}
function Beats({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const [v, setV] = useStateD(0);
  useMVE(p, "change", setV);
  const s = v > 0.005 ? Math.min(8, Math.floor(v * 9.5) + 1) : 0; // first row lights the moment the scene starts
  const total = SCORE.slice(0, Math.min(6, s)).reduce((a, [, sc, w]) => a + sc * w, 0);
  const beats = [[0, 3, "Beat 1"], [3, 7, "Beat 2"], [7, 8, "Beat 3"]] as const;
  return (
    <div className="flex h-full flex-col justify-center gap-5">
      <Panel className={d === "m" ? "p-3" : "p-5"}>
        <p className="mb-2 font-mono text-[11px] text-muted">T1 vs T2 · score × weight = points</p>
        {SCORE.map(([l, sc, w, what], i) => (
          <motion.div key={l} initial={false} animate={{ opacity: s > i ? 1 : 0.15 }} className="flex items-center gap-2 py-1 text-sm">
            <span className="w-8 font-mono text-xs font-bold" style={{ color: LV[5 - i].c }}>{l}</span>
            <span className={`truncate text-muted ${d === "m" ? "w-24 text-xs" : "w-36"}`}>{what}</span>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-line"><motion.div initial={false} animate={{ width: s > i ? `${sc * 100}%` : "0%" }} className="h-full rounded-full" style={{ background: LV[5 - i].c }} /></div>
            <span className="w-24 text-right font-mono text-xs">{sc.toFixed(2)} × {w}%</span>
          </motion.div>
        ))}
        <div className="mt-3 flex items-end justify-between border-t border-line pt-3">
          <span className="font-mono text-sm text-muted">Σ</span>
          <span className="display text-4xl" style={{ color: total >= 60 ? A : undefined }}>{total.toFixed(1)}</span>
          <span className={`rounded-full px-3 py-1 text-xs font-bold ${s >= 6 ? "text-black" : "text-muted"}`} style={{ background: s >= 6 ? "#48BB78" : "transparent" }}>{s >= 6 ? "same beat · needs 60" : "needs 60"}</span>
        </div>
      </Panel>
      <div className="relative">
        <div className="flex gap-1">{T.map((t, i) => <span key={t} className="grid h-9 flex-1 place-items-center rounded-lg bg-surface-2 font-mono text-[11px]">{t}</span>)}</div>
        {beats.map(([a, b, n], i) => (
          <motion.div key={n} initial={false} animate={{ opacity: s >= 7 ? 1 : 0, y: s >= 7 ? 0 : 8 }} transition={{ delay: i * 0.15 }} className="absolute -bottom-7 h-6 rounded-md text-center text-[11px] leading-6 font-bold text-black" style={{ left: `${(a / 8) * 100}%`, width: `calc(${((b - a) / 8) * 100}% - 4px)`, background: [A, B, "#8C6BFF"][i] }}>{n}</motion.div>
        ))}
      </div>
    </div>
  );
}

// ── 07 One temporal graph ──
function S7({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={7} eyebrow="The result" title="One node per real thing." body="Every person, place and object appears once — pointing at every moment it's in. Beats span the timeline. Behind every point is the original text." len={2.6}>
      {(p) => <Graph p={p} d={d} />}
    </Scene>
  );
}
function Graph({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const s = useStep(p, 5);
  const nodes: [string, string, number[]][] = [["Ben", "#ED64A6", [0, 1, 6, 7]], ["Julie", "#ED64A6", [2, 3, 4, 5]], ["Mr. Waters", "#ED64A6", [7]], ["Bar", "#8C6BFF", [0, 1, 2, 3, 4, 5]], ["Street", "#8C6BFF", [6]], ["Glass", "#F6AD55", [2, 3, 6]]];
  const W = 800, H = d === "m" ? 560 : 440, ty = H - 40, ny = 50;
  const nx = (i: number) => 70 + i * ((W - 140) / (nodes.length - 1));
  const tx = (i: number) => 60 + i * ((W - 120) / 7);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="size-full">
      {nodes.map(([n, c, ts], i) => ts.map((t) => (
        <motion.path key={n + t} d={`M${nx(i)} ${ny + 18} C ${nx(i)} ${H / 2}, ${tx(t)} ${H / 2}, ${tx(t)} ${ty - 16}`} fill="none" stroke={c} strokeWidth={1.5} strokeOpacity={0.55} initial={false} animate={{ pathLength: s >= 3 ? 1 : 0 }} transition={{ duration: 1.1, delay: i * 0.08 }} />
      )))}
      {[[0, 3, A], [3, 6, B], [6, 8, "#8C6BFF"]].map(([a, b, c], i) => (
        <motion.rect key={i} x={tx(a as number) - 22} y={ty - 22} width={tx((b as number) - 1) - tx(a as number) + 44} height={44} rx={22} fill={c as string} fillOpacity={0.14} stroke={c as string} strokeOpacity={0.6} initial={false} animate={{ opacity: s >= 4 ? 1 : 0 }} />
      ))}
      {T.map((t, i) => (
        <motion.g key={t} initial={false} animate={{ opacity: s >= 1 ? 1 : 0.15 }}>
          <circle cx={tx(i)} cy={ty} r={15} className="fill-[var(--surface-2)]" stroke="currentColor" strokeOpacity={0.3} />
          <text x={tx(i)} y={ty + 4} textAnchor="middle" className="fill-current font-mono text-[11px]">{t}</text>
        </motion.g>
      ))}
      {nodes.map(([n, c], i) => (
        <motion.g key={n} initial={false} animate={{ opacity: s >= 2 ? 1 : 0, y: s >= 2 ? 0 : -14 }} transition={{ delay: i * 0.06 }}>
          <rect x={nx(i) - (d === "m" ? 52 : 46)} y={ny - 16} width={d === "m" ? 104 : 92} height={34} rx={17} fill={c} />
          <text x={nx(i)} y={ny + 5} textAnchor="middle" className="fill-black text-[13px] font-bold">{n}</text>
        </motion.g>
      ))}
    </svg>
  );
}

// ── 08 Ask: raw text vs the graph ──
function S8({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={8} eyebrow="Why the graph" title="Ask anything. Get a cited answer." body="Without the graph, an AI rereads the whole script and guesses. With it, the agent touches one time point and gets the verbatim source around it - a 1,000-token touch diameter, overlapping its neighbours so nothing falls between the cuts." len={3.8}>
      {(p) => <Ask p={p} d={d} />}
    </Scene>
  );
}
function Ask({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const [v, setV] = useStateD(0);
  useMVE(p, "change", setV);
  const at = (x: number) => v >= x;
  const seg = (x0: number, x1: number) => Math.max(0, Math.min(1, (v - x0) / (x1 - x0)));
  const draw = seg(0.44, 0.58); // touch diameter opens out from the anchor
  const released = at(0.86);
  // pointer lines: from each segment of the touch diameter back to the exact blocks it pulls in the "Without" wall
  const wrap = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useStateD<{ d: string; c: string }[]>([]);
  const pull = at(0.44);
  useEffect(() => {
    if (!pull) { setLines([]); return; }
    const measure = () => {
      const w = wrap.current; if (!w) return;
      const o = w.getBoundingClientRect(), cs = ["#8C6BFF", A, B], out: { d: string; c: string }[] = [];
      for (let k = 0; k < 3; k++) {
        const s = w.querySelector(`[data-src="${k}"]`)?.getBoundingClientRect(), t = w.querySelector(`[data-dst="${k}"]`)?.getBoundingClientRect();
        if (!s || !t) continue;
        const x1 = s.left + s.width / 2 - o.left, y1 = s.top + s.height / 2 - o.top, x2 = t.left + t.width / 2 - o.left, y2 = t.top + t.height / 2 - o.top;
        const mx = (x1 + x2) / 2;
        out.push({ d: d === "m" ? `M${x2} ${y2} C${x2} ${(y1 + y2) / 2} ${x1} ${(y1 + y2) / 2} ${x1} ${y1}` : `M${x2} ${y2} C${mx} ${y2} ${mx} ${y1} ${x1} ${y1}`, c: cs[k] });
      }
      setLines(out);
    };
    const id = requestAnimationFrame(measure);
    addEventListener("resize", measure);
    return () => { cancelAnimationFrame(id); removeEventListener("resize", measure); };
  }, [pull, d]);
  const lineDraw = seg(0.46, 0.58);
  const SEGS = [
    { k: "Prior tail", tok: "~200 tok · T7", w: 20, c: "#8C6BFF", txt: "Ben nods and takes the glass. Julie slips out to the street." },
    { k: "Core beat", tok: "~600 tok · T8", w: 60, c: A, txt: "The door opens - \"Ben, your father called. Mr. Waters wants you home.\"" },
    { k: "Lead-in", tok: "~200 tok · T9", w: 20, c: B, txt: "Ben looks to the door. The street outside is empty…" },
  ];
  return (
    <div className="flex h-full flex-col justify-center gap-4">
      <Panel className="p-4 text-center font-bold">"Where is Julie when Mr. Waters arrives?"</Panel>
      <div ref={wrap} className={`relative grid gap-4 ${d === "m" ? "" : "grid-cols-[0.8fr_1.2fr]"}`}>
        <svg className="pointer-events-none absolute inset-0 z-10 h-full w-full overflow-visible">
          {lines.map((l, k) => (
            <g key={k} opacity={released ? 0.25 : 1} style={{ transition: "opacity .4s" }}>
              <path d={l.d} fill="none" stroke={l.c} strokeWidth={2} pathLength={1} strokeDasharray={1} strokeDashoffset={1 - lineDraw} style={{ filter: `drop-shadow(0 0 4px ${l.c})` }} />
              {lineDraw >= 1 && <circle r={3.5} fill={l.c}><animateMotion dur="1.4s" repeatCount="indefinite" path={l.d} keyPoints="1;0" keyTimes="0;1" calcMode="linear" /></circle>}
            </g>
          ))}
        </svg>
        <motion.div initial={false} animate={{ opacity: at(0.04) ? (at(0.3) && !at(0.44) ? 0.55 : 1) : 0.15 }} className="flex flex-col rounded-3xl border border-line bg-surface p-5">
          <p className="flex items-center gap-2 text-xs font-bold tracking-widest text-muted uppercase">Without <ToolLockup slug="story-atom" size={18} className="normal-case tracking-tight" /></p>
          <p className="mt-2 text-sm text-muted">Rereads ~30,000 tokens, every question</p>
          {(() => {
            // same script, same scale: when Story Atom touches T8, light up exactly the slice it reads
            const N = d === "m" ? 120 : 192, st = Math.round(N * 0.72), L = Math.round(N / 30), scoped = at(0.44);
            const col = (i: number) => (i === st ? "#8C6BFF" : i === st + L - 1 ? B : A);
            return (
              <>
                <div className="mt-3 flex flex-wrap gap-0.5">{Array.from({ length: N }, (_, i) => {
                  const hit = i >= st && i < st + L;
                  return <span key={i} data-src={scoped && hit ? (i === st ? 0 : i === st + Math.floor(L / 2) ? 1 : i === st + L - 1 ? 2 : undefined) : undefined} className="h-1.5 w-3 rounded-sm transition-all duration-500" style={{ background: scoped && hit ? col(i) : "var(--color-muted)", opacity: seg(0.04, 0.2) * N > i ? (scoped ? (hit ? 1 : 0.12) : 0.5) : 0, transform: scoped && hit ? "scaleY(1.8)" : "none", boxShadow: scoped && hit ? `0 0 10px ${A}` : "none" }} />;
                })}</div>
                <motion.p initial={false} animate={{ opacity: scoped ? 1 : 0 }} className="mt-2 font-mono text-[11px]" style={{ color: A }}>Story Atom reads only this: ~1,000 of 30,000 tokens</motion.p>
              </>
            );
          })()}
          <motion.p initial={false} animate={{ opacity: at(0.22) ? 1 : 0 }} className="mt-auto pt-4 text-xl font-bold">"Probably the bar?" <span className="text-sm font-normal text-[#F56565]">· no source</span></motion.p>
        </motion.div>
        <motion.div initial={false} animate={{ opacity: at(0.3) ? 1 : 0.15 }} className="glow flex flex-col rounded-3xl border-2 bg-surface p-5" style={{ borderColor: A }}>
          <p className="flex items-center gap-2 text-xs font-bold tracking-widest uppercase" style={{ color: A }}>With <ToolLockup slug="story-atom" size={18} className="normal-case tracking-tight" /></p>
          {/* 1. touch the graph: hop to the anchor */}
          <div className="mt-3 flex items-center gap-1.5 text-xs font-bold">
            {["Mr. Waters", "arrives", "T8 anchor"].map((x, i) => (
              <motion.span key={x} initial={false} animate={{ opacity: at(0.32 + i * 0.04) ? 1 : 0, x: at(0.32 + i * 0.04) ? 0 : -8 }} className="flex items-center gap-1.5">
                {i > 0 && <span className="text-muted">→</span>}
                <span className={`rounded-full px-2 py-1 text-black ${i === 2 && at(0.42) && !at(0.6) ? "animate-pulse" : ""}`} style={{ background: i === 2 ? A : B }}>{x}</span>
              </motion.span>
            ))}
          </div>
          {/* 2. the 1,000-token touch diameter around the anchor */}
          <div className="mt-4">
            <div className="flex justify-between font-mono text-[10px] text-muted" style={{ opacity: draw }}><span>◄</span><span>1,000-token touch diameter</span><span>►</span></div>
            <div className="relative mt-1 flex h-3 gap-0.5">
              {SEGS.map((s, i) => (
                <div key={s.k} data-dst={i} className="h-full overflow-hidden rounded-sm bg-line" style={{ width: `${s.w}%` }}>
                  <div className="h-full" style={{ background: s.c, width: `${Math.min(1, draw * (i === 1 ? 1.6 : 1)) * 100}%`, marginLeft: i === 0 ? "auto" : 0, opacity: released ? 0.25 : 1, transition: "opacity .4s" }} />
                </div>
              ))}
            </div>
            <div className="mt-1 flex gap-0.5 font-mono text-[9px] text-muted" style={{ opacity: draw }}>{SEGS.map((s) => <span key={s.k} style={{ width: `${s.w}%` }} className="truncate">{s.k} {s.tok}</span>)}</div>
          </div>
          {/* 3. verbatim source slice delivered, then released to a pointer */}
          <div className="relative mt-3 min-h-[76px]">
            <motion.div initial={false} animate={{ opacity: at(0.6) && !released ? 1 : 0, y: released ? -6 : 0 }} className="space-y-0.5 text-[12px] leading-snug">
              {SEGS.map((s, i) => <motion.p key={s.k} initial={false} animate={{ opacity: at(0.6 + i * 0.03) ? 1 : 0 }} className="border-l-2 pl-2" style={{ borderColor: s.c, color: i === 1 ? undefined : "var(--color-muted)" }}>{s.txt}</motion.p>)}
            </motion.div>
            <motion.div initial={false} animate={{ opacity: released ? 1 : 0 }} className="absolute inset-0 flex items-center gap-2 font-mono text-[11px] text-muted">
              <span className="rounded-md border border-line px-2 py-1">T8 → src[T7 tail … T9 lead-in]</span> slice released · pointer kept
            </motion.div>
          </div>
          <motion.p initial={false} animate={{ opacity: at(0.74) ? 1 : 0 }} className="mt-auto pt-2 text-xl font-bold">"On the street." <span className="text-sm font-normal text-[#48BB78]">· cites T8, from the prior tail</span></motion.p>
        </motion.div>
      </div>
      <motion.p initial={false} animate={{ opacity: at(0.74) ? 1 : 0 }} className="text-center text-xs text-muted">Verbatim source, never a summary · ~1,000 tokens per touch, never the whole script · any agent can touch the graph and pick up full continuity.</motion.p>
    </div>
  );
}// ── 09 What it powers — interactive tabs ──
const POWERS = [
  { k: "Authorship", slug: "lucid-lines" },
  { k: "Production", slug: "morpheus-wire" },
  { k: "Space", slug: "spatiallang" },
  { k: "Adaptation", slug: "roll-ignition" },
] as const;
function S9({ d }: { d: Dev }) {
  return (
    <Scene d={d} n={9} eyebrow="What the graph powers" title="One graph. Every room reads it." body="Story Atom does one thing: it maps the DNA of your story into a graph an agent can understand, grow and reshape. Each Storyhouse tool reads that same graph in its own way. Tap to explore." len={5.2}>
      {(p) => <Powers p={p} d={d} />}
    </Scene>
  );
}
function Powers({ p, d }: { p: MotionValue<number>; d: Dev }) {
  const auto = useStep(p, 3);
  const [pick, setPick] = useState<number | null>(null);
  const k = pick ?? auto;
  return (
    <div className="flex h-full flex-col justify-center gap-3">
      <div className={`flex gap-1.5 rounded-full border border-line p-1 ${d === "m" ? "no-scrollbar overflow-x-auto" : ""}`}>
        {POWERS.map((x, i) => (
          <button key={x.k} onClick={() => setPick(i)} className={`relative flex flex-1 shrink-0 items-center justify-center gap-1.5 rounded-full px-3 py-2 text-sm font-bold ${k === i ? "text-black" : "text-muted"}`}>
            {k === i && <motion.span layoutId={`pw-${d}`} className="absolute inset-0 rounded-full" style={{ background: `linear-gradient(90deg,${A},${B})` }} />}
            <span className="relative"><ToolLogo slug={x.slug} size={18} /></span>
            <span className="relative">{x.k}</span>
          </button>
        ))}
      </div>
      <Panel className={`relative overflow-hidden ${d === "m" ? "min-h-[380px] p-4" : "min-h-[430px] p-6"}`}>
        <AnimatePresence mode="wait">
          <motion.div key={k} initial={{ opacity: 0, y: 16, filter: "blur(6px)" }} animate={{ opacity: 1, y: 0, filter: "blur(0px)" }} exit={{ opacity: 0, y: -16, filter: "blur(6px)" }} transition={{ duration: 0.4 }}>
            <div className="mb-3"><ToolLockup slug={POWERS[k].slug} size={26} /></div>
            {k === 0 && <Authorship d={d} />}
            {k === 1 && <Production d={d} />}
            {k === 2 && <SpaceTab d={d} />}
            {k === 3 && <Adaptation d={d} />}
          </motion.div>
        </AnimatePresence>
        {k !== 3 && (
          <motion.p initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 1.6 }} className="absolute right-4 bottom-3 left-4 flex items-center gap-2 border-t border-line pt-2 text-[11px] text-muted">
            <ToolLogo slug="roll-ignition" size={14} /> Change the graph and this regenerates - re-editable, redeployable.
          </motion.p>
        )}
      </Panel>
    </div>
  );
}
const fade = (i: number, base = 0) => ({ initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0 }, transition: { delay: base + i * 0.18, duration: 0.35 } });

// Lucid Lines: write, and the graph builds live beside you. Continuity rides along. Explore your own story.
function Authorship({ d }: { d: Dev }) {
  const LINES = [
    { txt: "Ben pushes through the door of the bar,", tag: "Ben", c: "#5A99FF" },
    { txt: "scanning for Julie.", tag: "Julie", c: "#ED64A6" },
    { txt: "She's at the counter, glass in hand.", tag: "Glass", c: "#F6AD55" },
    { txt: "Julie slips out to the street.", tag: "Street", c: "#38B2AC" },
  ];
  const NODES: [string, number, number, string][] = [["Bar", 50, 20, "#8C6BFF"], ["Ben", 18, 55, "#5A99FF"], ["Julie", 82, 55, "#ED64A6"], ["Glass", 50, 85, "#F6AD55"], ["Street", 88, 92, "#38B2AC"]];
  return (
    <div className={`grid gap-4 ${d === "m" ? "" : "grid-cols-[1.1fr_0.9fr]"}`}>
      <div className="rounded-2xl bg-surface-2 p-4 font-serif text-[14px] leading-relaxed">
        <p className="mb-2 font-sans text-[10px] font-bold tracking-widest text-muted uppercase">Document · Scene 1</p>
        {LINES.map((l, i) => (
          <motion.p key={i} {...fade(i)}>
            {l.txt} <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: i * 0.18 + 0.3 }} className="ml-1 rounded px-1 font-sans text-[10px] font-bold text-black" style={{ background: l.c }}>{l.tag}</motion.span>
          </motion.p>
        ))}
        <motion.p {...fade(0, 1.2)} className="mt-3 rounded-lg border border-[#F56565]/60 bg-[#F56565]/10 px-2 py-1 font-sans text-[11px]"><b className="text-[#F56565]">Continuity:</b> Julie is at the bar and on the street at T5.</motion.p>
      </div>
      <div>
        <svg viewBox="0 0 100 100" className={`relative -top-[15px] w-full overflow-visible ${d === "m" ? "h-36" : "h-48"}`}>
          {NODES.slice(1).map(([n, x, y, c], i) => <motion.line key={n} x1={50} y1={20} x2={x} y2={y} stroke={c} strokeOpacity={0.6} strokeWidth={0.8} initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.3 + i * 0.2, duration: 0.4 }} />)}
          {NODES.map(([n, x, y, c], i) => (
            <motion.g key={n} initial={{ opacity: 0, scale: 0 }} animate={{ opacity: 1, scale: 1 }} transition={{ delay: 0.2 + i * 0.2 }} style={{ transformOrigin: `${x}px ${y}px` }}>
              <circle cx={x} cy={y} r={i ? 5 : 7} fill={c} />
              <text x={x} y={y + (i ? 10 : -10)} textAnchor="middle" fontSize={6} fontWeight={700} fill="currentColor" className="text-fg">{n}</text>
            </motion.g>
          ))}
        </svg>
        <motion.div {...fade(0, 1.4)} className="flex flex-wrap gap-1.5">
          {["Characters", "Plots", "Narratives", "Arcs", "Motifs"].map((x) => <span key={x} className="rounded-full border border-line px-2 py-0.5 text-[11px] text-muted">{x}</span>)}
        </motion.div>
        <motion.p {...fade(0, 1.6)} className="mt-2 text-[12px] text-muted">The graph grows as you write. Explore your own characters, plots and threads at a glance.</motion.p>
      </div>
    </div>
  );
}

// Morpheus Wire: the graph pulls tracked references as ingredients and orchestrates a new frame. Real Orchid's Gambit data.
function Production({ d }: { d: Dev }) {
  const ING = [
    { src: "/media/orchid/cast-mei.webp", k: "cast_mei", note: "bridal red, seated, glancing down" },
    { src: "/media/orchid/cast-madame-chou.webp", k: "cast_madame_chou", note: "frame right, observing" },
    { src: "/media/orchid/loc-mei-room.webp", k: "loc_mei_room", note: "evening, lantern glow" },
  ];
  return (
    <div>
      <div className={`flex items-center gap-3 ${d === "m" ? "flex-col" : ""}`}>
        <div className={`grid shrink-0 gap-2 ${d === "m" ? "w-full grid-cols-3" : "w-[44%] grid-cols-3"}`}>
          {ING.map((g, i) => (
            <motion.div key={g.k} {...fade(i)} className="overflow-hidden rounded-xl border border-line bg-surface-2">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={g.src} alt={g.k} className={`w-full object-cover ${i === 2 ? "aspect-[3/4]" : "aspect-[3/4] object-top"}`} />
              <p className="truncate px-1.5 pt-1 font-mono text-[9px] font-bold">{g.k}</p>
              <p className="truncate px-1.5 pb-1 text-[9px] text-muted">{g.note}</p>
            </motion.div>
          ))}
        </div>
        <motion.div initial={{ opacity: 0, scaleX: 0 }} animate={{ opacity: 1, scaleX: 1 }} transition={{ delay: 0.7, duration: 0.4 }} className={`shrink-0 text-center font-mono text-[10px] font-bold ${d === "m" ? "" : "w-16"}`} style={{ color: "#9B5CFF" }}>{d === "m" ? "↓ orchestrate ↓" : "orchestrate →"}</motion.div>
        <motion.div initial={{ opacity: 0, scale: 0.92, filter: "blur(10px)" }} animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }} transition={{ delay: 1.0, duration: 0.6 }} className="flex-1 overflow-hidden rounded-xl border-2" style={{ borderColor: "#9B5CFF" }}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src="/media/orchid/f001.webp" alt="Generated frame f_001" className="aspect-video w-full object-cover" />
          <p className="px-2 py-1 font-mono text-[10px]"><b>f_001</b> · wide · Mei centre, Madame Chou right</p>
        </motion.div>
      </div>
      <motion.p {...fade(0, 1.5)} className="mt-3 text-[12px] text-muted">The graph tracks every cast interaction, pose and plate - when each reference was used and where. Morpheus Wire pulls them in as ingredients to keep every frame consistent. <span className="text-fg">The Orchid's Gambit, real project data.</span></motion.p>
    </div>
  );
}

// SpatialLang: location and space data become deterministic maps and worlds.
function SpaceTab({ d }: { d: Dev }) {
  const ROOMS: [string, number, number, number, number, string][] = [["Bar", 6, 8, 52, 46, "#8C6BFF"], ["Counter", 14, 18, 22, 8, "#F6AD55"], ["Door", 56, 24, 6, 14, "#86A9A5"], ["Street", 64, 8, 30, 80, "#38B2AC"]];
  const PINS: [string, number, number, string][] = [["Ben", 40, 34, "#5A99FF"], ["Julie", 78, 60, "#ED64A6"], ["Glass", 24, 22, "#F6AD55"]];
  return (
    <div className={`grid gap-4 ${d === "m" ? "" : "grid-cols-[0.8fr_1.2fr]"}`}>
      <div className="space-y-1.5 font-mono text-[11px]">
        {[["Location", "Bar", "contains Counter, Door"], ["Location", "Street", "adjacent to Bar via Door"], ["Space", "T7", "Julie → Street"], ["Space", "T8", "Ben at Bar, facing Door"]].map(([a, b, c], i) => (
          <motion.div key={i} {...fade(i)} className="rounded-lg bg-surface-2 px-2 py-1.5"><span style={{ color: "#38B2AC" }}>{a}</span> <b>{b}</b> <span className="text-muted">· {c}</span></motion.div>
        ))}
      </div>
      <svg viewBox="0 0 100 100" className={`w-full ${d === "m" ? "h-44" : "h-56"} rounded-xl bg-surface-2`}>
        {Array.from({ length: 10 }, (_, i) => <g key={i} stroke="currentColor" className="text-line" strokeWidth={0.2}><line x1={i * 10} y1={0} x2={i * 10} y2={100} /><line x1={0} y1={i * 10} x2={100} y2={i * 10} /></g>)}
        {ROOMS.map(([n, x, y, w, h, c], i) => (
          <motion.g key={n} initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ delay: 0.6 + i * 0.2 }}>
            <rect x={x} y={y} width={w} height={h} rx={1.5} fill={c} fillOpacity={0.16} stroke={c} strokeWidth={0.6} />
            <text x={x + 2} y={y + 5} fontSize={4} fontWeight={700} fill={c}>{n}</text>
          </motion.g>
        ))}
        {PINS.map(([n, x, y, c], i) => (
          <motion.g key={n} initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 1.4 + i * 0.15 }}>
            <circle cx={x} cy={y} r={2.4} fill={c} />
            <text x={x} y={y - 4} textAnchor="middle" fontSize={3.6} fontWeight={700} fill="currentColor" className="text-fg">{n}</text>
          </motion.g>
        ))}
      </svg>
      <motion.p {...fade(0, 1.6)} className={`text-[12px] text-muted ${d === "m" ? "" : "col-span-2"}`}>Location and space atoms feed SpatialLang the deterministic facts it needs - what's where, what connects, who stands where at each time point - so it can generate maps and worlds that match the story.</motion.p>
    </div>
  );
}

// Roll Ignition: change one fact, every surface regenerates from the graph.
function Adaptation({ d }: { d: Dev }) {
  const OUT = [{ slug: "lucid-lines", k: "Script" }, { slug: "morpheus-wire", k: "Frames" }, { slug: "spatiallang", k: "World" }];
  return (
    <div>
      <motion.div {...fade(0)} className="mx-auto max-w-md rounded-xl border border-line bg-surface-2 px-3 py-2 text-center text-sm">
        Edit: <span className="text-muted line-through">Julie slips out to the street</span> → <b style={{ color: A }}>Julie stays at the bar</b>
      </motion.div>
      <motion.div initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ delay: 0.5 }} className="my-3 flex justify-center">
        <motion.div animate={{ rotate: 360 }} transition={{ repeat: Infinity, duration: 6, ease: "linear" }} className="grid size-14 place-items-center rounded-full border-2 border-dashed" style={{ borderColor: A }}><ToolLogo slug="story-atom" size={30} /></motion.div>
      </motion.div>
      <div className={`grid gap-2 ${d === "m" ? "grid-cols-3" : "grid-cols-3"}`}>
        {OUT.map((o, i) => (
          <motion.div key={o.k} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: 0.9 + i * 0.2 }} className="rounded-xl bg-surface-2 p-2 text-center">
            <div className="flex justify-center"><ToolLogo slug={o.slug} size={24} /></div>
            <p className="mt-1 text-xs font-bold">{o.k}</p>
            <motion.p initial={{ opacity: 0 }} animate={{ opacity: [0, 1, 0.6, 1] }} transition={{ delay: 1.3 + i * 0.2, duration: 0.8 }} className="text-[10px]" style={{ color: "#48BB78" }}>↻ regenerated</motion.p>
          </motion.div>
        ))}
      </div>
      <motion.p {...fade(0, 1.9)} className="mt-3 text-[12px] text-muted">Roll Ignition makes the whole graph recursive: re-edit any fact and every surface that reads it - script, frames, world - updates and redeploys. It runs underneath every room.</motion.p>
    </div>
  );
}
// ── 10 Every room reads from it ──
function S10({ d }: { d: Dev }) {
  const rooms = [["lucid-lines", "Lucid Lines", "co-writes live"], ["spatiallang", "SpatialLang", "builds the places"], ["morpheus-wire", "Morpheus Wire", "renders the shots"], ["roll-ignition", "Roll Ignition", "lets you play it"]];
  return (
    <Scene d={d} n={10} eyebrow="The engine" title="Every room reads from it." body="Story Atom isn't a product on its own. It's the DNA every Storyhouse room reads from — and writes back to." len={2}>
      {(p) => <Hub p={p} d={d} rooms={rooms} />}
    </Scene>
  );
}
function Hub({ p, d, rooms }: { p: MotionValue<number>; d: Dev; rooms: string[][] }) {
  const s = useStep(p, 2);
  // Planetary ring: rooms orbit Story Atom on a tilted ellipse that slowly wobbles (precesses + nods).
  const [tm, setTm] = useStateD(0);
  const paused = useRef(false);
  const acc = useRef(0);
  useAnimationFrame((_, dt) => { if (!paused.current) { acc.current += Math.min(dt, 50) / 1000; setTm(acc.current); } });
  const RX = d === "m" ? 40 : 42; // % of box
  const squash = 0.34 + 0.08 * Math.sin(tm * 0.5); // ring "nods" toward / away from you
  const tilt = -14 + 7 * Math.sin(tm * 0.31); // ring axis wobbles
  const tr = (tilt * Math.PI) / 180;
  const orbit = (tm * Math.PI * 2) / 36; // one lap every 36s
  const ring = Array.from({ length: 73 }, (_, k) => {
    const th = (k / 72) * Math.PI * 2, x = RX * Math.cos(th), y = RX * squash * Math.sin(th);
    return `${50 + x * Math.cos(tr) - y * Math.sin(tr)},${50 + x * Math.sin(tr) + y * Math.cos(tr)}`;
  }).join(" ");
  return (
    <div className="absolute inset-0">
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full">
        <polyline points={ring} fill="none" stroke="currentColor" className="text-line" strokeWidth={0.35} strokeDasharray="1 1.2" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="absolute inset-0 z-[5] grid place-items-center">
        <motion.div animate={{ scale: [1, 1.05, 1] }} transition={{ repeat: Infinity, duration: 4, ease: "easeInOut" }}><ToolLockup slug="story-atom" size={d === "m" ? 64 : 96} stack /></motion.div>
      </div>
      {rooms.map(([slug, name, what], i) => {
        const th = (i / rooms.length) * Math.PI * 2 + orbit;
        const x = RX * Math.cos(th), y = RX * squash * Math.sin(th);
        const px = 50 + x * Math.cos(tr) - y * Math.sin(tr), py = 50 + x * Math.sin(tr) + y * Math.cos(tr);
        const depth = (Math.sin(th) + 1) / 2; // 0 = far side, 1 = near side
        return (
          <div key={slug} className="absolute -translate-x-1/2 -translate-y-1/2" style={{ left: `${px}%`, top: `${py}%`, zIndex: depth > 0.5 ? 10 : 1 }}>
            <motion.div initial={false} animate={{ opacity: s >= 1 ? 0.45 + depth * 0.55 : 0, scale: s >= 1 ? 0.72 + depth * 0.32 : 0.4 }} transition={{ opacity: { duration: 0.2 }, scale: { duration: 0.2 } }}>
              <Link href={`/tools/${slug}`} onMouseEnter={() => (paused.current = true)} onMouseLeave={() => (paused.current = false)} className="flex flex-col items-center text-center transition-transform hover:scale-110">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={`/brand/tools/${slug}.svg`} alt="" className={d === "m" ? "size-12" : "size-16"} style={{ filter: `blur(${(1 - depth) * 0.8}px)` }} />
                <span className="mt-1 text-sm font-bold whitespace-nowrap">{name}</span>
                <span className="text-[11px] whitespace-nowrap text-muted">{what}</span>
              </Link>
            </motion.div>
          </div>
        );
      })}
    </div>
  );
}
export function AtomTour({ d }: { d: Dev }) {
  return (
    <div className="relative">
      <div className="pointer-events-none absolute inset-0 opacity-50" style={{ background: `radial-gradient(60% 40% at 80% 10%, ${B}14, transparent), radial-gradient(50% 40% at 10% 60%, ${A}10, transparent)` }} />
      <S1 d={d} /><S2 d={d} /><S3 d={d} /><S4 d={d} /><S5 d={d} /><S6 d={d} /><S7 d={d} /><S8 d={d} /><S9 d={d} /><S10 d={d} />
    </div>
  );
}
