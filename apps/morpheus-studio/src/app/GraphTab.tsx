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
export function GraphTab({ data }: { data: GraphPayload | null }) {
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

  // Cloud Studio's panel states. They sit beside the navigator, never inside it, and only when there is no graph to show.
  const empty = data && data.graph.nodes.length === 0 && data.graph.timepoints.length === 0;
  return (
    <div className="st-graph">
      <div className="st-graph-root" ref={host} />
      {!data ? (
        <div className="st-fill st-graph-overlay"><p className="st-wait" role="status"><span className="st-spin" aria-hidden="true" />Opening your story graph…</p></div>
      ) : empty ? (
        <div className="st-fill st-graph-overlay" data-testid="graph-empty">
          <div className="st-empty"><strong>No story yet</strong><p>Attach a script in the chat and your graph appears here.</p></div>
        </div>
      ) : null}
    </div>
  );
}

const STAGE_LABEL: Record<string, string> = { extract: 'Extract', cleanup: 'Align', l5_pass: 'Structure', living_stage: 'Living stage', rehydrate: 'Rehydrate', repair: 'Repair', satisfied: 'Satisfied' };

/** Story Atom progress, compact, for the tab bar (never on top of the graph). */
export function StoryAtomBadge({ done, total, stage, running }: { done: number; total: number; stage?: string; running: boolean }) {
  if (!total) return null;
  const pct = Math.round((done / total) * 100);
  const label = stage === 'extract' ? (running ? 'Extracting' : 'Extract') : STAGE_LABEL[stage ?? ''] ?? stage ?? '';
  return (
    <span className="st-sa" title={`Story Atom: ${label} · ${done} of ${total} time points`} data-testid="storyatom-progress">
      <span className="st-sa-bar" aria-hidden="true"><i style={{ width: pct + '%' }} /></span>
      <b>Story Atom</b><span>{label} · {pct}%</span>
    </span>
  );
}
