import { useEffect, useState, type ReactNode } from 'react';
import { Action, EmptyRecovery, StatusBadge } from '../../design';
import { FreshImg, FreshVideo } from './FreshMedia';
import type { ProjectDestination } from './resolveProjectLocation.mjs';
import type { PatchTimePointPayload } from './TimeAnchorControls';
import type { SpatialStateV2, V2ProjectOverview } from './v2Api';

/**
 * The clean views behind the project tabs (Studio IA cleanup, 2026-11-18). They show the project; the work is asked of Morpheus
 * (the "Ask Morpheus" chips put a request in the chat). The older consoles stay reachable under "Manual controls" on each tab.
 */

type Story = V2ProjectOverview['story'];
type Beat = Story['timePoints'][number] & { sceneId?: string };

// ---------------------------------------------------------------------------------------------------------------- shared

/** Requests the chat can run for this view; each chip sends its text to Morpheus. */
export function AskRow({ prompts, onAsk, label = 'Ask Morpheus' }: { prompts: ReadonlyArray<{ label: string; text: string }>; onAsk?: (text: string) => void; label?: string }) {
  if (!onAsk || !prompts.length) return null;
  return (
    <div className="mw-ask" role="group" aria-label={label}>
      <span className="mw-ask-label">{label}</span>
      {prompts.map(p => (
        <button key={p.label} type="button" className="mw-chip" title={p.text} onClick={() => onAsk(p.text)}>{p.label}</button>
      ))}
    </div>
  );
}

/** The older, step-by-step console for a view: folded away unless the person works hands-on. */
export function ManualControls({ open, children, testId }: { open: boolean; children: ReactNode; testId?: string }) {
  const [isOpen, setOpen] = useState(open);
  useEffect(() => setOpen(open), [open]);
  return (
    <details className="mw-manual" open={isOpen} data-testid={testId} onToggle={e => setOpen((e.currentTarget as HTMLDetailsElement).open)}>
      <summary>Manual controls</summary>
      {isOpen ? <div className="mw-manual-body">{children}</div> : null}
    </details>
  );
}

const secs = (n: number) => (Number.isInteger(n) ? n : Number(n.toFixed(1))) + 's';
const plural = (n: number, one: string, many = one + 's') => `${n} ${n === 1 ? one : many}`;

export const OUTPUT_KIND_LABELS: Record<string, string> = {
  film_cut: 'Film', film: 'Film', trailer: 'Trailer', comic_book: 'Comic', comic: 'Comic', storyboard: 'Storyboard',
  social: 'Social', music_video: 'Music video',
};
export const outputKind = (kind: string) => OUTPUT_KIND_LABELS[kind] ?? kind.replace(/_/g, ' ');

// -------------------------------------------------------------------------------------------------------------- overview

type StepMeta = { title: string; tab: ProjectDestination; ask: string; waiting: string };
const STEPS: Record<string, StepMeta> = {
  story_intake: { title: 'Read the story', tab: 'story', ask: 'Read my script and prepare the story: scenes, beats, cast and places.', waiting: 'Add a script first.' },
  engine_cards: { title: 'Cast, place and prop cards', tab: 'references', ask: 'Make the starter cards for the cast, places and props.', waiting: 'Waiting on the story.' },
  spatial_previs: { title: 'Previs', tab: 'scenes', ask: 'Block the first beat in 3D previs, check the framing and render the previs captures.', waiting: 'Waiting on the story and cards.' },
  references_lock: { title: 'Lock the look', tab: 'references', ask: 'Build the style collage and lock the reference pictures for the cast and places.', waiting: 'Waiting on previs.' },
  production_gate: { title: 'First shot', tab: 'production', ask: 'Prepare the first shot and show me what it will cost before generating.', waiting: 'Waiting on previs and the look.' },
  delivery_scorecard: { title: 'Deliver', tab: 'delivery', ask: 'Assemble the delivery package for this output.', waiting: 'Waiting on a finished shot.' },
};
const stepMeta = (id: string, fallbackTab: ProjectDestination): StepMeta => STEPS[id] ?? { title: id.replace(/_/g, ' '), tab: fallbackTab, ask: `Do the next step: ${id.replace(/_/g, ' ')}.`, waiting: 'Waiting on an earlier step.' };

export function OverviewView({ projectName, data, outputs, onGo, onSelectOutput, onAsk }: {
  projectName: string;
  data: V2ProjectOverview | null;
  outputs: ReadonlyArray<{ id: string; name: string; output: string }>;
  onGo: (dest: ProjectDestination) => void;
  onSelectOutput: (id: string) => void;
  onAsk?: (text: string) => void;
}) {
  const story = data?.story;
  const steps = data?.queue?.steps ?? [];
  const next = steps.find(s => s.status === 'ready') ?? null;
  const nextMeta = next ? stepMeta(next.step_id, next.destination) : null;
  const total = (story?.timePoints ?? []).reduce((sum, tp) => sum + (Number(tp.duration_seconds) || 0), 0);
  const facts = story ? [
    plural(story.scenes.length, 'scene'), plural(story.timePoints.length, 'beat'), total ? secs(total) + ' long' : null,
    plural(story.characters.length, 'cast member'), plural(story.locations.length, 'place'),
  ].filter(Boolean).join(' · ') : null;
  return (
    <section className="mw-view" data-testid="dest-view-overview">
      <header className="mw-view-head">
        <h2>{projectName || 'Untitled project'}</h2>
        {facts ? <p className="mw-sub">{facts}</p> : null}
      </header>

      {nextMeta ? (
        <div className="mw-next" data-testid="overview-next-step">
          <div>
            <p className="mw-eyebrow">Next step</p>
            <strong>{nextMeta.title}</strong>
          </div>
          <div className="mw-row">
            {onAsk ? <Action variant="primary" onClick={() => onAsk(nextMeta.ask)}>Ask Morpheus to do it</Action> : null}
            <Action variant="secondary" onClick={() => onGo(nextMeta.tab)}>Open</Action>
          </div>
        </div>
      ) : steps.length && steps.every(s => s.status === 'completed') ? (
        <div className="mw-next is-done"><strong>Everything is done.</strong></div>
      ) : null}

      {steps.length ? (
        <ol className="mw-steps" data-testid="overview-guided-harness">
          {steps.map(s => {
            const m = stepMeta(s.step_id, s.destination);
            return (
              <li key={s.step_id} className={'mw-step is-' + s.status} data-testid={'harness-step-' + s.step_id}>
                <button type="button" onClick={() => onGo(m.tab)}>
                  <span className="mw-dot" aria-hidden="true" />
                  <span className="mw-step-title">{m.title}</span>
                  <span className="mw-step-state" data-testid={'harness-status-' + s.step_id}>
                    {s.status === 'completed' ? <StatusBadge tone="mint" label="Done" /> : s.status === 'ready' ? <StatusBadge tone="cyan" label="Ready" /> : m.waiting}
                  </span>
                </button>
              </li>
            );
          })}
        </ol>
      ) : null}

      <h3 className="mw-h3">Outputs</h3>
      {outputs.length ? (
        <ul className="mw-cards">
          {outputs.map(o => (
            <li key={o.id}>
              <button type="button" className="mw-card mw-card-btn" onClick={() => onSelectOutput(o.id)}>
                <strong>{o.name}</strong>
                <span className="mw-muted">{outputKind(o.output)}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : <p className="mw-muted">No outputs</p>}

      <AskRow onAsk={onAsk} prompts={[
        { label: 'Where does it stand?', text: 'Where does my story stand, and what should we do next?' },
        { label: 'Run the next steps', text: 'Run the next steps for this project and check in with me before anything costs money.' },
      ]} />
    </section>
  );
}

// ----------------------------------------------------------------------------------------------------------------- story

/** A beat's length, edited in place: Enter or leaving the box saves it as the person's edit. */
function DurationField({ beat, onSave }: { beat: Beat; onSave: (seconds: number) => Promise<void> }) {
  const [value, setValue] = useState(String(beat.duration_seconds));
  const [state, setState] = useState<'idle' | 'saving' | 'failed'>('idle');
  useEffect(() => setValue(String(beat.duration_seconds)), [beat.duration_seconds]);
  const save = async (raw: string) => {
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0 || n > 600) { setValue(String(beat.duration_seconds)); return; }
    if (n === beat.duration_seconds) return;
    setState('saving');
    try { await onSave(n); setState('idle'); } catch { setState('failed'); setValue(String(beat.duration_seconds)); }
  };
  return (
    <label className={'mw-dur' + (state === 'failed' ? ' is-bad' : '')} title={state === 'failed' ? 'That length could not be saved' : 'Length of this beat in seconds'}>
      <input type="number" min={0.5} max={600} step={0.5} value={value} aria-label={`Length of ${beat.label || 'beat'} in seconds`}
        data-testid={'tp-duration-' + beat.tp_id} disabled={state === 'saving'}
        onChange={e => setValue(e.target.value)} onBlur={e => void save(e.currentTarget.value)}
        onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); (e.currentTarget as HTMLInputElement).blur(); } }} />
      <span>s</span>
    </label>
  );
}

export function StoryView({ story, projectId, outputWorkspaceId, selectedTpId, onSelectTp, onSelectEntity, onPatchTimePoint, onAsk, onGo, onAddSource }: {
  onAddSource?: () => void;
  story: Story | null;
  projectId: string;
  outputWorkspaceId: string | null;
  selectedTpId: string | null;
  onSelectTp: (tpId: string) => void;
  onSelectEntity: (entityId: string) => void;
  onPatchTimePoint?: (cmd: PatchTimePointPayload) => Promise<void>;
  onAsk?: (text: string) => void;
  onGo: (dest: ProjectDestination) => void;
}) {
  if (!story || (!story.scenes.length && !story.timePoints.length)) {
    return (
      <section className="mw-view" data-testid="dest-view-story">
        <EmptyRecovery status="No story" actionLabel={onAddSource ? 'Add source' : undefined} onAction={onAddSource} testId="story-empty" />
      </section>
    );
  }
  const beats = story.timePoints as Beat[];
  const total = beats.reduce((sum, tp) => sum + (Number(tp.duration_seconds) || 0), 0);
  const cast = new Map(story.characters.map(c => [c.name.toLowerCase(), c]));
  const places = new Map(story.locations.map(l => [l.entityId, l]));
  const byScene = new Map<string, Beat[]>();
  for (const b of beats) { const k = b.sceneId ?? ''; byScene.set(k, [...(byScene.get(k) ?? []), b]); }
  const loose = byScene.get('') ?? [];
  const save = (tp: Beat) => async (seconds: number) => {
    if (!onPatchTimePoint) throw Error('unavailable');
    await onPatchTimePoint({ operation: 'story.patchTimePoint', projectId, outputWorkspaceId, tpId: tp.tp_id, patch: { duration_seconds: seconds, duration_source: 'user_edit' } });
  };
  const beatRow = (tp: Beat) => (
    <li key={tp.tp_id} className={'mw-beat' + (selectedTpId === tp.tp_id ? ' is-on' : '')} data-testid={'tp-row-' + tp.tp_id}>
      <div className="mw-beat-head">
        <button type="button" className="mw-beat-name" onClick={() => onSelectTp(tp.tp_id)}>
          <span className="mw-beat-n">{tp.ordinal + 1}</span>{tp.label || `Beat ${tp.ordinal + 1}`}
        </button>
        {onPatchTimePoint ? <DurationField beat={tp} onSave={save(tp)} /> : <span className="mw-muted">{secs(tp.duration_seconds)}</span>}
      </div>
      {tp.action_summary ? <p className="mw-beat-action">{tp.action_summary}</p> : null}
      {tp.dialogue?.length ? (
        <ul className="mw-lines">
          {tp.dialogue.map((d, i) => {
            const who = cast.get(d.speaker.toLowerCase());
            return (
              <li key={i}>
                {who ? <button type="button" className="mw-speaker" title={`Open ${who.name} in Look`} onClick={() => onSelectEntity(who.entityId)}>{d.speaker}</button>
                  : <span className="mw-speaker is-plain">{d.speaker}</span>}
                <q>{d.text}</q>
              </li>
            );
          })}
        </ul>
      ) : null}
      <div className="mw-beat-tools">
        <button type="button" className="mw-link" onClick={() => { onSelectTp(tp.tp_id); onGo('scenes'); }}>Stage in Scenes</button>
      </div>
    </li>
  );
  return (
    <section className="mw-view" data-testid="dest-view-story">
      <header className="mw-view-head">
        <h2>Story</h2>
        <p className="mw-sub">
          {[story.source_name ? `From ${story.source_name}` : null, story.word_count ? `${story.word_count} words` : null,
            plural(story.scenes.length, 'scene'), plural(beats.length, 'beat'), total ? secs(total) : null].filter(Boolean).join(' · ')}
        </p>
      </header>
      <AskRow onAsk={onAsk} prompts={[
        { label: 'Tighten the pacing', text: 'Look at the beat lengths and tighten the pacing of the story. Tell me what you changed.' },
        { label: 'Add a beat', text: 'Suggest one beat that is missing from the story and add it once I agree.' },
        { label: 'Check continuity', text: 'Check the story for continuity problems between scenes and tell me what you find.' },
      ]} />
      {story.scenes.map((sc, i) => (
        <article key={sc.sceneId} className="mw-scene" data-testid={'story-scene-' + sc.sceneId}>
          <header>
            <span className="mw-eyebrow">Scene {i + 1}{sc.locationId && places.get(sc.locationId) ? ' · ' + places.get(sc.locationId)!.name : ''}</span>
            <h3>{sc.title}</h3>
            {sc.summary ? <p className="mw-muted">{sc.summary}</p> : null}
          </header>
          <ol className="mw-beats">{(byScene.get(sc.sceneId) ?? []).map(beatRow)}</ol>
        </article>
      ))}
      {loose.length ? <article className="mw-scene"><header><h3>Beats</h3></header><ol className="mw-beats">{loose.map(beatRow)}</ol></article> : null}
    </section>
  );
}

// ---------------------------------------------------------------------------------------------------------------- previs

const CAMERA_PRESETS: ReadonlyArray<{ label: string; text: string }> = [
  { label: 'Wide establishing', text: 'Wide establishing shot, camera high and far back, the whole location in frame.' },
  { label: 'Over the shoulder', text: 'Over-the-shoulder from behind the main character, looking toward where they are heading.' },
  { label: 'Low angle push-in', text: 'Low angle at knee height in front of the character, slowly pushing in over the beat.' },
  { label: 'Tracking alongside', text: 'Camera tracks alongside the character at shoulder height, matching their pace.' },
  { label: 'Close-up', text: 'Tight close-up on the character’s face, eye level, still camera.' },
];

type XYZ = [string, string, string];
const emptyXYZ: XYZ = ['', '', ''];
const toPoint = (v: XYZ): [number, number, number] | null => {
  if (v.every(x => x.trim() === '')) return null;
  const p = v.map(x => Number(x)) as [number, number, number];
  return p.every(Number.isFinite) ? p : null;
};

function XYZFields({ label, value, onChange, testId }: { label: string; value: XYZ; onChange: (v: XYZ) => void; testId: string }) {
  const names = ['Across', 'Height', 'Depth'];
  return (
    <fieldset className="mw-xyz" data-testid={testId}>
      <legend>{label}</legend>
      {names.map((n, i) => (
        <label key={n}>
          <span>{n} (m)</span>
          <input type="number" step={0.1} inputMode="decimal" value={value[i]} placeholder="m" aria-label={`${label} ${n.toLowerCase()} in metres`}
            onChange={e => { const next = [...value] as XYZ; next[i] = e.target.value; onChange(next); }} />
        </label>
      ))}
    </fieldset>
  );
}

export function PrevisView({ sceneId, story, spatial, selectedTpId, onSelectTp, busyAction, onPatchScene, onRenderCaptures, onAsk, handsOn }: {
  /** The selected story scene: its shots are the ones offered for staging. */
  sceneId?: string | null;
  story: Story | null;
  spatial: (SpatialStateV2 & { scene_id?: string; ownerUnavailable?: boolean; tp_id?: string }) | null;
  selectedTpId: string | null;
  onSelectTp: (tpId: string) => void;
  busyAction: string | null;
  onPatchScene: (patch: Record<string, unknown>) => Promise<void>;
  onRenderCaptures: () => Promise<void>;
  onAsk?: (text: string) => void;
  handsOn: boolean;
}) {
  const all = (story?.timePoints ?? []) as Beat[];
  const inScene = sceneId ? all.filter(b => b.sceneId === sceneId) : all;
  const beats = inScene.length ? inScene : all;
  const beat = beats.find(b => b.tp_id === selectedTpId) ?? beats[0] ?? null;
  const scene = beat?.sceneId ? story?.scenes.find(s => s.sceneId === beat.sceneId) : null;
  const [direction, setDirection] = useState('');
  const [camera, setCamera] = useState<XYZ>(emptyXYZ);
  const [standIn, setStandIn] = useState<XYZ>(emptyXYZ);
  const [sceneText, setSceneText] = useState(spatial?.scene_jsx ?? '');
  const [note, setNote] = useState<{ kind: 'ok' | 'bad'; text: string } | null>(null);
  useEffect(() => setSceneText(spatial?.scene_jsx ?? ''), [spatial?.scene_jsx]);
  const hasScene = Boolean(spatial?.scene_jsx);
  const sceneForBeat = hasScene && (!spatial?.tp_id || spatial.tp_id === beat?.tp_id);
  const assets = spatial?.assets;
  const run = async (fn: () => Promise<void>, ok: string) => {
    setNote(null);
    try { await fn(); setNote({ kind: 'ok', text: ok }); } catch (e) { setNote({ kind: 'bad', text: e instanceof Error ? friendlySpatialError(e.message) : 'That did not work.' }); }
  };
  const sendDirection = (text: string) => {
    if (!onAsk || !beat || !text.trim()) return;
    onAsk(`Previs for beat ${beat.ordinal + 1} “${beat.label || 'untitled'}”${scene ? ` in “${scene.title}”` : ''}: ${text.trim()} Place the camera and stand-ins to match, then render the previs captures and show me.`);
    setDirection('');
  };
  if (!beat) {
    return (
      <section className="mw-view" data-testid="scenes-staging">
        <EmptyRecovery status="No shots to stage" />
      </section>
    );
  }
  const cam = toPoint(camera), who = toPoint(standIn);
  return (
    <section className="mw-view" data-testid="scenes-staging" aria-label="Staged scene">
      <h3 className="mw-h3">Staging</h3>
      <div className="mw-beatpick" role="listbox" aria-label="Shot to stage">
        {beats.map(b => (
          <button key={b.tp_id} type="button" role="option" aria-selected={b.tp_id === beat.tp_id} className={'mw-chip' + (b.tp_id === beat.tp_id ? ' is-on' : '')}
            onClick={() => onSelectTp(b.tp_id)} data-testid={'previs-beat-' + b.tp_id}>
            {b.ordinal + 1}. {b.label || 'Beat'}
          </button>
        ))}
      </div>

      <div className="mw-card mw-beat-card">
        <p className="mw-eyebrow">{scene ? scene.title + ' · ' : ''}{secs(beat.duration_seconds)}</p>
        <strong>{beat.label || `Beat ${beat.ordinal + 1}`}</strong>
        {beat.action_summary ? <p className="mw-muted">{beat.action_summary}</p> : null}
      </div>

      <form className="mw-direct" data-testid="previs-direct" onSubmit={e => { e.preventDefault(); sendDirection(direction); }}>
        <label htmlFor="mw-direct-text">Camera</label>
        <textarea id="mw-direct-text" rows={3} value={direction} 
          onChange={e => setDirection(e.target.value)}
          onKeyDown={e => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); sendDirection(direction); } }} />
        <div className="mw-row mw-row-between">
          <div className="mw-presets">
            {CAMERA_PRESETS.map(p => <button key={p.label} type="button" className="mw-chip" onClick={() => setDirection(p.text)}>{p.label}</button>)}
          </div>
          <Action variant="primary" type="submit" disabled={!onAsk || !direction.trim()} data-testid="previs-direct-send">Send to Morpheus</Action>
        </div>
      </form>

      {spatial?.ownerUnavailable && !hasScene ? (
        <p className="mw-notice" role="status" data-testid="previs-unavailable">3D staging unavailable</p>
      ) : !sceneForBeat ? (
        <p className="mw-notice" role="status" data-testid="previs-no-scene">No staged scene for this shot</p>
      ) : null}

      {note ? <p className={note.kind === 'ok' ? 'mw-ok' : 'splash-error'} role={note.kind === 'ok' ? 'status' : 'alert'}>{note.text}</p> : null}

      {assets?.blockingStill || assets?.previsVideo || assets?.locationGrid ? (
        <div className="mw-captures" data-testid="spatial-captures-grid">
          {assets.previsVideo ? <figure><FreshVideo controls preload="metadata" src={assets.previsVideo.url} data-testid="spatial-previs-video" /><figcaption>Previs</figcaption></figure> : null}
          {assets.blockingStill ? <figure><FreshImg src={assets.blockingStill.url} alt="Blocking still for this beat" /><figcaption>Blocking</figcaption></figure> : null}
          {assets.locationGrid ? <figure><FreshImg src={assets.locationGrid.url} alt="The location from several angles, without actors" /><figcaption>Location</figcaption></figure> : null}
        </div>
      ) : null}

      <details className="mw-fold" open={handsOn || undefined}>
        <summary>Exact positions</summary>
        <div className="mw-fold-body">
          <div className="mw-xyz-row">
            <XYZFields label="Camera" value={camera} onChange={setCamera} testId="previs-camera-xyz" />
            <XYZFields label="Stand-in" value={standIn} onChange={setStandIn} testId="previs-standin-xyz" />
          </div>
          <div className="mw-row">
            <Action variant="secondary" disabled={!hasScene || (!cam && !who) || busyAction === 'spatial-patch'} data-testid="previs-apply-positions"
              onClick={() => void run(() => onPatchScene({ ...(cam ? { cameraPosition: cam } : {}), ...(who ? { standInPosition: who } : {}) }), 'Positions applied')}>
              Apply positions
            </Action>
            <Action variant="secondary" disabled={!hasScene || busyAction === 'spatial-render'}
              onClick={() => void run(onRenderCaptures, 'Previs rendered')}>
              {busyAction === 'spatial-render' ? 'Rendering…' : 'Render previs'}
            </Action>
          </div>
          {!hasScene ? <p className="mw-muted">Needs a staged scene</p> : null}
        </div>
      </details>

      <details className="mw-fold">
        <summary>Scene as text</summary>
        <div className="mw-fold-body">
          {hasScene ? (
            <>
              <textarea className="mw-code" rows={10} spellCheck={false} value={sceneText} aria-label="Scene description in SpatialLang" data-testid="previs-scene-text"
                onChange={e => setSceneText(e.target.value)} />
              <div className="mw-row">
                <Action variant="secondary" disabled={sceneText === spatial?.scene_jsx || busyAction === 'spatial-patch'}
                  onClick={() => void run(() => onPatchScene({ ops: [{ op: 'patch_scene_jsx', sceneId: spatial?.scene_id || 'shot_1', jsx: sceneText }] }), 'Scene updated')}>
                  Save scene text
                </Action>
                <button type="button" className="mw-link" disabled={sceneText === spatial?.scene_jsx} onClick={() => setSceneText(spatial?.scene_jsx ?? '')}>Undo edits</button>
              </div>
            </>
          ) : <p className="mw-muted">No staged scene</p>}
        </div>
      </details>
    </section>
  );
}

const SPATIAL_ERRORS: Record<string, string> = {
  current_spatial_scene_required: 'Build the 3D scene for this beat first.',
  invalid_spatial_camera_coordinates: 'The camera position needs three numbers.',
  invalid_spatial_blocking_coordinates: 'The stand-in position needs three numbers.',
  spatial_camera_not_found: 'This scene has no camera to move yet.',
  spatial_actor_not_found: 'This scene has no stand-in to move yet.',
  spatial_patch_failed: 'The scene could not take that change.',
  spatial_compile_failed: 'The scene text has a mistake, so it could not be built.',
  spatial_time_point_coverage_mismatch: 'That change does not fit the beat’s length.',
  spatial_engine_unavailable: 'The 3D previs engine isn’t connected here.',
};
const friendlySpatialError = (msg: string) => Object.entries(SPATIAL_ERRORS).find(([code]) => msg.includes(code))?.[1] ?? 'That did not work.';

// ----------------------------------------------------------------------------------------------------------------- shots

export function ShotsView({ data, outputName, onAsk }: { data: V2ProjectOverview | null; outputName: string | null; onAsk?: (text: string) => void }) {
  const beats = (data?.story?.timePoints ?? []) as Beat[];
  const packets = new Map((data?.production?.shot_packets ?? []).map(p => [p.tp_id, p]));
  const gens = data?.production?.generations ?? [];
  const gate = data?.production?.video_gate;
  const forOutput = outputName ? ` for ${outputName}` : '';
  return (
    <section className="mw-view" data-testid="dest-view-shots">
      <header className="mw-view-head">
        <h2>Shots</h2>
        <p className="mw-sub">
          {[plural(packets.size, 'shot') + ' prepared', plural(gens.filter(g => g.status === 'completed').length, 'clip') + ' made',
            gate?.approved ? `video approved at ${gate.resolution}` : 'video not approved yet'].join(' · ')}
        </p>
      </header>
      <AskRow onAsk={onAsk} prompts={[
        { label: 'Prepare every shot', text: `Prepare every shot${forOutput} and show me the plan and the cost before generating anything.` },
        { label: 'Make storyboards', text: `Make storyboard frames for every beat${forOutput}.` },
        { label: 'Generate the video', text: `Generate the video${forOutput}. Ask me to approve the cost first.` },
      ]} />
      <ol className="mw-beats">
        {beats.map(b => {
          const p = packets.get(b.tp_id);
          return (
            <li key={b.tp_id} className="mw-beat" data-testid={'shot-row-' + b.tp_id}>
              <div className="mw-beat-head">
                <span className="mw-beat-name"><span className="mw-beat-n">{b.ordinal + 1}</span>{b.label || `Beat ${b.ordinal + 1}`}</span>
                <span className="mw-row"><StatusBadge tone={p ? 'mint' : 'muted'} label={p ? 'Prepared' : 'Not prepared'} /><span className="mw-muted">{secs(b.duration_seconds)}</span></span>
              </div>
              {p?.seven_parts?.camera ? <p className="mw-beat-action">Camera: {p.seven_parts.camera}</p> : b.action_summary ? <p className="mw-beat-action">{b.action_summary}</p> : null}
              {onAsk ? <div className="mw-beat-tools"><button type="button" className="mw-link" onClick={() => onAsk(`Prepare the shot for beat ${b.ordinal + 1} “${b.label || 'untitled'}”${forOutput} and show it to me.`)}>{p ? 'Redo this shot' : 'Prepare this shot'}</button></div> : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

// ------------------------------------------------------------------------------------------------------------------ look

export function LookView({ data, selectedEntityId, onAsk }: { data: V2ProjectOverview | null; selectedEntityId: string | null; onAsk?: (text: string) => void }) {
  const story = data?.story;
  const stamps = new Map((data?.references?.entity_stamps ?? []).map(s => [s.entityId, s]));
  const collage = data?.references?.style_collage ?? null;
  const groups: ReadonlyArray<{ title: string; items: Story['characters']; empty: string }> = [
    { title: 'Cast', items: story?.characters ?? [], empty: 'No cast yet.' },
    { title: 'Places', items: story?.locations ?? [], empty: 'No places yet.' },
    { title: 'Props', items: story?.props ?? [], empty: 'No props yet.' },
  ];
  useEffect(() => {
    if (selectedEntityId) document.querySelector(`[data-entity="${CSS.escape(selectedEntityId)}"]`)?.scrollIntoView({ block: 'center', behavior: 'smooth' });
  }, [selectedEntityId]);
  return (
    <section className="mw-view" data-testid="dest-view-references">
      <header className="mw-view-head">
        <h2>References</h2>
      </header>
      <AskRow onAsk={onAsk} prompts={[
        { label: 'Picture the cast', text: 'Make a reference picture for every cast member, place and prop that is still missing one.' },
        { label: 'Build the style', text: 'Build the style collage for this project and show it to me.' },
        { label: 'Check consistency', text: 'Check the reference pictures for anything inconsistent with the story and tell me what you find.' },
      ]} />
      {collage ? (
        <figure className="mw-collage"><FreshImg src={collage.url} alt="Style collage" /><figcaption>Style</figcaption></figure>
      ) : null}
      {groups.map(g => (
        <div key={g.title}>
          <h3 className="mw-h3">{g.title}</h3>
          {g.items.length ? (
            <ul className="mw-cards mw-entities">
              {g.items.map(e => {
                const pic = stamps.get(e.entityId);
                return (
                  <li key={e.entityId} data-entity={e.entityId} className={selectedEntityId === e.entityId ? 'is-on' : ''} data-testid={'ref-entity-' + e.entityId}>
                    <div className="mw-card mw-entity">
                      <div className="mw-thumb">{pic ? <FreshImg src={pic.url} alt={e.name} /> : <span aria-hidden="true">{e.name.slice(0, 1)}</span>}</div>
                      <div>
                        <strong>{e.name}</strong>
                        {e.appearance || e.description ? <p className="mw-muted">{e.appearance || e.description}</p> : null}
                        {!pic && onAsk ? <button type="button" className="mw-link" onClick={() => onAsk(`Make a reference picture of ${e.name}.`)}>Make a picture</button> : null}
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : <p className="mw-muted">{g.empty}</p>}
        </div>
      ))}
    </section>
  );
}

// ---------------------------------------------------------------------------------------------------------------- scenes

/** The scene roster: each story scene with its place, shots and length; selecting one scopes the staging below. */
export function ScenesView({ story, selectedSceneId, onSelectScene, onOpenInStory }: {
  story: Story | null;
  selectedSceneId: string | null;
  onSelectScene: (sceneId: string) => void;
  onOpenInStory: (sceneId: string) => void;
}) {
  const scenes = story?.scenes ?? [];
  const beats = (story?.timePoints ?? []) as Beat[];
  const places = new Map((story?.locations ?? []).map(l => [l.entityId, l.name]));
  const first = scenes[0]?.sceneId ?? null;
  useEffect(() => {
    if (!selectedSceneId && first) onSelectScene(first);
  }, [selectedSceneId, first]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!scenes.length) return <section className="mw-view" data-testid="dest-view-scenes"><EmptyRecovery status="No scenes" /></section>;
  return (
    <section className="mw-view" data-testid="dest-view-scenes">
      <h2 className="cc-sr">Scenes</h2>
      <ul className="mw-cards mw-scenes" role="listbox" aria-label="Scenes">
        {scenes.map((sc, i) => {
          const own = beats.filter(b => b.sceneId === sc.sceneId);
          const total = own.reduce((t, b) => t + (Number(b.duration_seconds) || 0), 0);
          const on = selectedSceneId === sc.sceneId;
          return (
            <li key={sc.sceneId} role="option" aria-selected={on} data-testid={'scene-card-' + sc.sceneId}>
              <button type="button" className={'mw-card mw-card-btn' + (on ? ' is-on' : '')} onClick={() => onSelectScene(sc.sceneId)}>
                <span className="mw-eyebrow">Scene {i + 1}{sc.locationId && places.get(sc.locationId) ? ' · ' + places.get(sc.locationId) : ''}</span>
                <strong>{sc.title}</strong>
                <span className="mw-muted">{[plural(own.length, 'shot'), total ? secs(total) : null].filter(Boolean).join(' · ')}</span>
              </button>
              {on ? <button type="button" className="mw-link" onClick={() => onOpenInStory(sc.sceneId)}>Open in Story</button> : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

// -------------------------------------------------------------------------------------------------------------- timeline

export type PlanDoc = { planRevision: number; items: Array<{ tpSpan: [string, string]; orderIndex: number }> };

/** The Timeline lens: one output's shots in their authored order, reordered and saved as `story.presentation_plan/1`. */
export function TimelineView({ story, outputs, outputWorkspaceId, plans, selectedTpId, onSelectTp, onSelectOutput, onSavePlan }: {
  story: Story | null;
  projectId: string;
  outputs: ReadonlyArray<{ id: string; name: string; output: string }>;
  outputWorkspaceId: string | null;
  plans?: Record<string, PlanDoc>;
  selectedTpId: string | null;
  onSelectTp: (tpId: string) => void;
  onSelectOutput: (id: string) => void;
  onSavePlan?: (payload: { outputWorkspaceId: string; order: string[]; expectedRevision: number | null }) => Promise<void>;
  onAsk?: (text: string) => void;
}) {
  const beats = (story?.timePoints ?? []) as Beat[];
  const byId = new Map(beats.map(b => [b.tp_id, b]));
  const plan = outputWorkspaceId ? plans?.[outputWorkspaceId] ?? null : null;
  const saved = plan ? [...plan.items].sort((a, b) => a.orderIndex - b.orderIndex).map(i => i.tpSpan[0]).filter(id => byId.has(id)) : beats.map(b => b.tp_id);
  const savedKey = saved.join(',');
  const [order, setOrder] = useState<string[]>(saved);
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'conflict' | 'failed'>('idle');
  useEffect(() => { setOrder(savedKey ? savedKey.split(',') : []); }, [savedKey, outputWorkspaceId]);
  // The Timeline is output-scoped: with no output selected it opens on the first one.
  const firstOutput = outputs[0]?.id ?? null;
  useEffect(() => { if (!outputWorkspaceId && firstOutput) onSelectOutput(firstOutput); }, [outputWorkspaceId, firstOutput]); // eslint-disable-line react-hooks/exhaustive-deps
  const dirty = order.join(',') !== savedKey;
  const move =(i: number, d: -1 | 1) => { setState('idle'); setOrder(o => { const j = i + d; if (j < 0 || j >= o.length) return o; const n = [...o]; [n[i], n[j]] = [n[j], n[i]]; return n; }); };
  let cursor = 0;
  const save = async () => {
    if (!onSavePlan || !outputWorkspaceId) return;
    setState('saving');
    try { await onSavePlan({ outputWorkspaceId, order, expectedRevision: plan?.planRevision ?? 0 }); setState('saved'); }
    catch (e) { setState(e instanceof Error && /conflict|409/.test(e.message) ? 'conflict' : 'failed'); }
  };
  return (
    <section className="mw-view" data-testid="story-timeline">
      <div className="mw-row mw-row-between">
        <label className="mw-outpick">
          <span className="cc-sr">Output</span>
          <select value={outputWorkspaceId ?? ''} aria-label="Output" data-testid="timeline-output" onChange={e => onSelectOutput(e.target.value)}>
            {!outputWorkspaceId ? <option value="">Output</option> : null}
            {outputs.map(o => <option key={o.id} value={o.id}>{o.name} · {outputKind(o.output)}</option>)}
          </select>
        </label>
        <span className="mw-muted" data-testid="timeline-plan-revision">{plan ? `Order ${plan.planRevision}` : 'Story order'}</span>
      </div>
      {!outputWorkspaceId ? <EmptyRecovery status="Choose an output" /> : (
        <>
          <ol className="mw-timeline" aria-label="Shot order">
            {order.map((id, i) => {
              const b = byId.get(id);
              if (!b) return null;
              const start = cursor; cursor += Number(b.duration_seconds) || 0;
              return (
                <li key={id} className={'mw-tl-item' + (selectedTpId === id ? ' is-on' : '')} data-testid={'timeline-item-' + id}>
                  <span className="mw-tl-time">{secs(Number(start.toFixed(1)))}</span>
                  <button type="button" className="mw-beat-name" onClick={() => onSelectTp(id)}>
                    <span className="mw-beat-n">{i + 1}</span>{b.label || `Shot ${i + 1}`}
                  </button>
                  <span className="mw-muted">{secs(b.duration_seconds)}</span>
                  <span className="mw-tl-move">
                    <button type="button" className="mw-icon-btn" aria-label={`Move ${b.label || 'shot'} earlier`} disabled={i === 0} onClick={() => move(i, -1)} data-testid={'timeline-up-' + id}>
                      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 15 6-6 6 6" /></svg>
                    </button>
                    <button type="button" className="mw-icon-btn" aria-label={`Move ${b.label || 'shot'} later`} disabled={i === order.length - 1} onClick={() => move(i, 1)} data-testid={'timeline-down-' + id}>
                      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6" /></svg>
                    </button>
                  </span>
                </li>
              );
            })}
          </ol>
          <div className="mw-row">
            <Action variant="primary" disabled={!dirty || !onSavePlan || state === 'saving'} onClick={() => void save()} data-testid="timeline-save">
              {state === 'saving' ? 'Saving…' : 'Save order'}
            </Action>
            <button type="button" className="mw-link" disabled={!dirty} onClick={() => { setState('idle'); setOrder(saved); }}>Reset</button>
            {state === 'saved' ? <span className="mw-ok" role="status">Order saved</span>
              : state === 'conflict' ? <span className="splash-error" role="alert">Changed elsewhere. Reset and try again.</span>
              : state === 'failed' ? <span className="splash-error" role="alert">Not saved</span> : null}
          </div>
        </>
      )}
    </section>
  );
}

// ----------------------------------------------------------------------------------------------- activity and details

/** Activity and Details: progressive disclosures from every destination. Details holds exact ids and revisions. */
export function Disclosures({ activityOpen, detailsOpen, activity, rows }: {
  activityOpen: boolean;
  detailsOpen: boolean;
  activity: ReadonlyArray<{ id: string; at: string; stage: string; summary: string }>;
  rows: ReadonlyArray<readonly [string, string | number | null | undefined]>;
}) {
  if (!activityOpen && !detailsOpen) return null;
  return (
    <div className="mw-disclosures">
      {activityOpen ? (
        <section className="mw-drawer" id="mw-activity" aria-label="Activity" data-testid="v2-activity-drawer">
          <h3>Activity</h3>
          {activity.length ? (
            <ol className="mw-activity">
              {activity.slice(0, 30).map(a => (
                <li key={a.id}><span className="mw-hit-type">{a.stage}</span> {a.summary} <time className="mw-muted" dateTime={a.at}>{new Date(a.at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}</time></li>
              ))}
            </ol>
          ) : <p className="mw-muted">No activity</p>}
        </section>
      ) : null}
      {detailsOpen ? (
        <section className="mw-drawer" id="mw-details" aria-label="Details" data-testid="v2-details-drawer">
          <h3>Details</h3>
          <dl>
            {rows.filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => <div key={k} style={{ display: 'contents' }}><dt>{k}</dt><dd>{String(v)}</dd></div>)}
          </dl>
        </section>
      ) : null}
    </div>
  );
}
