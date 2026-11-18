import { useCallback, useEffect, useMemo, useReducer, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from 'react';
import { loadNavigator, type Graph, type GraphNavigator, type NavigatorModule, type NavigatorMode } from './navigator';
import './room.css';
import { ComicPanel } from './ComicPanel';
import { EditorPanel } from './EditorPanel';
import { WorkspaceHeader, type StyleReference } from './WorkspaceHeader';
import { ImageCard, WaveCard } from './SpendCards';
import { ExploreCard, type CardDecision, type ExploreImage } from './ExploreCard';
import { readEvents, studio, type ChatFile, type ChatMessage, type StudioProject } from './api';
import { listWorkspaces, type OutputWorkspace } from './outputs-api';
import { resolveProjectLocation, serializeProjectLocation } from './v2/resolveProjectLocation.mjs';
import {
  createInitialProjectLocationState,
  createLocationRequestGuard,
  projectLocationReducer,
} from './v2/projectLocationState.mjs';
import { InvolvementControl, StudioTabBar, tabOf } from './v2/StudioTabBar';
import { toGraphThemeAdapter } from '../design/foundations/adapters.mjs';
import { ContextBar, LensBar } from './v2/ContextBar';
import { Disclosures } from './v2/CleanViews';
import { AssetRefreshContext } from './v2/FreshMedia';
import { OutputStrip } from './v2/OutputStrip';
import { WorkspaceOverview, type OverviewOutputSummary } from './v2/WorkspaceOverview';
import type { PatchTimePointPayload } from './v2/TimeAnchorControls';
import type { ComicBalloonPatchItem } from './v2/ComicFlipbookPlayer';
import {
  applyReferencePatchApi,
  approveVideoGateApi,
  buildSpatialPrevis,
  buildStyleCollage,
  buildVoicedFlipbookApi,
  checkSpatialScene,
  compileShotPacketApi,
  dispatchGenerationApi,
  exifRestampReference,
  fetchDeliveryScorecard,
  fetchV2Overview,
  generateAudioFirstForTp,
  listHiggsfieldVoices,
  patchSpatialScene,
  pollGenerationApi,
  renderSpatialCaptures,
  runStoryComprehend,
  adoptStoryProposal,
  synthesizeStarterCards,
  uploadStoryIntake,
  uploadSuppliedAudioForTp,
  validateOrthogonalCardsApi,
  savePresentationPlan,
  refreshAssetUrl,
  type V2DeliveryScorecard,
  type V2ProjectOverview,
} from './v2/v2Api';
import { shapeIdentities, type Shaped } from './identity';
import { dropFailure, dropTargetOf, mergeFailure, pickPicture, renameFailure, unmergeFailure, type DropTarget } from './node-drop';
import { BEFORE_RUN, FAILED_STATUSES, buildCardOf, buildPhaseOf, newlyDone, resumeCall, tickerOf, type BuildPhase, type NoticeStep, type SeenKey, type Ticker } from './build-ticker';
import { CopyReply, KindIcon, MessageView, StateBadge, addText, addTool, replaceText, fileSize, type Message, type ToolChip } from './ChatMessage';
import { reconcileReplies } from './chat-reconcile';
import { canStage, clipboardFiles, noticeMayRun, sendAction, shouldFlush } from './composer-queue';
import { catchUpSteps } from './catch-up';
import { beginConversationScope, conversationBody, conversationUrl, isCurrentConversationScope, isUnsupportedConversationsEndpoint } from './conversation-scope.mjs';

type Attached = { name: string; text: string; words: number };
// A chip for a file in the composer: id is empty until its upload lands.
type Pending = ChatFile & { key: string };
type StudioConversation = { id: string; title: string; workspace_id: string | null; output?: string | null; aspect_ratio?: string | null; runtime_seconds?: number | null; media_style?: string | null; style_label?: string | null; scope_label?: string | null; style_ref?: string | null; style_line?: string | null };
const CONVERSATION_OUTPUTS = [
  { value: 'film', label: 'Film' }, { value: 'trailer', label: 'Trailer' }, { value: 'social', label: 'Social' },
  { value: 'comic', label: 'Comic' }, { value: 'music_video', label: 'Music video' },
];
const CONVERSATION_ASPECTS = ['16:9', '9:16', '1:1', '4:5', '2:3', '3:2', '21:9', '4:3', '3:4'];
// A paste this long is a script, not a message: it is attached and sent exactly as pasted.
const PASTE_AS_SCRIPT = 3000;
const MAX_SCRIPT = 600000;
// Other files upload to the Studio, mirroring the server's limits (25 MB, the listed types, 8 per message).
const MAX_FILES = 8;
const MAX_FILE = 25 * 1024 * 1024;
// Word documents: .docx is read for the agent; legacy .doc is accepted and the agent asks for a save as .docx or PDF.
// Final Draft .fdx is a screenplay XML file; browsers report it as an empty type or as XML, so it is matched by extension.
const DOC_TYPES = ['application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'application/msword', 'application/x-fdx'];
const UPLOAD_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'application/pdf', ...DOC_TYPES, 'audio/mpeg', 'audio/wav', 'audio/x-wav', 'audio/ogg', 'audio/mp4', 'audio/x-m4a', 'audio/aac', 'video/mp4', 'video/webm', 'video/quicktime'];
// Some systems leave the type empty for these; the extension says what they are.
const EXT_TYPES: Record<string, string> = { pdf: 'application/pdf', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', doc: 'application/msword', fdx: 'application/x-fdx', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif', mp3: 'audio/mpeg', wav: 'audio/wav', ogg: 'audio/ogg', m4a: 'audio/x-m4a', aac: 'audio/aac', mp4: 'video/mp4', webm: 'video/webm', mov: 'video/quicktime' };
const ATTACH_ACCEPT = '.txt,.fountain,.md,text/plain,text/markdown,image/png,image/jpeg,image/webp,image/gif,application/pdf,.docx,.doc,.fdx,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/msword,application/x-fdx,audio/mpeg,audio/wav,audio/x-wav,audio/ogg,audio/mp4,audio/x-m4a,audio/aac,.m4a,video/mp4,video/webm,video/quicktime';
const TOO_LARGE = 'That file is too large (25 MB max).';
const BAD_TYPE = "That file type can't be attached.";
const isTextFile = (f: File) => !/\.fdx$/i.test(f.name) && (/\.(txt|fountain|md)$/i.test(f.name) || f.type.startsWith('text/'));
const mimeOf = (f: File) => /\.fdx$/i.test(f.name) ? EXT_TYPES.fdx : f.type || EXT_TYPES[/\.([^.]+)$/.exec(f.name)?.[1].toLowerCase() ?? ''] || '';
const kindOf = (mime: string) => mime.startsWith('image/') ? 'image' : mime === 'application/pdf' ? 'pdf' : DOC_TYPES.includes(mime) ? 'doc' : mime.startsWith('audio/') ? 'audio' : mime.startsWith('video/') ? 'video' : 'text';
const uploadError = (e: unknown) => { const m = e instanceof Error ? e.message : ''; return m.includes('too_large') ? TOO_LARGE : m.includes('attachment_type') ? BAD_TYPE : 'That file could not be attached.'; };
const countWords = (text: string) => text.trim().split(/\s+/).filter(Boolean).length;
type Change<T> = { upsert: T[]; remove: string[] };
type Patch = { project: Graph['project']; base: string; revision: string; nodes: Change<Graph['nodes'][number]>; timepoints: Change<Graph['timepoints'][number]>; edges: Change<Graph['edges'][number]> };

const edgeKey = (e: Graph['edges'][number]) => JSON.stringify([e.source, e.target, e.kind || '']);
function apply<T>(items: T[], change: Change<T>, key: (x: T) => string): T[] {
  const map = new Map(items.map(x => [key(x), x]));
  for (const id of change.remove) map.delete(id);
  for (const item of change.upsert) map.set(key(item), item);
  return [...map.values()];
}

// A picture dragged over the graph: where it would land (null over empty space), then the save and how it went.
type PictureDrop = { phase: 'over'; target: DropTarget | null } | { phase: 'saving'; target: DropTarget } | { phase: 'saved'; target: DropTarget } | { phase: 'failed'; text: string };

/**
 * The Story Atom Graph Navigator on the project's live graph: the snapshot, then each revision-checked patch. A picture file dropped
 * on a character, place or prop becomes its identity picture (onDropPicture: upload, then studio/node-picture.mjs).
 */
type GraphPanelProps = {
  token: string; project: string;
  lens?: string | null;
  onLensChange?: (lens: 'focused' | 'detailed' | 'narrative') => void;
  onDropPicture?: (file: File, target: DropTarget) => Promise<void>;
  onRename?: (node: string, name: string) => Promise<void>;
  onMerge?: (node: string, into: string) => Promise<void>;
  onUnmerge?: (node: string) => Promise<void>;
  onAddSource?: () => void;
  /** A time point's length, set from the beat card the graph shows when a time point is selected. */
  onPatchDuration?: (tpId: string, seconds: number) => Promise<void>;
  onPrevisBeat?: (tpId: string) => void;
  /** Beat lengths from the Studio's story, for a graph whose time points do not carry them yet. */
  durations?: Record<string, number>;
};
// The Story Atom navigator module (src/studio/navigator.ts); null until it has loaded. A failed load is retried quietly.
function useNavigator() {
  const [mod, setMod] = useState<NavigatorModule | null>(null);
  useEffect(() => {
    let live = true, wait = 1000, timer = 0;
    const tryLoad = () => loadNavigator().then(m => { if (live) setMod(m); }, () => {
      if (!live) return;
      timer = window.setTimeout(tryLoad, wait);
      wait = Math.min(wait * 2, 30000);
    });
    tryLoad();
    return () => { live = false; clearTimeout(timer); };
  }, []);
  return mod?.GraphNavigator ?? null;
}

function GraphPanel({ token, project, lens, onLensChange, onDropPicture, onRename, onMerge, onUnmerge, onAddSource, onPatchDuration, onPrevisBeat, durations }: GraphPanelProps) {
  const durationsRef = useRef(durations); durationsRef.current = durations;
  const secondsOf = (tp: { id: string; props?: Record<string, unknown> }) => {
    const d = Number(tp.props?.duration_seconds ?? durationsRef.current?.[tp.id]);
    return Number.isFinite(d) && d > 0 ? d : null;
  };
  // The selected time point: a small card over the graph with its length (editable) and a way into Previs.
  const [beat, setBeat] = useState<{ id: string; label: string; seconds: number | null } | null>(null);
  useEffect(() => {
    setBeat(b => { if (!b) return b; const d = Number(durations?.[b.id]); return Number.isFinite(d) && d > 0 && d !== b.seconds ? { ...b, seconds: d } : b; });
  }, [durations]);
  const Navigator = useNavigator();
  // The navigator is built once per project; the pencil's save reads the current callback.
  const renameRef = useRef(onRename);
  renameRef.current = onRename;
  const mergeRef = useRef(onMerge);
  mergeRef.current = onMerge;
  const unmergeRef = useRef(onUnmerge);
  unmergeRef.current = onUnmerge;
  const box = useRef<HTMLDivElement>(null);
  // 'empty' is the calm state for a stream that has not delivered a snapshot yet: retries run quietly behind it.
  const [phase, setPhase] = useState<'loading' | 'empty' | 'live' | 'reconnecting'>('loading');
  const [nodes, setNodes] = useState(-1);
  const navRef = useRef<GraphNavigator | null>(null);
  const graphLoaded = useRef(false);
  const modeRef = useRef<NavigatorMode | null>('focus');
  const lensChangeRef = useRef(onLensChange); lensChangeRef.current = onLensChange;
  modeRef.current = lens === 'detailed' ? 'detailed' : lens === 'narrative' ? 'narrative' : !lens || lens === 'focused' ? 'focus' : null;
  useEffect(() => { if (graphLoaded.current && modeRef.current) navRef.current?.setMode(modeRef.current); }, [lens]);
  const rawRef = useRef<Graph | null>(null);
  const shapedRef = useRef<Shaped | null>(null);
  const [, setDetail] = useState<string | null>(null);
  // The time points in view (timeline positions, inclusive); the details panel shows only what they touch.
  const [, setRange] = useState<[number, number] | null>(null);
  const [, setRev] = useState(0);
  const [slow, setSlow] = useState(false);
  const [drop, setDrop] = useState<PictureDrop | null>(null);
  const dropTimer = useRef(0);
  useEffect(() => () => clearTimeout(dropTimer.current), []);
  useEffect(() => {
    setSlow(false);
    if (phase !== 'loading') return;
    const t = setTimeout(() => setSlow(true), 10000);
    return () => clearTimeout(t);
  }, [phase, project]);
  useEffect(() => {
    if (!box.current || !Navigator) return;
    setPhase('loading'); setNodes(-1); setDetail(null);
    shapedRef.current = null; rawRef.current = null; setRange(null);
    let built: GraphNavigator | null = null; // the navigator reports view changes while it is still being built
    const readWindow = () => {
      if (!built) return;
      const [lo, hi] = built.windowRange();
      setRange(r => r && r[0] === lo && r[1] === hi ? r : [lo, hi]);
    };
    // The Studio look through the explicit theme bridge (PLAN-022 T-17): DOM variables and Pixi colors and fonts. Reduced motion
    // follows the OS preference, which the navigator watches itself.
    const nav = built = new Navigator(box.current, {
      theme: toGraphThemeAdapter('studio'),
      onWindow: readWindow,
      onViewChange: () => {
        readWindow();
        // The navigator's own Focus / Detailed / Narrative toggle is the one lens control: whatever it shows is the location's lens,
        // including when the location held a lens the navigator has no button for (list, timeline), so the highlight never disagrees.
        if (built && graphLoaded.current && modeRef.current !== built.mode) lensChangeRef.current?.(built.mode === 'focus' ? 'focused' : built.mode);
      },
      // The pencil beside a node's name in the details panel (studio/node-rename.mjs); the message of a refusal shows under the name.
      onRename: async (n, name) => {
        if (!renameRef.current) throw Error('Renaming isn’t available here.');
        try { await renameRef.current(n.id, name); } catch (error) { throw Error(renameFailure(n.label, error)); }
      },
      // A character dragged onto another, then confirmed: the two are one person (studio/node-merge.mjs). A refusal's message shows.
      onMerge: async (a, into) => {
        if (!mergeRef.current) throw Error('Marking two characters as one person isn’t available here.');
        try { await mergeRef.current(a.id, into.id); } catch (error) { throw Error(mergeFailure(a.label, into.label, error)); }
      },
      // A name unlinked from its person in the details panel, then confirmed: it is its own person again (studio/node-merge.mjs).
      onUnmerge: async member => {
        if (!unmergeRef.current) throw Error('Unlinking isn’t available here.');
        try { await unmergeRef.current(member.id); } catch (error) { throw Error(unmergeFailure(member.label, error)); }
      },
      onSelect: sel => {
        const tp = sel ? rawRef.current?.timepoints.find(t => t.id === sel.id) : undefined;
        if (tp) {
          setBeat({ id: tp.id, label: tp.label, seconds: secondsOf(tp) });
          return;
        }
        setBeat(null);
        if (!sel || sel.type === 'TIME_POINT') return;
        if (/(^|\.)(dialogue|action)$/i.test(sel.type)) setDetail(sel.id);
      },
      // The details panel: every name an identity goes by (from the raw graph), and the script behind each time point. names is the
      // node's own name first, then each other node joined to it as one person, by id (the navigator lists those under Identities,
      // each with an Unlink), even one that shares the node's name.
      identityOf: id => {
        const shaped = shapedRef.current, raw = rawRef.current;
        if (!shaped || !raw) return null;
        const node = shaped.graph.nodes.find(n => n.id === id);
        if (!node) return null;
        const group = shaped.groups.get(id);
        const own = group?.timepoints ?? raw.edges.filter(e => e.kind === 'time_point' && e.source === id).map(e => e.target);
        return {
          names: [{ id, label: node.label, timepoints: own }, ...(group?.members ?? [])],
          areas: (shaped.areas.get(id) ?? []).map(a => ({ id: a.id, label: a.label, timepoints: a.timepoints, members: a.members, present: a.present })),
          disguises: shaped.disguises.filter(d => d.node === id || d.of === id),
        };
      },
      sourceLines: async ids => {
        const out: Record<string, string> = {};
        for (let i = 0; i < ids.length; i += 120) {
          const r = await fetch('/studio-api/source?project=' + encodeURIComponent(project) + '&tps=' + ids.slice(i, i + 120).map(encodeURIComponent).join(','), { headers: { Authorization: 'Bearer ' + token } });
          if (!r.ok) throw Error('source ' + r.status);
          const b = await r.json() as { slices?: { id: string; text: string }[] };
          for (const s of b.slices ?? []) out[s.id] = s.text;
        }
        return out;
      },
    });
    navRef.current = nav; graphLoaded.current = false;
    const el = box.current;
    // Local dev only: browser checks read node positions and counts, and can add a relation to the loaded graph (__inject).
    if (import.meta.env.DEV) (el as HTMLDivElement & { __nav?: GraphNavigator }).__nav = nav;
    const stop = new AbortController();
    let graph: Graph | null = null, revision = '', wait = 1000, loaded = false, frame = 0;
    // One node per identity: the navigator gets the shaped graph; the panel keeps the raw one for every name's evidence.
    // The first snapshot loads; every later revision is applied in place, so points already on screen keep their place.
    const show = (g: Graph, first: boolean) => {
      const shaped = shapeIdentities(g);
      rawRef.current = g; shapedRef.current = shaped; setNodes(shaped.graph.nodes.length); setRev(x => x + 1);
      setBeat(b => {
        if (!b) return b;
        const tp = g.timepoints.find(t => t.id === b.id);
        if (!tp) return null;
        const seconds = secondsOf(tp);
        return seconds === b.seconds && tp.label === b.label ? b : { id: tp.id, label: tp.label, seconds };
      });
      setDetail(d => d && shaped.graph.nodes.some(n => n.id === d) ? d : null);
      if (import.meta.env.DEV) Object.assign(el, { __shaped: shaped, __inject: (edit: (g: Graph) => Graph) => { if (graph) { graph = edit(structuredClone(graph)); paint(); } } });
      void (first ? nav.load(shaped.graph) : nav.sync(shaped.graph)).then(() => {
        if (stop.signal.aborted) return;
        graphLoaded.current = true;
        if (modeRef.current) nav.setMode(modeRef.current);
        else lensChangeRef.current?.(nav.mode === 'focus' ? 'focused' : nav.mode);
        readWindow();
      });
    };
    // Data is applied the moment it arrives; the graph is reshaped and drawn at most once per frame.
    const paint = () => {
      if (frame) return;
      frame = requestAnimationFrame(() => { frame = 0; if (graph) show(graph, false); });
    };
    const run = async () => {
      while (!stop.signal.aborted) {
        const cur = new AbortController();
        const onStop = () => cur.abort();
        stop.signal.addEventListener('abort', onStop);
        try {
          // Story Atom sends a keep-alive about every 10 s, so 35 s of silence means the stream is dead.
          await readEvents('/studio-api/stream?project=' + encodeURIComponent(project), { token, idleMs: 35000 }, (event, data) => {
            if (event === 'snapshot') {
              const d = data as { revision: string; graph: Graph };
              graph = d.graph; revision = d.revision; wait = 1000; setPhase('live');
              // A reconnect's snapshot updates the graph already on screen instead of building it again.
              if (loaded) paint();
              else { loaded = true; cancelAnimationFrame(frame); frame = 0; show(graph, true); }
            } else if (event === 'patch') {
              const d = data as Patch;
              if (!graph || d.base !== revision) throw Error('revision gap');
              graph = { ...graph, project: d.project, nodes: apply(graph.nodes, d.nodes, x => x.id),
                timepoints: apply(graph.timepoints, d.timepoints, x => x.id).sort((a, b) => a.index - b.index), edges: apply(graph.edges, d.edges, edgeKey) };
              revision = d.revision;
              paint();
            }
          }, cur.signal);
        } catch {
          if (stop.signal.aborted) return;
          // No snapshot ever loaded: the calm empty state, not an alert. The retry below keeps going quietly.
          setPhase(graph ? 'reconnecting' : 'empty');
        } finally {
          stop.signal.removeEventListener('abort', onStop);
        }
        await new Promise(r => setTimeout(r, wait));
        wait = Math.min(wait * 2, 30000);
      }
    };
    void run();
    return () => { stop.abort(); cancelAnimationFrame(frame); graphLoaded.current = false; navRef.current = null; if (box.current) box.current.replaceChildren(); };
  }, [token, project, Navigator]);

  // Drag a picture onto a node: the node under the pointer is ringed (the navigator's hover) and named; anywhere else drops nothing.
  const fileDrag = (e: DragEvent) => Array.from(e.dataTransfer.types).includes('Files');
  // The node under the pointer, ringed as the navigator rings a hovered node, when it can take a picture; null elsewhere.
  const targetAt = (e: DragEvent) => {
    const nav = navRef.current;
    const hit = nav ? nav.nodeAt(e.clientX, e.clientY) : null;
    const target = dropTargetOf(hit);
    if (nav) nav.hover = target ? hit : null;
    return target;
  };
  const unring = () => { if (navRef.current) navRef.current.hover = null; };
  const busyDrop = drop?.phase === 'saving';
  const onDragOver = (e: DragEvent) => {
    if (!fileDrag(e) || !onDropPicture) return;
    e.preventDefault();
    const target = busyDrop ? null : targetAt(e);
    e.dataTransfer.dropEffect = target ? 'copy' : 'none';
    if (busyDrop) return;
    clearTimeout(dropTimer.current);
    setDrop(d => d?.phase === 'over' && d.target?.id === target?.id ? d : { phase: 'over', target });
  };
  const onDragLeave = (e: DragEvent) => {
    if (!fileDrag(e) || (e.relatedTarget instanceof Node && e.currentTarget.contains(e.relatedTarget))) return;
    setDrop(d => (d?.phase === 'over' ? null : d));
    unring();
  };
  const onDrop = (e: DragEvent) => {
    if (!fileDrag(e) || !onDropPicture) return;
    e.preventDefault();
    const target = busyDrop ? null : targetAt(e);
    unring();
    if (busyDrop) return;
    if (!target) { setDrop(null); return; }
    const picked = pickPicture(Array.from(e.dataTransfer.files));
    const settle = (next: PictureDrop) => { setDrop(next); clearTimeout(dropTimer.current); dropTimer.current = window.setTimeout(() => setDrop(null), next.phase === 'saved' ? 4000 : 8000); };
    if ('error' in picked) { settle({ phase: 'failed', text: picked.error }); return; }
    setDrop({ phase: 'saving', target });
    onDropPicture(picked.file, target).then(() => settle({ phase: 'saved', target }), error => settle({ phase: 'failed', text: dropFailure(target.name, error) }));
  };
  return (
    <div className="st-graph" onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
      <div ref={box} className="st-graph-root" />
      {drop?.phase === 'over' ? (
        <div className={'st-node-drop' + (drop.target ? ' st-node-drop-on' : '')} data-testid="node-drop">
          <span>{drop.target ? `Drop to set ${drop.target.name}’s picture` : 'Drop on a character, place or prop'}</span>
        </div>
      ) : null}
      {drop && drop.phase !== 'over' ? (
        <p className={'st-node-drop-status st-node-drop-' + drop.phase} role={drop.phase === 'failed' ? 'alert' : 'status'} data-testid="node-drop-status">
          {drop.phase === 'saving' ? <><span className="st-spin" aria-hidden="true" />Saving on {drop.target.name}…</>
            : drop.phase === 'saved' ? <>Saved on {drop.target.name}</> : drop.text}
        </p>
      ) : null}
      {beat ? <BeatCard key={beat.id + ':' + beat.seconds} beat={beat} onSave={onPatchDuration} onPrevis={onPrevisBeat} onClose={() => setBeat(null)} /> : null}
      {phase === 'loading' ? (
        <div className="st-fill st-graph-overlay"><div role="status"><p className="st-wait"><span className="st-spin" aria-hidden="true" />Loading graph…</p>{slow ? <p className="st-wait-slow">Still loading…</p> : null}</div></div>
      ) : phase === 'reconnecting' ? <p className="st-graph-status" role="status">Reconnecting…</p> : null}
      {phase === 'empty' || (phase === 'live' && nodes === 0) ? (
        <div className="st-fill st-graph-overlay" data-testid="graph-empty">
          <div className="st-empty">
            <strong>No story</strong>
            {onAddSource ? <button type="button" className="splash-button" onClick={onAddSource}>Add source</button> : null}
          </div>
        </div>
      ) : null}
    </div>
  );
}

/** The selected time point over the graph: its name, its length (Enter or leaving the box saves it) and Previs. */
function BeatCard({ beat, onSave, onPrevis, onClose }: { beat: { id: string; label: string; seconds: number | null }; onSave?: (tpId: string, seconds: number) => Promise<void>; onPrevis?: (tpId: string) => void; onClose: () => void }) {
  const [value, setValue] = useState(beat.seconds === null ? '' : String(beat.seconds));
  const [state, setState] = useState<'idle' | 'saving' | 'saved' | 'failed'>('idle');
  const save = async (raw: string) => {
    const n = Number(raw);
    if (!onSave || !Number.isFinite(n) || n <= 0 || n > 600 || n === beat.seconds) { if (!(Number.isFinite(n) && n > 0)) setValue(beat.seconds === null ? '' : String(beat.seconds)); return; }
    setState('saving');
    try { await onSave(beat.id, n); setState('saved'); } catch { setState('failed'); setValue(beat.seconds === null ? '' : String(beat.seconds)); }
  };
  return (
    <div className="mw-graph-beat" role="group" aria-label={'Time point ' + beat.label} data-testid="graph-beat-card">
      <div className="mw-row mw-row-between">
        <strong title={beat.label}>{beat.label}</strong>
        <button type="button" className="mw-link" aria-label="Close" onClick={onClose}>×</button>
      </div>
      <div className="mw-row">
        <label className={'mw-dur' + (state === 'failed' ? ' is-bad' : '')}>
          <span>Length</span>
          <input type="number" min={0.5} max={600} step={0.5} value={value} disabled={!onSave || state === 'saving'} aria-label={'Length of ' + beat.label + ' in seconds'}
            data-testid="graph-beat-duration" onChange={e => { setValue(e.target.value); setState('idle'); }} onBlur={e => void save(e.currentTarget.value)}
            onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); (e.currentTarget as HTMLInputElement).blur(); } }} />
          <span>s</span>
        </label>
        {state === 'saved' ? <span className="mw-ok">Saved</span> : state === 'failed' ? <span className="splash-error">Not saved</span> : null}
        {onPrevis ? <button type="button" className="mw-link" onClick={() => onPrevis(beat.id)}>Previs this beat</button> : null}
      </div>
    </div>
  );
}

/**
 * The person's approval for a graph build the Morpheus agent asked for: nothing spends until Approve. After Approve the card
 * follows the build to its end (starting, building, then ready or didn't finish), so there is no silent gap.
 */
// The phases (build-ticker.ts buildPhaseOf): 'partial' is a stage-1-only run that ended normally, not a failure and not red.
const DIDNT_FINISH = "This didn't finish.";
const runUrl = (run: string) => '/studio-api/pregraph/' + encodeURIComponent(run);
/** The phase a card starts in, from the status stored with its message (a running build starts in building). */
const startPhase = (status: string): BuildPhase => (status === 'running' ? 'building' : buildPhaseOf(status, []) ?? 'waiting');
type RunSnapshot = { status: string; events: unknown[]; seen?: SeenKey[] };
// The run's keys as the server sends them; a run view without them (an older server) leaves the ticker to the events.
const seenOfView = (v: unknown): SeenKey[] | undefined => Array.isArray(v)
  ? v.filter((k): k is SeenKey => !!k && typeof k === 'object' && typeof (k as SeenKey).key === 'string' && typeof (k as SeenKey).first === 'number' && typeof (k as SeenKey).last === 'number')
  : undefined;
const snapshotOf = (v: { status?: unknown; events?: unknown; seen?: unknown }): RunSnapshot => ({ status: typeof v.status === 'string' ? v.status : '', events: Array.isArray(v.events) ? v.events : [], seen: seenOfView(v.seen) });

// A build notice for the chat: the Approve press ('started'), then each ticker step that turns green. The room sends it as a hidden turn.
type Notice = { run: string; step: 'started' | NoticeStep | 'open' };
// This page load: a project opened here asks the chat once for its rundown (where we left off, what is still needed).
const PAGE_ID = Math.random().toString(36).slice(2, 10);

// offer: a cut-off build the chat offered to continue (build_graph resume: true); its press is the same approve call, labelled Continue building.
function ApproveRun({ token, run, project, status, offer, catchUp, onOpen, onNotice }: { token: string; run: string; project: string; status: string; offer: boolean; catchUp: boolean; onOpen: (id: string) => void; onNotice: (n: Notice) => void; }) {
  const [phase, setPhase] = useState<BuildPhase>(() => startPhase(status));
  // The run the card follows: the one the build started with, or the run a Try again resumed (it replaces this one).
  const [runId, setRunId] = useState(run);
  // The last read of the run: its status and events drive the ticker (rebuilt from the same events after a reload).
  const [snap, setSnap] = useState<RunSnapshot>({ status, events: [] });
  // Polling starts once the approve call has answered (or at once for a build that is already running).
  const [polling, setPolling] = useState(() => startPhase(status) === 'building');
  const [declining, setDeclining] = useState(false);
  // The project the build actually runs in, when it is not the one open here (the safety net for a build started elsewhere).
  const [elsewhere, setElsewhere] = useState<string | null>(null);

  // The stored status is the one from the build_graph result, so a card reloaded before its approval may be stale: read the run once.
  // A held build is read for its press; a stopped one is read for the steps it reached (its seen keys), so the ticker shows them.
  useEffect(() => {
    if (status !== 'awaiting_approval' && !FAILED_STATUSES.includes(status)) return;
    let alive = true;
    fetch(runUrl(runId), { headers: { Authorization: 'Bearer ' + token } })
      .then((r): Promise<{ status?: unknown; events?: unknown } | null> => (r.ok ? r.json() : Promise.resolve(null)))
      .then(v => {
        if (!alive || !v) return;
        const read = snapshotOf(v);
        setSnap(read);
        const next = read.status === 'running' ? 'building' : buildPhaseOf(read.status, read.events);
        if (next === 'building') { setPhase('building'); setPolling(true); } else if (next) setPhase(next);
      })
      .catch(() => undefined);
    return () => { alive = false; };
  }, []);

  // The chat's latest run, read once on the page's first load: the start and the steps already green are announced, because the
  // page may have been closed while they turned green (N52). A run with no event in the last 30 minutes is left alone. The room
  // dedupes per page, and the server skips a notice it already stored, so a repeat is harmless.
  useEffect(() => {
    if (!catchUp) return;
    let alive = true;
    fetch(runUrl(runId), { headers: { Authorization: 'Bearer ' + token } })
      .then((r): Promise<unknown> => (r.ok ? r.json() : Promise.resolve(null)))
      .then(v => {
        if (!alive || !v || typeof v !== 'object') return;
        const read = snapshotOf(v as { status?: unknown; events?: unknown; seen?: unknown });
        const ticker = tickerOf(read.events, read.status, read.seen);
        for (const step of catchUpSteps({ run: runId, ticker, events: read.events, now: Date.now() })) onNotice({ run: runId, step });
      })
      .catch(() => undefined);
    return () => { alive = false; };
  }, []);

  // Follows the run: every 2 s while it starts (its first event hands off to building), every 5 s while it builds, until it ends.
  useEffect(() => {
    if (!polling || (phase !== 'starting' && phase !== 'building')) return;
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const delay = phase === 'starting' ? 2000 : 5000;
    const tick = () => {
      fetch(runUrl(runId), { headers: { Authorization: 'Bearer ' + token } })
        .then(async (r): Promise<BuildPhase | null> => {
          if (r.status === 404) return 'failed';
          if (!r.ok) return null;
          const read = snapshotOf(await r.json().catch(() => ({})) as { status?: unknown; events?: unknown });
          setSnap(read);
          return buildPhaseOf(read.status, read.events);
        })
        .then(next => {
          if (!alive) return;
          if (next === 'building') setPhase('building');
          else if (next) { setPhase(next); return; }
          timer = setTimeout(tick, delay);
        })
        .catch(() => { if (alive) timer = setTimeout(tick, delay); });
    };
    tick();
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, [polling, phase, runId, token]);

  // Try again resumes this project's build from its saved stage: one call, no approval and no chat round trip. The run it
  // answers with (or the live run of this project, on a 409) is the one the card follows; the ticker starts from its seeded keys.
  const resume = () => {
    const call = resumeCall({ run: runId, project, status: snap.status });
    setPhase('starting');
    fetch(call.url, { method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' }, body: call.body ? JSON.stringify(call.body) : undefined })
      .then(async r => {
        const b = await r.json().catch(() => ({})) as { id?: unknown };
        if (typeof b.id !== 'string' || (!r.ok && r.status !== 409)) throw Error('resume');
        return b.id;
      })
      .then(id => {
        // A resumed run is a new run: its seeded steps are already green, so the notice baseline is taken from its first read.
        // The steps the run reached are kept on the card until its first read, so the ticker does not blank out.
        lastTicker.current = null;
        setRunId(id);
        onNotice({ run: id, step: 'started' });
        setSnap(s => ({ status: 'running', events: [], seen: s.seen }));
        setPolling(true);
      })
      // A failed resume keeps the run's last read (its steps and status), so the card reads its stopped line and Try again.
      .catch(() => setPhase('failed'));
  };
  const approve = () => {
    // The buttons leave in this same render, before the call answers.
    setPhase('starting');
    fetch(runUrl(runId) + '/approve', { method: 'POST', headers: { Authorization: 'Bearer ' + token } })
      .then(async r => {
        const b = await r.json().catch(() => ({})) as { project?: unknown };
        if (!r.ok) throw Error('approve');
        if (typeof b.project === 'string' && b.project !== project) setElsewhere(b.project);
        // The press starts a run with no green step: its first read is compared with that, so a step green by the first poll is announced.
        lastTicker.current = BEFORE_RUN;
        setPolling(true);
        onNotice({ run: runId, step: 'started' });
      })
      .catch(() => setPhase('failed'));
  };
  const decline = () => {
    setDeclining(true);
    fetch(runUrl(runId), { method: 'DELETE', headers: { Authorization: 'Bearer ' + token } })
      .then(r => { if (!r.ok) throw Error('decline'); setPhase('declined'); })
      .catch(() => setPhase('failed'))
      .finally(() => setDeclining(false));
  };

  // The ticker replaces the Starting spinner once the run's first event lands; it stays on the card, updated in place.
  const ticker = tickerOf(snap.events, snap.status, snap.seen);
  // Each step that turns green is announced once. The baseline is the first ticker that has events, so steps already green
  // when the card reads a live run (a reopened chat) are not news; the room dedupes what it sends.
  const lastTicker = useRef<Ticker | null>(null);
  const stepStates = ticker.steps.map(s => s.state).join();
  useEffect(() => {
    if (!lastTicker.current) { if (ticker.started) lastTicker.current = ticker; return; }
    for (const step of newlyDone(lastTicker.current, ticker)) onNotice({ run: runId, step });
    lastTicker.current = ticker;
  }, [stepStates]);
  const starting = phase === 'starting' || (phase === 'building' && !ticker.started);
  const showTicker = ticker.started && (phase === 'building' || phase === 'done' || phase === 'partial' || phase === 'failed');
  const stopped = ticker.steps.some(s => s.state === 'failed');
  const badge = phase === 'waiting' ? <StateBadge tone="amber" label="Needs your approval" />
    : phase === 'starting' ? <StateBadge tone="cyan" label="Starting" />
    : phase === 'building' ? <StateBadge tone="mint" label="Building" />
    : phase === 'done' ? <StateBadge tone="mint" label="Ready" />
    : phase === 'partial' ? <StateBadge tone="mint" label="First part done" />
    : phase === 'declined' ? <StateBadge tone="muted" label="Not approved" />
    : <StateBadge tone="red" label="Didn't finish" />;
  const line = starting ? 'Starting'
    : phase === 'building' ? 'Building graph'
    : phase === 'done' ? 'Graph ready'
    : phase === 'partial' ? 'First part complete'
    : phase === 'declined' ? 'Not approved'
    : phase === 'failed' ? (stopped ? 'Stopped' : DIDNT_FINISH) : '';
  const lineClass = [starting ? 'st-approve-wait' : '', phase === 'done' || phase === 'partial' || phase === 'building' || phase === 'declined' ? 'st-approve-done' : phase === 'failed' ? 'splash-error' : ''].filter(Boolean).join(' ');
  return (
    <div className="st-approve" role="group" aria-label="Build the graph" data-testid="build-card">
      <div className="st-card-head"><strong>Build graph</strong>{badge}</div>
      {phase === 'waiting' ? <>
        <p>{offer ? 'Continue graph build' : 'Build story graph'}</p>
        <div className="cc-actions">
          <button type="button" className="cc-btn-quiet" disabled={declining} onClick={decline}>Not yet</button>
          <button type="button" className="splash-button" onClick={approve} data-testid="approve-build">{offer ? 'Continue' : 'Approve'}</button>
        </div>
      </> : <>
        {showTicker ? <ol className="st-ticker" aria-label="Build steps" data-testid="build-ticker">
          {ticker.steps.map(s => <li key={s.label} data-state={s.state} aria-current={s.state === 'active' ? 'step' : undefined}>
            <span className="st-tick-mark" aria-hidden="true">{s.state === 'done' ? '✓' : s.state === 'failed' ? '!' : null}</span>{s.label}
          </li>)}
        </ol> : null}
        <p role="status" className={lineClass} data-testid="build-card-state">{starting ? <span className="st-spin" aria-hidden="true" /> : null}{line}</p>
        {phase === 'failed' ? <div className="cc-actions"><button type="button" className="cc-btn-quiet" onClick={resume} data-testid="build-retry">Try again</button></div> : null}
      </>}
      {elsewhere ? <div className="cc-actions"><button type="button" className="cc-btn-quiet" onClick={() => onOpen(elsewhere)}>Open it</button></div> : null}
    </div>
  );
}

type TabItem<T extends string> = { id: T; label: string; title?: string; soon?: boolean };
/** An accessible tab row: roving tabIndex, Arrow/Home/End move focus and selection. */
function Tabs<T extends string>({ items, value, onChange, prefix, label, className, controls }: { items: TabItem<T>[]; value: T; onChange: (id: T) => void; prefix: string; label: string; className: string; controls: (id: T) => string }) {
  const row = useRef<HTMLDivElement>(null);
  const key = (e: ReactKeyboardEvent) => {
    const i = items.findIndex(x => x.id === value);
    const next = e.key === 'ArrowRight' ? (i + 1) % items.length : e.key === 'ArrowLeft' ? (i - 1 + items.length) % items.length : e.key === 'Home' ? 0 : e.key === 'End' ? items.length - 1 : -1;
    if (next < 0) return;
    e.preventDefault();
    onChange(items[next].id);
    row.current?.querySelectorAll<HTMLButtonElement>('[role=tab]')[next]?.focus();
  };
  return (
    <div ref={row} className={className} role="tablist" aria-label={label} onKeyDown={key}>
      {items.map(t => (
        <button key={t.id} type="button" role="tab" id={prefix + t.id} aria-selected={value === t.id} aria-controls={controls(t.id)} tabIndex={value === t.id ? 0 : -1} title={t.title} onClick={() => onChange(t.id)}>{t.label}{t.soon ? <span className="st-soon">Soon</span> : null}</button>
      ))}
    </div>
  );
}
const MOBILE_TABS: TabItem<'chat' | 'panel'>[] = [{ id: 'chat', label: 'Chat' }, { id: 'panel', label: 'Project', title: 'The project’s views' }];
function useMobile() {
  const q = '(max-width: 760px)';
  const [m, setM] = useState(() => typeof window !== 'undefined' && window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const on = () => setM(mq.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  return m;
}

/** Last known project names, so a failed or slow name fetch never falls back to an id. */
const knownNames = new Map<string, string>();

/** One project: the operator chat beside the Graph Navigator, the Video Editor and the Comic output. */
export function StudioRoom({ token, project, onOpen }: { token: string; project: string; onOpen: (id: string) => void }) {
  const [mview, setMview] = useState<'chat' | 'panel'>('chat');
  const mobile = useMobile();
  const [seen, setSeen] = useState({ video: false, comic: false });
  // Inside the Output tab: the cut (the video editor or the comic) or the shot console. Delivery is its own destination.
  const [outputView, setOutputView] = useState<'cut' | 'shots'>('cut');
  const [vaultOpen, setVaultOpen] = useState(false);
  const refreshAsset = useCallback((assetId: string) => refreshAssetUrl(token, project, assetId).then((r) => r.url), [token, project]);
  const [locationState, dispatchLocation] = useReducer(
    projectLocationReducer,
    project,
    (proj) => {
      const initialHash = typeof window !== 'undefined' ? window.location.hash : '';
      const resolved = resolveProjectLocation(initialHash);
      if (resolved.ok && resolved.kind === 'project' && resolved.location.projectId === proj) {
        return createInitialProjectLocationState(proj, resolved.location);
      }
      return createInitialProjectLocationState(proj);
    },
  );
  const locationGuard = useRef(createLocationRequestGuard());
  const [roomWorkspaces, setRoomWorkspaces] = useState<OutputWorkspace[]>([]);
  const [v2Overview, setV2Overview] = useState<V2ProjectOverview | null>(null);
  const [v2Scorecard, setV2Scorecard] = useState<V2DeliveryScorecard | null>(null);
  const [v2Busy, setV2Busy] = useState<string | null>(null);

  const refreshV2 = async () => {
    try {
      const ov = await fetchV2Overview(token, project);
      setV2Overview(ov);
    } catch {
      // ignore if offline
    }
    try {
      const deliv = await fetchDeliveryScorecard(token, project);
      setV2Scorecard(deliv);
    } catch {
      // ignore if offline
    }
  };

  useEffect(() => {
    let live = true;
    fetchV2Overview(token, project)
      .then((ov) => { if (live) setV2Overview(ov); })
      .catch(() => undefined);
    fetchDeliveryScorecard(token, project)
      .then((deliv) => { if (live) setV2Scorecard(deliv); })
      .catch(() => undefined);
    return () => { live = false; };
  }, [token, project]);

  const withV2Busy = async (key: string, fn: () => Promise<unknown>) => {
    setV2Busy(key);
    try {
      await fn();
      await refreshV2();
    } finally {
      setV2Busy(null);
    }
  };

  const [messages, setMessages] = useState<Message[]>([]);
  const [conversations, setConversations] = useState<StudioConversation[]>([]);
  const [conversationId, setConversationId] = useState(() => locationState.location.conversationId ?? '');
  // Decoupled from conversationId (N07): outputWorkspaceId lives in the controlled ProjectLocation reducer.
  const activeWorkspaceId = locationState.location.outputWorkspaceId;

  useEffect(() => {
    locationGuard.current.syncLocation(locationState.location);
    if (typeof window === 'undefined') return;
    const nextHash = serializeProjectLocation(locationState.location);
    if (window.location.hash !== nextHash && window.location.hash.startsWith('#/studio/')) {
      const previous = resolveProjectLocation(window.location.hash);
      const url = window.location.pathname + window.location.search + nextHash;
      if (previous.ok && previous.kind === 'project' && previous.location.projectId === project &&
          previous.location.destination !== locationState.location.destination) {
        window.history.pushState(null, '', url);
      } else {
        window.history.replaceState(null, '', url);
      }
    }
  }, [locationState.location, project]);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onHashChange = () => {
      const resolved = resolveProjectLocation(window.location.hash);
      if (resolved.ok && resolved.kind === 'project' && resolved.location.projectId === project) {
        dispatchLocation({ type: 'HYDRATE_LOCATION', location: resolved.location });
      }
    };
    window.addEventListener('hashchange', onHashChange);
    return () => window.removeEventListener('hashchange', onHashChange);
  }, [project]);

  useEffect(() => {
    const ticket = locationGuard.current.begin('output:list', { projectId: project });
    listWorkspaces(token, project, ticket.signal)
      .then((list) => {
        if (!ticket.isCurrent()) return;
        setRoomWorkspaces(list);
      })
      .catch(() => {
        if (ticket.isCurrent()) setRoomWorkspaces([]);
      });
    return () => ticket.abort();
  }, [token, project]);

  // What the panel body draws: the graph, the cut (video editor or comic), or a view's content (WorkspaceOverview).
  const destination = locationState.location.destination;
  const cutIsComic = roomWorkspaces.find((w) => w.id === activeWorkspaceId)?.output === 'comic'
    || /comic/i.test(v2Overview?.outputs.find((o) => o.id === activeWorkspaceId)?.output ?? '');
  // Story shows the graph under its graph lenses (Focused, Detailed, Narrative); List and Timeline are page views.
  const lens = locationState.location.lens;
  const graphLens = !lens || lens === 'focused' || lens === 'detailed' || lens === 'narrative';
  const tab: 'graph' | 'video' | 'comic' | null = destination === 'story' && graphLens ? 'graph'
    : destination === 'production' && outputView === 'cut' ? (cutIsComic ? 'comic' : 'video') : null;
  const showing = (id: 'graph' | 'video' | 'comic') => tab === id && !(mobile && mview === 'chat');
  // Opening Output with no output chosen picks the first one, so the tab never opens on an empty picker.
  const firstOutputId = v2Overview?.outputs?.[0]?.id ?? roomWorkspaces[0]?.id ?? null;
  useEffect(() => {
    if ((destination === 'production' || destination === 'delivery') && !activeWorkspaceId && firstOutputId) {
      dispatchLocation({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: firstOutputId });
    }
  }, [destination, activeWorkspaceId, firstOutputId]);
  const graphShown = showing('graph');
  useEffect(() => { if (showing('video') && !seen.video) setSeen(x => ({ ...x, video: true })); if (showing('comic') && !seen.comic) setSeen(x => ({ ...x, comic: true })); });
  // The graph stays mounted while hidden; nudge it to re-measure when it is shown again.
  useEffect(() => {
    if (!graphShown) return;
    const f = requestAnimationFrame(() => window.dispatchEvent(new Event('resize')));
    return () => cancelAnimationFrame(f);
  }, [graphShown]);
  const conversationIdRef = useRef('');
  const conversationScope = useRef<{ project: string; conversationId: string; generation: number } | null>(null);
  const conversationMetadataRequest = useRef(0);
  const [conversationsLoading, setConversationsLoading] = useState(true);
  const [creatingConversation, setCreatingConversation] = useState(false);
  const [conversationsAvailable, setConversationsAvailable] = useState(true);
  const [legacyFallback, setLegacyFallback] = useState(false);
  const [createOpen, setCreateOpen] = useState(false);
  const [newOutput, setNewOutput] = useState('');
  const [newAspectRatio, setNewAspectRatio] = useState('');
  const [newRuntimeSeconds, setNewRuntimeSeconds] = useState('');
  // The run of the chat's latest build card, set on the page's first load (its card catches up on the steps it missed, N52).
  const [catchUp, setCatchUp] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);
  const [attached, setAttached] = useState<Attached | null>(null);
  const [files, setFiles] = useState<Pending[]>([]);
  const fileSeq = useRef(0);
  const uploads = useRef(new Map<string, AbortController>());
  const [dragging, setDragging] = useState(false);
  const dragDepth = useRef(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [failed, setFailed] = useState<{ text: string; source: Attached | null; files: ChatFile[] } | null>(null);
  const [name, setName] = useState(() => knownNames.get(project) ?? '');
  const [loading, setLoading] = useState(true);
  const scroller = useRef<HTMLDivElement>(null);
  const chatBox = useRef<HTMLElement>(null);
  const form = useRef<HTMLFormElement>(null);
  const stick = useRef(true);
  const [scrolled, setScrolled] = useState(false);
  const [aboveEnd, setAboveEnd] = useState(false);
  const turn = useRef<AbortController | null>(null);
  // The busy flag as the callbacks see it right away (state updates land on the next render). A reconcile never touches an open reply.
  const busyNow = useRef(false);
  const setTurnBusy = (on: boolean) => { busyNow.current = on; setBusy(on); };
  // The person's next message, held while a reply runs; sent once when it ends. The ref is taken before sending, so it goes once.
  // reject: a Not this answer on a picture card (its sketches), sent with the message so the card is stamped with it.
  type Held = { text: string; source: Attached | null; files: ChatFile[]; reject?: { explore_ids: string[]; paid?: boolean } | null };
  const [queued, setQueuedState] = useState<Held | null>(null);
  const queuedNow = useRef<Held | null>(null);
  const setQueued = (q: Held | null) => { queuedNow.current = q; setQueuedState(q); };
  // Bumped on each project switch, so a late server read never lands in another project's chat.
  const epoch = useRef(0);
  // Build notices wait here while a person turn runs; one is sent at a time. Each run and step is queued once per page.
  const [notices, setNotices] = useState<(Notice & { project: string; conversationId: string })[]>([]);
  const noticed = useRef(new Set<string>());
  const queueNotice = (n: Notice, forConversation = conversationIdRef.current) => {
    if (!forConversation) return;
    const key = forConversation + ':' + n.run + ':' + n.step;
    if (noticed.current.has(key)) return;
    noticed.current.add(key);
    setNotices(q => [...q, { ...n, project, conversationId: forConversation }]);
  };
  const toEnd = () => { const s = scroller.current; if (s) s.scrollTop = s.scrollHeight; };
  // Follow new messages only while the reader is near the bottom; a new project or a finished load opens at the newest.
  useEffect(() => { if (stick.current) toEnd(); }, [messages, loading]);
  useEffect(() => {
    if (loading) return;
    stick.current = true; toEnd();
    const ts = [60, 250, 700].map(ms => setTimeout(() => { if (stick.current) toEnd(); }, ms));
    return () => ts.forEach(clearTimeout);
  }, [loading, project]);
  // Keep the last reply clear of the composer on a phone: expose the composer's height to the scroller's padding.
  useEffect(() => {
    const f = form.current, c = chatBox.current;
    if (!f || !c || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(() => c.style.setProperty('--st-composer-h', f.offsetHeight + 'px'));
    ro.observe(f);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    let live = true;
    epoch.current++;
    conversationMetadataRequest.current++;
    conversationIdRef.current = '';
    beginConversationScope(conversationScope, project, '');
    stick.current = true; setName(knownNames.get(project) ?? ''); setMessages([]); setConversations([]); setConversationId(''); setConversationsLoading(true); setConversationsAvailable(true); setLegacyFallback(false); setCatchUp(null); setError(''); setFailed(null); setTurnBusy(false); setLoading(true);
    setNotices([]); setDraft(''); setAttached(null); setQueued(null); setCreateOpen(false);
    uploads.current.forEach(c => c.abort()); uploads.current.clear(); setFiles([]);
    studio<StudioProject>(token, '/projects/' + encodeURIComponent(project))
      .then(p => { if (p.name) knownNames.set(project, p.name); if (live) setName(p.name || knownNames.get(project) || 'Untitled project'); })
      .catch(() => { if (live) setName(knownNames.get(project) || 'Untitled project'); });
    const listRequest = conversationMetadataRequest.current;
    studio<{ conversations?: StudioConversation[]; default_conversation_id?: string; available?: boolean }>(token, '/conversations?project=' + encodeURIComponent(project))
      .then(r => {
        if (!live || listRequest !== conversationMetadataRequest.current) return;
        const list = (Array.isArray(r.conversations) ? r.conversations : []).filter(c => c && typeof c.id === 'string' && typeof c.title === 'string'
          && (c.workspace_id === null || typeof c.workspace_id === 'string')
          && (c.output == null || typeof c.output === 'string') && (c.aspect_ratio == null || typeof c.aspect_ratio === 'string'));
        setConversationsAvailable(r.available !== false);
        const selected = list.find(c => c.id === r.default_conversation_id) ?? list[0];
        setConversations(list);
        if (!selected) { setError('Conversations are unavailable for this project.'); setConversationsLoading(false); setLoading(false); return; }
        conversationIdRef.current = selected.id;
        beginConversationScope(conversationScope, project, selected.id);
        setConversationId(selected.id);
        dispatchLocation({ type: 'SELECT_CONVERSATION', conversationId: selected.id });
        setConversationsLoading(false);
      })
      .catch(async error => {
        if (!live) return;
        if (!isUnsupportedConversationsEndpoint(error)) {
          setError(error instanceof Error ? error.message : 'The conversations could not be loaded.');
          setConversationsLoading(false); setLoading(false);
          return;
        }
        try {
          const legacy = await studio<{ messages?: ChatMessage[] }>(token, '/chat?project=' + encodeURIComponent(project));
          if (!live) return;
          setLegacyFallback(true); setConversationsAvailable(false); setConversations([]);
          conversationIdRef.current = 'legacy';
          beginConversationScope(conversationScope, project, 'legacy');
          setConversationId('legacy');
          const list = (legacy.messages ?? []).map(m => ({ ...m, tools: m.tools ?? [] }));
          setMessages(list);
          queueNotice({ run: ('open-' + PAGE_ID + '-' + project).replace(/[^\w-]/g, '').slice(0, 80), step: 'open' }, 'legacy');
          setCatchUp([...list].reverse().flatMap(m => [...m.tools].reverse()).map(buildCardOf).find(c => c)?.run ?? null);
        } catch (legacyError) {
          if (live) setError(legacyError instanceof Error ? legacyError.message : 'The earlier conversation could not be loaded.');
        } finally {
          if (live) { setConversationsLoading(false); setLoading(false); }
        }
      });
    return () => { live = false; turn.current?.abort(); turn.current = null; uploads.current.forEach(c => c.abort()); uploads.current.clear(); };
  }, [token, project]);
  useEffect(() => {
    if (!conversationId || conversationIdRef.current !== conversationId) return;
    let live = true;
    const generation = beginConversationScope(conversationScope, project, conversationId);
    const requestEpoch = ++epoch.current;
    stick.current = true; setMessages([]); setCatchUp(null); setError(''); setFailed(null); setTurnBusy(false); setLoading(true);
    uploads.current.forEach(c => c.abort()); uploads.current.clear(); setFiles([]);
    studio<{ messages?: ChatMessage[] }>(token, conversationUrl('/chat', project, conversationId))
      .then(r => {
        if (!live || !isCurrentConversationScope(conversationScope, project, conversationId, generation) || requestEpoch !== epoch.current) return;
        const list = (r.messages ?? []).map(m => ({ ...m, tools: m.tools ?? [] }));
        setMessages(list);
        queueNotice({ run: ('open-' + PAGE_ID + '-' + project + '-' + conversationId).replace(/[^\w-]/g, '').slice(0, 80), step: 'open' }, conversationId);
        setCatchUp([...list].reverse().flatMap(m => [...m.tools].reverse()).map(buildCardOf).find(c => c)?.run ?? null);
      })
      .catch(() => { if (live && requestEpoch === epoch.current) setError('The earlier conversation could not be loaded.'); })
      .finally(() => { if (live && requestEpoch === epoch.current) setLoading(false); });
    return () => { live = false; turn.current?.abort(); turn.current = null; };
  }, [token, project, conversationId]);
  const refreshConversationMetadata = (expectedProject: string, expectedConversation: string, generation: number) => {
    const request = ++conversationMetadataRequest.current;
    return studio<{ conversations?: StudioConversation[]; available?: boolean }>(token, '/conversations?project=' + encodeURIComponent(expectedProject))
      .then(r => {
        if (request !== conversationMetadataRequest.current || !isCurrentConversationScope(conversationScope, expectedProject, expectedConversation, generation)) return;
        const list = (Array.isArray(r.conversations) ? r.conversations : []).filter(c => c && typeof c.id === 'string' && typeof c.title === 'string'
          && (c.workspace_id === null || typeof c.workspace_id === 'string')
          && (c.output == null || typeof c.output === 'string') && (c.aspect_ratio == null || typeof c.aspect_ratio === 'string'));
        setConversations(list);
        setConversationsAvailable(r.available !== false);
      })
      .catch(() => undefined);
  };
  // Record that this project was just opened (for "Recently opened"); silent on failure.
  useEffect(() => {
    studio<{ opened_at?: string }>(token, '/projects/' + encodeURIComponent(project) + '/opened', { method: 'POST' }).catch(() => undefined);
  }, [token, project]);

  // Picture cards (ExploreCard): Approve saves the picture through the Studio at once, with no chat turn; Not this sends the person's
  // change to the chat with the card's stamp (held like any message while a reply runs). The stamps the chat holds survive a reload.
  const [stamps, setStamps] = useState<Record<string, CardDecision>>({});
  const decisions = useMemo(() => {
    const out: Record<string, CardDecision> = { ...stamps };
    for (const m of messages) if (m.decision) out[m.decision.card] = m.decision.decision;
    return out;
  }, [messages, stamps]);
  const approveCard = async (shown: ExploreImage[]) => {
    const ids = shown.map(x => x.id);
    await studio(token, '/cards/approve', { method: 'POST', body: JSON.stringify({ project, conversation_id: conversationIdRef.current, explore_ids: ids }) });
    setStamps(s => ({ ...s, [ids.join(',')]: 'approve' }));
    reconcileNow.current();
  };
  // A picture dropped on a character, place or prop in the graph: uploaded like any chat file, then made that node's identity picture
  // through the Studio at once, with no chat turn (studio/node-picture.mjs). The conversation records it, so the chat shows it.
  const dropPicture = async (file: File, target: DropTarget) => {
    const a = await studio<ChatFile>(token, '/attachments?project=' + encodeURIComponent(project) + '&conversation_id=' + encodeURIComponent(conversationIdRef.current) + '&name=' + encodeURIComponent(file.name),
      { method: 'POST', body: file, headers: { 'Content-Type': file.type } });
    await studio(token, '/nodes/picture', { method: 'POST', body: JSON.stringify({ project, conversation_id: conversationIdRef.current, node: target.id, attachment_id: a.id }) });
    reconcileNow.current();
  };
  // The pencil beside a node's name in the graph's details panel: the new name is written at once, with no chat turn
  // (studio/node-rename.mjs). The conversation records it, so the chat's next turn uses the new name.
  const renameNode = async (node: string, name: string) => {
    await studio(token, '/nodes/rename', { method: 'POST', body: JSON.stringify({ project, conversation_id: conversationIdRef.current, node, name }) });
    reconcileNow.current();
  };
  // A character dragged onto another in the graph, then confirmed: the two are marked as one person at once, with no chat turn
  // (studio/node-merge.mjs). Unlinking a name in the details panel makes it its own person again. The conversation records both.
  const mergeNodes = async (node: string, into: string) => {
    await studio(token, '/nodes/merge', { method: 'POST', body: JSON.stringify({ project, conversation_id: conversationIdRef.current, node, into }) });
    reconcileNow.current();
  };
  const unmergeNode = async (node: string) => {
    await studio(token, '/nodes/unmerge', { method: 'POST', body: JSON.stringify({ project, conversation_id: conversationIdRef.current, node }) });
    reconcileNow.current();
  };
  // "Generate the rest" (studio/fill-rest.mjs): first picture cards for every cast member and place still missing one, then the
  // references wave's card. It runs on the server; the chat is refreshed every few seconds until it ends.
  const [fillRunning, setFillRunning] = useState(false);
  const generateRest = async () => {
    if (fillRunning) return;
    setFillRunning(true);
    try {
      await studio(token, '/fill-rest', { method: 'POST', body: JSON.stringify({ project, conversation_id: conversationIdRef.current }) });
      for (;;) {
        await new Promise(r => setTimeout(r, 6000));
        reconcileNow.current();
        const s = await studio<{ running: boolean }>(token, '/fill-rest?project=' + encodeURIComponent(project));
        if (!s.running) break;
      }
      // The wave card lives on a stored tool result, so the finished run reloads the stored chat whole.
      const done = await studio<{ messages?: ChatMessage[] }>(token, conversationUrl('/chat', project, conversationIdRef.current));
      if (!busyNow.current) setMessages((done.messages ?? []).map(m => ({ ...m, tools: m.tools ?? [] })));
    } catch { /* a run already going, or the page lost its session: the chat shows what was made */ }
    finally { setFillRunning(false); }
  };
  // paid: a change to a character's picture ("Make this change", shown with its price) approves one Higgsfield edit.
  const rejectCard = async (shown: ExploreImage[], change: string | null, subject: string, cast = false) => {
    const ids = shown.map(x => x.id);
    const text = change ? `Not this for ${subject}. Change: ${change}` : `Not this for ${subject}. Make a brand-new one instead.`;
    const action = sendAction(gate, true);
    if (action === 'none') throw Error('not_now');
    const held = { text, source: null, files: [], reject: { explore_ids: ids, ...(cast && change ? { paid: true } : {}) } };
    if (action === 'queue') setQueued(held); else submit(held.text, null, messages, [], null, held.reject);
    setStamps(s => ({ ...s, [ids.join(',')]: 'reject' }));
  };

  // Pre-fill the composer from a panel's call to action, focus it, and on a phone show the chat.
  const ask = (text: string) => {
    setDraft(text);
    if (mobile) setMview('chat');
    setTimeout(() => {
      const t = box.current;
      if (!t) return;
      t.focus();
      t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px';
      t.setSelectionRange(t.value.length, t.value.length);
    }, 60);
  };

  const selectConversation = (id: string, newlyCreated?: StudioConversation) => {
    const conversation = conversations.find(c => c.id === id) ?? newlyCreated;
    if (!conversation || id === conversationIdRef.current || busyNow.current) return;
    conversationIdRef.current = id;
    conversationMetadataRequest.current++;
    beginConversationScope(conversationScope, project, id);
    epoch.current++;
    turn.current?.abort(); turn.current = null; setTurnBusy(false);
    uploads.current.forEach(c => c.abort()); uploads.current.clear();
    setConversations(items => newlyCreated ? [...items.filter(c => c.id !== id), newlyCreated] : items);
    setConversationId(id); dispatchLocation({ type: 'SELECT_CONVERSATION', conversationId: id });
    setMessages([]); setDraft(''); setAttached(null); setQueued(null); setFiles([]); setFailed(null); setError(''); setCatchUp(null); setNotices([]); setLoading(true);
    if (box.current) box.current.style.height = '';
  };
  const openNewConversation = () => {
    const current = conversations.find(c => c.id === conversationId);
    setNewOutput(current?.output ?? CONVERSATION_OUTPUTS[0].value);
    setNewAspectRatio(current?.aspect_ratio ?? CONVERSATION_ASPECTS[0]);
    setNewRuntimeSeconds(current?.runtime_seconds ? String(current.runtime_seconds) : '');
    setCreateOpen(true); setError('');
  };
  const createConversation = (withSettings = false) => {
    if (busy || creatingConversation || !conversationsAvailable) return;
    const runtime = newRuntimeSeconds.trim() ? Number(newRuntimeSeconds) : undefined;
    if (withSettings && (!newOutput || !newAspectRatio)) return;
    if (withSettings && runtime !== undefined && (!Number.isSafeInteger(runtime) || runtime <= 0)) { setError('Enter a whole number of seconds.'); return; }
    setCreatingConversation(true); setError('');
    studio<{ conversation?: StudioConversation }>(token, '/conversations', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project, ...(withSettings ? { output: newOutput, aspect_ratio: newAspectRatio, ...(runtime ? { runtime_seconds: runtime } : {}) } : {}) }) })
      .then(r => {
        const c = r.conversation;
        if (!c || typeof c.id !== 'string' || typeof c.title !== 'string' || !(c.workspace_id === null || typeof c.workspace_id === 'string')) throw Error('conversation_create');
        setCreateOpen(false);
        selectConversation(c.id, c);
      })
      .catch(() => setError('The conversation could not be created.'))
      .finally(() => setCreatingConversation(false));
  };

  const attachText = (name: string, text: string) => {
    if (!text.trim()) { setError('That script is empty.'); return; }
    if (text.length > MAX_SCRIPT) { setError('That script is too long to attach.'); return; }
    setError('');
    setAttached({ name, text, words: countWords(text) });
  };
  const attachFile = async (file: File) => {
    if (file.size > MAX_SCRIPT * 4) { setError('That script is too long to attach.'); return; }
    attachText(file.name, await file.text());
  };
  const nextKey = () => 'f' + ++fileSeq.current;
  const uploading = files.some(f => !f.id);
  // Text files stay scripts; every other file uploads now and waits as a chip until it is sent or removed.
  const addFiles = (list: File[]) => {
    let room = MAX_FILES - files.length;
    for (const f of list) {
      if (isTextFile(f)) { void attachFile(f); continue; }
      const type = mimeOf(f);
      if (f.size > MAX_FILE) { setError(TOO_LARGE); continue; }
      if (!UPLOAD_TYPES.includes(type)) { setError(BAD_TYPE); continue; }
      if (room <= 0) { setError(`You can attach up to ${MAX_FILES} files.`); continue; }
      room--;
      void uploadFile(f, type);
    }
  };
  const uploadFile = async (file: File, type: string) => {
    const key = nextKey(), ctrl = new AbortController();
    uploads.current.set(key, ctrl);
    setError('');
    setFiles(fs => [...fs, { key, id: '', name: file.name, type, size: file.size, kind: kindOf(type) }]);
    try {
      const a = await studio<ChatFile>(token, '/attachments?project=' + encodeURIComponent(project) + '&conversation_id=' + encodeURIComponent(conversationIdRef.current) + '&name=' + encodeURIComponent(file.name),
        { method: 'POST', body: file, headers: { 'Content-Type': type }, signal: ctrl.signal });
      uploads.current.delete(key);
      setFiles(fs => fs.map(f => f.key === key ? { ...f, id: a.id, kind: a.kind } : f));
    } catch (e) {
      uploads.current.delete(key);
      if (ctrl.signal.aborted) return;
      setFiles(fs => fs.filter(f => f.key !== key));
      setError(uploadError(e));
    }
  };
  const removeFile = (key: string) => {
    uploads.current.get(key)?.abort(); uploads.current.delete(key);
    setFiles(fs => fs.filter(f => f.key !== key));
  };
  // Files dropped on the chat column take the same route as the picker; other drags (text, links) are ignored. A running reply
  // does not close the composer: the person stages the next message while it runs.
  const fileDrag = (e: DragEvent) => Array.from(e.dataTransfer.types).includes('Files');
  const stageable = canStage({ loading, conversationId });
  const gate = { busy, loading, conversationId, uploading, queued: !!queued, failed: !!failed };
  const onDragEnter = (e: DragEvent) => { if (!fileDrag(e)) return; e.preventDefault(); if (!stageable) return; dragDepth.current++; setDragging(true); };
  const onDragOver = (e: DragEvent) => { if (!fileDrag(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = stageable ? 'copy' : 'none'; };
  const onDragLeave = (e: DragEvent) => { if (!fileDrag(e)) return; dragDepth.current = Math.max(0, dragDepth.current - 1); if (!dragDepth.current) setDragging(false); };
  const onDrop = (e: DragEvent) => {
    if (!fileDrag(e)) return;
    e.preventDefault(); dragDepth.current = 0; setDragging(false);
    if (stageable) addFiles(Array.from(e.dataTransfer.files));
  };
  const clearComposer = () => { setDraft(''); setAttached(null); setFiles([]); if (box.current) box.current.style.height = ''; };

  // Send now, or, while a reply runs, hold the message (the composer empties for the one after) until the reply ends.
  const send = (e: FormEvent) => {
    e.preventDefault();
    const text = draft.trim();
    const action = sendAction(gate, !!(text || attached || files.length));
    if (action === 'none') return;
    const held = { text, source: attached, files: files.map(({ id, name, type, size, kind }) => ({ id, name, type, size, kind })) };
    clearComposer();
    if (action === 'queue') setQueued(held);
    else submit(held.text, held.source, messages, held.files);
  };
  // Take the held message back into the composer, ahead of anything typed since.
  const unqueue = () => {
    const q = queuedNow.current;
    if (!q) return;
    setQueued(null);
    setDraft(d => [q.text, d].filter(s => s.trim()).join('\n'));
    if (q.source) setAttached(a => a ?? q.source);
    setFiles(fs => [...q.files.map(f => ({ ...f, key: nextKey() })), ...fs]);
  };
  const retrySend = () => {
    if (!failed || busy || loading) return;
    const f = failed;
    setFailed(null);
    // Drop the failed turn (a kept partial reply, then the user's message) so the resend does not repeat it.
    let base = messages;
    if (base.length && base[base.length - 1].role === 'assistant') base = base.slice(0, -1);
    if (base.length && base[base.length - 1].role === 'user') base = base.slice(0, -1);
    submit(f.text, f.source, base, f.files);
  };
  const resendLast = () => {
    const last = messages[messages.length - 1];
    if (busy || loading || !last || last.role !== 'user') return;
    submit(last.content, null, messages.slice(0, -1));
  };
  // Stop the running reply: end the stream (the server then stops the model), keep the person's message, drop an empty reply.
  const stopReply = () => {
    const t = turn.current;
    if (!t) return;
    t.abort(); turn.current = null;
    setMessages(all => all.length && all[all.length - 1].role === 'assistant' && !all[all.length - 1].content.trim() ? all.slice(0, -1)
      : all.map((m, i) => i === all.length - 1 ? { ...m, tools: m.tools.map(x => x.state === 'running' ? { ...x, state: 'failed' as const } : x) } : m));
    setTurnBusy(false);
  };
  // Takes the server's stored chat and shows any reply the page is missing (N38). Skipped while a turn runs, and for a read that
  // answers after the project changed. Each stored reply is shown once: reconcileReplies matches by text, never by position.
  const reconcile = () => {
    if (busyNow.current || loading) return;
    const e = epoch.current;
    const selected = conversationIdRef.current;
    if (!selected) return;
    const generation = conversationScope.current?.generation;
    if (generation === undefined) return;
    studio<{ messages?: ChatMessage[] }>(token, conversationUrl('/chat', project, selected))
      .then(r => {
        if (e !== epoch.current || !isCurrentConversationScope(conversationScope, project, selected, generation)) return;
        setMessages(all => busyNow.current ? all : reconcileReplies(all, r.messages ?? []));
        void refreshConversationMetadata(project, selected, generation);
      })
      .catch(() => undefined);
  };
  const reconcileNow = useRef(reconcile);
  reconcileNow.current = reconcile;
  // Safety net: while the page is idle it checks the stored chat every 10 s, so a reply that never reached the page is shown.
  useEffect(() => {
    const t = setInterval(() => reconcileNow.current(), 10000);
    return () => clearInterval(t);
  }, []);
  // A build notice (notice set) is the Studio speaking: no person bubble, the draft and attachments stay as they are.
  const submit = (text: string, source: Attached | null, prior: Message[], attach: ChatFile[] = [], notice: Notice | null = null, reject: Held['reject'] = null) => {
    const selectedConversation = conversationIdRef.current;
    if (!selectedConversation) return;
    let activeTurnConversation = selectedConversation;
    const generation = conversationScope.current?.generation ?? 0;
    const isCurrentTurn = () => isCurrentConversationScope(conversationScope, project, activeTurnConversation, generation);
    const shown = text || (source ? 'Here is my script.' : '');
    setFailed(null);
    const history = notice ? prior : [...prior, { role: 'user' as const, content: shown, tools: [], ...(source ? { attachment: { name: source.name, words: source.words } } : {}), ...(attach.length ? { files: attach } : {}) }];
    setMessages([...history, { role: 'assistant', content: '', tools: [], segments: [] }]);
    stick.current = true;
    // The composer is left alone here: Send empties it itself, and a held, retried or resent message never wipes what is typed since.
    setTurnBusy(true); setError('');
    const update = (fn: (m: Message) => Message) => setMessages(all => all.length ? [...all.slice(0, -1), fn(all[all.length - 1])] : all);
    const stop = new AbortController();
    turn.current = stop;
    let gone = false;
    // A reply that never started is dropped; one that began stays, and the person can resend the same text. A notice is not resent.
    const fail = () => {
      setError('');
      setMessages(all => all.length && all[all.length - 1].role === 'assistant' && !all[all.length - 1].content && !all[all.length - 1].tools.length ? all.slice(0, -1) : all);
      if (!notice) setFailed({ text, source, files: attach });
    };
    readEvents('/studio-api/chat', { token, method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(conversationBody(project, selectedConversation, { text, ...(notice ? { notice } : {}), ...(source ? { source: { name: source.name, text: source.text } } : {}), ...(attach.length ? { files: attach.map(f => f.id) } : {}), ...(reject ? { card_reject: reject } : {}) })) }, (event, data) => {
      if (stop.signal.aborted || !isCurrentTurn()) return;
      const d = data as { delta?: string; from?: string; id?: string; name?: string; args?: string; ok?: boolean; skipped?: boolean; text?: string; message?: string; structured?: ToolChip['structured']; conversation?: StudioConversation };
      if (event === 'text') update(m => addText(m, d.delta ?? ''));
      else if (event === 'replace') update(m => replaceText(m, d.from ?? '', d.text ?? ''));
      else if (event === 'tool') update(m => addTool(m, { id: d.id ?? '', name: d.name ?? '', state: 'running', args: d.args }));
      else if (event === 'tool_result') update(m => ({ ...m, tools: m.tools.map(t => t.id === d.id ? { ...t, state: d.skipped ? 'skipped' : d.ok ? 'ok' : 'failed', text: d.text, structured: d.structured } : t) }));
      else if (event === 'conversation_updated' && d.conversation) {
        const updatedConv = d.conversation;
        setConversations(items => items.some(c => c.id === updatedConv.id) ? items.map(c => c.id === updatedConv.id ? updatedConv : c) : [...items, updatedConv]);
      } else if (event === 'conversation_switched' && d.conversation) {
        const nextConv = d.conversation;
        activeTurnConversation = nextConv.id;
        conversationIdRef.current = nextConv.id;
        if (conversationScope.current) conversationScope.current.conversationId = nextConv.id;
        setConversations(items => items.some(c => c.id === nextConv.id) ? items.map(c => c.id === nextConv.id ? nextConv : c) : [...items, nextConv]);
        setConversationId(nextConv.id);
      }
      else if (event === 'error') { gone = true; fail(); }
      // A build step folded into the person's turn that was running: no reply of its own, so its empty placeholder goes (only if it is still there).
      else if (event === 'folded') setMessages(all => { const last = all[all.length - 1]; return last && last.role === 'assistant' && !last.content && !last.tools.length ? all.slice(0, -1) : all; });
    }, stop.signal)
      .catch(err => {
        if (!isCurrentTurn()) return;
        if (stop.signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return;
        const msg = err instanceof Error ? err.message : '';
        if (notice && msg === 'chat_busy') { setMessages(all => all.slice(0, -1)); window.setTimeout(() => setNotices(q => [{ ...notice, project, conversationId: selectedConversation }, ...q]), 3000); }
        else if (msg === 'chat_busy') { setMessages(all => all.slice(0, -2)); setDraft(d => [text, d].filter(s => s.trim()).join('\n')); if (source) setAttached(a => a ?? source); setFiles(fs => [...attach.map(f => ({ ...f, key: nextKey() })), ...fs]); setError('The agent is still answering. Try again in a moment.'); }
        else if (!gone) fail();
      })
      // The turn is over, however it ended: the page takes the stored chat now, and once more after a moment in case the server saved
      // its reply after the stream closed (an aborted or folded turn).
      .finally(() => {
        if (!isCurrentTurn()) return;
        if (!stop.signal.aborted) setTurnBusy(false);
        if (turn.current === stop) turn.current = null;
        reconcileNow.current();
        window.setTimeout(() => reconcileNow.current(), 2000);
      });
  };
  // A held person message goes first, once, when the reply ends; notices wait behind it.
  useEffect(() => {
    const q = queuedNow.current;
    if (!q || !shouldFlush({ queued: true, busy, loading, failed: !!failed, conversationId })) return;
    setQueued(null);
    submit(q.text, q.source, messages, q.files, null, q.reject ?? null);
  }, [busy, loading, failed, conversationId, queued]);
  // The next queued build notice goes out when no person turn is running; the state change it makes starts the next one.
  // A notice for a project or conversation that is no longer open is dropped before it can write to another transcript.
  useEffect(() => {
    if (!noticeMayRun({ queued: !!queued, busy, loading }) || !notices.length) return;
    const [next, ...rest] = notices;
    setNotices(rest);
    if (next.project === project && next.conversationId === conversationId) submit('', null, messages, [], { run: next.run, step: next.step });
  }, [busy, loading, notices, conversationId, queued]);

  return (
    <div className={'st-room ' + (mview === 'chat' ? 'is-m-chat' : 'is-m-panel')} data-testid="studio-room" data-workspace-id={activeWorkspaceId ?? undefined}>
      <Tabs className="st-tabs st-mtabs" label="Room view" prefix="st-mtab-" items={MOBILE_TABS} value={mview}
        controls={id => id === 'chat' ? 'st-chat' : 'mw-view'} onChange={setMview} />
      <section ref={chatBox} className="st-chat" id="st-chat" aria-label="Chat" onDragEnter={onDragEnter} onDragOver={onDragOver} onDragLeave={onDragLeave} onDrop={onDrop}>
        {dragging ? <div className="st-drop is-dragging" data-testid="chat-drop-zone" aria-hidden="true"><strong>Drop files to attach</strong></div> : null}
        {/* EJ 2026-10-25: the chat's header is its workspace. The project (story, graph) stays the same across conversations; each
            conversation is one workspace on it, picked from the menu, and the slate shows what is set, so the person sees a setting
            land. No Clear: a new conversation starts fresh instead. */}
        <WorkspaceHeader projectName={name ?? ''} conversations={conversations} activeId={conversationId}
          switchable={conversationsAvailable && !legacyFallback && conversations.length > 0}
          disabled={conversationsLoading || busy || creatingConversation} onSelect={selectConversation} onNew={openNewConversation} onAsk={ask}
          loadStyleReference={() => studio<StyleReference>(token, '/projects/' + encodeURIComponent(project) + '/style-reference'
            + (conversationIdRef.current.startsWith('conversation_') ? '?conversation_id=' + encodeURIComponent(conversationIdRef.current) : ''))} />
        {createOpen ? (
          <div className="st-conversation-dialog" role="dialog" aria-modal="true" aria-labelledby="st-new-conversation-title"
            style={{ position: 'fixed', inset: 0, zIndex: 20, display: 'grid', placeItems: 'center', padding: 20, background: 'rgba(7, 12, 24, .72)' }}>
            <form onSubmit={e => { e.preventDefault(); createConversation(true); }} style={{ width: 'min(100%, 420px)', display: 'grid', gap: 12, padding: 20, borderRadius: 14, background: 'var(--st-panel, #151a2a)', boxShadow: '0 16px 48px rgba(0,0,0,.4)' }}>
              <h2 id="st-new-conversation-title">New conversation</h2>
              <label>Output
                <select value={newOutput} onChange={e => setNewOutput(e.target.value)} required data-testid="studio-new-output">
                  {CONVERSATION_OUTPUTS.map(x => <option key={x.value} value={x.value}>{x.label}</option>)}
                </select>
              </label>
              <label>Aspect ratio
                <select value={newAspectRatio} onChange={e => setNewAspectRatio(e.target.value)} required data-testid="studio-new-aspect">
                  {CONVERSATION_ASPECTS.map(x => <option key={x} value={x}>{x}</option>)}
                </select>
              </label>
              <label>Duration in seconds (optional)
                <input type="number" min="1" step="1" value={newRuntimeSeconds} onChange={e => setNewRuntimeSeconds(e.target.value)} data-testid="studio-new-runtime" />
              </label>
              <div className="st-conversation-actions">
                <button type="button" className="cc-btn-quiet" onClick={() => setCreateOpen(false)} disabled={creatingConversation}>Cancel</button>
                <button type="button" className="cc-btn-quiet" disabled={creatingConversation || !conversationsAvailable} onClick={() => createConversation(false)} data-testid="studio-new-conversation">Start without settings</button>
                <button type="button" className="cc-btn-quiet" disabled={creatingConversation || !conversationsAvailable} onClick={() => createConversation(true)} data-testid="studio-conversation-options">{creatingConversation ? 'Creating…' : 'Create with these options'}</button>
              </div>
            </form>
          </div>
        ) : null}
        <div ref={scroller} className={'st-messages' + (scrolled ? ' is-scrolled' : '') + (aboveEnd ? ' is-above-end' : '')}
          onLoadCapture={e => {
            // A picture finishing late grows the list; stay on the newest if the image is in one of the last three messages.
            const s = scroller.current, t = e.target as HTMLElement;
            if (!s || t.tagName !== 'IMG' || !stick.current) return;
            const items = Array.from(s.querySelectorAll('.st-msg')), at = items.indexOf(t.closest('.st-msg') as Element);
            if (at >= 0 && at >= items.length - 3) toEnd();
          }}
          onScroll={e => { const s = e.currentTarget, d = s.scrollHeight - s.scrollTop - s.clientHeight; stick.current = d < 80; setScrolled(s.scrollTop > 4); setAboveEnd(d > 8); }}>
          {loading ? <p role="status" className="st-wait st-chat-wait"><span className="st-spin" aria-hidden="true" />Loading…</p> : null}
          {messages.length || loading ? null : <div className="st-empty st-empty-chat" data-testid="chat-empty"><strong>No messages</strong>
            <div className="st-suggest"><button type="button" className="cc-btn-quiet" onClick={() => picker.current?.click()}>Add source</button>
              <button type="button" className="cc-btn-quiet" onClick={() => ask('Project status')}>Project status</button></div></div>}
          {messages.map((m, i) => (
            <div key={i} className={'st-msg is-' + m.role}>
              <MessageView m={m} projectId={project} projectName={name || 'this project'}>
              {(() => {
                const seenBuildRuns = new Set<string>();
                for (let prevIdx = 0; prevIdx < i; prevIdx++) {
                  for (const pt of messages[prevIdx]?.tools ?? []) {
                    const pc = buildCardOf(pt);
                    if (pc?.run) seenBuildRuns.add(pc.run);
                  }
                }
                return m.tools.map(t => {
                  const card = buildCardOf(t);
                  if (!card || seenBuildRuns.has(card.run)) return null;
                  seenBuildRuns.add(card.run);
                  return <ApproveRun key={t.id} token={token} run={card.run} project={project} status={card.status} offer={card.offer} catchUp={card.run === catchUp} onOpen={onOpen} onNotice={n => queueNotice(n, conversationId)} />;
                });
              })()}
              {m.tools.map(t => { const a = t.structured?.approve as Record<string, unknown> | null | undefined;
                return a && typeof a === 'object' && typeof a.project_id === 'string' && typeof a.workspace_id === 'string' && typeof a.wave_id === 'string'
                  ? <WaveCard key={t.id} token={token} binding={{ project_id: a.project_id, workspace_id: a.workspace_id, wave_id: a.wave_id }} /> : null; })}
              {m.tools.map(t => t.name === 'generate_image' && typeof t.structured?.image_id === 'string' ? <ImageCard key={t.id} token={token} imageId={t.structured.image_id} onRetry={() => ask('Try making that image again.')} /> : null)}
              {m.tools.map(t => {
                const structured = t.structured;
                const images = structured?.explore;
                const nodeId = typeof structured?.node_id === 'string' && structured.node_id.trim() ? structured.node_id : undefined;
                const nodeName = typeof structured?.node_name === 'string' && structured.node_name.trim() ? structured.node_name.trim() : undefined;
                const exploreType = typeof structured?.type === 'string' && structured.type.trim() ? structured.type.trim() : undefined;
                return Array.isArray(images)
                  ? <ExploreCard
                      key={t.id}
                      token={token}
                      images={images as ExploreImage[]}
                      project={project}
                      nodeId={nodeId}
                      nodeName={nodeName}
                      exploreType={exploreType}
                      conversationId={conversationId}
                      decided={decisions[(exploreType === 'style' ? (images as ExploreImage[]).slice(0, 6) : (images as ExploreImage[]).slice(0, 1)).map(x => x.id).join(',')] ?? null}
                      onApprove={approveCard}
                      onReject={(shown, change) => rejectCard(shown, change, exploreType === 'style' || shown.length > 1 ? 'the style reference' : (nodeName || shown[0]?.label || 'this picture'), exploreType === 'cast')}
                    />
                  : null;
              })}
              </MessageView>
              {busy && i === messages.length - 1 && m.role === 'assistant' && !m.content.trim() && !m.tools.some(t => t.state === 'running')
                ? <span className="st-typing" role="status"><i /><i /><i /><span className="st-typing-label">{m.tools.length ? 'Working on it…' : 'Thinking…'}</span></span> : null}
            </div>
          ))}
          {!loading && !busy && !failed && messages.length && messages[messages.length - 1].role === 'user' ? (
            <div className="st-msg is-assistant st-failed is-neutral" role="status" data-testid="chat-dangling">
              <p>No reply</p>
              {messages[messages.length - 1].attachment || messages[messages.length - 1].files?.length ? null : <div className="st-failed-row"><button type="button" className="cc-btn-quiet st-copy" onClick={resendLast}>Retry</button></div>}
            </div>
          ) : null}
          {failed ? (
            <div className="st-msg is-assistant st-failed" role="alert">
              <p>Reply failed</p>
              <div className="st-failed-row">
                <button type="button" className="cc-btn-quiet st-copy" onClick={retrySend} disabled={busy}>Retry</button>
                {failed.text ? <CopyReply text={failed.text} label="Copy message" word="Copy message" /> : null}
              </div>
            </div>
          ) : null}
          {error ? <p role="alert" className="splash-error">{error}</p> : null}
        </div>
        {attached ? (
          <div className="st-attach" data-testid="composer-attachment">
            <span>{attached.name} · {attached.words.toLocaleString()} words</span>
            <button type="button" aria-label="Remove the attached script" onClick={() => setAttached(null)}>×</button>
          </div>
        ) : null}
        {queued ? (
          <div className="st-attach st-queued" role="status" data-testid="composer-queued">
            <span className="st-queued-label">{failed ? 'Waiting for Try again' : 'Sends when this reply finishes'}</span>
            <span className="st-queued-text" title={queued.text}>
              {[queued.text, queued.source?.name, queued.files.length ? queued.files.length + (queued.files.length === 1 ? ' file' : ' files') : ''].filter(Boolean).join(' · ')}
            </span>
            <button type="button" aria-label="Edit the waiting message" title="Edit" onClick={unqueue} data-testid="composer-unqueue">×</button>
          </div>
        ) : null}
        {files.length ? (
          <div className="st-attach-row" role="list" aria-label="Attached files">
            {files.map(f => (
              <div key={f.key} role="listitem" className={'st-chip' + (f.id ? '' : ' is-uploading')} data-testid="attach-chip">
                <KindIcon kind={f.kind} />
                <span className="st-chip-name" title={f.name}>{f.name}</span>
                {f.id ? <span className="st-chip-size">{fileSize(f.size)}</span>
                  : <><span className="st-spin" aria-hidden="true" /><span className="st-chip-size" role="status">Uploading…</span></>}
                <button type="button" aria-label={'Remove ' + f.name} onClick={() => removeFile(f.key)}>×</button>
              </div>
            ))}
          </div>
        ) : null}
        {busy ? (() => {
          const lastMsg = messages[messages.length - 1];
          const runningTool = lastMsg?.role === 'assistant' ? lastMsg.tools.find(t => t.state === 'running') ?? lastMsg.tools[lastMsg.tools.length - 1] : undefined;
          const label = runningTool?.name === 'fill_fields' ? 'Generating preview image...'
            : runningTool?.name === 'cover' ? 'Updating style reference & cover...'
            : runningTool?.name === 'media' ? 'Saving image to story node...'
            : runningTool?.name === 'build_graph' ? 'Preparing story graph...'
            : runningTool?.name === 'wave' ? 'Preparing generation wave...'
            : lastMsg?.role === 'assistant' && lastMsg.tools.length ? 'Morpheus is working on your story...'
            : 'Morpheus is thinking...';
          return (
            <div className="st-attach st-working-banner" role="status" aria-live="polite" data-testid="chat-working-banner"
              style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '8px 14px', borderRadius: 10, background: 'rgba(99, 179, 237, 0.14)', border: '1px solid rgba(99, 179, 237, 0.35)', color: '#d8ecff', fontSize: 13, fontWeight: 500, marginBottom: 8 }}>
              <span className="st-spin" aria-hidden="true" />
              <span>{label}</span>
              <span style={{ marginLeft: 'auto', opacity: 0.75, fontSize: 12 }}>Active</span>
            </div>
          );
        })() : null}
        <div className="mw-chat-tools">
        <InvolvementControl value={locationState.involvement} dispatch={dispatchLocation} />
        <button type="button" className="st-attach-btn is-quiet" data-testid="generate-rest" disabled={!stageable || fillRunning} onClick={() => { void generateRest(); }}
          title="Make missing cast and place pictures"
          style={{ width: 'auto', padding: '6px 12px', marginBottom: 8, fontSize: 12, borderRadius: 999 }}>
          {fillRunning ? 'Making pictures…' : 'Generate the rest'}
        </button>
        </div>
        <form ref={form} className="splash-field st-composer" onSubmit={send}>
          <input ref={picker} type="file" multiple accept={ATTACH_ACCEPT} hidden data-testid="attach-input"
            onChange={e => { const list = Array.from(e.target.files ?? []); e.target.value = ''; addFiles(list); }} />
          <button type="button" className="st-attach-btn is-quiet" aria-label="Attach files" title="Attach files" disabled={!stageable} onClick={() => picker.current?.click()} data-testid="attach-script">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20 11.5 12.5 19a5 5 0 0 1-7-7l8-8a3.3 3.3 0 0 1 4.7 4.7l-8 8a1.7 1.7 0 0 1-2.4-2.4l7.3-7.3" /></svg>
          </button>
          <textarea ref={box} rows={1} value={draft} placeholder={busy ? 'Write your next message…' : 'Message Morpheus'} aria-label="Message Morpheus" data-testid="studio-input"
            onChange={e => { setDraft(e.target.value); const t = e.currentTarget; t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, 200) + 'px'; }}
            onPaste={e => {
              // A pasted image or file stages like a dropped one; long text becomes a script; short text pastes as typed.
              const pasted = clipboardFiles(e.clipboardData);
              if (pasted.length) { e.preventDefault(); if (stageable) addFiles(pasted); return; }
              const t = e.clipboardData.getData('text/plain'); if (t.length >= PASTE_AS_SCRIPT) { e.preventDefault(); attachText('Pasted script', t); }
            }}
            onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }} />
          {busy ? <button key="stop" type="button" className="st-send st-stop" aria-label="Stop reply" title="Stop" onClick={stopReply} data-testid="studio-stop"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="7" y="7" width="10" height="10" rx="2" /></svg></button> : null}
          <button key="send" type="submit" className="st-send" aria-label={busy ? 'Send when the reply finishes' : 'Send'} title={busy ? 'Send when the reply finishes' : 'Send'}
            disabled={sendAction(gate, !!(draft.trim() || attached || files.length)) === 'none'} data-testid="studio-send"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg></button>
        </form>
      </section>
      <section className="st-panel mw-panel" aria-label="Project views">
        <StudioTabBar
          destination={destination}
          activityOpen={locationState.activityOpen}
          detailsOpen={locationState.detailsOpen}
          vaultOpen={vaultOpen}
          onToggleVault={() => setVaultOpen((v) => !v)}
          dispatch={dispatchLocation}
        />
        <ContextBar
          projectName={name || v2Overview?.name || 'Untitled project'}
          location={locationState.location}
          overview={v2Overview}
          outputs={(v2Overview?.outputs?.length ? v2Overview.outputs : roomWorkspaces).map((o) => ({ id: o.id, name: o.name, output: o.output }))}
          dispatch={dispatchLocation}
        />
        {destination === 'story' ? <LensBar value={lens ?? 'focused'} onChange={(l) => dispatchLocation({ type: 'SELECT_LENS', lens: l })} /> : null}
        <Disclosures
          activityOpen={locationState.activityOpen}
          detailsOpen={locationState.detailsOpen}
          activity={v2Overview?.activity_log ?? []}
          rows={[
            ['Project', project],
            ['Destination', destination],
            ['Lens', lens ?? null],
            ['Output', activeWorkspaceId],
            ['Scene', locationState.location.storySceneId],
            ['Shot', locationState.location.shotId],
            ['Entity', locationState.location.entityId],
            ['Asset', locationState.location.assetId],
            ['Run', locationState.location.runId],
            ['Conversation', locationState.location.conversationId],
            ['Story revision', (v2Overview?.story as { revision?: number } | undefined)?.revision ?? null],
            ['Staged scene revision', v2Overview?.spatial?.revision ?? null],
            ['Order revision', activeWorkspaceId ? v2Overview?.presentation_plans?.[activeWorkspaceId]?.planRevision ?? null : null],
          ]}
        />
        {destination === 'production' || destination === 'delivery' ? (
          <OutputStrip
            outputs={(v2Overview?.outputs?.length ? v2Overview.outputs : roomWorkspaces).map((o) => ({ id: o.id, name: o.name, output: o.output }))}
            activeId={activeWorkspaceId}
            view={destination === 'delivery' ? null : outputView}
            onSelectOutput={(id) => dispatchLocation({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id })}
            onView={setOutputView}
          />
        ) : null}
        <div className="st-panel-body mw-body" role="tabpanel" id="mw-view" aria-labelledby={'dest-tab-' + tabOf(destination)}>
          <div className="st-pane" hidden={!graphShown}><GraphPanel token={token} project={project} lens={locationState.location.lens} onLensChange={lens => dispatchLocation({ type: 'SELECT_LENS', lens })} onDropPicture={dropPicture} onRename={renameNode} onMerge={mergeNodes} onUnmerge={unmergeNode} onAddSource={() => picker.current?.click()}
            onPatchDuration={async (tpId, seconds) => {
              await withV2Busy('patch-tp', () => studio(token, '/v2/story/patch-time-point', { method: 'POST', body: JSON.stringify({
                operation: 'story.patchTimePoint', projectId: project, outputWorkspaceId: activeWorkspaceId, tpId,
                patch: { duration_seconds: seconds, duration_source: 'user_edit' } }) }));
            }}
            durations={Object.fromEntries((v2Overview?.story?.timePoints ?? []).map((t) => [t.tp_id, t.duration_seconds]))}
            onPrevisBeat={(tpId) => dispatchLocation({ type: 'SELECT_SHOT', shotId: tpId, destination: 'scenes' })} /></div>
          {seen.video ? (
            <div className="st-pane" hidden={!showing('video')}>
              <EditorPanel
                token={token}
                project={project}
                workspaceId={activeWorkspaceId}
                onWorkspaceChange={(id) => dispatchLocation({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id })}
                onAsk={ask}
              />
            </div>
          ) : null}
          {seen.comic ? (
            <div className="st-pane" hidden={!showing('comic')}>
              <ComicPanel
                token={token}
                project={project}
                workspaceId={activeWorkspaceId}
                onWorkspaceChange={(id) => dispatchLocation({ type: 'SELECT_OUTPUT_WORKSPACE', outputWorkspaceId: id })}
                onAsk={ask}
              />
            </div>
          ) : null}
          <div className="mw-scroll" hidden={tab !== null || (mobile && mview === 'chat')}>
          <AssetRefreshContext.Provider value={refreshAsset}>
          <WorkspaceOverview
            token={token}
            projectName={name || v2Overview?.name || 'Untitled project'}
            location={locationState.location}
            involvement={locationState.involvement}
            activityOpen={locationState.activityOpen}
            detailsOpen={locationState.detailsOpen}
            pendingSwitchPrompt={locationState.pendingSwitchPrompt}
            dispatch={dispatchLocation}
            outputs={roomWorkspaces.map((w): OverviewOutputSummary => ({
              id: w.id,
              name: w.name,
              output: w.output,
              stage: 'Preparing',
            }))}
            overviewData={v2Overview}
            scorecardData={v2Scorecard}
            busyAction={v2Busy}
            onPatchTimePoint={async (cmd: PatchTimePointPayload) => {
              await withV2Busy('patch-tp', () =>
                studio(token, '/v2/story/patch-time-point', { method: 'POST', body: JSON.stringify(cmd) }),
              );
            }}
            onLoadVoices={(cursor) => listHiggsfieldVoices(token, cursor)}
            onGenerateAudioFirst={async (tpId, voice) => {
              await withV2Busy('audio-first', () => generateAudioFirstForTp(token, project, tpId, voice));
            }}
            onUploadSuppliedAudio={async (payload) => {
              await withV2Busy('supplied-audio', () => uploadSuppliedAudioForTp(token, project, payload));
            }}
            onSaveBalloonPatch={async (patch: ComicBalloonPatchItem) => {
              await withV2Busy('balloon-patch', () =>
                studio(token, '/v2/media/comic-balloon-patch', { method: 'POST', body: JSON.stringify(patch) }),
              );
            }}
            onApplyAlertPatch={async (patch) => {
              await withV2Busy('apply-patch', () => applyReferencePatchApi(token, project, { patch }));
            }}
            onSynthesizeStarterCards={async () => {
              await withV2Busy('starter-cards', () => synthesizeStarterCards(token, project));
            }}
            onIntakeStory={async (payload) => {
              await withV2Busy('intake', () => uploadStoryIntake(token, project, payload));
            }}
            onAdoptProposal={async (proposalId) => {
              await withV2Busy('adopt-story', () => adoptStoryProposal(token, project, proposalId));
            }}
            onRunComprehend={async () => {
              await withV2Busy('comprehend', () => runStoryComprehend(token, project, { proposalId: 'proposal_' + crypto.randomUUID().replaceAll('-', '') }));
            }}
            onBuildPrevis={async (plan) => {
              await withV2Busy('spatial-build', () => buildSpatialPrevis(token, project, plan));
            }}
            onPatchScene={async (patch) => {
              await withV2Busy('spatial-patch', () => patchSpatialScene(token, project, patch));
            }}
            onCheckScene={async () => {
              await withV2Busy('spatial-check', () => checkSpatialScene(token, project));
            }}
            onRenderCaptures={async () => {
              await withV2Busy('spatial-render', () => renderSpatialCaptures(token, project));
            }}
            onBuildStyleCollage={async () => {
              await withV2Busy('style-collage', () => buildStyleCollage(token, project));
            }}
            onExifRestamp={async (payload) => {
              await withV2Busy(`restamp-${payload.entityId}`, () => exifRestampReference(token, project, payload));
            }}
            onValidateCards={async () => {
              await withV2Busy('validate-cards', () => validateOrthogonalCardsApi(token, project));
            }}
            onApproveVideoGate={async (payload) => {
              await withV2Busy('video-gate', () => approveVideoGateApi(token, project, payload));
            }}
            onCompileShot={async (payload) => {
              await withV2Busy('compile-shot', () => compileShotPacketApi(token, project, payload));
            }}
            onDispatchGenerate={async (payload) => {
              await withV2Busy('generate', () => dispatchGenerationApi(token, project, payload));
            }}
            onPollGeneration={async (payload) => {
              await withV2Busy('poll-gen', () => pollGenerationApi(token, project, payload));
            }}
            onBuildFlipbook={async () => {
              await withV2Busy('flipbook', () => buildVoicedFlipbookApi(token, project));
            }}
            onRefreshScorecard={async () => {
              await refreshV2();
            }}
            onAsk={ask}
            onAddSource={() => picker.current?.click()}
            onSavePresentationPlan={async (payload) => {
              await withV2Busy('presentation-plan', () => savePresentationPlan(token, project, payload));
            }}
            vaultOpen={vaultOpen}
            onOpenVault={() => setVaultOpen(true)}
            onCloseVault={() => setVaultOpen(false)}
            outputView={outputView}
          />
          </AssetRefreshContext.Provider>
          </div>
        </div>
      </section>
    </div>
  );
}
