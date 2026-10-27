import { useEffect, useMemo, useRef, useState } from 'react';
import type { Graph } from '../vendor/graph-navigator/graph-navigator.js';
import type { Shaped } from './identity';
import { isJsonAnswer, StudioUnavailable } from './api';

type Nav = { selectById(id: string | null): boolean };

const KINDS: Record<string, string> = { CAST: 'Character', CHARACTER: 'Character', LOCATION: 'Location', PROP: 'Prop', TIME_OF_DAY: 'Time of day', DIALOGUE: 'Dialogue', ACTION: 'Action', WARDROBE: 'Wardrobe' };
export function kindLabel(type: string): string {
  const t = type.replace(/^L[1-6]\./, '');
  const known = KINDS[t.toUpperCase()];
  if (known) return known;
  const s = t.split('.').pop() || t;
  const words = s.replace(/_/g, ' ').toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

// Verbatim source lines already fetched, per project and time point. Survives closing and re-opening the panel.
const lines = new Map<string, string>();
const lineKey = (project: string, id: string) => project + '\u0000' + id;
const SHOWN = 3;

/** Slices are cut at a fixed word count: mark a cut start or end with an ellipsis. */
function passageText(parts: string[]): string {
  const t = parts.map(x => x.trim()).filter(Boolean).join(' ');
  return (/^[A-Z"'“‘(\d]/.test(t) ? '' : '…') + t + (/[.!?"'”’):]$/.test(t) ? '' : '…');
}

type Entry = { key: string; label: string; timepoints: string[] };
type AreaBlock = { id: string; label: string; entries: Entry[]; present: { node: string; timepoints: string[] }[] };

/** The right-side details for a node: every name it goes by, where each appears, and the source lines behind them. */
/** range: the time points in view, as inclusive positions on the timeline (null = all). */
export function IdentityPanel({ token, project, graph, shaped, nodeId, nav, range, onClose, onOpen }: {
  token: string; project: string; graph: Graph; shaped: Shaped; nodeId: string; nav: Nav; range: [number, number] | null; onClose: () => void; onOpen: (id: string) => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [, bump] = useState(0);
  const [failed, setFailed] = useState(false);
  const [pending, setPending] = useState(0);
  const [all, setAll] = useState<Record<string, boolean>>({});
  const node = shaped.graph.nodes.find(n => n.id === nodeId);
  const group = shaped.groups.get(nodeId);
  // Position on the timeline (the navigator numbers time points 1..N in this order).
  const index = useMemo(() => new Map([...graph.timepoints].sort((a, b) => a.index - b.index).map((t, i) => [t.id, i])), [graph.timepoints]);
  const scoped = !!range && (range[0] > 0 || range[1] < graph.timepoints.length - 1);
  const inView = (t: string) => { const i = index.get(t); return !scoped || (i !== undefined && i >= range![0] && i <= range![1]); };
  const rangeKey = scoped ? range!.join('-') : '';
  const nameOf = useMemo(() => {
    const m = new Map<string, string>();
    for (const n of graph.nodes) m.set(n.id, n.label);
    for (const n of shaped.graph.nodes) m.set(n.id, n.label);
    return m;
  }, [graph.nodes, shaped.graph.nodes]);

  // The node's own time points: its group when it has one, otherwise the time points it is linked to in the story graph.
  const own = useMemo(() => {
    if (group) return group.timepoints;
    const out: string[] = [];
    for (const e of graph.edges) {
      const other = e.source === nodeId ? e.target : e.target === nodeId ? e.source : '';
      if (other && index.has(other) && !out.includes(other)) out.push(other);
    }
    return out.sort((a, b) => (index.get(a) ?? 0) - (index.get(b) ?? 0));
  }, [group, graph.edges, nodeId, index]);
  // Only what the time points in view touch; a name or area with none of them is left out.
  const entries: Entry[] = useMemo(() => {
    const main = { key: nodeId, label: node?.label ?? group?.label ?? '', timepoints: own };
    return [main, ...(group ? group.members.filter(m => m.id !== nodeId && m.label !== main.label).map(m => ({ key: m.id, label: m.label, timepoints: m.timepoints })) : [])]
      .map(e => ({ ...e, timepoints: e.timepoints.filter(inView) })).filter(e => e.timepoints.length);
  }, [group, node, nodeId, own, rangeKey, index]);
  const areas: AreaBlock[] = useMemo(() => (shaped.areas.get(nodeId) ?? []).map(a => ({
    id: a.id, label: a.label,
    entries: [{ key: a.id, label: a.label, timepoints: a.timepoints }, ...a.members.map(m => ({ key: m.id, label: m.label, timepoints: m.timepoints }))]
      .map(e => ({ ...e, timepoints: e.timepoints.filter(inView) })).filter(e => e.timepoints.length),
    present: a.present.map(x => ({ ...x, timepoints: x.timepoints.filter(inView) })).filter(x => x.timepoints.length),
  })).filter(a => a.entries.length || a.present.length), [shaped.areas, nodeId, rangeKey, index]);
  const total = useMemo(() => {
    const u = new Set<string>();
    for (const e of [...entries, ...areas.flatMap(a => a.entries)]) for (const t of e.timepoints) u.add(t);
    return u.size;
  }, [entries, areas]);
  const disguises = shaped.disguises.filter(d => d.node === nodeId || d.of === nodeId);
  const relations = useMemo(() => {
    const outRel: Record<string, string[]> = {};
    const inRel: Record<string, string[]> = {};
    for (const e of shaped.graph.edges) {
      if (!e.kind || e.kind === 'time_point' || e.kind === 'born_from' || e.kind === 'same_as' || e.kind === 'disguise_of') continue;
      if (e.source === nodeId && nameOf.has(e.target)) {
        const list = (outRel[e.kind] ??= []);
        if (!list.includes(e.target)) list.push(e.target);
      } else if (e.target === nodeId && nameOf.has(e.source)) {
        const list = (inRel[e.kind] ??= []);
        if (!list.includes(e.source)) list.push(e.source);
      }
    }
    return { outRel, inRel };
  }, [shaped.graph.edges, nodeId, nameOf]);
  // Every other name, whether or not it is in view.
  const others = group ? group.members.filter(m => m.id !== nodeId && m.label !== node?.label) : [];
  const hasAka = others.length > 0;
  const named = entries.some(e => e.key !== nodeId);

  // Which time points' lines are on screen right now.
  const wanted = useMemo(() => {
    const ids: string[] = [];
    for (const e of [...entries, ...areas.flatMap(a => a.entries)]) for (const t of all[e.key] ? e.timepoints : e.timepoints.slice(0, SHOWN)) if (!ids.includes(t)) ids.push(t);
    return ids;
  }, [entries, areas, all]);
  const missing = wanted.filter(id => !lines.has(lineKey(project, id)));
  const missingKey = missing.join(',');
  useEffect(() => {
    if (!missing.length) return;
    const stop = new AbortController();
    setFailed(false); setPending(n => n + 1);
    const chunks: string[][] = [];
    for (let i = 0; i < missing.length; i += 120) chunks.push(missing.slice(i, i + 120));
    Promise.all(chunks.map(async ids => {
      const r = await fetch('/studio-api/source?project=' + encodeURIComponent(project) + '&tps=' + ids.map(encodeURIComponent).join(','), { headers: { Authorization: 'Bearer ' + token }, signal: stop.signal });
      if (!r.ok) throw Error('source');
      if (!isJsonAnswer(r)) throw new StudioUnavailable();
      const b = await r.json() as { slices?: { id: string; text: string }[] };
      for (const s of b.slices ?? []) lines.set(lineKey(project, s.id), s.text);
      for (const id of ids) if (!lines.has(lineKey(project, id))) lines.set(lineKey(project, id), '');
    }))
      .then(() => { if (!stop.signal.aborted) bump(n => n + 1); })
      .catch(() => { if (!stop.signal.aborted) setFailed(true); })
      .finally(() => { if (!stop.signal.aborted) setPending(n => n - 1); });
    return () => { stop.abort(); setPending(n => Math.max(0, n - 1)); };
  }, [missingKey, project, token]);

  useEffect(() => { setAll({}); heading.current?.focus(); }, [nodeId]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); onClose(); } };
    document.addEventListener('keydown', key);
    return () => document.removeEventListener('keydown', key);
  }, [onClose]);

  if (!node) return null;
  const span = scoped ? 'time points ' + (range![0] + 1) + '–' + (range![1] + 1) : '';
  const go = (id: string) => { nav.selectById(shaped.canonicalOf.get(id) ?? id); onOpen(shaped.canonicalOf.get(id) ?? id); };
  const chips = (tps: string[]) => (
    <span className="st-id-chips">
      {tps.map(t => <button key={t} type="button" className="st-id-chip" aria-label={'Time point ' + ((index.get(t) ?? 0) + 1)} title={'Time point ' + ((index.get(t) ?? 0) + 1)} onClick={() => nav.selectById(t)}>{(index.get(t) ?? 0) + 1}</button>)}
    </span>
  );
  const nameButton = (id: string) => <button type="button" className="st-id-link" onClick={() => go(id)}>{nameOf.get(id) ?? id}</button>;
  const evidence = (e: Entry) => {
    const open = all[e.key], list = open ? e.timepoints : e.timepoints.slice(0, SHOWN);
    const have = list.filter(t => lines.get(lineKey(project, t)));
    // Consecutive time points read as one passage.
    const passages: string[][] = [];
    for (const t of have) {
      const last = passages[passages.length - 1];
      if (last && (index.get(t) ?? -2) === (index.get(last[last.length - 1]) ?? -9) + 1) last.push(t); else passages.push([t]);
    }
    return (
      <>
        {passages.length ? <ul className="st-id-lines">{passages.map(p => <li key={p[0]}>{passageText(p.map(t => lines.get(lineKey(project, t)) as string))}</li>)}</ul>
          : pending && missing.some(id => list.includes(id)) ? <p className="st-id-quiet" role="status">Loading…</p> : null}
        {e.timepoints.length > SHOWN && !open ? <button type="button" className="st-id-more" onClick={() => setAll(a => ({ ...a, [e.key]: true }))}>Show all</button> : null}
      </>
    );
  };

  return (
    <aside className="st-id-panel" role="dialog" aria-modal="false" aria-labelledby="st-id-title" data-testid="identity-panel">
      <button type="button" className="st-id-close" aria-label="Close details" onClick={onClose}>
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
      </button>
      <div className="st-id-body">
        <p className="st-id-kind">{kindLabel(node.type)}</p>
        <h3 id="st-id-title" className="st-id-title" tabIndex={-1} ref={heading}>{node.label}</h3>
        {hasAka ? <p className="st-id-aka">Also known as {others.map(e => e.label).join(' · ')}</p> : null}
        {total ? <p className="st-id-count" data-testid="identity-count">Appears in {total} time point{total === 1 ? '' : 's'}{span ? ' of ' + span : ''}</p>
          : span ? <p className="st-id-count" data-testid="identity-count">Not in {span}</p> : null}
        {entries.length ? (
          <section aria-label={named ? 'Where each name appears' : 'Appears in'} data-testid="identity-names">
            <h4 className="st-id-sec">{named ? 'Where each name appears' : 'Appears in'}</h4>
            {entries.map(e => (
              <div key={e.key} className="st-id-name">
                <div className="st-id-name-head"><strong>{e.label}</strong>{chips(e.timepoints)}</div>
                {evidence(e)}
              </div>
            ))}
          </section>
        ) : null}
        {areas.length ? (
          <section aria-label="Areas" data-testid="identity-areas">
            <h4 className="st-id-sec">Areas</h4>
            {areas.map(a => (
              <div key={a.id} className="st-id-name" data-testid="identity-area">
                <div className="st-id-name-head"><strong>{a.label}</strong>{chips(a.entries.find(e => e.key === a.id)?.timepoints ?? [])}</div>
                {a.entries.map(e => (
                  <div key={e.key}>
                    {e.key === a.id ? null : <div className="st-id-name-head"><span>{e.label}</span>{chips(e.timepoints)}</div>}
                    {evidence(e)}
                  </div>
                ))}
                {a.present.map(x => (
                  <div key={x.node} className="st-id-name-head">{nameButton(x.node)}{chips(x.timepoints)}</div>
                ))}
              </div>
            ))}
          </section>
        ) : null}
        {failed ? <p className="st-id-quiet" role="alert">The source lines could not be loaded.</p> : null}
        {(relations.outRel.spoken_by?.length || relations.outRel.done_by?.length || relations.outRel.involves?.length || relations.inRel.spoken_by?.length || relations.inRel.done_by?.length) ? (
          <section aria-label="Placement" data-testid="identity-placement">
            {relations.outRel.spoken_by?.length ? (
              <div className="st-id-name">
                <h4 className="st-id-sec">Spoken by</h4>
                <div className="st-id-name-head">{relations.outRel.spoken_by.map(id => <span key={id}>{nameButton(id)} </span>)}</div>
              </div>
            ) : null}
            {relations.outRel.done_by?.length ? (
              <div className="st-id-name">
                <h4 className="st-id-sec">Performed by</h4>
                <div className="st-id-name-head">{relations.outRel.done_by.map(id => <span key={id}>{nameButton(id)} </span>)}</div>
              </div>
            ) : null}
            {relations.outRel.involves?.length ? (
              <div className="st-id-name">
                <h4 className="st-id-sec">Involves</h4>
                <div className="st-id-name-head">{relations.outRel.involves.map(id => <span key={id}>{nameButton(id)} </span>)}</div>
              </div>
            ) : null}
            {relations.inRel.spoken_by?.length ? (
              <div className="st-id-name">
                <h4 className="st-id-sec">Lines spoken ({relations.inRel.spoken_by.length})</h4>
                <div className="st-id-lines">{relations.inRel.spoken_by.slice(0, 12).map(id => <div key={id} style={{ marginBottom: 4 }}>{nameButton(id)}</div>)}</div>
              </div>
            ) : null}
            {relations.inRel.done_by?.length ? (
              <div className="st-id-name">
                <h4 className="st-id-sec">Actions performed ({relations.inRel.done_by.length})</h4>
                <div className="st-id-lines">{relations.inRel.done_by.slice(0, 12).map(id => <div key={id} style={{ marginBottom: 4 }}>{nameButton(id)}</div>)}</div>
              </div>
            ) : null}
          </section>
        ) : null}
        {disguises.length ? (
          <section aria-label="Disguises">
            <h4 className="st-id-sec">Disguises</h4>
            {disguises.map((d, i) => (
              <div key={i} className="st-id-name">
                <div className="st-id-disguise">
                  {d.node === nodeId ? <>Disguise of {nameButton(d.of)}</> : <>{node.label} appears in disguise as {nameButton(d.node)}</>}
                </div>
                {chips(d.timepoints)}
              </div>
            ))}
          </section>
        ) : null}
      </div>
    </aside>
  );
}
