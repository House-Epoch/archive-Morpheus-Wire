import { useEffect, useMemo, useRef, useState, type MouseEvent, type PointerEvent as ReactPointerEvent, type WheelEvent } from 'react';
import { ChevronLeft, ChevronRight, Crosshair, Download, FolderOpen, Minus, Network, Play, Plus, RotateCcw, Search, Tag, X } from 'lucide-react';
import { useMorpheusStore } from '../../store';
import type { SelectedItem, StoryProgress, StudioEntity, StudioGraphEdge, StudioGraphNode, StudioMoment, StudioView } from '../../types';
import { useStageRun } from '../../lib/stageRun';
import { clock, momentSeconds, timelineMoments } from './studioMedia';
import './showcase.css';

type Tab = 'project' | 'world' | 'media' | 'video';
type Filter = 'all' | 'cast' | 'locations' | 'props';

const STYLE_LABEL: Record<string, string> = {
  chiaroscuro_live: 'Neon noir', live_clear: 'Live action', western_comic: 'Western comic', anime: 'Anime',
};
const SCOPE_LABEL: Record<string, string> = {
  film: 'Film', short_story: 'Short film', trailer: 'Trailer', music_video: 'Music video', comic: 'Comic',
};

/** Shift-click any media to point the director at it. */
function usePointing() {
  const selected = useMorpheusStore((s) => s.selectedItems);
  const toggle = useMorpheusStore((s) => s.toggleItemSelection);
  const list = Array.isArray(selected) ? selected : [];
  return {
    ring: (id: string) => (list.some((i) => i.id === id) ? ' is-pointed' : ''),
    point: (item: SelectedItem) => (e: MouseEvent) => { if (e.shiftKey) { e.preventDefault(); toggle(item, true); } },
  };
}

/** Peaks of an audio file, decoded in the browser, normalised to 0–1. */
function useWaveform(url: string | null | undefined, bars: number): number[] | null {
  const [peaks, setPeaks] = useState<number[] | null>(null);
  useEffect(() => {
    if (!url) return;
    let cancelled = false;
    const context = new AudioContext();
    fetch(url).then((r) => r.arrayBuffer()).then((data) => context.decodeAudioData(data)).then((audio) => {
      const channel = audio.getChannelData(0);
      const step = Math.max(1, Math.floor(channel.length / bars));
      const raw = Array.from({ length: bars }, (_, i) => {
        let peak = 0;
        for (let j = i * step; j < Math.min(channel.length, (i + 1) * step); j += 16) peak = Math.max(peak, Math.abs(channel[j]));
        return peak;
      });
      const top = Math.max(...raw, 0.0001);
      if (!cancelled) setPeaks(raw.map((v) => v / top));
    }).catch(() => undefined).finally(() => { void context.close(); });
    return () => { cancelled = true; };
  }, [url, bars]);
  return url ? peaks : null;
}

function Waveform({ url, bars, tone, label, height = 28 }: { url: string | null; bars: number; tone: 'amber' | 'violet' | 'cyan'; label: string; height?: number }) {
  const peaks = useWaveform(url, bars);
  return (
    <div className={`sc-wave is-${tone}`} role="img" aria-label={label} style={{ height: height + 8 }}>
      {(peaks ?? Array.from({ length: bars }, () => 0.08)).map((v, i) => (
        <span key={i} style={{ height: Math.max(3, Math.round(v * height)) }} />
      ))}
    </div>
  );
}

function Shimmer({ ratio, label }: { ratio: string; label?: string }) {
  return <div className="sc-shim" style={{ aspectRatio: ratio }}>{label}</div>;
}

function ago(at: string): string {
  const minutes = Math.round((Date.now() - Date.parse(at)) / 60000);
  if (!Number.isFinite(minutes)) return '';
  if (minutes < 1) return 'now';
  if (minutes < 60) return `${minutes}m`;
  return minutes < 1440 ? `${Math.round(minutes / 60)}h` : `${Math.round(minutes / 1440)}d`;
}

function GraphValue({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === '') return <span className="sc-faint">—</span>;
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') return <span>{String(value)}</span>;
  if (Array.isArray(value)) {
    if (!value.length) return <span className="sc-faint">—</span>;
    return <ul className="sc-graph-list">{value.map((item, index) => <li key={index}><GraphValue value={item} /></li>)}</ul>;
  }
  if (typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>);
    if (!entries.length) return <span className="sc-faint">—</span>;
    return <dl className="sc-graph-fields">{entries.map(([key, item]) => (
      <div key={key}><dt>{key.replace(/_/g, ' ')}</dt><dd><GraphValue value={item} /></dd></div>
    ))}</dl>;
  }
  return <span>{String(value)}</span>;
}

const GRAPH_TYPE_LABEL: Record<string, string> = {
  syn: 'Synopsis', aes: 'Aesthetic', vis: 'Visual register', cul: 'Culture', spc: 'Species',
  cast: 'Character', age: 'Age', xtr: 'Extra', crd: 'Crowd', loc: 'Location', subloc: 'Sublocation',
  prop: 'Prop', mode: 'Prop mode', dlg: 'Source dialogue', dlgx: 'Authored dialogue', cho: 'Choreography',
  chr: 'Chronicle moment', lane: 'Story lane', rel: 'Relation', fac: 'Faction', nar: 'Narrative',
  ke: 'Key event', cfl: 'Conflict', thm: 'Theme', lore: 'Lore', arc: 'Character arc', vw: 'Viewpoint',
  mov: 'Movement and action', state: 'Character state', state_trigger: 'State trigger',
};

// The story wiki: Story Atom's graph by subject, filling in as each agent's part lands.
const WIKI_SECTIONS: { id: string; title: string; types: string[] }[] = [
  { id: 'world', title: 'World', types: ['syn', 'aes', 'vis', 'cul', 'spc', 'lore', 'fac'] },
  { id: 'people', title: 'People', types: ['cast', 'age', 'state', 'state_trigger', 'xtr', 'crd', 'arc', 'vw'] },
  { id: 'places', title: 'Places', types: ['loc', 'subloc', 'cho'] },
  { id: 'props', title: 'Props', types: ['prop', 'mode'] },
  { id: 'story', title: 'Story', types: ['chr', 'lane', 'nar', 'ke', 'cfl', 'thm', 'rel', 'mov'] },
  { id: 'dialogue', title: 'Dialogue', types: ['dlg', 'dlgx'] },
];
const SUMMARY_FIELDS = ['synopsis', 'logline', 'premise', 'description', 'line', 'text', 'appearance', 'summary',
  'register', 'general', 'wardrobe', 'condition', 'statement', 'from', 'wants'];

function entrySummary(node: StudioGraphNode): string {
  const fields = node.fields ?? {};
  for (const key of SUMMARY_FIELDS) {
    const value = fields[key];
    if (typeof value === 'string' && value.trim()) return value.trim();
  }
  const first = Object.values(fields).find((v) => typeof v === 'string' && v.trim().length > 24);
  return typeof first === 'string' ? first.trim() : node.body;
}

type GraphCategory = 'all' | 'people' | 'places' | 'props' | 'world' | 'story';

const GRAPH_CATEGORIES: { id: GraphCategory; label: string; color: string; types: string[] }[] = [
  { id: 'all', label: 'All', color: '#65d3ff', types: [] },
  { id: 'people', label: 'Characters', color: '#f3bf74', types: ['cast', 'age', 'state', 'state_trigger', 'xtr', 'crd', 'arc', 'vw'] },
  { id: 'places', label: 'Places', color: '#3bd4a0', types: ['loc', 'subloc', 'cho'] },
  { id: 'props', label: 'Props', color: '#9b85ff', types: ['prop', 'mode'] },
  { id: 'world', label: 'World', color: '#65d3ff', types: ['syn', 'aes', 'vis', 'cul', 'spc', 'lore', 'fac'] },
  { id: 'story', label: 'Moments & Story', color: '#ff7eb6', types: ['chr', 'lane', 'nar', 'ke', 'cfl', 'thm', 'rel', 'mov', 'dlg', 'dlgx'] },
];

function nodeCategory(type: string): { id: GraphCategory; label: string; color: string } {
  for (const cat of GRAPH_CATEGORIES) {
    if (cat.id !== 'all' && cat.types.includes(type)) return cat;
  }
  return { id: 'world', label: 'World', color: '#65d3ff' };
}

function formatFieldPreview(value: unknown): string {
  if (value === null || value === undefined || value === '') return '';
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'number' || typeof value === 'boolean') return String(value);
  if (Array.isArray(value)) {
    return value.map((item) => formatFieldPreview(item)).filter(Boolean).join(', ');
  }
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${formatFieldPreview(v)}`)
      .join(' · ');
  }
  return String(value);
}

function truncateText(text: string, maxLen: number): string {
  const clean = text.replace(/\s+/g, ' ').trim();
  return clean.length > maxLen ? `${clean.slice(0, maxLen - 1)}…` : clean;
}

interface VaultFieldSatellite {
  id: string;
  parentId: string;
  fieldKey: string;
  label: string;
  preview: string;
  value: unknown;
  x: number;
  y: number;
}

interface VaultPositionedNode {
  node: StudioGraphNode;
  category: { id: GraphCategory; label: string; color: string };
  x: number;
  y: number;
  radius: number;
  imageUrl: string | null;
  variants: { id: string; name: string; imageUrl: string | null }[];
  satellites: VaultFieldSatellite[];
}

/**
 * Unifies authored StoryAtom graph nodes with live project cast, locations, props,
 * brief, and moments so the Obsidian-style vault graph is always populated and
 * expands live as the director or Story Atom learns about the project.
 */
function buildVaultGraph(studio: StudioView): {
  nodes: StudioGraphNode[];
  edges: StudioGraphEdge[];
  entityById: Map<string, StudioEntity>;
} {
  const entityById = new Map<string, StudioEntity>();
  for (const c of studio.cast) entityById.set(c.id, c);
  for (const l of studio.locations) entityById.set(l.id, l);
  for (const p of studio.props) entityById.set(p.id, p);

  const byId = new Map<string, StudioGraphNode>();
  for (const raw of studio.authoredGraph ?? []) {
    const entity = entityById.get(raw.id);
    byId.set(raw.id, {
      ...raw,
      imageUrl: raw.imageUrl ?? entity?.imageUrl ?? null,
    });
  }

  // Synthesize root synopsis node from brief if no syn_ node exists yet
  const hasSyn = Array.from(byId.values()).some((n) => n.type === 'syn');
  if (!hasSyn && (studio.brief.name || studio.brief.synopsis || studio.brief.premise || studio.brief.logline)) {
    const briefFields: Record<string, unknown> = {};
    if (studio.brief.scope) briefFields.scope = SCOPE_LABEL[studio.brief.scope] ?? studio.brief.scope;
    if (studio.brief.style) briefFields.style = STYLE_LABEL[studio.brief.style] ?? studio.brief.style;
    if (studio.brief.look) briefFields.visual_look = studio.brief.look;
    if (studio.brief.premise) briefFields.premise = studio.brief.premise;
    if (studio.brief.synopsis) briefFields.synopsis = studio.brief.synopsis;
    if (studio.brief.notes) briefFields.notes = studio.brief.notes;
    if (studio.brief.aspect) briefFields.aspect_ratio = studio.brief.aspect;
    byId.set('syn_main', {
      id: 'syn_main',
      wave: '1',
      type: 'syn',
      title: studio.brief.name || 'Project Synopsis',
      authoredBy: 'director_chat',
      scope: studio.brief.scope,
      fields: briefFields,
      body: studio.brief.synopsis || studio.brief.logline || studio.brief.premise || '',
      imageUrl: studio.brief.coverUrl ?? studio.brief.moodboardUrl ?? null,
    });
  }

  // Ensure every cast, location, and prop in studio appears in the graph
  for (const c of studio.cast) {
    if (!byId.has(c.id)) {
      const fields: Record<string, unknown> = {};
      if (c.description) fields.appearance = c.description;
      if (c.source) fields.reference_source = c.source;
      if (c.moments.length) fields.moments = c.moments.map((m) => `Moment ${m}`).join(', ');
      byId.set(c.id, {
        id: c.id,
        wave: '2',
        type: 'cast',
        title: c.name || c.id,
        authoredBy: 'director',
        scope: studio.brief.scope,
        fields,
        body: c.description || '',
        imageUrl: c.imageUrl,
      });
    }
  }
  for (const l of studio.locations) {
    if (!byId.has(l.id)) {
      const fields: Record<string, unknown> = {};
      if (l.description) fields.atmosphere = l.description;
      if (l.moments.length) fields.moments = l.moments.map((m) => `Moment ${m}`).join(', ');
      byId.set(l.id, {
        id: l.id,
        wave: '2',
        type: 'loc',
        title: l.name || l.id,
        authoredBy: 'director',
        scope: studio.brief.scope,
        fields,
        body: l.description || '',
        imageUrl: l.imageUrl,
      });
    }
  }
  for (const p of studio.props) {
    if (!byId.has(p.id)) {
      const fields: Record<string, unknown> = {};
      if (p.description) fields.description = p.description;
      if (p.moments.length) fields.moments = p.moments.map((m) => `Moment ${m}`).join(', ');
      byId.set(p.id, {
        id: p.id,
        wave: '2',
        type: 'prop',
        title: p.name || p.id,
        authoredBy: 'director',
        scope: studio.brief.scope,
        fields,
        body: p.description || '',
        imageUrl: p.imageUrl,
      });
    }
  }
  for (const m of studio.moments) {
    if (!byId.has(m.id)) {
      const fields: Record<string, unknown> = { line: m.line };
      if (m.castIds.length) fields.characters = m.castIds;
      if (m.locationIds.length) fields.locations = m.locationIds;
      if (m.dialogue.length) fields.dialogue = m.dialogue.map((d) => `${d.speaker}: "${d.text}"`);
      byId.set(m.id, {
        id: m.id,
        wave: '3',
        type: 'chr',
        title: `Moment ${m.seq}`,
        authoredBy: 'director',
        scope: studio.brief.scope,
        fields,
        body: m.line,
        imageUrl: m.frameUrl,
      });
    }
  }

  const nodes = Array.from(byId.values());
  const edgeKeys = new Set<string>();
  const edges: StudioGraphEdge[] = [];
  const addEdge = (source: string, target: string, type: string) => {
    if (!source || !target || source === target || !byId.has(source) || !byId.has(target)) return;
    const pair = [source, target].sort().join('::');
    if (edgeKeys.has(pair)) return;
    edgeKeys.add(pair);
    edges.push({ source, target, type });
  };

  for (const e of studio.authoredEdges ?? []) {
    addEdge(e.source, e.target, e.type || 'RELATES_TO');
  }

  // Infer edges from moment castIds / locationIds and field CID references
  const synNode = nodes.find((n) => n.type === 'syn');
  for (const m of studio.moments) {
    for (const cid of m.castIds) addEdge(m.id, cid, 'APPEARS_IN');
    for (const lid of m.locationIds) addEdge(m.id, lid, 'LOCATED_AT');
  }
  const cidRegex = /\b(?:cast|loc|subloc|prop|mode|chr|syn|aes|vis|cul|spc|age|state|rel|fac|nar|ke|cfl|thm|lore|arc|dlg|dlgx)_[a-z0-9_]+\b/gi;
  for (const n of nodes) {
    const rawText = `${JSON.stringify(n.fields ?? {})} ${n.body ?? ''}`;
    const matches = rawText.match(cidRegex) ?? [];
    for (const match of matches) {
      addEdge(n.id, match.toLowerCase(), 'RELATES_TO');
    }
    if (synNode && n.id !== synNode.id && ['cast', 'loc', 'prop', 'aes', 'vis', 'thm'].includes(n.type)) {
      addEdge(synNode.id, n.id, 'ANCHORS');
    }
  }

  return { nodes, edges, entityById };
}

function extractNodeFields(node: StudioGraphNode): { key: string; label: string; preview: string; value: unknown }[] {
  const entries = Object.entries(node.fields ?? {}).filter(
    ([key, val]) => key !== 'cid' && key !== 'name' && val !== null && val !== undefined && val !== '' && (!Array.isArray(val) || val.length > 0),
  );
  const result = entries.map(([key, value]) => ({
    key,
    label: key.replace(/_/g, ' '),
    preview: truncateText(formatFieldPreview(value), 34),
    value,
  })).filter((f) => f.preview.length > 0);

  if (result.length === 0 && node.body.trim()) {
    result.push({
      key: 'summary',
      label: 'summary',
      preview: truncateText(node.body, 34),
      value: node.body,
    });
  }
  return result;
}

function WikiEntry({ node, onInspect }: { node: StudioGraphNode; onInspect: (node: StudioGraphNode, fieldKey?: string) => void }) {
  const fields = Object.entries(node.fields ?? {}).filter(([key]) => key !== 'cid' && key !== 'name');
  const summary = entrySummary(node);
  const cat = nodeCategory(node.type);
  return (
    <article className="sc-wiki-entry" id={`wiki-${node.id}`} data-testid="wiki-entry">
      <header>
        <button type="button" className="sc-wiki-entry-btn" onClick={() => onInspect(node)} title="Open node details">
          <i className="sc-wiki-dot" style={{ background: cat.color }} aria-hidden="true" />
          <h4>{node.title || node.id}</h4>
        </button>
        <span className="sc-tag">{GRAPH_TYPE_LABEL[node.type] ?? node.type.replace(/_/g, ' ')}</span>
      </header>
      {summary ? <p className="sc-wiki-summary">{summary}</p> : null}
      {fields.length ? (
        <details className="sc-wiki-more">
          <summary>All details · {fields.length}</summary>
          <dl className="sc-graph-fields">{fields.map(([key, value]) => (
            <div key={key}><dt>{key.replace(/_/g, ' ')}</dt><dd><GraphValue value={value} /></dd></div>
          ))}</dl>
          <p className="sc-graph-meta"><span className="sc-mono">{node.id}</span>
            {node.authoredBy ? <span>by <b>{node.authoredBy.replace(/_/g, ' ')}</b></span> : null}
            {node.wave ? <span>wave <b>{node.wave}</b></span> : null}</p>
        </details>
      ) : null}
    </article>
  );
}

function GraphNodeModal({
  node,
  highlightedField,
  allNodes,
  edges,
  entity,
  onClose,
  onSelectNode,
}: {
  node: StudioGraphNode;
  highlightedField: string | null;
  allNodes: StudioGraphNode[];
  edges: StudioGraphEdge[];
  entity?: StudioEntity;
  onClose: () => void;
  onSelectNode: (next: StudioGraphNode, fieldKey?: string) => void;
}) {
  const toggleSelection = useMorpheusStore((s) => s.toggleItemSelection);
  const selectedItems = useMorpheusStore((s) => s.selectedItems);
  const cat = nodeCategory(node.type);
  const fields = Object.entries(node.fields ?? {}).filter(([key]) => key !== 'cid' && key !== 'name');
  const summary = entrySummary(node);
  const connected = useMemo(() => {
    const byId = new Map(allNodes.map((n) => [n.id, n]));
    const links: { other: StudioGraphNode; relation: string }[] = [];
    for (const e of edges) {
      if (e.source === node.id && byId.has(e.target)) {
        links.push({ other: byId.get(e.target)!, relation: e.type });
      } else if (e.target === node.id && byId.has(e.source)) {
        links.push({ other: byId.get(e.source)!, relation: e.type });
      }
    }
    return links;
  }, [allNodes, edges, node.id]);

  const pointableType: SelectedItem['type'] | null =
    node.type === 'cast' || node.type === 'state' || node.type === 'age' ? 'cast'
      : node.type === 'loc' || node.type === 'subloc' ? 'location'
      : node.type === 'prop' || node.type === 'mode' ? 'prop'
      : node.type === 'chr' ? 'storyboard'
      : null;
  const pointableId = node.type === 'chr' ? `frame:${node.id}` : node.id;
  const isPointed = (selectedItems ?? []).some((i) => i.id === pointableId);

  const gallery = useMemo(() => {
    const list: { id: string; name: string; imageUrl: string }[] = [];
    const primaryUrl = node.imageUrl ?? entity?.imageUrl;
    if (primaryUrl) list.push({ id: node.id, name: node.title || node.id, imageUrl: primaryUrl });
    for (const v of entity?.variants ?? []) {
      if (v.imageUrl && !list.some((item) => item.imageUrl === v.imageUrl)) {
        list.push({ id: v.id, name: v.name, imageUrl: v.imageUrl });
      }
    }
    return list;
  }, [entity, node]);

  useEffect(() => {
    const onKey = (e: globalThis.KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div className="sc-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="sc-modal-title"
      data-testid="graph-node-modal" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="sc-modal">
        <header className="sc-modal-head">
          <div className="sc-modal-title-wrap">
            <div className="sc-modal-badges">
              <span className="sc-modal-cat" style={{ borderColor: cat.color, color: cat.color }}>
                <i style={{ background: cat.color }} aria-hidden="true" />
                {GRAPH_TYPE_LABEL[node.type] ?? node.type.replace(/_/g, ' ')}
              </span>
              <span className="sc-chip is-mono">{node.id}</span>
              {node.wave ? <span className="sc-chip">Wave {node.wave}</span> : null}
              {node.authoredBy ? <span className="sc-chip">by {node.authoredBy.replace(/_/g, ' ')}</span> : null}
            </div>
            <h2 id="sc-modal-title">{node.title || node.id}</h2>
          </div>
          <div className="sc-modal-actions">
            {pointableType ? (
              <button
                type="button"
                className={`sc-btn${isPointed ? ' is-pointed' : ''}`}
                onClick={() => toggleSelection({ type: pointableType, id: pointableId, name: node.title || node.id }, true)}
              >
                <Crosshair size={14} aria-hidden="true" />
                {isPointed ? 'Pointed in chat' : 'Point director at this'}
              </button>
            ) : null}
            <button type="button" className="sc-modal-close" aria-label="Close node details" onClick={onClose}>
              <X size={18} aria-hidden="true" />
            </button>
          </div>
        </header>

        <div className="sc-modal-body">
          {gallery.length > 0 ? (
            <div className="sc-modal-gallery">
              {gallery.map((img) => (
                <figure key={img.id} className="sc-modal-plate">
                  <img src={img.imageUrl} alt={img.name} />
                  <figcaption>{img.name}</figcaption>
                </figure>
              ))}
            </div>
          ) : null}

          {summary ? (
            <section className="sc-modal-section">
              <h3>Overview</h3>
              <p className="sc-modal-prose">{summary}</p>
            </section>
          ) : null}

          {node.body && node.body.trim() && node.body.trim() !== summary ? (
            <section className="sc-modal-section">
              <h3>Authored Notes</h3>
              <p className="sc-modal-prose">{node.body}</p>
            </section>
          ) : null}

          <section className="sc-modal-section" data-testid="graph-modal-fields">
            <h3>Node Fields & Attributes ({fields.length})</h3>
            {fields.length > 0 ? (
              <div className="sc-modal-field-grid">
                {fields.map(([key, value]) => (
                  <div
                    key={key}
                    className={`sc-modal-field-card${highlightedField === key ? ' is-highlighted' : ''}`}
                    data-testid={`graph-modal-field-${key}`}
                  >
                    <span className="sc-modal-field-key">
                      <Tag size={11} aria-hidden="true" />
                      {key.replace(/_/g, ' ')}
                    </span>
                    <div className="sc-modal-field-val">
                      <GraphValue value={value} />
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <p className="sc-faint">No structured fields authored on this node yet.</p>
            )}
          </section>

          {connected.length > 0 ? (
            <section className="sc-modal-section" data-testid="graph-modal-connections">
              <h3>Connected Graph Nodes ({connected.length})</h3>
              <div className="sc-modal-links">
                {connected.map(({ other, relation }) => {
                  const otherCat = nodeCategory(other.type);
                  return (
                    <button
                      key={`${relation}-${other.id}`}
                      type="button"
                      className="sc-modal-link-chip"
                      onClick={() => onSelectNode(other)}
                    >
                      <i style={{ background: otherCat.color }} aria-hidden="true" />
                      <span className="sc-modal-link-rel sc-mono">{relation.replace(/_/g, ' ')}</span>
                      <strong>{other.title || other.id}</strong>
                      <span className="sc-mono sc-faint">{other.id}</span>
                    </button>
                  );
                })}
              </div>
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}

/**
 * Obsidian-vault-style interactive node graph in the Project tab.
 * Renders character, place, prop, world, and moment bubbles with their names on the bubbles,
 * extending outward to satellite bubbles for every field/detail as the system learns about the story.
 */
function StoryGraphVault({
  studio,
  writing,
  onInspectNode,
}: {
  studio: StudioView;
  writing: boolean;
  onInspectNode: (node: StudioGraphNode, fieldKey?: string) => void;
}) {
  const { nodes: allNodes, edges: allEdges, entityById } = useMemo(() => buildVaultGraph(studio), [studio]);
  const [category, setCategory] = useState<GraphCategory>('all');
  const [query, setQuery] = useState('');
  const [showAllFields, setShowAllFields] = useState(true);
  const [hoveredNodeId, setHoveredNodeId] = useState<string | null>(null);
  const [focusedNodeId, setFocusedNodeId] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [nodeOffsets, setNodeOffsets] = useState<Record<string, { dx: number; dy: number }>>({});
  const dragRef = useRef<
    | { kind: 'pan'; startX: number; startY: number; origX: number; origY: number; moved: boolean }
    | { kind: 'node'; id: string; startX: number; startY: number; origDx: number; origDy: number; moved: boolean }
    | null
  >(null);

  const filteredNodes = useMemo(() => {
    const q = query.trim().toLowerCase();
    return allNodes.filter((n) => {
      if (category !== 'all') {
        const cat = nodeCategory(n.type);
        if (cat.id !== category) return false;
      }
      if (!q) return true;
      const inTitle = (n.title || '').toLowerCase().includes(q) || n.id.toLowerCase().includes(q);
      const inBody = (n.body || '').toLowerCase().includes(q);
      const inFields = JSON.stringify(n.fields ?? {}).toLowerCase().includes(q);
      return inTitle || inBody || inFields;
    });
  }, [allNodes, category, query]);

  const WIDTH = 980;
  const HEIGHT = 540;
  const CX = WIDTH / 2;
  const CY = HEIGHT / 2;

  const positioned = useMemo<VaultPositionedNode[]>(() => {
    const count = filteredNodes.length;
    if (!count) return [];

    // Group into concentric/sectored rings so world/synopsis anchors the center,
    // characters/places/props form the primary constellation, and moments orbit outside.
    const centerNodes = filteredNodes.filter((n) => n.type === 'syn' || n.type === 'aes' || n.type === 'vis');
    const primaryNodes = filteredNodes.filter((n) => !centerNodes.includes(n) && n.type !== 'chr' && n.type !== 'dlg' && n.type !== 'dlgx');
    const outerNodes = filteredNodes.filter((n) => n.type === 'chr' || n.type === 'dlg' || n.type === 'dlgx');

    const baseCoords = new Map<string, { x: number; y: number; angle: number }>();

    if (centerNodes.length === 1) {
      baseCoords.set(centerNodes[0].id, { x: CX, y: CY, angle: -Math.PI / 2 });
    } else {
      centerNodes.forEach((n, idx) => {
        const angle = (idx / Math.max(1, centerNodes.length)) * Math.PI * 2 - Math.PI / 2;
        baseCoords.set(n.id, {
          x: CX + Math.cos(angle) * 58,
          y: CY + Math.sin(angle) * 46,
          angle,
        });
      });
    }

    const ring1RadiusX = centerNodes.length ? 225 : 185;
    const ring1RadiusY = centerNodes.length ? 150 : 130;
    primaryNodes.forEach((n, idx) => {
      const angle = (idx / Math.max(1, primaryNodes.length)) * Math.PI * 2 - Math.PI / 2;
      baseCoords.set(n.id, {
        x: CX + Math.cos(angle) * ring1RadiusX,
        y: CY + Math.sin(angle) * ring1RadiusY,
        angle,
      });
    });

    const ring2RadiusX = primaryNodes.length ? 365 : 250;
    const ring2RadiusY = primaryNodes.length ? 210 : 165;
    outerNodes.forEach((n, idx) => {
      const angle = (idx / Math.max(1, outerNodes.length)) * Math.PI * 2 - Math.PI / 3;
      baseCoords.set(n.id, {
        x: CX + Math.cos(angle) * ring2RadiusX,
        y: CY + Math.sin(angle) * ring2RadiusY,
        angle,
      });
    });

    return filteredNodes.map((node) => {
      const base = baseCoords.get(node.id) ?? { x: CX, y: CY, angle: 0 };
      const offset = nodeOffsets[node.id] ?? { dx: 0, dy: 0 };
      const x = base.x + offset.dx;
      const y = base.y + offset.dy;
      const cat = nodeCategory(node.type);
      const entity = entityById.get(node.id);
      const isPrimary = ['syn', 'cast', 'loc', 'prop'].includes(node.type);
      const radius = node.type === 'syn' ? 28 : isPrimary ? 24 : 19;

      const rawFields = extractNodeFields(node).slice(0, 8);
      const satCount = rawFields.length;
      const satDistance = radius + 68;
      // Fan satellites outward around the node's radial direction from center
      const baseAngle = Math.atan2(y - CY, x - CX);
      const spread = Math.min(Math.PI * 1.35, Math.max(0.75, satCount * 0.42));

      const satellites: VaultFieldSatellite[] = rawFields.map((f, sIdx) => {
        const offsetAngle = satCount === 1 ? 0 : ((sIdx / (satCount - 1)) - 0.5) * spread;
        const angle = (x === CX && y === CY)
          ? (sIdx / Math.max(1, satCount)) * Math.PI * 2 - Math.PI / 2
          : baseAngle + offsetAngle;
        return {
          id: `${node.id}::field::${f.key}`,
          parentId: node.id,
          fieldKey: f.key,
          label: f.label,
          preview: f.preview,
          value: f.value,
          x: x + Math.cos(angle) * satDistance,
          y: y + Math.sin(angle) * (satDistance * 0.84),
        };
      });

      return {
        node,
        category: cat,
        x,
        y,
        radius,
        imageUrl: node.imageUrl ?? entity?.imageUrl ?? null,
        variants: entity?.variants ?? [],
        satellites,
      };
    });
  }, [filteredNodes, nodeOffsets, entityById, CX, CY]);

  const posById = useMemo(() => new Map(positioned.map((p) => [p.node.id, p])), [positioned]);
  const visibleEdges = useMemo(
    () => allEdges.filter((e) => posById.has(e.source) && posById.has(e.target)),
    [allEdges, posById],
  );
  const totalFieldTags = useMemo(
    () => positioned.reduce((sum, p) => sum + p.satellites.length, 0),
    [positioned],
  );

  const handleWheel = (e: WheelEvent<SVGSVGElement>) => {
    e.preventDefault();
    const delta = e.deltaY < 0 ? 0.12 : -0.12;
    setZoom((z) => Math.max(0.45, Math.min(2.4, Number((z + delta).toFixed(2)))));
  };

  const onCanvasPointerDown = (e: ReactPointerEvent<SVGSVGElement>) => {
    if ((e.target as HTMLElement).closest('[data-graph-interactive="true"]')) return;
    dragRef.current = { kind: 'pan', startX: e.clientX, startY: e.clientY, origX: pan.x, origY: pan.y, moved: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };

  const onNodePointerDown = (e: ReactPointerEvent<SVGGElement>, id: string) => {
    e.stopPropagation();
    const cur = nodeOffsets[id] ?? { dx: 0, dy: 0 };
    dragRef.current = { kind: 'node', id, startX: e.clientX, startY: e.clientY, origDx: cur.dx, origDy: cur.dy, moved: false };
    (e.currentTarget.ownerSVGElement ?? e.currentTarget).setPointerCapture?.(e.pointerId);
  };

  const onPointerMove = (e: ReactPointerEvent<SVGSVGElement>) => {
    const drag = dragRef.current;
    if (!drag) return;
    const dx = e.clientX - drag.startX;
    const dy = e.clientY - drag.startY;
    if (Math.abs(dx) > 3 || Math.abs(dy) > 3) drag.moved = true;
    if (drag.kind === 'pan') {
      setPan({ x: drag.origX + dx, y: drag.origY + dy });
    } else {
      setNodeOffsets((prev) => ({
        ...prev,
        [drag.id]: { dx: drag.origDx + dx / zoom, dy: drag.origDy + dy / zoom },
      }));
    }
  };

  const onPointerUp = () => {
    dragRef.current = null;
  };

  const resetView = () => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setNodeOffsets({});
    setFocusedNodeId(null);
  };

  return (
    <div className="sc-vault" data-testid="obsidian-graph-vault">
      <div className="sc-vault-toolbar">
        <div className="sc-pills" role="group" aria-label="Filter graph nodes">
          {GRAPH_CATEGORIES.map((cat) => {
            const count = cat.id === 'all'
              ? allNodes.length
              : allNodes.filter((n) => cat.types.includes(n.type)).length;
            if (cat.id !== 'all' && count === 0) return null;
            return (
              <button
                key={cat.id}
                type="button"
                aria-pressed={category === cat.id}
                className={category === cat.id ? 'is-on' : ''}
                onClick={() => setCategory(cat.id)}
              >
                <i className="sc-vault-pill-dot" style={{ background: cat.color }} aria-hidden="true" />
                {cat.label} <span>{count}</span>
              </button>
            );
          })}
        </div>

        <div className="sc-vault-controls">
          <label className="sc-vault-search">
            <Search size={13} aria-hidden="true" />
            <input
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search characters, fields, tags…"
              aria-label="Search story graph"
              data-testid="graph-search"
            />
          </label>
          <button
            type="button"
            className={`sc-btn is-glass${showAllFields ? ' is-active' : ''}`}
            onClick={() => setShowAllFields((v) => !v)}
            title="Toggle expanding field detail bubbles on all nodes"
            data-testid="graph-toggle-fields"
          >
            <Tag size={13} aria-hidden="true" />
            {showAllFields ? 'All field tags' : 'Focused tags'}
          </button>
          <div className="sc-vault-zoom" role="group" aria-label="Graph zoom controls">
            <button type="button" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(0.45, Number((z - 0.15).toFixed(2))))}><Minus size={13} /></button>
            <span className="sc-mono">{Math.round(zoom * 100)}%</span>
            <button type="button" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(2.4, Number((z + 0.15).toFixed(2))))}><Plus size={13} /></button>
            <button type="button" aria-label="Reset graph view" title="Reset view" onClick={resetView}><RotateCcw size={12} /></button>
          </div>
        </div>
      </div>

      <div className="sc-vault-canvas-wrap">
        <svg
          className="sc-vault-svg"
          viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
          role="img"
          aria-label="Interactive story node graph"
          onWheel={handleWheel}
          onPointerDown={onCanvasPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
        >
          <defs>
            <radialGradient id="sc-vault-bg-glow" cx="50%" cy="50%" r="55%">
              <stop offset="0%" stopColor="rgba(101, 211, 255, 0.08)" />
              <stop offset="65%" stopColor="rgba(155, 133, 255, 0.03)" />
              <stop offset="100%" stopColor="rgba(7, 12, 20, 0)" />
            </radialGradient>
            {positioned.map((p) => (
              p.imageUrl ? (
                <clipPath key={`clip-${p.node.id}`} id={`clip-${p.node.id}`}>
                  <circle cx={p.x} cy={p.y} r={p.radius - 2} />
                </clipPath>
              ) : null
            ))}
          </defs>

          <rect x={0} y={0} width={WIDTH} height={HEIGHT} fill="url(#sc-vault-bg-glow)" />

          <g transform={`translate(${pan.x + CX * (1 - zoom)}, ${pan.y + CY * (1 - zoom)}) scale(${zoom})`}>
            {/* Node-to-node relationship edges */}
            {visibleEdges.map((edge, idx) => {
              const src = posById.get(edge.source);
              const dst = posById.get(edge.target);
              if (!src || !dst) return null;
              const isHighlighted = hoveredNodeId === src.node.id || hoveredNodeId === dst.node.id
                || focusedNodeId === src.node.id || focusedNodeId === dst.node.id;
              return (
                <g key={`edge-${idx}-${edge.source}-${edge.target}`} className={`sc-vault-edge${isHighlighted ? ' is-lit' : ''}`}>
                  <line x1={src.x} y1={src.y} x2={dst.x} y2={dst.y} />
                </g>
              );
            })}

            {/* Field satellite spokes & bubbles extending from each entity bubble */}
            {positioned.map((p) => {
              const expanded = showAllFields || hoveredNodeId === p.node.id || focusedNodeId === p.node.id;
              if (!expanded) return null;
              return (
                <g key={`sats-${p.node.id}`} className="sc-vault-satellites">
                  {p.satellites.map((sat) => (
                    <g
                      key={sat.id}
                      className="sc-vault-sat"
                      data-graph-interactive="true"
                      data-testid="graph-field-satellite"
                      onClick={(e) => {
                        e.stopPropagation();
                        setFocusedNodeId(p.node.id);
                        onInspectNode(p.node, sat.fieldKey);
                      }}
                    >
                      <line
                        x1={p.x}
                        y1={p.y}
                        x2={sat.x}
                        y2={sat.y}
                        stroke={p.category.color}
                        strokeOpacity={0.34}
                        strokeDasharray="3 3"
                      />
                      <circle cx={sat.x} cy={sat.y} r={4.5} fill={p.category.color} />
                      <g transform={`translate(${sat.x}, ${sat.y - 11})`}>
                        <rect
                          x={-Math.min(115, Math.max(46, (sat.label.length + sat.preview.length) * 3.1))}
                          y={-10}
                          width={Math.min(230, Math.max(92, (sat.label.length + sat.preview.length) * 6.2))}
                          height={19}
                          rx={9.5}
                          className="sc-vault-sat-pill"
                          stroke={p.category.color}
                        />
                        <text textAnchor="middle" y={3} className="sc-vault-sat-text">
                          {`${sat.label} · ${truncateText(sat.preview, 22)}`}
                        </text>
                      </g>
                    </g>
                  ))}
                </g>
              );
            })}

            {/* Entity & story node bubbles with character/entity names on the bubbles */}
            {positioned.map((p) => {
              const isHovered = hoveredNodeId === p.node.id;
              const isFocused = focusedNodeId === p.node.id;
              const label = p.node.title || p.node.id;
              const pillWidth = Math.min(186, Math.max(68, label.length * 7.2 + 22));
              return (
                <g
                  key={p.node.id}
                  className={`sc-vault-node${isHovered || isFocused ? ' is-active' : ''}`}
                  data-graph-interactive="true"
                  data-testid="graph-node-bubble"
                  data-node-id={p.node.id}
                  onPointerDown={(e) => onNodePointerDown(e, p.node.id)}
                  onMouseEnter={() => setHoveredNodeId(p.node.id)}
                  onMouseLeave={() => setHoveredNodeId((cur) => (cur === p.node.id ? null : cur))}
                  onClick={(e) => {
                    e.stopPropagation();
                    if (dragRef.current?.moved) return;
                    setFocusedNodeId(p.node.id);
                    onInspectNode(p.node);
                  }}
                >
                  {/* Ambient Obsidian halo */}
                  <circle
                    cx={p.x}
                    cy={p.y}
                    r={p.radius + (isHovered || isFocused ? 11 : 6)}
                    fill={p.category.color}
                    fillOpacity={isHovered || isFocused ? 0.22 : 0.1}
                  />
                  {/* Main bubble circle */}
                  <circle
                    cx={p.x}
                    cy={p.y}
                    r={p.radius}
                    fill="#0d1622"
                    stroke={p.category.color}
                    strokeWidth={isHovered || isFocused ? 2.8 : 2}
                  />
                  {p.imageUrl ? (
                    <image
                      href={p.imageUrl}
                      x={p.x - p.radius + 2}
                      y={p.y - p.radius + 2}
                      width={(p.radius - 2) * 2}
                      height={(p.radius - 2) * 2}
                      preserveAspectRatio="xMidYMid slice"
                      clipPath={`url(#clip-${p.node.id})`}
                    />
                  ) : (
                    <text
                      x={p.x}
                      y={p.y + 4}
                      textAnchor="middle"
                      className="sc-vault-node-initials"
                      fill={p.category.color}
                    >
                      {(label.replace(/^The\s+/i, '').slice(0, 2) || p.node.type.slice(0, 2)).toUpperCase()}
                    </text>
                  )}

                  {/* Field count badge on bubble */}
                  {p.satellites.length > 0 ? (
                    <g transform={`translate(${p.x + p.radius * 0.72}, ${p.y - p.radius * 0.72})`}>
                      <circle r={9} fill="#08101a" stroke={p.category.color} strokeWidth={1.3} />
                      <text y={3} textAnchor="middle" className="sc-vault-node-count sc-mono" fill={p.category.color}>
                        {`+${p.satellites.length}`}
                      </text>
                    </g>
                  ) : null}

                  {/* Name pill directly on/under the bubble */}
                  <g transform={`translate(${p.x}, ${p.y + p.radius + 14})`}>
                    <rect
                      x={-pillWidth / 2}
                      y={-10}
                      width={pillWidth}
                      height={20}
                      rx={10}
                      fill="rgba(7, 12, 20, 0.9)"
                      stroke={p.category.color}
                      strokeOpacity={isHovered || isFocused ? 0.75 : 0.35}
                    />
                    <text y={3.5} textAnchor="middle" className="sc-vault-node-label">
                      {truncateText(label, 24)}
                    </text>
                  </g>
                </g>
              );
            })}
          </g>
        </svg>

        <div className="sc-vault-footer">
          <span className="sc-mono sc-faint">
            <Network size={12} aria-hidden="true" />
            {writing ? <span className="sc-live"> expanding live · </span> : ' '}
            {positioned.length} nodes · {totalFieldTags} field details · {visibleEdges.length} connections
          </span>
          <span className="sc-faint">Click any node or field bubble to inspect full details · Drag bubbles to arrange</span>
        </div>
      </div>
    </div>
  );
}

function StoryWiki({
  studio,
  nodes,
  writing,
  onInspectNode,
}: {
  studio: StudioView;
  nodes: StudioGraphNode[];
  writing: boolean;
  onInspectNode: (node: StudioGraphNode, fieldKey?: string) => void;
}) {
  const sections = WIKI_SECTIONS.map((section) => ({
    ...section, entries: nodes.filter((n) => section.types.includes(n.type)),
  }));
  const known = new Set(WIKI_SECTIONS.flatMap((section) => section.types));
  const other = nodes.filter((n) => !known.has(n.type));
  if (other.length) sections.push({ id: 'more', title: 'More', types: [], entries: other });
  return (
    <section className="sc-card" data-testid="story-wiki">
      <div className="sc-card-head">
        <h2>Story graph & wiki</h2>
        <span className="sc-mono sc-faint">{writing ? <span className="sc-live">writing… </span> : null}{nodes.length} entries</span>
      </div>
      <StoryGraphVault studio={studio} writing={writing} onInspectNode={onInspectNode} />
      {nodes.length ? (
        <>
          <nav className="sc-wiki-toc" aria-label="Story wiki contents">
            {sections.filter((section) => section.entries.length).map((section) => (
              <a key={section.id} href={`#wiki-section-${section.id}`} className="sc-chip">
                {section.title} <span className="sc-faint">{section.entries.length}</span>
              </a>
            ))}
          </nav>
          {sections.filter((section) => section.entries.length).map((section) => (
            <details key={section.id} open className="sc-wiki-section" id={`wiki-section-${section.id}`}>
              <summary><span>{section.title}</span><span className="sc-mono sc-faint">{section.entries.length}</span></summary>
              <div className="sc-wiki-entries">{section.entries.map((node) => <WikiEntry key={node.id} node={node} onInspect={onInspectNode} />)}</div>
            </details>
          ))}
        </>
      ) : <p className="sc-faint">The story wiki fills in here as Story Atom writes the world, the people, the places and the story.</p>}
    </section>
  );
}

// ---------------------------------------------------------------------------

/** Story Atom at work: each wave, and each agent ticked off as its part of the story lands. */
function StoryAtomProgress({ progress }: { progress: StoryProgress }) {
  const agents = progress.waves.flatMap((w) => w.agents);
  const done = agents.filter((a) => a.done).length;
  const active = progress.waves.find((w) => w.agents.some((a) => !a.done));
  return (
    <aside className="sc-card sc-waves-card" data-testid="story-progress" aria-live="polite">
      <div className="sc-card-head">
        <h2>Story Atom</h2>
        <span className="sc-mono sc-faint">{done}/{agents.length}</span>
      </div>
      <div className="sc-progress" role="progressbar" aria-valuemin={0} aria-valuemax={agents.length} aria-valuenow={done}>
        <span style={{ width: `${agents.length ? (done / agents.length) * 100 : 0}%` }} />
      </div>
      <ol className="sc-waves">
        {progress.waves.map((w) => {
          const finished = w.agents.filter((a) => a.done).length;
          const state = finished === w.agents.length ? 'done' : w === active ? 'active' : 'waiting';
          const writing = w.agents.filter((a) => !a.done).map((a) => a.label).join(', ');
          return (
            <li key={w.wave} className={`sc-wave-row is-${state}`} title={w.agents.map((a) => `${a.done ? '✓' : '·'} ${a.label}`).join('\n')}>
              <i className={state === 'active' ? 'sc-stripe' : undefined} aria-hidden="true" />
              <span className="sc-wave-name">Wave {w.wave}</span>
              <span className="sc-mono sc-faint">{finished}/{w.agents.length}</span>
              {state === 'active' && writing ? <span className="sc-wave-now">{writing}</span> : null}
            </li>
          );
        })}
      </ol>
    </aside>
  );
}

function ProjectTab({ studio }: { studio: StudioView }) {
  const { ring, point } = usePointing();
  const running = useStageRun();
  const [modalState, setModalState] = useState<{ node: StudioGraphNode; fieldKey: string | null } | null>(null);
  const { nodes: vaultNodes, edges: vaultEdges, entityById } = useMemo(() => buildVaultGraph(studio), [studio]);
  const moments = timelineMoments(studio);
  const seconds = momentSeconds(studio, moments);
  const total = seconds.reduce((a, b) => a + b, 0) || 1;
  const firstPending = moments.findIndex((m) => !m.clipUrl);
  const master = studio.audio.find((t) => t.id === 'A1');
  const placeName = (m: StudioMoment) => studio.locations.find((l) => l.id === m.locationIds[0])?.name ?? `Moment ${m.seq}`;
  const { brief } = studio;
  const starts = seconds.map((_, i) => seconds.slice(0, i).reduce((a, b) => a + b, 0));
  return (
    <div className="sc-stack">
      <div className={`sc-top${studio.storyProgress?.waves.length ? ' has-waves' : ''}`}>
        <div className="sc-brief sc-card">
          {brief.coverUrl ? <img className="sc-cover" src={brief.coverUrl} alt={`${brief.name} cover`} /> : null}
          <div className="sc-brief-main">
            <h1>{brief.name}</h1>
            <div className="sc-chips">
              {brief.scope ? <span className="sc-chip is-accent">{SCOPE_LABEL[brief.scope] ?? brief.scope}</span> : null}
              {brief.style ? <span className="sc-chip">{STYLE_LABEL[brief.style] ?? brief.style.replace(/_/g, ' ')}</span> : null}
              {brief.aspect ? <span className="sc-chip">{brief.aspect}</span> : null}
              {brief.durationSec ? <span className="sc-chip is-mono">{clock(brief.durationSec)}</span> : null}
              {master ? <span className="sc-chip is-mono">A1 · {clock(master.durationSec ?? 0)}</span> : null}
            </div>
            {brief.synopsis || brief.logline || brief.premise ? <p>{brief.synopsis || brief.logline || brief.premise}</p> : null}
            {brief.look ? <p className="sc-faint">{brief.look}</p> : null}
            {brief.notes ? <p className="sc-notes" data-testid="project-notes">{brief.notes}</p> : null}
          </div>
        </div>
        {studio.storyProgress?.waves.length ? <StoryAtomProgress progress={studio.storyProgress} /> : null}
      </div>

      <StoryWiki
        studio={studio}
        nodes={studio.authoredGraph ?? []}
        writing={Boolean(studio.storyProgress?.running)}
        onInspectNode={(node, fieldKey) => setModalState({ node, fieldKey: fieldKey ?? null })}
      />

      {modalState ? (
        <GraphNodeModal
          node={vaultNodes.find((n) => n.id === modalState.node.id) ?? modalState.node}
          highlightedField={modalState.fieldKey}
          allNodes={vaultNodes}
          edges={vaultEdges}
          entity={entityById.get(modalState.node.id)}
          onClose={() => setModalState(null)}
          onSelectNode={(next, fieldKey) => setModalState({ node: next, fieldKey: fieldKey ?? null })}
        />
      ) : null}


      <section className="sc-card">
        <div className="sc-card-head">
          <h2>Timeline</h2>
          <div className="sc-legend">
            <span><i className="is-rendered" />Rendered</span>
            <span><i className="is-rendering sc-stripe" />Rendering</span>
            <span><i className="is-boarded" />Boarded</span>
            <span><i className="is-none" />Not yet</span>
          </div>
        </div>
        {moments.length ? (
          <div className="sc-sections">
            {moments.map((m, i) => {
              const state = m.clipUrl ? 'rendered' : running === 'video' && i === firstPending ? 'rendering' : m.frameUrl ? 'boarded' : 'none';
              const thumb = m.frameUrl;
              const item: SelectedItem = m.clipUrl ? { type: 'frame', id: `clip:${m.id}`, name: `Clip ${m.seq}` } : { type: 'storyboard', id: `frame:${m.id}`, name: `Frame ${m.seq}` };
              return (
                <button key={m.id} type="button" className="sc-section" style={{ width: `${(seconds[i] / total) * 100}%` }}
                  onClick={point(item)} title={`${m.line} — shift-click to point the director at it`}>
                  <span className={`sc-section-bar is-${state}${state === 'rendering' ? ' sc-stripe' : ''}${ring(item.id)}`}>
                    {thumb ? <img src={thumb} alt="" /> : null}
                  </span>
                  <span className="sc-section-label"><b>{placeName(m)}</b><span className="sc-mono sc-hide-sm">{clock(starts[i])}</span></span>
                </button>
              );
            })}
          </div>
        ) : <p className="sc-faint">The timeline fills in once the story is written.</p>}
        {master ? <Waveform url={master.url} bars={96} tone="amber" label="Master track A1 waveform" /> : null}
      </section>

      <section className="sc-card" data-testid="project-chronology">
        <h2>Chronology</h2>
        {studio.moments.length ? studio.moments.map((m) => {
          const who = [...m.castIds.map((id) => studio.cast.find((c) => c.id === id)?.name ?? id),
            ...m.locationIds.map((id) => studio.locations.find((l) => l.id === id)?.name ?? id)].filter(Boolean);
          return (
            <article key={m.id} className="sc-chrono">
              <header>
                <span className="sc-mono">{m.id}</span>
                {m.inCut ? <span className="sc-tag is-accent">In the cut</span> : null}
                {who.length ? <span className="sc-faint">{who.join(' · ')}</span> : null}
              </header>
              <p>{m.line}</p>
              {m.dialogue.map((d, i) => (
                <p key={`${m.id}-${i}`} className="sc-dialogue-line"><b>{d.speaker || 'Speaker'}.</b> {d.text}</p>
              ))}
            </article>
          );
        }) : <p className="sc-faint">The chronology appears once the story is written.</p>}
      </section>

      <div className="sc-two">
        <section className="sc-card">
          <h2>Activity</h2>
          {studio.activity.length ? studio.activity.map((a, i) => (
            <div key={i} className="sc-row">
              <i className={`sc-dot is-${a.tone}`} aria-hidden="true" />
              <span className="sc-row-text">{a.text}</span>
              <span className="sc-mono sc-faint">{ago(a.at)}</span>
            </div>
          )) : <p className="sc-faint">Nothing has run yet.</p>}
        </section>
        <section className="sc-card">
          <h2>References</h2>
          {studio.references.length ? studio.references.map((r) => (
            <div key={r.file} className="sc-row">
              <span className="sc-row-text sc-mono">{r.file}</span>
              <span className={`sc-tag is-${r.kind.toLowerCase()}`}>{r.kind}</span>
            </div>
          )) : <p className="sc-faint">Drop files into the chat to use them as references.</p>}
        </section>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------

function EntityCard({ entity, type, ratio, note }: { entity: StudioEntity; type: SelectedItem['type']; ratio: string; note: string }) {
  const { ring, point } = usePointing();
  // The base plate first, then each state or mode; the chevrons and thumbnails choose which one fills the card.
  const frames = [{ id: entity.id, name: entity.name, imageUrl: entity.imageUrl }, ...(entity.variants ?? [])];
  const [shown, setShown] = useState(0);
  const at = Math.min(shown, frames.length - 1);
  const frame = frames[at];
  const step = (by: number) => () => setShown((at + by + frames.length) % frames.length);
  return (
    <div className={`sc-entity${ring(frame.id)}`}>
      <span className="sc-entity-media">
        <button type="button" className="sc-entity-hit" onClick={point({ type, id: frame.id, name: frame.name })}
          title="Shift-click to point the director at this">
          {frame.imageUrl ? <img src={frame.imageUrl} alt={frame.name} style={{ aspectRatio: ratio }} /> : <Shimmer ratio={ratio} label="Not rendered yet" />}
        </button>
        {entity.source && at === 0 ? <span className={`sc-badge${entity.source === 'Your photo' ? ' is-yours' : ''}`}>{entity.source}</span> : null}
        {frames.length > 1 ? (
          <>
            <button type="button" className="sc-entity-step is-prev" onClick={step(-1)} aria-label={`Previous image of ${entity.name}`}><ChevronLeft size={16} aria-hidden="true" /></button>
            <button type="button" className="sc-entity-step is-next" onClick={step(1)} aria-label={`Next image of ${entity.name}`}><ChevronRight size={16} aria-hidden="true" /></button>
            <span className="sc-entity-count sc-mono">{at + 1}/{frames.length}</span>
          </>
        ) : null}
      </span>
      <span className="sc-entity-text"><b>{entity.name}</b><span>{at ? frame.name : note}</span></span>
      {frames.length > 1 ? (
        <span className="sc-variants" role="group" aria-label={`Images of ${entity.name}`}>
          {frames.map((v, i) => (
            <button key={v.id} type="button" className={`sc-variant${i === at ? ' is-on' : ''}`} title={i ? v.name : `${v.name} — base`}
              aria-pressed={i === at} onClick={(e) => { point({ type, id: v.id, name: v.name })(e); if (!e.shiftKey) setShown(i); }}>
              {v.imageUrl ? <img src={v.imageUrl} alt={v.name} /> : <span className="sc-variant-none" aria-label={`${v.name}, not rendered yet`} />}
            </button>
          ))}
        </span>
      ) : null}
    </div>
  );
}

const inMoments = (e: StudioEntity) => (e.moments.length ? `Moments ${e.moments.slice(0, 4).join(', ')}${e.moments.length > 4 ? '…' : ''}` : 'Not in the story yet');

function WorldTab({ studio, onAdd }: { studio: StudioView; onAdd: () => void }) {
  const [filter, setFilter] = useState<Filter>('all');
  const groups: { id: Filter; label: string; items: StudioEntity[] }[] = [
    { id: 'cast', label: 'Cast', items: studio.cast },
    { id: 'locations', label: 'Locations', items: studio.locations },
    { id: 'props', label: 'Props', items: studio.props },
  ];
  const total = groups.reduce((n, g) => n + g.items.length, 0);
  const moodboard = studio.brief.moodboardUrl;
  if (!total && !moodboard) return <p className="sc-empty">Cast, locations and props appear here once the director builds the world.</p>;
  return (
    <div className="sc-stack">
      <div className="sc-toolbar">
        <div className="sc-pills" role="group" aria-label="Show">
          {[{ id: 'all' as Filter, label: 'All', n: total }, ...groups.map((g) => ({ id: g.id, label: g.label, n: g.items.length }))].map((f) => (
            <button key={f.id} type="button" aria-pressed={filter === f.id} className={filter === f.id ? 'is-on' : ''} onClick={() => setFilter(f.id)}>
              {f.label} <span>{f.n}</span>
            </button>
          ))}
        </div>
        <button type="button" className="sc-btn" onClick={onAdd}><Plus size={14} aria-hidden="true" />Add reference</button>
      </div>
      {moodboard && filter === 'all' ? (
        <section className="sc-group">
          <h2 className="sc-eyebrow">Style</h2>
          <figure className="sc-moodboard"><img src={moodboard} alt="Style reference moodboard" /></figure>
        </section>
      ) : null}
      {groups.filter((g) => g.items.length && (filter === 'all' || filter === g.id)).map((g) => (
        <section key={g.id} className="sc-group">
          <h2 className="sc-eyebrow">{g.label}</h2>
          <div className={g.id === 'locations' ? 'sc-grid-3' : 'sc-grid-4'}>
            {g.items.map((e) => (
              <EntityCard key={e.id} entity={e} type={g.id === 'cast' ? 'cast' : g.id === 'locations' ? 'location' : 'prop'}
                ratio={g.id === 'cast' ? '3 / 4' : g.id === 'locations' ? '16 / 9' : '1 / 1'}
                note={g.id === 'cast' ? (e.description.split(/[.;]/)[0] || inMoments(e)) : inMoments(e)} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------------------

function MediaTab({ studio }: { studio: StudioView }) {
  const { ring, point } = usePointing();
  const pages = studio.comicPages ?? [];
  const [sub, setSub] = useState<'storyboard' | 'comics'>('storyboard');
  const view = pages.length ? sub : 'storyboard';
  const moments = timelineMoments(studio);
  const seconds = momentSeconds(studio, moments);
  // Consecutive moments in one place form a group.
  const groups: { place: string; start: number; end: number; items: { m: StudioMoment; t: number }[] }[] = [];
  let at = 0;
  moments.forEach((m, i) => {
    const place = studio.locations.find((l) => l.id === m.locationIds[0])?.name ?? 'Unplaced';
    const last = groups[groups.length - 1];
    if (last && last.place === place) { last.items.push({ m, t: at }); last.end = at + seconds[i]; }
    else groups.push({ place, start: at, end: at + seconds[i], items: [{ m, t: at }] });
    at += seconds[i];
  });
  return (
    <div className="sc-stack">
      <div className="sc-segment" role="tablist" aria-label="Media type">
        <button type="button" role="tab" aria-selected={view === 'storyboard'} className={view === 'storyboard' ? 'is-on' : ''} onClick={() => setSub('storyboard')}>Storyboard</button>
        <button type="button" role="tab" aria-selected={view === 'comics'} disabled={!pages.length} title={pages.length ? '' : 'No comic pages yet'}
          className={view === 'comics' ? 'is-on' : ''} onClick={() => setSub('comics')}>Comics</button>
      </div>
      {view === 'comics' ? (
        <div className="sc-grid-4">
          {pages.map((p) => (
            <figure key={p.id} className="sc-page"><img src={p.imageUrl} alt={`Page ${p.number}`} /><figcaption>Page {p.number}</figcaption></figure>
          ))}
        </div>
      ) : studio.boards?.length ? <Boards studio={studio} /> : !moments.length ? <p className="sc-empty">Frames appear here once the director boards the story.</p> : groups.map((g, gi) => {
        const done = g.items.every(({ m }) => m.frameUrl);
        const some = g.items.some(({ m }) => m.frameUrl);
        return (
          <section key={gi} className="sc-group">
            <div className="sc-group-head">
              <h2>{g.place}</h2>
              <span className="sc-mono sc-faint">{clock(g.start)}–{clock(g.end)}</span>
              <span className={`sc-tag ${done ? 'is-good' : some ? 'is-accent' : ''}`}>{done ? 'Rendered' : some ? 'Rendering' : 'Boarding'}</span>
            </div>
            <div className="sc-grid-3">
              {g.items.map(({ m, t }) => {
                const id = `frame:${m.id}`;
                return (
                  <div key={m.id} className="sc-frame">
                    {m.frameUrl ? (
                      <button type="button" className={`sc-frame-img${ring(id)}`} onClick={point({ type: 'storyboard', id, name: `Frame ${m.seq}` })} title="Shift-click to point the director at this">
                        <img src={m.frameUrl} alt={`Frame ${m.seq}`} />
                      </button>
                    ) : <Shimmer ratio="16 / 9" />}
                    <div className="sc-frame-cap"><span className="sc-mono sc-faint">{clock(t)}</span><span>{m.line}</span></div>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}

/** Each Director Board, then the six storyboard cells cut from it. */
function Boards({ studio }: { studio: StudioView }) {
  const { ring, point } = usePointing();
  const boards = studio.boards ?? [];
  const starts = boards.map((_, i) => boards.slice(0, i).reduce((t, b) => t + b.durationSec, 0));
  return (
    <>
      {boards.map((b, bi) => {
        const id = `board:${b.id}`;
        return (
          <section key={b.id} className="sc-group" data-testid="director-board">
            <div className="sc-group-head">
              <h2>Board {String(b.index).padStart(2, '0')} · {b.place}</h2>
              <span className="sc-mono sc-faint">{clock(starts[bi])}–{clock(starts[bi] + b.durationSec)}</span>
              <span className={`sc-tag ${b.clipUrl ? 'is-good' : b.imageUrl ? 'is-accent' : ''}`}>{b.clipUrl ? 'Clip ready' : b.imageUrl ? 'Boarded' : 'Boarding'}</span>
            </div>
            {b.imageUrl ? (
              <button type="button" className={`sc-board${ring(id)}`} onClick={point({ type: 'storyboard', id, name: `Board ${b.index}` })}
                title="Shift-click to point the director at this board">
                <img src={b.imageUrl} alt={`Director Board ${b.index}`} />
              </button>
            ) : <Shimmer ratio="16 / 9" label="Board not rendered yet" />}
            <div className="sc-grid-3">
              {b.cells.map((c) => {
                const cellId = `frame:${b.id}:${c.shot}`;
                return (
                  <div key={c.shot} className="sc-frame">
                    {c.url ? (
                      <button type="button" className={`sc-frame-img${ring(cellId)}`} onClick={point({ type: 'storyboard', id: cellId, name: `${b.id} ${c.shot}` })}>
                        <img src={c.url} alt={`${c.shot}`} />
                      </button>
                    ) : <Shimmer ratio="16 / 9" />}
                    <div className="sc-frame-cap"><span className="sc-mono sc-faint">{c.shot} · {clock(starts[bi] + c.start)}</span><span>{c.action}</span></div>
                  </div>
                );
              })}
            </div>
          </section>
        );
      })}
    </>
  );
}

// ---------------------------------------------------------------------------

function VideoTab({ studio, onReveal }: { studio: StudioView; onReveal: (url: string) => void }) {
  const { ring, point } = usePointing();
  const running = useStageRun();
  const moments = timelineMoments(studio);
  const seconds = momentSeconds(studio, moments);
  const total = seconds.reduce((a, b) => a + b, 0) || 1;
  const starts = seconds.map((_, i) => seconds.slice(0, i).reduce((a, b) => a + b, 0));
  const finalCut = studio.finalCut?.url ?? null;
  const firstClip = moments.findIndex((m) => m.clipUrl);
  // What plays: the final cut, or one clip at a time from the timeline.
  // A board's clip is shared by its moments: `seek` is where a moment starts inside it.
  const [source, setSource] = useState<{ url: string; offset: number; seek: number } | null>(null);
  const at = (i: number) => ({ url: moments[i].clipUrl!, offset: starts[i] - (moments[i].clipStart ?? 0), seek: moments[i].clipStart ?? 0 });
  const playing = source ?? (finalCut ? { url: finalCut, offset: 0, seek: 0 } : firstClip >= 0 ? at(firstClip) : null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const poster = moments.find((m) => m.frameUrl)?.frameUrl ?? undefined;
  const firstPending = moments.findIndex((m) => !m.clipUrl);
  const dialogue = moments.flatMap((m, i) => m.dialogue.map((d, j) => ({ key: `${m.id}-${j}`, who: d.speaker, line: d.text, x: starts[i] + (seconds[i] * j) / Math.max(1, m.dialogue.length), w: seconds[i] / Math.max(1, m.dialogue.length) })));
  const lanes = studio.audio.filter((t) => t.url);
  const ticks = Array.from({ length: 7 }, (_, i) => (total * i) / 6);
  const head = Math.min(1, (playing ? playing.offset + time : 0) / total);

  const playClip = (i: number) => {
    if (!moments[i].clipUrl) return;
    const next = at(i);
    setSource(next);
    setTime(next.seek);
    window.setTimeout(() => {
      const video = videoRef.current;
      if (!video) return;
      if (video.readyState > 0) video.currentTime = next.seek;
      void video.play().catch(() => undefined);
    }, 0);
  };

  if (!moments.length) return <p className="sc-empty">The cut appears here once clips render.</p>;
  return (
    <div className="sc-stack">
      <div className="sc-player">
        {playing ? (
          <video ref={videoRef} key={playing.url} src={playing.url} poster={poster} controls preload="metadata"
            onLoadedMetadata={(e) => { if (playing.seek) e.currentTarget.currentTime = playing.seek; }}
            onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
            onEnded={() => {
              if (!source || finalCut) return;
              const last = moments.map((m) => m.clipUrl).lastIndexOf(source.url);
              const next = moments.findIndex((m, i) => i > last && m.clipUrl && m.clipUrl !== source.url);
              if (next >= 0) playClip(next);
            }} />
        ) : (
          <div className="sc-player-empty">
            {poster ? <img src={poster} alt="" /> : null}
            <span><Play size={22} aria-hidden="true" />No clips yet</span>
          </div>
        )}
        <div className="sc-player-bar">
          <span className="sc-mono">{clock(playing ? playing.offset + time : 0)} / {clock(total)}</span>
          <span className="sc-faint">{finalCut && !source ? 'Final cut' : source ? 'Clip' : ''}</span>
          <span style={{ flex: 1 }} />
          {finalCut ? <button type="button" className="sc-btn is-glass" onClick={() => onReveal(finalCut)}><Download size={13} aria-hidden="true" />Export</button> : null}
          {source && finalCut ? <button type="button" className="sc-btn is-glass" onClick={() => setSource(null)}>Final cut</button> : null}
        </div>
      </div>

      <section className="sc-card sc-tracks">
        <div className="sc-track"><span /><div className="sc-ticks sc-mono">{ticks.map((t, i) => <span key={i}>{clock(t)}</span>)}</div></div>
        <div className="sc-track-body">
          <div className="sc-track">
            <span className="sc-track-id is-v">V1</span>
            <div className="sc-clips">
              {moments.map((m, i) => {
                const state = m.clipUrl ? 'ready' : running === 'video' && i === firstPending ? 'rendering' : m.frameUrl ? 'waiting' : 'none';
                const id = `clip:${m.id}`;
                return (
                  <button key={m.id} type="button" style={{ width: `${(seconds[i] / total) * 100}%` }}
                    className={`sc-clip is-${state}${state === 'rendering' ? ' sc-stripe' : ''}${ring(id)}`}
                    title={`${m.line}${m.clipUrl ? ' — click to play, shift-click to point at it' : ''}`}
                    onClick={(e) => { if (e.shiftKey) point({ type: 'frame', id, name: `Clip ${m.seq}` })(e); else playClip(i); }}>
                    {m.frameUrl ? <img src={m.frameUrl} alt="" /> : null}
                    <span className="sc-mono">{i + 1}</span>
                  </button>
                );
              })}
            </div>
          </div>
          {dialogue.length ? (
            <div className="sc-track">
              <span className="sc-track-id">D1</span>
              <div className="sc-dialogue">
                {dialogue.map((d) => <span key={d.key} title={d.line} style={{ left: `${(d.x / total) * 100}%`, width: `${(d.w / total) * 100}%` }}>{d.who}</span>)}
              </div>
            </div>
          ) : null}
          {lanes.map((t) => (
            <div key={t.id} className="sc-track">
              <span className={`sc-track-id ${t.id === 'A1' ? 'is-a' : 'is-vo'}`}>{t.id}</span>
              <div className="sc-lane">
                <div style={{ marginLeft: `${((t.offsetSec ?? 0) / total) * 100}%`, width: `${Math.min(1, (t.durationSec ?? total) / total) * 100}%` }}>
                  <Waveform url={t.url} bars={110} tone={t.id === 'A1' ? 'amber' : 'violet'} label={`${t.name} waveform`} height={24} />
                </div>
              </div>
            </div>
          ))}
          <span className="sc-playhead" aria-hidden="true" style={{ left: `calc(38px + (100% - 38px) * ${head})` }} />
        </div>
      </section>
    </div>
  );
}

// ---------------------------------------------------------------------------

export function Showcase({ onAddReference }: { onAddReference?: () => void }) {
  const studio = useMorpheusStore((s) => s.studio);
  const [tab, setTab] = useState<Tab>('project');
  const counts = useMemo(() => studio ? {
    world: studio.cast.length + studio.locations.length + studio.props.length,
    media: studio.boards?.length ? studio.boards.length : studio.moments.filter((m) => m.frameUrl).length,
    video: studio.moments.filter((m) => m.clipUrl).length + (studio.finalCut ? 1 : 0),
  } : { world: 0, media: 0, video: 0 }, [studio]);
  const reveal = (url: string) => {
    const rel = decodeURIComponent(url.split('/file/')[1]?.split('?')[0] ?? '');
    const dir = useMorpheusStore.getState().currentProject?.localPath;
    if (rel && dir) void window.electronAPI?.openInExplorer(`${dir}/${rel}`);
  };
  const tabs: { id: Tab; label: string; count?: number }[] = [
    { id: 'project', label: 'Project' }, { id: 'world', label: 'World', count: counts.world },
    { id: 'media', label: 'Media', count: counts.media }, { id: 'video', label: 'Video', count: counts.video },
  ];
  return (
    <section className="sc" aria-label="Project showcase" data-testid="showcase">
      <div className="sc-tabs" role="tablist" aria-label="Showcase">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} className={tab === t.id ? 'is-on' : ''}
            onClick={() => setTab(t.id)} data-testid={`showcase-tab-${t.id}`}>
            {t.label}{t.count ? <span className="sc-count">{t.count}</span> : null}
          </button>
        ))}
      </div>
      <div className="sc-scroll">
        {!studio ? <p className="sc-empty"><FolderOpen size={16} aria-hidden="true" /> Reading the project…</p>
          : tab === 'project' ? <ProjectTab studio={studio} />
          : tab === 'world' ? <WorldTab studio={studio} onAdd={() => onAddReference?.()} />
          : tab === 'media' ? <MediaTab studio={studio} />
          : <VideoTab studio={studio} onReveal={reveal} />}
      </div>
    </section>
  );
}
