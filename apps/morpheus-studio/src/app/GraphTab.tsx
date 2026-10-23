import { useEffect, useRef } from 'react';
import { GraphNavigator } from '@storyatom/graph-navigator';
import navCss from '@storyatom/graph-navigator/style.css?raw';
import type { GraphPayload } from '../lib/engine';

// The navigator ships compiled CSS; inject it once as-is.
if (typeof document !== 'undefined' && !document.getElementById('sa-graph-navigator-css')) {
  const style = document.createElement('style');
  style.id = 'sa-graph-navigator-css';
  style.textContent = navCss;
  document.head.appendChild(style);
}

/** Story Atom's Graph Navigator, embedded: graph plane, time bar, in-view slider and the node track / detail panel. */
export function GraphTab({ data, progress }: { data: GraphPayload | null; progress: { done: number; total: number; stage?: string; running: boolean } }) {
  const host = useRef<HTMLDivElement>(null);
  const nav = useRef<GraphNavigator | null>(null);
  const loadedFor = useRef<string | null>(null);

  useEffect(() => {
    if (!host.current || !data) return;
    const g = data.graph as any;
    const key = g.project?.id ?? 'none';
    if (!nav.current) nav.current = new GraphNavigator(host.current, {});
    if (loadedFor.current !== key) { loadedFor.current = key; nav.current.load(g); }
    else nav.current.sync(g);   // live: keeps the person's camera, window and selection
  }, [data]);

  void progress;
  return (
    <div className="mw-graph">
      <div className="mw-graph-host" ref={host} />
      {data && !data.graph.timepoints.length && <div className="mw-graph-empty">No source yet. Attach a script in the chat to start the graph.</div>}
    </div>
  );
}

const STAGE_LABEL: Record<string, string> = { extract: 'Extract', cleanup: 'Align', l5_pass: 'Structure', living_stage: 'Living stage', rehydrate: 'Rehydrate', repair: 'Repair', satisfied: 'Satisfied' };

/** Story Atom progress, compact, for the tab bar (never on top of the graph). */
export function StoryAtomBadge({ done, total, stage, running, issues }: { done: number; total: number; stage?: string; running: boolean; issues?: number | null }) {
  if (!total) return null;
  const pct = Math.round((done / total) * 100);
  const label = stage === 'extract' ? (running ? 'Extracting' : 'Extract') : STAGE_LABEL[stage ?? ''] ?? stage ?? '';
  // in repair every time point is covered; what is left is the validator's open list
  if (stage === 'repair' && typeof issues === 'number') return (
    <div className="mw-storyatom" title="Story Atom: nodes the validator still rejects">
      <svg viewBox="0 0 64 64" className="mw-ring"><circle cx="32" cy="32" r="27" /><circle cx="32" cy="32" r="27" style={{ strokeDasharray: '169.6 169.6' }} /><text x="32" y="38">{issues}</text></svg>
      <div><b><i className="mw-dot" />Story Atom</b><span>{label} · {issues} open</span></div>
    </div>
  );
  return (
    <div className="mw-storyatom" title="Story Atom">
      <svg viewBox="0 0 64 64" className="mw-ring"><circle cx="32" cy="32" r="27" /><circle cx="32" cy="32" r="27" style={{ strokeDasharray: `${(pct / 100) * 169.6} 169.6` }} /><text x="32" y="38">{pct}%</text></svg>
      <div><b><i className="mw-dot" />Story Atom</b><span>{label} · {done}/{total}</span></div>
    </div>
  );
}
