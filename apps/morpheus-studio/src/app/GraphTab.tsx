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

  const pct = progress.total ? Math.round((progress.done / progress.total) * 100) : 0;
  return (
    <div className="mw-graph">
      <div className="mw-graph-host" ref={host} />
      {data && !data.graph.timepoints.length && <div className="mw-graph-empty">No source yet. Attach a script in the chat to start the graph.</div>}
      {progress.total > 0 && (
        <div className="mw-storyatom" title="Story Atom extract progress">
          <div><b><i className="mw-dot" />Story Atom</b><span>{progress.stage === 'extract' ? (progress.running ? 'Extracting' : 'Extract') : progress.stage ?? ''} · {progress.done}/{progress.total}</span></div>
          <svg viewBox="0 0 64 64" className="mw-ring"><circle cx="32" cy="32" r="27" /><circle cx="32" cy="32" r="27" style={{ strokeDasharray: `${(pct / 100) * 169.6} 169.6` }} /><text x="32" y="37">{pct}%</text></svg>
        </div>
      )}
    </div>
  );
}
