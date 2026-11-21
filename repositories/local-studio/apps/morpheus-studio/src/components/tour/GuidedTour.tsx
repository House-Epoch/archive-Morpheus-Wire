import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { createPortal } from 'react-dom';
import { ArrowLeft, ArrowRight, MessageSquareQuote, X } from 'lucide-react';
import { AnimatedLogo } from '../MorpheusLogo';
import { TOUR_STEPS, type TourActions, type TourContext, type TourStep } from './tourSteps';
import './tour.css';

type Rect = { top: number; left: number; width: number; height: number };

const GAP = 14; // between the spotlight and the card
const EDGE = 12; // the card never comes closer than this to the window edge
const PAD = 8; // spotlight breathing room around the element
const WAIT_MS = 8000; // how long a step waits for its element to appear
const PREFER_MS = 2500; // how long it holds out for its first-choice element

/** Split a selector list at its top-level commas (not those inside :has(...) and the like). */
function alternatives(selector: string): string[] {
  const parts: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < selector.length; i += 1) {
    const ch = selector[i];
    if (ch === '(' || ch === '[') depth += 1;
    else if (ch === ')' || ch === ']') depth -= 1;
    else if (ch === ',' && depth === 0) { parts.push(selector.slice(start, i).trim()); start = i + 1; }
  }
  parts.push(selector.slice(start).trim());
  return parts.filter(Boolean);
}

/**
 * The element for a step: the first alternative in the list that matches wins (a preference
 * order, not document order). An alternative the browser cannot parse is skipped.
 */
function find(selector: string | undefined, firstOnly = false): HTMLElement | null {
  if (!selector) return null;
  const parts = alternatives(selector);
  for (const part of firstOnly ? parts.slice(0, 1) : parts) {
    try { const hit = document.querySelector<HTMLElement>(part); if (hit) return hit; } catch { /* next one */ }
  }
  return null;
}

function waitFor(selector: string | undefined, cancelled: () => boolean): Promise<HTMLElement | null> {
  return new Promise((resolve) => {
    const started = Date.now();
    const look = () => {
      if (cancelled()) return resolve(null);
      // The preferred element gets a moment to load before a fallback is accepted.
      const hit = find(selector, Date.now() - started < PREFER_MS);
      if (hit && hit.getBoundingClientRect().width > 0) return resolve(hit);
      if (!selector || Date.now() - started > WAIT_MS) return resolve(null);
      window.setTimeout(look, 90);
    };
    look();
  });
}

/** Where the card goes: under the element when there is room, else above, beside, or centred. */
function place(rect: Rect | null, card: { width: number; height: number }) {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const clampX = (x: number) => Math.min(Math.max(EDGE, x), vw - card.width - EDGE);
  const clampY = (y: number) => Math.min(Math.max(EDGE, y), vh - card.height - EDGE);
  if (!rect) return { left: (vw - card.width) / 2, top: (vh - card.height) / 2, side: 'none' as const, arrow: 0 };
  const cx = rect.left + rect.width / 2;
  const cy = rect.top + rect.height / 2;
  const below = vh - (rect.top + rect.height) - GAP;
  const above = rect.top - GAP;
  const right = vw - (rect.left + rect.width) - GAP;
  const left = rect.left - GAP;
  if (below >= card.height + EDGE) {
    const x = clampX(cx - card.width / 2);
    return { left: x, top: rect.top + rect.height + GAP, side: 'bottom' as const, arrow: cx - x };
  }
  if (above >= card.height + EDGE) {
    const x = clampX(cx - card.width / 2);
    return { left: x, top: rect.top - GAP - card.height, side: 'top' as const, arrow: cx - x };
  }
  if (right >= card.width + EDGE) {
    const y = clampY(cy - card.height / 2);
    return { left: rect.left + rect.width + GAP, top: y, side: 'right' as const, arrow: cy - y };
  }
  if (left >= card.width + EDGE) {
    const y = clampY(cy - card.height / 2);
    return { left: rect.left - GAP - card.width, top: y, side: 'left' as const, arrow: cy - y };
  }
  // A large element (a whole panel): the card sits inside it, at its lower edge.
  return { left: clampX(cx - card.width / 2), top: clampY(rect.top + rect.height - card.height - 24), side: 'none' as const, arrow: 0 };
}

/**
 * The guided tour: a spotlight on one part of the studio at a time, with a card that says what it
 * is for. Steps drive the real screens (Settings, the shelf, the demo project's tabs) through
 * `actions` and the controls' own test ids, so what you see is the studio itself.
 */
export function GuidedTour({ actions, onClose, steps = TOUR_STEPS }: {
  actions: TourActions;
  onClose: () => void;
  steps?: TourStep[];
}) {
  const ctxRef = useRef<TourContext | null>(null);
  if (!ctxRef.current) {
    ctxRef.current = {
      ...actions,
      demoReady: false,
      click: (selector) => { const el = find(selector); if (!el) return false; el.click(); return true; },
    };
  }
  const ctx = ctxRef.current;
  Object.assign(ctx, actions);

  const [index, setIndex] = useState(0);
  const [ready, setReady] = useState(false);
  const [target, setTarget] = useState<HTMLElement | null>(null);
  const [rect, setRect] = useState<Rect | null>(null);
  const [cardSize, setCardSize] = useState({ width: 360, height: 220 });
  const cardRef = useRef<HTMLDivElement>(null);
  const nextRef = useRef<HTMLButtonElement>(null);
  const busy = useRef(false);
  const generation = useRef(0);

  const step = steps[index];
  const visible = useMemo(() => steps.map((s, i) => ({ s, i })), [steps]);
  const position = visible.filter(({ s }) => !s.welcome).findIndex(({ i }) => i === index) + 1;
  const total = visible.filter(({ s }) => !s.welcome).length;

  // Show a step: run its enter, wait for its element, then spotlight it. False: the step skipped itself.
  const show = useCallback(async (to: number): Promise<boolean> => {
    const run = ++generation.current;
    setReady(false);
    setTarget(null);
    const next = steps[to];
    let entered: boolean | void = undefined;
    try { entered = await next.enter?.(ctx); } catch { /* a step that cannot set up still shows its card */ }
    if (entered === false || run !== generation.current) return false;
    const el = await waitFor(next.target, () => run !== generation.current);
    if (run !== generation.current) return false;
    el?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' });
    setIndex(to);
    setTarget(el);
    setReady(true);
    return true;
  }, [ctx, steps]);

  useEffect(() => { void show(0); return () => { generation.current += 1; }; }, [show]);

  const go = useCallback(async (direction: 1 | -1) => {
    if (busy.current) return;
    busy.current = true;
    try {
      try { await steps[index].leave?.(ctx); } catch { /* best effort */ }
      for (let to = index + direction; to >= 0; to += direction) {
        if (to >= steps.length) { onClose(); return; }
        if (steps[to].welcome) return;
        if (steps[to].when && !steps[to].when!(ctx)) continue;
        if (await show(to)) return;
      }
    } finally {
      busy.current = false;
    }
  }, [ctx, index, onClose, show, steps]);

  const close = useCallback(async () => {
    generation.current += 1;
    try { await steps[index].leave?.(ctx); } catch { /* best effort */ }
    onClose();
  }, [ctx, index, onClose, steps]);

  // Follow the element while it moves (panels animate, the window resizes).
  useEffect(() => {
    if (!target) { setRect(null); return; }
    let frame = 0;
    let last = '';
    const tick = () => {
      const r = target.getBoundingClientRect();
      const key = `${r.left}|${r.top}|${r.width}|${r.height}`;
      if (key !== last) {
        last = key;
        setRect({ top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: r.height + PAD * 2 });
      }
      frame = window.requestAnimationFrame(tick);
    };
    tick();
    return () => window.cancelAnimationFrame(frame);
  }, [target]);

  useLayoutEffect(() => {
    const card = cardRef.current;
    if (!card) return;
    const { width, height } = card.getBoundingClientRect();
    if (Math.abs(width - cardSize.width) > 1 || Math.abs(height - cardSize.height) > 1) setCardSize({ width, height });
  });

  useEffect(() => { if (ready) nextRef.current?.focus({ preventScroll: true }); }, [ready, index]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); void close(); }
      else if (e.key === 'ArrowRight') { e.preventDefault(); void go(1); }
      else if (e.key === 'ArrowLeft') { e.preventDefault(); void go(-1); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [close, go]);

  const spot = step.welcome ? null : rect;
  const where = place(spot, cardSize);
  const holeStyle: CSSProperties = spot
    ? { top: spot.top, left: spot.left, width: spot.width, height: spot.height }
    : { top: window.innerHeight / 2, left: window.innerWidth / 2, width: 0, height: 0 };
  const last = index === steps.length - 1;

  return createPortal(
    <div className={`mw-tour${ready ? ' is-ready' : ''}`} data-testid="guided-tour">
      {/* Clicks stay with the tour; it drives the studio itself. */}
      <div className="mw-tour-shield" onClick={(e) => e.stopPropagation()} />
      <div className={`mw-tour-hole${spot ? ' has-target' : ''}`} style={holeStyle} aria-hidden="true" />
      <div
        ref={cardRef}
        className={`mw-tour-card${step.welcome ? ' is-welcome' : ''} is-${where.side}`}
        style={{ top: where.top, left: where.left, '--arrow': `${where.arrow}px` } as CSSProperties}
        role="dialog"
        aria-modal="true"
        aria-labelledby="mw-tour-title"
        aria-describedby="mw-tour-body"
        data-testid="tour-card"
        key={step.id}
      >
        {step.welcome ? (
          <div className="mw-tour-mark" aria-hidden="true"><AnimatedLogo size={84} density="high" strokeMul={1.3} /></div>
        ) : (
          <div className="mw-tour-top">
            <span className="mw-tour-count" data-testid="tour-count">{position} of {total}</span>
            <button type="button" className="mw-tour-x" onClick={() => void close()} aria-label="Close the tour"><X size={15} /></button>
          </div>
        )}
        <h2 id="mw-tour-title">{step.title}</h2>
        <p id="mw-tour-body">{step.body}</p>
        {step.examples?.length ? (
          <div className="mw-tour-examples">
            <span><MessageSquareQuote size={13} aria-hidden="true" />Try saying</span>
            <ul>{step.examples.map((example) => <li key={example}>“{example}”</li>)}</ul>
          </div>
        ) : null}
        <div className="mw-tour-actions">
          {step.welcome ? (
            <button type="button" className="mw-tour-skip" onClick={() => void close()} data-testid="tour-skip">Not now</button>
          ) : (
            <>
              <button type="button" className="mw-tour-skip" onClick={() => void close()} data-testid="tour-skip">Skip tour</button>
              <span className="mw-tour-progress" aria-hidden="true"><i style={{ width: `${(position / total) * 100}%` }} /></span>
              <button type="button" className="mw-tour-back" onClick={() => void go(-1)} disabled={index <= 1} aria-label="Back" data-testid="tour-back">
                <ArrowLeft size={15} />
              </button>
            </>
          )}
          <button ref={nextRef} type="button" className="mw-tour-next" onClick={() => void go(1)} disabled={!ready} data-testid="tour-next">
            {step.welcome ? 'Start the tour' : last ? 'Finish' : 'Next'}
            {last ? null : <ArrowRight size={15} aria-hidden="true" />}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
