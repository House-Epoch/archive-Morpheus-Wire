import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { ContextHeader, TabList } from '../../design';
import type { ProjectLens, ProjectLocation } from './resolveProjectLocation.mjs';
import type { ProjectLocationAction } from './projectLocationState.mjs';
import type { V2ProjectOverview } from './v2Api';
import { outputKind } from './CleanViews';

type Output = { id: string; name: string; output: string };
type Hit = { key: string; type: 'Character' | 'Place' | 'Prop' | 'Scene' | 'Shot' | 'Picture' | 'Output'; label: string; scope: string; go: () => void };

/** Output-scoped destinations show the output in the path; the others say they are project-wide. */
const OUTPUT_SCOPED = new Set(['production', 'delivery']);

/**
 * The room's persistent context row: `Project / Output / Scene / Shot` (each level links back) and search across the project's
 * cast, places, props, scenes, shots, pictures and outputs. Choosing a result moves the one selected context (ProjectLocation).
 */
export function ContextBar({ projectName, location, overview, outputs, dispatch }: {
  projectName: string;
  location: ProjectLocation;
  overview: V2ProjectOverview | null;
  outputs: ReadonlyArray<Output>;
  dispatch: (action: ProjectLocationAction) => void;
}) {
  const story = overview?.story;
  const output = outputs.find(o => o.id === location.outputWorkspaceId) ?? null;
  const scene = location.storySceneId ? story?.scenes.find(s => s.sceneId === location.storySceneId) : null;
  const beat = location.shotId ? story?.timePoints.find(t => t.tp_id === location.shotId) : null;
  const beatScene = beat && (beat as { sceneId?: string }).sceneId ? story?.scenes.find(s => s.sceneId === (beat as { sceneId?: string }).sceneId) : null;
  const shownScene = scene ?? beatScene ?? null;
  const scoped = OUTPUT_SCOPED.has(location.destination);
  const segments = [
    { label: projectName, onSelect: () => dispatch({ type: 'SELECT_DESTINATION', destination: 'overview' }), testId: 'crumb-project' },
    scoped
      ? (output ? { label: `${outputKind(output.output)}: ${output.name}`, onSelect: () => dispatch({ type: 'SELECT_SHOT', shotId: null, destination: 'production' }), testId: 'crumb-output' } : null)
      : { label: 'Project-wide', testId: 'crumb-scope' },
    shownScene ? { label: shownScene.title, onSelect: () => dispatch({ type: 'SELECT_SCENE', storySceneId: shownScene.sceneId, destination: 'scenes' }), testId: 'crumb-scene' } : null,
    beat ? { label: `Shot ${beat.ordinal + 1}`, title: beat.label, testId: 'crumb-shot' } : null,
  ];
  return (
    <ContextHeader testId="v2-breadcrumb" label="Project location" segments={segments}
      actions={<ProjectSearch overview={overview} outputs={outputs} dispatch={dispatch} />} />
  );
}

function ProjectSearch({ overview, outputs, dispatch }: { overview: V2ProjectOverview | null; outputs: ReadonlyArray<Output>; dispatch: (action: ProjectLocationAction) => void }) {
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const wrap = useRef<HTMLDivElement>(null);
  const all = useMemo<Hit[]>(() => {
    const s = overview?.story;
    if (!s && !outputs.length) return [];
    const sceneTitle = new Map((s?.scenes ?? []).map(x => [x.sceneId, x.title]));
    const entity = (type: Hit['type']) => (e: { entityId: string; name: string }) => ({
      key: 'e:' + e.entityId, type, label: e.name, scope: 'Project',
      go: () => dispatch({ type: 'SELECT_ENTITY', entityId: e.entityId, destination: 'references' }),
    });
    const stamps = (overview?.references?.entity_stamps ?? []).map(p => ({
      key: 'a:' + p.assetId, type: 'Picture' as const, label: p.label, scope: p.role,
      go: () => dispatch({ type: 'SELECT_ASSET', assetId: p.assetId, destination: 'references' }),
    }));
    return [
      ...(s?.characters ?? []).map(entity('Character')),
      ...(s?.locations ?? []).map(entity('Place')),
      ...(s?.props ?? []).map(entity('Prop')),
      ...(s?.scenes ?? []).map(x => ({ key: 's:' + x.sceneId, type: 'Scene' as const, label: x.title, scope: 'Story',
        go: () => dispatch({ type: 'SELECT_SCENE', storySceneId: x.sceneId, destination: 'scenes' }) })),
      ...(s?.timePoints ?? []).map(t => ({ key: 't:' + t.tp_id, type: 'Shot' as const, label: `${t.ordinal + 1}. ${t.label || 'Shot'}`,
        scope: sceneTitle.get((t as { sceneId?: string }).sceneId ?? '') ?? 'Story',
        go: () => dispatch({ type: 'SELECT_SHOT', shotId: t.tp_id, destination: 'scenes' }) })),
      ...stamps,
      ...outputs.map(o => ({ key: 'o:' + o.id, type: 'Output' as const, label: o.name, scope: outputKind(o.output),
        go: () => dispatch({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: o.id, destination: 'production' }) })),
    ];
  }, [overview, outputs, dispatch]);
  const term = q.trim().toLowerCase();
  const hits = term ? all.filter(h => h.label.toLowerCase().includes(term) || h.type.toLowerCase().startsWith(term)).slice(0, 12) : [];
  useEffect(() => setActive(0), [term]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!wrap.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);
  const choose = (h: Hit) => { h.go(); setQ(''); setOpen(false); };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setOpen(true); setActive(i => Math.min(hits.length - 1, i + 1)); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(i => Math.max(0, i - 1)); }
    else if (e.key === 'Enter' && hits[active]) { e.preventDefault(); choose(hits[active]); }
    else if (e.key === 'Escape') { setOpen(false); }
  };
  const showList = open && term.length > 0;
  return (
    <div className="mw-search" ref={wrap}>
      <input type="search" role="combobox" aria-label="Search the project" placeholder="Search" value={q} data-testid="project-search"
        aria-expanded={showList} aria-controls={listId} aria-autocomplete="list"
        aria-activedescendant={showList && hits[active] ? `${listId}-${active}` : undefined}
        onChange={e => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onKeyDown={onKey} />
      {showList ? (
        <ul className="mw-search-list" role="listbox" id={listId} aria-label="Results" data-testid="project-search-results">
          {hits.length ? hits.map((h, i) => (
            <li key={h.key} id={`${listId}-${i}`} role="option" aria-selected={i === active} className={i === active ? 'is-on' : ''}
              onMouseDown={e => { e.preventDefault(); choose(h); }} onMouseEnter={() => setActive(i)}>
              <span className="mw-hit-type">{h.type}</span>
              <span className="mw-hit-label">{h.label}</span>
              <span className="mw-hit-scope">{h.scope}</span>
            </li>
          )) : <li className="mw-search-none" role="option" aria-selected={false} aria-disabled="true">No matches</li>}
        </ul>
      ) : null}
    </div>
  );
}

const LENSES: ReadonlyArray<{ id: ProjectLens; label: string; title: string }> = [
  { id: 'focused', label: 'Focused', title: 'Cast, action, dialogue, place and timing' },
  { id: 'detailed', label: 'Detailed', title: 'Every detail level and relationship' },
  { id: 'narrative', label: 'Narrative', title: 'Story progression, cast and dialogue' },
  { id: 'list', label: 'List', title: 'Scenes and shots as a list' },
  { id: 'timeline', label: 'Timeline', title: 'Output order and timing' },
];

/** The lens switch: a view of the same selected work, separate from the destination tabs. */
export function LensBar({ value, onChange }: { value: ProjectLens; onChange: (lens: ProjectLens) => void }) {
  return (
    <div className="mw-lensbar">
      <TabList items={LENSES} value={value} onChange={onChange} prefix="lens-tab-" label="Lens" className="mw-seg mw-lenses"
        controls={() => 'mw-view'} testIdPrefix="lens-" />
    </div>
  );
}
