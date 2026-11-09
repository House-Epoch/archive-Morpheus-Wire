import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Box,
  BrickWall,
  Building2,
  Camera,
  ImageDown,
  Car,
  ChevronLeft,
  ChevronRight,
  Clapperboard,
  DoorOpen,
  Globe,
  Landmark,
  Layers,
  Map as MapIcon,
  Minus,
  PanelLeft,
  Pause,
  Play,
  PawPrint,
  Plus,
  Rotate3d,
  RotateCcw,
  RotateCw,
  Scan,
  Snowflake,
  Store,
  Trees,
  User,
  Video,
  type LucideIcon,
} from 'lucide-react';
import { boardTransform, drawBoard } from './board2d.js';
import WorldPicker from './WorldPicker.js';
import {
  defaultDistance,
  defaultView,
  RIG_VIEWS,
  savedCameras,
  subjectKind,
  subjectName,
  subjectsIn,
  viewOffset,
  type SavedCamera,
  type SubjectKind,
} from './cameras.js';
import { WorldViewport, type Shot } from './viewport3d.js';
import CameraPanel from './CameraPanel.js';
import { postReceipt, renderTarget, saveShot, tagStill, type RenderSubject } from './render.js';
import { DEFAULT_BODY_STYLE, mannequinReady } from './SPXCharacterActor.js';
import { evalRig, KEY_SNAP, nextRigId, removeRigKey, setRigKey, setRigType, sortedKeys, type CameraRig, type RigType } from '../core/camera_rigs.js';
import { planWalk } from './walk.js';
import { bakeScene, type BakedScene, type SceneLibrary } from './scenes/bake.js';
import { parseSceneJSX, upsertSceneRigShot } from './scenes/jsx.js';
import { SceneClock, sceneToPlayback, walkToPlayback, type Playback } from './scenes/playback.js';
import type { Scene } from './scenes/schema.js';
import {
  buildModel,
  fitView,
  panView,
  parentOf,
  pathTo,
  placeAt,
  placeKind,
  placeName,
  placeTree,
  slicesOn,
  tierHeight,
  TOP_PITCH,
  visibleIn3D,
  zoomView,
  type PlaceKind,
  type Scopes,
  type Tier,
  type ViewState,
  type WallMode,
  type WorldModel,
} from './world.js';

type Mode = '2d' | 'split' | '3d';

/**
 * The model camera: the plan-mirrored free view, free flight (WASD/QE), a saved camera, or
 * tracking a subject from one of its nine views (or a saved follow offset), pushed in or out.
 */
type CamState =
  | { kind: 'free' }
  | { kind: 'scene' }
  | { kind: 'fly' }
  | { kind: 'saved'; key: string }
  | { kind: 'rig'; id: string }
  | { kind: 'track'; subject: string; view: number | null; distance: number; offset?: [number, number, number] };

const WALL_LABEL: Record<WallMode, string> = { up: 'Walls solid', cutaway: 'See through facing', down: 'No walls' };
const NEXT_WALL: Record<WallMode, WallMode> = { up: 'cutaway', cutaway: 'down', down: 'up' };
const FLY_KEYS = new Set(['w', 'a', 's', 'd', 'q', 'e']);

const PLACE_ICON: Record<PlaceKind, LucideIcon> = {
  world: Globe,
  town: MapIcon,
  building: Building2,
  floor: Layers,
  shop: Store,
  temple: Landmark,
  garden: Trees,
  view: Clapperboard,
  room: DoorOpen,
};
const SUBJECT_ICON: Record<SubjectKind, LucideIcon> = { person: User, vehicle: Car, animal: PawPrint, plant: Trees, object: Box };

const savedKey = (c: SavedCamera) => `${c.scopeId}#${c.id}`;
const eyeOf = (kind: SubjectKind) => (kind === 'person' ? 1.5 : kind === 'vehicle' ? 1.4 : 0.8);
const hashScope = () => decodeURIComponent(window.location.hash.slice(1));
/** The pressed key by its physical position for letters (KeyW -> "w"), so press and release always match */
const keyOf = (e: KeyboardEvent) => (/^Key[A-Z]$/.test(e.code) ? e.code.slice(3).toLowerCase() : e.key.toLowerCase());

/**
 * Page options. `?embed=1` is the 3D-only viewer other apps frame (no plan, no rail);
 * `?render=<rigs | rig:id | subject:id | video>&job=<id>` renders shots headless and writes a job receipt
 * (`video` with `&scene=<id>&fps=<n>` steps the scene's director's cut frame by frame).
 */
const PAGE = new URLSearchParams(window.location.search);
const RENDER = PAGE.get('render');
const EMBED = PAGE.get('embed') === '1' || RENDER !== null;
const numParam = (name: string, fallback: number) => {
  const v = Number(PAGE.get(name));
  return PAGE.has(name) && Number.isFinite(v) ? v : fallback;
};

/** The studio: the world picker until a world is chosen, then that world (?world=<id> in the address) */
export default function Studio() {
  const worldParam = () => new URLSearchParams(window.location.search).get('world');
  const [worldId, setWorldId] = useState<string | null>(worldParam());

  useEffect(() => {
    const onPop = () => setWorldId(worldParam());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const openWorld = useCallback((id: string) => {
    // The studio and the agents share the current world
    fetch('/api/worlds', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'use', id }) }).catch(() => null);
    window.history.pushState(null, '', `?world=${encodeURIComponent(id)}#/world`);
    setWorldId(id);
  }, []);

  const showWorlds = useCallback(() => {
    window.history.pushState(null, '', window.location.pathname);
    setWorldId(null);
  }, []);

  if (!worldId) return <WorldPicker onOpen={openWorld} />;
  // A fresh studio per world, so nothing carries over from the last one
  return <WorldStudio key={worldId} worldId={worldId} onWorlds={showWorlds} />;
}

function WorldStudio({ worldId, onWorlds }: { worldId: string; onWorlds: () => void }) {
  const api = `/api/spatial?world=${encodeURIComponent(worldId)}`;
  const [scopes, setScopes] = useState<Scopes | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [activeId, setActiveId] = useState(hashScope());
  const [mode, setMode] = useState<Mode>(() => '3d');
  const [bodyStyle, setBodyStyle] = useState<'mannequin' | 'pill'>(DEFAULT_BODY_STYLE);
  const [tier, setTier] = useState<Tier>(0);
  const [view, setView] = useState<ViewState>({ cx: 0, cy: 0, span: 40, yaw: 0, pitch: TOP_PITCH });
  const [wallMode, setWallMode] = useState<WallMode>('up');
  const [scenesText, setScenesText] = useState<Record<string, string>>({});
  /** 'world' = the frozen world with nothing playing; otherwise the id of the scene that plays */
  const [sceneId, setSceneId] = useState(PAGE.get('scene') ?? '__visitor');
  const clockRef = useRef(new SceneClock());
  const [, setPlayTick] = useState(0);
  const [hoverId, setHoverId] = useState<string>();
  const [railOpen, setRailOpen] = useState(false);
  const [cam, setCam] = useState<CamState>({ kind: 'free' });
  const [selected, setSelected] = useState<string | null>(null);
  const [notice, setNotice] = useState<string>();
  const stageRef = useRef<HTMLDivElement>(null);
  const vpRef = useRef<WorldViewport | null>(null);
  const lastPayload = useRef('');
  /** Camera rigs for this world (all scopes); local edits win over a poll for a moment after saving */
  const [rigs, setRigs] = useState<CameraRig[]>([]);
  const [rigError, setRigError] = useState<string>();
  const rigsSavedAt = useRef(0);
  const [activeRigId, setActiveRigId] = useState<string | null>(null);
  const [newRigType, setNewRigType] = useState<RigType>('dolly');
  const [panelOpen, setPanelOpen] = useState(!RENDER);
  const [lensFov, setLensFov] = useState(37.8);
  const [renderingRig, setRenderingRig] = useState<string | null>(null);

  // Live world data: the CLI and MCP write .spatial/state.json, the dev server serves it
  const pull = useCallback(
    () =>
      fetch(api)
        .then((r) => (r.ok ? r.text() : Promise.reject()))
        .then((text) => {
          setLoadError(false);
          if (text === lastPayload.current) return;
          lastPayload.current = text;
          const data = JSON.parse(text);
          if (!data.scopes) return;
          setScopes(data.scopes);
          setScenesText(data.scenes ?? {});
          if (Date.now() - rigsSavedAt.current > 3000) setRigs(data.cameraRigs ?? []);
          setRigError(data.cameraRigsError);
          setActiveId((cur) => (cur && data.scopes[cur] ? cur : data.scopes[data.activeScopeId] ? data.activeScopeId : '/world'));
        })
        .catch(() => setLoadError(true)),
    []
  );
  useEffect(() => {
    pull();
    // A headless render works from one snapshot, so nothing re-poses the camera mid-render
    if (RENDER) return;
    const timer = setInterval(pull, 2500);
    return () => clearInterval(timer);
  }, [pull]);

  useEffect(() => {
    const onHash = () => setActiveId(hashScope());
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const go = useCallback((id: string) => {
    window.location.hash = encodeURIComponent(id).replace(/%2F/g, '/');
    setActiveId(id);
    setRailOpen(false);
  }, []);

  const model = useMemo(() => (scopes && activeId ? buildModel(scopes, activeId) : null), [scopes, activeId]);
  const tree = useMemo(() => (scopes ? placeTree(scopes) : []), [scopes]);
  const crumbs = useMemo(() => (scopes && activeId ? pathTo(scopes, activeId) : []), [scopes, activeId]);
  const slices = useMemo(() => (model ? slicesOn(model, tier) : []), [model, tier]);
  const walk = useMemo(() => (scopes && model ? planWalk(scopes, model) : null), [scopes, model]);
  const subjects = useMemo(() => (scopes && model ? subjectsIn(scopes, model) : []), [scopes, model]);

  // Recorded scenes: parsed and baked once per world change (a bake never touches the world)
  const bakedScenes = useMemo(() => {
    if (!scopes) return [] as Array<{ scene: Scene; baked: BakedScene }>;
    const parsed = Object.values(scenesText).flatMap((text) => {
      try {
        return parseSceneJSX(text);
      } catch {
        return [];
      }
    });
    const library: SceneLibrary = Object.fromEntries(parsed.map((sc) => [sc.id, sc]));
    return parsed.flatMap((scene) => {
      try {
        return [{ scene, baked: bakeScene(scopes, scene, library) }];
      } catch {
        return [];
      }
    });
  }, [scopes, scenesText]);

  // Scenes in this world, seen from the place in view; the visitor walk is the default scene
  const playbacks = useMemo(() => {
    if (!scopes || !model) return [] as Playback[];
    const inWorld = new Set(model.composed.map((c) => c.scope.id));
    const list: Playback[] = walk ? [walkToPlayback(walk)] : [];
    for (const { scene, baked } of bakedScenes) {
      if (!inWorld.has(baked.at)) continue;
      const pb = sceneToPlayback(scopes, baked, scene.title || scene.id.replace(/_/g, ' '), model.active.id);
      if (pb) list.push(pb);
    }
    return list;
  }, [scopes, model, walk, bakedScenes]);
  const playing = playbacks.find((pb) => pb.id === sceneId) ?? null;
  const clock = clockRef.current;

  // A scene that is no longer here (new place, removed) falls back to the default
  useEffect(() => {
    if (!model || sceneId === 'world' || playbacks.some((pb) => pb.id === sceneId)) return;
    setSceneId(playbacks[0]?.id ?? 'world');
  }, [model, playbacks, sceneId]);

  // Starting a scene starts its clock; live data refreshes keep the time
  useEffect(() => {
    if (playing) clock.restart(playing.cycle);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing?.id]);
  useEffect(() => {
    if (playing) clock.cycle = playing.cycle;
  }, [playing, clock]);
  const cameras = useMemo(() => (scopes && model ? savedCameras(scopes, model) : []), [scopes, model]);

  const paneAspect = useCallback(() => {
    const el = stageRef.current;
    if (!el) return 1.4;
    const stacked = window.innerWidth < 860;
    const w = el.clientWidth / (mode === 'split' && !stacked ? 2 : 1);
    const h = el.clientHeight / (mode === 'split' && stacked ? 2 : 1);
    return w / Math.max(1, h);
  }, [mode]);

  const fit = useCallback(
    (keepAngle = false) => {
      if (model) setView((v) => fitView(model.active, paneAspect(), keepAngle ? v : undefined));
    },
    [model, paneAspect]
  );

  // Entering a place: show the whole stack if it has levels, framed top-down like the board
  const activeKey = model?.active.id;
  useEffect(() => {
    if (!model) return;
    setTier(model.levels.length ? 'all' : 0);
    setHoverId(undefined);
    setCam({ kind: 'free' });
    setSelected(null);
    fit();
    // 3D-first Studio and embedded viewer open on a tilted 3D perspective angle
    if (EMBED || mode === '3d') setView((v) => ({ ...v, pitch: 52, yaw: v.yaw || -30 }));
    // Only when the place changes, not on every live data refresh
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeKey]);

  // Pane shapes change with the view mode, so frame the place again (keeping the model's angle)
  useEffect(() => {
    requestAnimationFrame(() => fit(true));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode]);

  const say = useCallback((text: string) => {
    setNotice(text);
    window.setTimeout(() => setNotice((n) => (n === text ? undefined : n)), 2600);
  }, []);

  /** One click: this view at 2560x1440 with its points and key, saved beside the renders and downloaded */
  const screenshot = useCallback(async () => {
    const vp = vpRef.current;
    if (!vp || !model) return;
    const [w, h] = [2560, 1440];
    const clean = vp.captureFrame(w, h);
    const names = Object.fromEntries((playing?.cast ?? []).map((c) => [c.key, c.name]));
    const { tagged, legend } = await tagStill(vp, clean, w, h, names);
    const place = (model.active.id.split('/').pop() || 'world').replace(/[^\w-]/g, '_');
    const base = `${place}_${new Date().toISOString().replace(/[-:]/g, '').replace('T', '_').slice(0, 15)}`;
    try {
      await saveShot(worldId, 'screenshots', `${base}.png`, { data: tagged });
      await saveShot(worldId, 'screenshots', `${base}_clean.png`, { data: clean });
      await saveShot(worldId, 'screenshots', `${base}_legend.txt`, { text: legend.text(base) });
    } catch (err) {
      console.error('[screenshot] saving beside the renders failed', err);
    }
    const a = document.createElement('a');
    a.href = tagged;
    a.download = `${base}.png`;
    a.click();
    say(`Screenshot saved: ${base}.png (Downloads and .spatial/shots/screenshots)`);
  }, [model, playing, worldId, say]);

  /** Click a subject: select it and track it from its default view */
  const track = useCallback(
    (key: string) => {
      if (!scopes) return;
      const kind = subjectKind(scopes, key);
      const size = vpRef.current?.subjectPose(key)?.size ?? 1;
      setSelected(key);
      setCam({ kind: 'track', subject: key, view: defaultView(kind), distance: defaultDistance(kind, size) });
      if (mode === '2d') setMode('split');
    },
    [scopes, mode]
  );

  const cycleView = useCallback((step: number) => {
    setCam((c) => (c.kind === 'track' ? { ...c, view: ((c.view ?? 0) + step + RIG_VIEWS.length) % RIG_VIEWS.length, offset: undefined } : c));
  }, []);

  // The shot the model camera should show
  const shot: Shot = useMemo(() => {
    if (cam.kind === 'fly') return { kind: 'fly' };
    if (cam.kind === 'rig') return { kind: 'rig', id: cam.id };
    if (cam.kind === 'scene') return playing ? { kind: 'scene' } : { kind: 'orbit' };
    if (cam.kind === 'saved') return cameras.find((c) => savedKey(c) === cam.key)?.shot ?? { kind: 'orbit' };
    if (cam.kind === 'track' && scopes) {
      const kind = subjectKind(scopes, cam.subject);
      const base = cam.offset ?? viewOffset(RIG_VIEWS[cam.view ?? 0], 1, eyeOf(kind));
      // Push and pull scale the view's distance; saved offsets keep their shape
      const offset: [number, number, number] = cam.offset
        ? [base[0] * cam.distance, base[1] * cam.distance, base[2]]
        : viewOffset(RIG_VIEWS[cam.view ?? 0], cam.distance, eyeOf(kind));
      return { kind: 'follow', subject: cam.subject, offset, fov: 55 };
    }
    return { kind: 'orbit' };
  }, [cam, cameras, scopes, playing]);

  useEffect(() => {
    vpRef.current?.setShot(shot);
  }, [shot]);
  const shotRef = useRef(shot);
  shotRef.current = shot;

  useEffect(() => {
    vpRef.current?.select(selected);
  }, [selected]);

  // Camera rigs in the place in view, for the scene that plays (rigs without a scene are always here)
  const playingRef = useRef(playing);
  playingRef.current = playing;
  const rigTime = useCallback(() => (playingRef.current ? clock.time() : 0), [clock]);
  const visibleRigs = useMemo(
    () => (model ? rigs.filter((r) => r.scopeId === model.active.id && (!r.scene || r.scene === playing?.id)) : []),
    [rigs, model, playing?.id]
  );
  useEffect(() => {
    vpRef.current?.setRigs(visibleRigs, rigTime, activeRigId);
  }, [visibleRigs, rigTime, activeRigId, mode]);
  // A rig that left the view stops being looked through or edited
  useEffect(() => {
    if (cam.kind === 'rig' && !visibleRigs.some((r) => r.id === cam.id)) setCam({ kind: 'free' });
    if (activeRigId && !visibleRigs.some((r) => r.id === activeRigId)) setActiveRigId(null);
  }, [visibleRigs, cam, activeRigId]);

  const saveRigList = useCallback(
    async (next: CameraRig[]) => {
      setRigs(next);
      rigsSavedAt.current = Date.now();
      const res = await fetch(`/api/cameras?world=${encodeURIComponent(worldId)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ rigs: next }),
      }).catch(() => null);
      if (!res) return say('Couldn’t save cameras: the dev server is not reachable.');
      const data = await res.json().catch(() => ({ ok: false, error: `HTTP ${res.status}` }));
      if (!data.ok) say(`Couldn’t save cameras: ${data.error}`);
    },
    [worldId, say]
  );
  const updateRig = useCallback(
    (id: string, change: (r: CameraRig) => CameraRig) => saveRigList(rigs.map((r) => (r.id === id ? change(r) : r))),
    [rigs, saveRigList]
  );

  /**
   * Drop a camera where you are looking from (flying, tracking or through another camera); from
   * the overview it stands at eye level in the middle of the view, facing the way you face.
   */
  const [newRigAim, setNewRigAim] = useState('');
  // A camera can aim at anyone in the playing scene or at anything placed here
  const aimTargets = useMemo(
    () => [
      ...(playing?.cast ?? []).map((c) => ({ value: c.key.replace(/^actor:/, ''), name: c.name, person: true })),
      ...subjects.filter((s) => s.kind !== 'person').map((s) => ({ value: `#${s.key.split('#').pop()}`, name: s.name, person: false })),
    ],
    [playing, subjects]
  );
  const dropCamera = useCallback(() => {
    const vp = vpRef.current;
    if (!vp || !model || mode === '2d') return;
    const t = rigTime();
    const pose =
      cam.kind === 'free' || cam.kind === 'scene'
        ? { x: view.cx, y: view.cy, z: 1.6, yaw: view.yaw, pitch: -6, fov: lensFov }
        : vp.pose();
    const id = nextRigId(rigs);
    const n = id.replace('cam_', '');
    const rig: CameraRig = {
      id,
      label: `Camera ${n}`,
      type: newRigType,
      scopeId: model.active.id,
      scene: playing && !playing.builtin ? playing.id : undefined,
      aim: newRigAim || undefined,
      keys: [{ t, ...pose }],
    };
    saveRigList([...rigs, rig]);
    setActiveRigId(id);
    setPanelOpen(true);
    if (cam.kind === 'free' || cam.kind === 'scene') setCam({ kind: 'rig', id });
    say(
      newRigType === 'tripod'
        ? `Camera ${n} on a tripod. Fly to adjust, then K to key.`
        : `Camera ${n} (${newRigType === 'dolly' ? 'dolly' : 'fly cam'}) keyed at ${t.toFixed(1)} s. Scrub ahead, move the camera, press K.`
    );
  }, [model, mode, rigTime, cam, view, lensFov, rigs, newRigType, playing, saveRigList, say]);

  /** Key the edited camera at the current time from the current view */
  const keyRig = useCallback(() => {
    const vp = vpRef.current;
    const rig = rigs.find((r) => r.id === activeRigId);
    if (!vp || !rig) return say('Pick or drop a camera first, then K keys it.');
    const t = rigTime();
    const replacing = rig.keys.some((k) => Math.abs(k.t - t) < KEY_SNAP);
    const pose = cam.kind === 'rig' && cam.id === rig.id ? evalRig(rig, t) : vp.pose();
    updateRig(rig.id, (r) => setRigKey(r, { ...pose, t }));
    say(`${replacing ? 'Updated' : 'Added'} key at ${t.toFixed(2)} s on ${rig.label ?? rig.id}`);
  }, [rigs, activeRigId, rigTime, cam, updateRig, say]);

  const lookThrough = useCallback(
    (id: string) => {
      setActiveRigId(id);
      setCam((c) => (c.kind === 'rig' && c.id === id ? { kind: 'free' } : { kind: 'rig', id }));
      if (mode === '2d') setMode('split');
    },
    [mode]
  );

  /** Two-way sync: write or update `<Shot rig="..." />` in the active scene JSX file */
  const syncRigToScene = useCallback(
    async (rig: CameraRig) => {
      if (!playing || playing.builtin) return say('Open a scene first to sync this camera into its <Shot> timeline.');
      const keys = sortedKeys(rig);
      const at = keys[0]?.t ?? rigTime();
      const entry = Object.entries(scenesText).find(([, text]) => {
        try {
          return parseSceneJSX(text).some((sc) => sc.id === playing.id);
        } catch {
          return false;
        }
      });
      if (!entry) return say(`Couldn’t locate scene file for "${playing.id}".`);
      const [fileName, source] = entry;
      const updated = upsertSceneRigShot(source, { rig: rig.id, at, aim: rig.aim, label: rig.label });
      setScenesText((prev) => ({ ...prev, [fileName]: updated }));
      const res = await fetch(`/api/scenes?world=${encodeURIComponent(worldId)}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file: fileName, content: updated }),
      }).catch(() => null);
      if (res?.ok) say(`Synced <Shot rig="${rig.id}" at={${at.toFixed(1)}} /> into ${fileName}`);
      else say(`Synced <Shot rig="${rig.id}" /> locally in ${fileName}`);
    },
    [playing, rigTime, scenesText, worldId, say]
  );

  const renderRigNow = useCallback(
    async (id: string) => {
      const vp = vpRef.current;
      if (!vp || renderingRig) return;
      const restoreTime = clock.time();
      const wasPlaying = clock.playing;
      setRenderingRig(id);
      try {
        const [folder] = await renderTarget(
          {
            vp,
            worldId,
            width: 1280,
            height: 720,
            seek: (t) => {
              clock.pause();
              clock.seek(t);
            },
            now: () => clock.time(),
            sceneId: playing?.id ?? null,
            sceneTitle: playing?.title ?? null,
            rigs: visibleRigs,
            subjects: [],
          },
          `rig:${id}`
        );
        say(`Rendered ${folder.files.filter((f) => f.endsWith('.png')).length} frames to .spatial/shots/${folder.folder}`);
      } catch (err) {
        say(`Render failed: ${(err as Error).message}`);
      } finally {
        clock.seek(restoreTime);
        if (wasPlaying) clock.play();
        vp.setShot(shotRef.current);
        setRenderingRig(null);
      }
    },
    [renderingRig, clock, worldId, playing, visibleRigs, say]
  );

  // Headless render (?render=...): go to the rig's place and scene, wait for the cast models,
  // render every frame from this viewport, then hand the caller a job receipt
  const renderStarted = useRef(false);
  useEffect(() => {
    if (!RENDER || renderStarted.current || !model || !scopes) return;
    const job = PAGE.get('job') ?? `job_local_${Date.now().toString(36)}`;
    const fail = (message: string) =>
      postReceipt(worldId, job, { error: message }).catch((err) => console.error('[spatial-render] receipt failed', err));
    const rigId = RENDER.startsWith('rig:') ? RENDER.slice(4).split(',')[0] : null;
    const rig = rigId ? rigs.find((r) => r.id === rigId) : undefined;
    if (rig && rig.scopeId !== model.active.id && scopes[rig.scopeId]) return go(rig.scopeId);
    const askedScope = PAGE.get('scope');
    if (!rig && askedScope && askedScope !== model.active.id) {
      if (scopes[askedScope]) return go(askedScope);
      renderStarted.current = true;
      fail(`No place "${askedScope}" in this world.`);
      return;
    }
    const asked = PAGE.get('scene');
    const want = asked ?? rig?.scene ?? playbacks.find((pb) => !pb.builtin)?.id ?? 'world';
    if (asked && asked !== 'world' && !playbacks.some((pb) => pb.id === asked)) {
      renderStarted.current = true;
      fail(`No scene "${asked}" plays in ${model.active.id}. Scenes: ${playbacks.map((pb) => pb.id).join(', ') || 'none'}`);
      return;
    }
    if (sceneId !== want) return setSceneId(want);
    if (want !== 'world' && playing?.id !== want) return;
    renderStarted.current = true;
    (async () => {
      // Refuse to auto-render unless spx/MCP opened this page with the job's one-time token
      const check = await fetch(`/api/render-token?world=${encodeURIComponent(worldId)}&job=${encodeURIComponent(PAGE.get('job') ?? '')}&token=${encodeURIComponent(PAGE.get('token') ?? '')}`)
        .then((r) => r.json())
        .catch(() => ({ ok: false }));
      if (!check.ok) {
        console.warn('[spatial-render] no valid render token; this page will not auto-render');
        return;
      }
      await mannequinReady();
      // Let the cast swap onto the loaded mannequin and the first shadows settle
      await new Promise((r) => setTimeout(r, 800));
      const vp = vpRef.current;
      if (!vp) throw new Error('The 3D viewport did not start (WebGL unavailable in this browser?)');
      clock.pause();
      const cast: RenderSubject[] = (playing?.cast ?? []).map((c) => ({ key: c.key, name: c.name, kind: 'person' }));
      const folders = await renderTarget(
        {
          vp,
          worldId,
          width: Math.round(Math.min(3840, Math.max(320, numParam('w', 2560)))),
          height: Math.round(Math.min(2160, Math.max(240, numParam('h', 1440)))),
          seek: (t) => {
            clock.pause();
            clock.seek(t);
          },
          now: () => clock.time(),
          sceneId: playing?.id ?? null,
          sceneTitle: playing?.title ?? null,
          rigs: visibleRigs,
          subjects: [...cast, ...subjects],
          between: numParam('between', 1),
          views: PAGE.get('views')?.split(',').filter(Boolean),
          t: PAGE.has('t') ? numParam('t', 0) : undefined,
          sceneDuration: playing?.duration,
          sceneShots: playing?.shots,
          sceneRigIds: playing?.rigIds,
          placeViews: cameras.filter((c) => c.scopeId === model.active.id).map((c) => ({ id: c.id, label: c.label, place: c.place, shot: c.shot })),
          placeId: model.active.id,
          fps: Math.min(60, Math.max(1, numParam('fps', 24))),
          snapshotTimes: PAGE.get('times')?.split(',').map(Number).filter(Number.isFinite),
        },
        RENDER
      );
      await postReceipt(worldId, job, { folders });
    })().catch((err: Error) => fail(err.message || String(err)));
  }, [model, scopes, rigs, playbacks, playing, sceneId, visibleRigs, subjects, worldId, clock, go]);

  const goUp = useCallback(() => {
    const p = scopes && activeId ? parentOf(scopes, activeId) : null;
    if (p) go(p);
  }, [scopes, activeId, go]);

  const backToFree = useCallback(() => setCam({ kind: 'free' }), []);

  /** Pick a scene: it plays and the camera follows its director; the frozen world stops playback */
  const chooseScene = useCallback(
    (id: string) => {
      setSceneId(id);
      setSelected(null);
      setCam(id === 'world' ? { kind: 'free' } : { kind: 'scene' });
      if (id !== 'world' && mode === '2d') setMode('split');
    },
    [mode]
  );

  const togglePlay = useCallback(() => {
    if (clock.playing) clock.pause();
    else clock.play();
    setPlayTick((n) => n + 1);
  }, [clock]);

  const seek = useCallback(
    (t: number) => {
      clock.seek(t);
      setPlayTick((n) => n + 1);
    },
    [clock]
  );

  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if ((e.target as HTMLElement | null)?.closest?.('input, textarea, select, [contenteditable="true"]')) return;
      const k = keyOf(e);
      if (FLY_KEYS.has(k) && mode !== '2d') {
        // Any fly key takes the model camera into free flight from wherever it is
        vpRef.current?.keys.add(k);
        setCam((c) => (c.kind === 'fly' ? c : { kind: 'fly' }));
      } else if (k === 'shift') vpRef.current?.keys.add('shift');
      else if (k === 'escape') {
        if (cam.kind !== 'free') backToFree();
        else if (selected) setSelected(null);
        else goUp();
      } else if (k === 'backspace') goUp();
      else if (k === ' ' && playing) togglePlay();
      else if (k === 'arrowleft' && cam.kind === 'track') cycleView(-1);
      else if (k === 'arrowright' && cam.kind === 'track') cycleView(1);
      else if (k === 'c') dropCamera();
      else if (k === 'p') screenshot();
      else if (k === 'k') keyRig();
      else if (k === 'f') {
        backToFree();
        fit(true);
      } else if (k === 't') {
        backToFree();
        setView((v) => ({ ...v, yaw: 0, pitch: TOP_PITCH }));
      } else if (k === 'v') setWallMode((m) => NEXT_WALL[m]);
      else if (k === '=' || k === '+') setView((v) => zoomView(v, 0.8));
      else if (k === '-') setView((v) => zoomView(v, 1.25));
      else return;
      e.preventDefault();
    };
    const up = (e: KeyboardEvent) => vpRef.current?.keys.delete(keyOf(e));
    // A key whose release the page never sees (window switch, hidden tab) must not keep the camera moving
    const clear = () => vpRef.current?.keys.clear();
    const hidden = () => document.hidden && clear();
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    window.addEventListener('blur', clear);
    document.addEventListener('visibilitychange', hidden);
    return () => {
      window.removeEventListener('keydown', down);
      window.removeEventListener('keyup', up);
      window.removeEventListener('blur', clear);
      document.removeEventListener('visibilitychange', hidden);
    };
  }, [goUp, fit, mode, cam, selected, cycleView, dropCamera, keyRig, backToFree, playing, togglePlay, screenshot]);

  const show3D = mode !== '2d';
  const show2D = mode !== '3d';
  const hovered = hoverId && scopes?.[hoverId];
  const trackedName = cam.kind === 'track' && scopes ? subjectName(scopes, cam.subject) : null;
  const listedSubjects = selected && !subjects.some((s) => s.key === selected) && scopes
    ? [...subjects, { key: selected, name: subjectName(scopes, selected), kind: subjectKind(scopes, selected) }]
    : subjects;
  const followCams = (key: string) => cameras.filter((c) => c.follow === key);
  // Cameras riding with a scene's cast live under that scene; the rest belong to the frozen world
  const worldCams = cameras.filter((c) => !c.follow || (!c.follow.startsWith('actor:') && !listedSubjects.some((s) => s.key === c.follow)));

  return (
    <div className="studio" data-embed={EMBED || undefined} data-render={RENDER !== null || undefined}>
      {!EMBED && (
      <header className="bar">
        <button className="key rail-toggle" aria-label="Show places and cameras" onClick={() => setRailOpen((o) => !o)}>
          <PanelLeft size={16} />
        </button>
        <button className="key world-switch" title="All worlds" onClick={onWorlds}>
          <Globe size={16} />
          <span>{scopes?.['/world']?.title && scopes['/world'].title !== 'Root World Scope' ? scopes['/world'].title : worldId}</span>
        </button>
        <nav className="crumbs" aria-label="Where you are">
          {crumbs.map((id, i) => (
            <React.Fragment key={id}>
              {i > 0 && <span className="sep">/</span>}
              <button className="crumb" aria-current={id === activeId ? 'page' : undefined} onClick={() => id !== activeId && go(id)}>
                {placeName(scopes!, id)}
              </button>
            </React.Fragment>
          ))}
        </nav>
        <div className="segmented" role="group" aria-label="View">
          {(['2d', 'split', '3d'] as Mode[]).map((m) => (
            <button key={m} className="key" aria-pressed={mode === m} onClick={() => setMode(m)}>
              {m === '2d' ? 'Plan' : m === '3d' ? 'Model' : 'Both'}
            </button>
          ))}
        </div>
        <button
          className="key"
          title="Click to copy Remote MCP URL to clipboard"
          onClick={() => {
            const mcpUrl = `${window.location.origin}/mcp`;
            navigator.clipboard?.writeText(mcpUrl).catch(() => {});
            say(`Copied MCP link: ${mcpUrl}`);
          }}
        >
          <span style={{ fontFamily: 'ui-monospace, monospace', fontSize: '11px' }}>
            MCP: {typeof window !== 'undefined' ? `${window.location.origin}/mcp` : '/mcp'}
          </span>
        </button>
      </header>
      )}

      {!EMBED && (
      <aside className="rail" data-open={railOpen}>
        <section className="rail-scenes">
          <h2>Scenes</h2>
          <RailItem icon={Snowflake} label="World" sub="frozen" current={sceneId === 'world'} onClick={() => chooseScene('world')} />
          {playbacks.map((pb) => (
            <RailItem
              key={pb.id}
              icon={Clapperboard}
              label={pb.title}
              sub={pb.errors ? `${pb.errors} issue${pb.errors > 1 ? 's' : ''}` : `${Math.round(pb.duration)} s`}
              current={sceneId === pb.id}
              onClick={() => chooseScene(pb.id)}
            />
          ))}
        </section>
        <section className="rail-shots">
          <h2>{playing ? 'Cast and cameras' : 'World cameras'}</h2>
          {!playing ? (
            <>
              <RailItem icon={MapIcon} label="Free view" current={cam.kind === 'free'} onClick={backToFree} hint="Esc" />
              {listedSubjects.map((s) => (
                <React.Fragment key={s.key}>
                  <RailItem
                    icon={SUBJECT_ICON[s.kind]}
                    label={s.name}
                    current={cam.kind === 'track' && cam.subject === s.key}
                    onClick={() => track(s.key)}
                    hint="Track"
                  />
                  {followCams(s.key).map((c) => (
                    <RailItem
                      key={savedKey(c)}
                      icon={Video}
                      label={c.label}
                      depth={1}
                      current={cam.kind === 'saved' && cam.key === savedKey(c)}
                      onClick={() => {
                        setSelected(s.key);
                        setCam({ kind: 'saved', key: savedKey(c) });
                      }}
                    />
                  ))}
                </React.Fragment>
              ))}
              {worldCams.map((c) => (
                <RailItem
                  key={savedKey(c)}
                  icon={c.follow ? Video : Camera}
                  label={c.label}
                  sub={c.scopeId !== activeId ? c.place : undefined}
                  current={cam.kind === 'saved' && cam.key === savedKey(c)}
                  onClick={() => {
                    if (mode === '2d') setMode('split');
                    setCam({ kind: 'saved', key: savedKey(c) });
                  }}
                />
              ))}
            </>
          ) : (
            <>
                  <RailItem icon={Clapperboard} label="Director’s cut" current={cam.kind === 'scene'} onClick={() => setCam({ kind: 'scene' })} />
                  <RailItem icon={MapIcon} label="Free view" current={cam.kind === 'free'} onClick={backToFree} hint="Esc" />
                  {playing.cast.map((c) => (
                    <React.Fragment key={c.key}>
                      <RailItem
                        icon={User}
                        label={c.name}
                        current={cam.kind === 'track' && cam.subject === c.key}
                        onClick={() => track(c.key)}
                        hint="Track"
                      />
                      {followCams(c.key).map((sc) => (
                        <RailItem
                          key={savedKey(sc)}
                          icon={Video}
                          label={sc.label}
                          depth={1}
                          current={cam.kind === 'saved' && cam.key === savedKey(sc)}
                          onClick={() => {
                            setSelected(c.key);
                            setCam({ kind: 'saved', key: savedKey(sc) });
                          }}
                        />
                      ))}
                    </React.Fragment>
                  ))}
                  {playing.shots.map((mark, i) => (
                    <RailItem
                      key={`${mark.t}-${i}`}
                      icon={Camera}
                      label={mark.label ?? `Shot ${i + 1}`}
                      sub={`${Math.round(mark.t)} s`}
                      onClick={() => {
                        seek(mark.t);
                        setCam({ kind: 'scene' });
                      }}
                    />
                  ))}
                </>
          )}
        </section>
        <section>
          <h2>Places</h2>
          {tree.map((n) => (
            <RailItem
              key={n.id}
              icon={PLACE_ICON[placeKind(scopes!, n.id)]}
              label={n.name}
              depth={n.depth}
              title={scopes?.[n.id]?.title}
              current={n.id === activeId}
              onClick={() => {}}
              onDoubleClick={() => go(n.id)}
            />
          ))}
        </section>
      </aside>
      )}

      <main className="stage" ref={stageRef}>
        {!model ? (
          <p className="notice">
            {loadError ? 'Can’t reach the world data. Start the dev server with npx vite, then reload this page.' : 'Loading the world…'}
          </p>
        ) : (
          <>
            {show2D && (
              <section className="pane">
                {mode === 'split' && <span className="pane-label">Plan</span>}
                <PlanBoard
                  scopes={scopes!}
                  model={model}
                  slices={slices}
                  raised={tierHeight(tier) !== 0}
                  view={view}
                  setView={setView}
                  hoverId={hoverId}
                  onHover={setHoverId}
                  onOpen={go}
                  playback={playing}
                  clock={clock}
                  tier={tier}
                  vpRef={vpRef}
                  showCamera={cam.kind !== 'free'}
                  selected={selected}
                />
              </section>
            )}
            {show3D && (
              <section className="pane">
                {mode === 'split' && <span className="pane-label">Model</span>}
                <ModelView
                  scopes={scopes!}
                  model={model}
                  playback={playing}
                  clock={clock}
                  tier={tier}
                  view={view}
                  setView={setView}
                  wallMode={wallMode}
                  vpRef={vpRef}
                  cam={cam}
                  setCam={setCam}
                  onHover={setHoverId}
                  onOpen={go}
                  onPickSubject={(key) => {
                    if (key?.startsWith('rig:')) {
                      setActiveRigId(key.slice(4));
                      setPanelOpen(true);
                    } else if (key) track(key);
                    else if (cam.kind === 'free') setSelected(null);
                  }}
                />
                {!RENDER && (
                  <CameraPanel
                    rigs={visibleRigs}
                    activeId={activeRigId}
                    viewingId={cam.kind === 'rig' ? cam.id : null}
                    newType={newRigType}
                    onNewType={setNewRigType}
                    targets={aimTargets}
                    newAim={newRigAim}
                    onNewAim={setNewRigAim}
                    onAim={(id, aim) => updateRig(id, (r) => ({ ...r, aim: aim || undefined }))}
                    onPickAimTarget={(cx, cy) => vpRef.current?.pickAimTarget(cx, cy) ?? null}
                    bodyStyle={bodyStyle}
                    onBodyStyle={(style) => {
                      setBodyStyle(style);
                      vpRef.current?.setBodyStyle(style);
                    }}
                    onDrop={dropCamera}
                    onSelect={(id) => setActiveRigId((cur) => (cur === id ? null : id))}
                    onLook={lookThrough}
                    onSetKey={keyRig}
                    onDeleteKey={(t) => activeRigId && updateRig(activeRigId, (r) => removeRigKey(r, t))}
                    onGoToKey={(t) => {
                      if (clock.playing) togglePlay();
                      seek(t);
                      if (activeRigId) setCam({ kind: 'rig', id: activeRigId });
                    }}
                    onType={(id, t) => updateRig(id, (r) => setRigType(r, t))}
                    onUpdateRig={(id, patch) => updateRig(id, (r) => ({ ...r, ...patch }))}
                    onSyncToScene={playing && !playing.builtin ? syncRigToScene : undefined}
                    onDelete={(id) => {
                      saveRigList(rigs.filter((r) => r.id !== id));
                      if (cam.kind === 'rig' && cam.id === id) backToFree();
                      setActiveRigId(null);
                    }}
                    onRender={renderRigNow}
                    onLens={(fov) => {
                      setLensFov(fov);
                      vpRef.current?.setLens(fov);
                      setCam((c) => (c.kind === 'fly' ? c : { kind: 'fly' }));
                    }}
                    lensFov={lensFov}
                    duration={playing?.duration ?? 0}
                    time={rigTime}
                    open={panelOpen}
                    onOpen={setPanelOpen}
                    error={rigError}
                    busy={renderingRig}
                  />
                )}
                {cam.kind === 'track' && (
                  <CameraDial
                    name={trackedName!}
                    view={cam.view}
                    onView={(v) => setCam({ ...cam, view: v, offset: undefined })}
                    onStep={cycleView}
                    onPush={(f) => setCam({ ...cam, distance: Math.min(60, Math.max(0.8, cam.distance * f)) })}
                    onAdd={dropCamera}
                    onClose={backToFree}
                  />
                )}
              </section>
            )}

            {playing && <Scrubber playback={playing} clock={clock} onToggle={togglePlay} onSeek={seek} />}

            {model.levels.length > 0 && (
              <div className="levels" role="group" aria-label="Levels">
                <h2>Levels</h2>
                <LevelButton label="All" on={tier === 'all'} onClick={() => setTier('all')} stack />
                {model.levels.map((l) => (
                  <LevelButton key={l.z} label={l.label} on={tier === l.z} onClick={() => setTier(l.z)} />
                ))}
              </div>
            )}

            <div className="readout" aria-live="polite">
              {notice ? (
                <strong>{notice}</strong>
              ) : cam.kind === 'fly' ? (
                <>
                  <strong>Flying</strong>{' '}
                  <span>
                    WASD to move, Q and E down and up, right-drag to look
                    {activeRigId ? `, K keys ${rigs.find((r) => r.id === activeRigId)?.label ?? 'the camera'} here` : ', C drops a camera here'}, Esc for free view
                  </span>
                </>
              ) : cam.kind === 'rig' ? (
                <>
                  <strong>{rigs.find((r) => r.id === cam.id)?.label ?? 'Camera'}</strong> <span>Press a WASD key or right-drag to pilot it, then K to key</span>
                </>
              ) : cam.kind === 'track' ? (
                <>
                  <strong>Tracking {trackedName}</strong>{' '}
                  <span>{cam.view !== null ? `${RIG_VIEWS[cam.view].name} view` : 'Saved view'}, scroll to push or pull</span>
                </>
              ) : cam.kind === 'saved' ? (
                <>
                  <strong>{cameras.find((c) => savedKey(c) === cam.key)?.label ?? 'Camera'}</strong> <span>Press a WASD key to pilot it</span>
                </>
              ) : hovered ? (
                <>
                  <strong>{placeName(scopes!, hoverId!)}</strong> <span>Double-click to open</span>
                </>
              ) : (
                <>
                  <strong>{placeName(scopes!, activeId)}</strong>{' '}
                  <span>
                    {model.active.w} × {model.active.d} m
                  </span>
                </>
              )}
            </div>

            <div className="controls">
              <div className="keys">
                <button className="key" aria-label="Zoom out" title="Zoom out (-)" onClick={() => setView((v) => zoomView(v, 1.25))}>
                  <Minus size={16} />
                </button>
                <button className="key" aria-label="Zoom in" title="Zoom in (+)" onClick={() => setView((v) => zoomView(v, 0.8))}>
                  <Plus size={16} />
                </button>
                <button
                  className="key"
                  aria-label="Fit to view"
                  title="Fit (F)"
                  onClick={() => {
                    backToFree();
                    fit(true);
                  }}
                >
                  <Scan size={16} />
                </button>
              </div>
              <div className="keys">
                <button className="key" aria-label="Turn left" title="Turn left" disabled={!show3D} onClick={() => setView((v) => ({ ...v, yaw: v.yaw - 45 }))}>
                  <RotateCcw size={16} />
                </button>
                <button className="key" aria-label="Turn right" title="Turn right" disabled={!show3D} onClick={() => setView((v) => ({ ...v, yaw: v.yaw + 45 }))}>
                  <RotateCw size={16} />
                </button>
                <button
                  className="key"
                  aria-label={view.pitch >= TOP_PITCH - 0.5 ? 'Tilt the model' : 'Look straight down'}
                  title={view.pitch >= TOP_PITCH - 0.5 ? 'Tilt' : 'Top view (T)'}
                  disabled={!show3D}
                  aria-pressed={view.pitch < TOP_PITCH - 0.5}
                  onClick={() => {
                    backToFree();
                    setView((v) => (v.pitch < TOP_PITCH - 0.5 ? { ...v, pitch: TOP_PITCH, yaw: 0 } : { ...v, pitch: 50 }));
                  }}
                >
                  {view.pitch < TOP_PITCH - 0.5 ? <MapIcon size={16} /> : <Rotate3d size={16} />}
                </button>
              </div>
              <div className="keys">
                <button className="key" title="Walls (V)" disabled={!show3D} onClick={() => setWallMode((m) => NEXT_WALL[m])}>
                  <BrickWall size={16} />
                  {WALL_LABEL[wallMode]}
                </button>
                <button className="key" title="Drop a camera where you are looking from (C)" disabled={!show3D} onClick={dropCamera}>
                  <Camera size={16} />
                  Drop camera
                </button>
                <button className="key" title="Save this view with its points and key (P)" disabled={!show3D} onClick={screenshot}>
                  <ImageDown size={16} />
                  Screenshot
                </button>
              </div>
            </div>
          </>
        )}
      </main>
    </div>
  );
}

function RailItem({
  icon: Icon,
  label,
  sub,
  hint,
  depth = 0,
  current,
  title,
  onClick,
  onDoubleClick,
}: {
  icon: LucideIcon;
  label: string;
  sub?: string;
  hint?: string;
  depth?: number;
  current?: boolean;
  title?: string;
  onClick: () => void;
  onDoubleClick?: () => void;
}) {
  return (
    <button className="place" style={{ paddingLeft: 8 + depth * 14 }} aria-current={current} title={title ?? label} onClick={onClick} onDoubleClick={onDoubleClick}>
      <Icon size={15} aria-hidden="true" className="place-icon" />
      <span className="place-label">{label}</span>
      {sub && <span className="place-sub">{sub}</span>}
      {hint && <span className="place-hint">{hint}</span>}
    </button>
  );
}

/** Play/pause, the scene clock and its beats; click or drag the bar to scrub */
function Scrubber({ playback, clock, onToggle, onSeek }: { playback: Playback; clock: SceneClock; onToggle: () => void; onSeek: (t: number) => void }) {
  const trackRef = useRef<HTMLDivElement>(null);
  const headRef = useRef<HTMLDivElement>(null);
  const timeRef = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      raf = requestAnimationFrame(tick);
      const t = Math.min(clock.time(), playback.duration);
      if (headRef.current) headRef.current.style.left = `${(t / playback.duration) * 100}%`;
      if (timeRef.current) timeRef.current.textContent = `${t.toFixed(1)} / ${Math.round(playback.duration)} s`;
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [playback, clock]);
  const seekAt = (clientX: number) => {
    const r = trackRef.current!.getBoundingClientRect();
    onSeek(Math.max(0, Math.min(1, (clientX - r.left) / r.width)) * playback.duration);
  };
  return (
    <div className="scrubber" role="group" aria-label={`Scene ${playback.title}`}>
      <button className="key" aria-label={clock.playing ? 'Pause' : 'Play'} title={clock.playing ? 'Pause (Space)' : 'Play (Space)'} onClick={onToggle}>
        {clock.playing ? <Pause size={16} /> : <Play size={16} />}
      </button>
      <div
        className="scrub-track"
        ref={trackRef}
        onPointerDown={(e) => {
          (e.target as HTMLElement).setPointerCapture?.(e.pointerId);
          seekAt(e.clientX);
        }}
        onPointerMove={(e) => e.buttons === 1 && seekAt(e.clientX)}
      >
        {playback.beats.map((b, i) => (
          <span key={i} className="scrub-beat" style={{ left: `${(b.t / playback.duration) * 100}%` }} title={b.label} />
        ))}
        <div className="scrub-head" ref={headRef} />
      </div>
      <span className="scrub-time" ref={timeRef} />
    </div>
  );
}

function LevelButton({ label, on, onClick, stack }: { label: string; on: boolean; onClick: () => void; stack?: boolean }) {
  return (
    <button className="level" aria-pressed={on} onClick={onClick}>
      <svg width="46" height="18" viewBox="0 0 46 18" aria-hidden="true">
        {stack && <polygon points="23,-4 45,3 23,10 1,3" opacity="0.6" />}
        <polygon points="23,1 45,8 23,15 1,8" />
      </svg>
      {label}
    </button>
  );
}

/** The nine views around a tracked subject, laid out as a dial: eight around, overhead in the middle */
function CameraDial({
  name,
  view,
  onView,
  onStep,
  onPush,
  onAdd,
  onClose,
}: {
  name: string;
  view: number | null;
  onView: (v: number) => void;
  onStep: (step: number) => void;
  onPush: (factor: number) => void;
  onAdd: () => void;
  onClose: () => void;
}) {
  const R = 46;
  return (
    <div
      className="dial"
      role="group"
      aria-label={`Camera views of ${name}`}
      onWheel={(e) => {
        e.stopPropagation();
        onStep(e.deltaY > 0 ? 1 : -1);
      }}
    >
      <div className="dial-head">
        <strong>{name}</strong>
        <button className="dial-close" onClick={onClose} aria-label="Stop tracking">
          Esc
        </button>
      </div>
      <svg width="132" height="132" viewBox="-66 -66 132 132">
        <circle r={R} className="dial-ring" />
        {RIG_VIEWS.map((v, i) => {
          // Screen-up is the subject's front; the overhead view sits in the middle
          const a = (v.azimuth * Math.PI) / 180;
          const [x, y] = v.elevation > 60 ? [0, 0] : [Math.sin(a) * R, -Math.cos(a) * R];
          return (
            <g key={v.name} className="dial-stop" aria-pressed={view === i} role="button" tabIndex={0} onClick={() => onView(i)} onKeyDown={(e) => e.key === 'Enter' && onView(i)}>
              <title>{v.name}</title>
              <circle cx={x} cy={y} r={view === i ? 11 : 8} />
              <text x={x} y={y + 4}>
                {i + 1}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="dial-name">{view !== null ? RIG_VIEWS[view].name : 'Saved view'}</div>
      <div className="keys">
        <button className="key" aria-label="Previous view" title="Previous view (←)" onClick={() => onStep(-1)}>
          <ChevronLeft size={16} />
        </button>
        <button className="key" aria-label="Pull out" title="Pull out" onClick={() => onPush(1.2)}>
          <Minus size={16} />
        </button>
        <button className="key" aria-label="Push in" title="Push in" onClick={() => onPush(1 / 1.2)}>
          <Plus size={16} />
        </button>
        <button className="key" aria-label="Next view" title="Next view (→)" onClick={() => onStep(1)}>
          <ChevronRight size={16} />
        </button>
      </div>
      <button className="key dial-add" onClick={onAdd} title="Keep this view as a camera (C)">
        <Camera size={16} />
        Add camera
      </button>
    </div>
  );
}

interface GestureOptions {
  setView: React.Dispatch<React.SetStateAction<ViewState>>;
  rotate: boolean;
  /** Board point under a client position (2D only), for zooming around the cursor */
  toWorld?: (clientX: number, clientY: number) => { x: number; y: number };
  /** When the model camera is flying or on a shot, drags look and the wheel pushes instead */
  camera?: { active: () => boolean; look: (dx: number, dy: number) => void; wheel: (deltaY: number) => void };
}

/**
 * Drag to pan, wheel to zoom. In the model: right-drag looks around (taking the camera into free
 * flight, as in Unreal), Shift-drag orbits the overview.
 */
function useGestures(el: React.RefObject<HTMLElement>, { setView, rotate, toWorld, camera }: GestureOptions) {
  const drag = useRef<{ x: number; y: number; orbit: boolean; look: boolean } | null>(null);
  const moved = useRef(false);
  const cameraRef = useRef(camera);
  cameraRef.current = camera;

  useEffect(() => {
    const node = el.current;
    if (!node) return;
    const onDown = (e: PointerEvent) => {
      drag.current = { x: e.clientX, y: e.clientY, orbit: rotate && e.shiftKey, look: rotate && e.button === 2 && Boolean(cameraRef.current) };
      moved.current = false;
      node.setPointerCapture(e.pointerId);
    };
    const onMove = (e: PointerEvent) => {
      const d = drag.current;
      if (!d) return;
      if (e.buttons === 0) {
        drag.current = null;
        return;
      }
      const dx = e.clientX - d.x;
      const dy = e.clientY - d.y;
      if (Math.abs(dx) + Math.abs(dy) > 2) moved.current = true;
      d.x = e.clientX;
      d.y = e.clientY;
      if (d.look || (!d.orbit && cameraRef.current?.active())) cameraRef.current!.look(dx, dy);
      else if (d.orbit) setView((v) => ({ ...v, yaw: v.yaw - dx * 0.35, pitch: Math.min(TOP_PITCH, Math.max(15, v.pitch + dy * 0.3)) }));
      else setView((v) => panView(v, dx, dy, node.clientWidth / v.span, rotate));
    };
    const onUp = (e: PointerEvent) => {
      drag.current = null;
      if (node.hasPointerCapture(e.pointerId)) node.releasePointerCapture(e.pointerId);
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (cameraRef.current?.active()) {
        cameraRef.current.wheel(e.deltaY);
        return;
      }
      const factor = Math.pow(1.0015, e.deltaY);
      setView((v) => zoomView(v, factor, toWorld?.(e.clientX, e.clientY)));
    };
    const noMenu = (e: Event) => rotate && e.preventDefault();
    node.addEventListener('pointerdown', onDown);
    node.addEventListener('pointermove', onMove);
    node.addEventListener('pointerup', onUp);
    node.addEventListener('pointercancel', onUp);
    node.addEventListener('wheel', onWheel, { passive: false });
    node.addEventListener('contextmenu', noMenu);
    return () => {
      node.removeEventListener('pointerdown', onDown);
      node.removeEventListener('pointermove', onMove);
      node.removeEventListener('pointerup', onUp);
      node.removeEventListener('pointercancel', onUp);
      node.removeEventListener('wheel', onWheel);
      node.removeEventListener('contextmenu', noMenu);
    };
  }, [el, setView, rotate, toWorld]);

  return { isDragging: () => drag.current !== null && moved.current, moved: () => moved.current };
}

function PlanBoard({
  scopes,
  model,
  slices,
  raised,
  view,
  setView,
  hoverId,
  onHover,
  onOpen,
  playback,
  clock,
  tier,
  vpRef,
  showCamera,
  selected,
}: {
  scopes: Scopes;
  model: WorldModel;
  playback: Playback | null;
  clock: SceneClock;
  tier: Tier;
  slices: ReturnType<typeof slicesOn>;
  raised: boolean;
  view: ViewState;
  setView: React.Dispatch<React.SetStateAction<ViewState>>;
  hoverId?: string;
  onHover: (id?: string) => void;
  onOpen: (id: string) => void;
  vpRef: React.MutableRefObject<WorldViewport | null>;
  showCamera: boolean;
  selected: string | null;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const liveRef = useRef<HTMLCanvasElement>(null);
  const [size, setSize] = useState({ w: 1, h: 1 });

  // Moving things (the scene's cast, the selected subject, the live model camera) are drawn on their
  // own layer so the plan itself is not redrawn every frame
  useEffect(() => {
    const c = liveRef.current;
    if (!c) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    c.width = Math.round(size.w * dpr);
    c.height = Math.round(size.h * dpr);
    const ctx = c.getContext('2d')!;
    let raf = 0;
    const frame = () => {
      raf = requestAnimationFrame(frame);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size.w, size.h);
      const { toPx, scale } = boardTransform(view, size.w, size.h);
      const vp = vpRef.current;

      for (const pose of Object.values(playback?.stateAt(clock.time()).actors ?? {})) {
        // Shown on the level being viewed, and while on the stairs leading to or from it
        if (Math.abs(pose.z - tierHeight(tier)) <= 2.2) {
          const [px, py] = toPx(pose.x, pose.y);
          const r = Math.max(4, 0.3 * scale);
          const h = (pose.headingDeg * Math.PI) / 180;
          ctx.fillStyle = '#2f6e9e';
          ctx.strokeStyle = '#eceeef';
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(px, py, r, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.beginPath();
          ctx.moveTo(px + Math.sin(h) * r * 2, py + Math.cos(h) * r * 2);
          ctx.lineTo(px + Math.sin(h + 2.5) * r, py + Math.cos(h + 2.5) * r);
          ctx.lineTo(px + Math.sin(h - 2.5) * r, py + Math.cos(h - 2.5) * r);
          ctx.closePath();
          ctx.fill();
        }
      }

      if (vp && selected) {
        const s = vp.subjectPose(selected);
        if (s) {
          const [px, py] = toPx(s.pos.x, s.pos.z);
          ctx.strokeStyle = '#2f6e9e';
          ctx.lineWidth = 2;
          ctx.setLineDash([4, 3]);
          ctx.beginPath();
          ctx.arc(px, py, Math.max(10, s.size * 0.7 * scale), 0, Math.PI * 2);
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }

      if (vp && showCamera) {
        // The model camera as a wedge pointing where it looks
        const pose = vp.pose();
        const [px, py] = toPx(pose.x, pose.y);
        const yaw = (pose.yaw * Math.PI) / 180;
        const half = ((pose.fov * Math.PI) / 180) * 0.6;
        const len = 26;
        const dir = (a: number): [number, number] => [px - Math.sin(a) * len, py - Math.cos(a) * len];
        ctx.fillStyle = 'rgba(47, 110, 158, 0.22)';
        ctx.strokeStyle = '#1f4e73';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.moveTo(px, py);
        ctx.lineTo(...dir(yaw - half));
        ctx.lineTo(...dir(yaw + half));
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#1f4e73';
        ctx.fillRect(px - 4, py - 4, 8, 8);
      }
    };
    frame();
    return () => cancelAnimationFrame(raf);
  }, [playback, clock, tier, view, size, vpRef, showCamera, selected]);

  useEffect(() => {
    const c = canvasRef.current!;
    const ro = new ResizeObserver(() => setSize({ w: c.clientWidth || 1, h: c.clientHeight || 1 }));
    ro.observe(c);
    return () => ro.disconnect();
  }, []);

  const toWorld = useCallback(
    (clientX: number, clientY: number) => {
      const r = canvasRef.current!.getBoundingClientRect();
      return boardTransform(view, size.w, size.h).toWorld(clientX - r.left, clientY - r.top);
    },
    [view, size]
  );
  const gestures = useGestures(canvasRef, { setView, rotate: false, toWorld });

  const activeFilled = useMemo(
    () => model.composed.find((c) => c.scope.id === model.active.id)?.filledSlots ?? new Set<string>(),
    [model]
  );

  useEffect(() => {
    const c = canvasRef.current!;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    c.width = Math.round(size.w * dpr);
    c.height = Math.round(size.h * dpr);
    const ctx = c.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    drawBoard(ctx, size.w, size.h, view, { scopes, active: model.active, activeFilled, slices, raisedLevel: raised, hoverId });
  }, [size, view, scopes, model, slices, raised, hoverId, activeFilled]);

  // Unbound slots in the active scope (e.g. a link to a detached story view) open too
  const linkAt = (x: number, y: number) =>
    (model.active.frames || []).find(
      (f) => f.childScope && !f.isVerticalConnector && !activeFilled.has(f.id) && x >= f.x && x <= f.x + f.w && y >= f.y && y <= f.y + f.d
    )?.childScope;

  return (
    <>
      <canvas ref={liveRef} aria-hidden="true" style={{ position: 'absolute', inset: 0, pointerEvents: 'none', zIndex: 1 }} />
      <canvas
        ref={canvasRef}
        aria-label={`Plan of ${placeName(scopes, model.active.id)}`}
        style={{ cursor: hoverId ? 'pointer' : 'grab' }}
        onPointerMove={(e) => {
          if (gestures.isDragging()) return;
          const p = toWorld(e.clientX, e.clientY);
          onHover(placeAt(slices, p.x, p.y)?.scope.id);
        }}
        onPointerLeave={() => onHover(undefined)}
        onDoubleClick={(e) => {
          const p = toWorld(e.clientX, e.clientY);
          const target = placeAt(slices, p.x, p.y)?.scope.id ?? linkAt(p.x, p.y);
          if (target && scopes[target]) onOpen(target);
        }}
      />
    </>
  );
}

function ModelView({
  scopes,
  model,
  playback,
  clock,
  tier,
  view,
  setView,
  wallMode,
  vpRef,
  cam,
  setCam,
  onHover,
  onOpen,
  onPickSubject,
}: {
  scopes: Scopes;
  model: WorldModel;
  playback: Playback | null;
  clock: SceneClock;
  tier: Tier;
  view: ViewState;
  setView: React.Dispatch<React.SetStateAction<ViewState>>;
  wallMode: WallMode;
  vpRef: React.MutableRefObject<WorldViewport | null>;
  cam: CamState;
  setCam: React.Dispatch<React.SetStateAction<CamState>>;
  onHover: (id?: string) => void;
  onOpen: (id: string) => void;
  onPickSubject: (key: string | undefined) => void;
}) {
  const hostRef = useRef<HTMLDivElement>(null);
  const camRef = useRef(cam);
  camRef.current = cam;
  const gestures = useGestures(hostRef, {
    setView,
    rotate: true,
    camera: {
      active: () => camRef.current.kind !== 'free',
      // Dragging on a shot takes the camera over (pilot it from there)
      look: (dx, dy) => {
        vpRef.current?.look(dx, dy);
        if (camRef.current.kind !== 'fly') setCam({ kind: 'fly' });
      },
      // Scroll: on the tracking rig it pushes in and pulls out; flying, it sets the fly speed (as in Unreal)
      wheel: (deltaY) => {
        const c = camRef.current;
        if (c.kind === 'track') setCam({ ...c, distance: Math.min(60, Math.max(0.8, c.distance * Math.pow(1.0015, deltaY))) });
        else {
          vpRef.current?.adjustFlySpeed(deltaY);
          if (c.kind !== 'fly') setCam({ kind: 'fly' });
        }
      },
    },
  });

  useEffect(() => {
    vpRef.current = new WorldViewport(hostRef.current!);
    // Dev only: the live viewport for console debugging of shots and tags
    if ((import.meta as any).env?.DEV) (window as any).__spxViewport = vpRef.current;
    return () => {
      vpRef.current?.dispose();
      vpRef.current = null;
    };
  }, [vpRef]);

  useEffect(() => {
    const visible = visibleIn3D(model, tier);
    // Roofs show unless a single level is in focus; the ones over where you are stay off
    vpRef.current?.build(visible, Math.min(...visible.map((c) => c.depth)), scopes, {
      show: tier === 'all' || model.levels.length === 0,
      hideOver: new Set(pathTo(scopes, model.active.id)),
    });
  }, [model, tier, scopes, vpRef]);

  // The playing scene drives the cast and, on the director's camera, the shot
  useEffect(() => {
    const vp = vpRef.current;
    if (!vp) return;
    if (!playback) {
      vp.setCast([], null);
      vp.setSceneShot(null);
      vp.setPropSource(null);
      return;
    }
    vp.setCastMeta(
      Object.fromEntries(playback.cast.map((c) => [c.key, { calloutId: c.calloutId, descriptor: c.descriptor }]))
    );
    vp.setCast(
      playback.cast.map((c) => c.key),
      () => playback.stateAt(clock.time()).actors,
      tier === 'all' ? Infinity : tier
    );
    vp.setSceneShot(() => playback.stateAt(clock.time()).shot);
    vp.setPropSource(() => playback.stateAt(clock.time()).props ?? {});
  }, [playback, clock, tier, vpRef]);

  useEffect(() => {
    vpRef.current?.setView(view, tierHeight(tier));
  }, [view, tier, vpRef]);

  useEffect(() => {
    vpRef.current?.setWallMode(wallMode);
  }, [wallMode, vpRef]);

  const pickPlace = (clientX: number, clientY: number) => {
    const id = vpRef.current?.pick(clientX, clientY);
    return id && id !== model.active.id ? id : undefined;
  };

  return (
    <div
      ref={hostRef}
      className="gl"
      aria-label={`Model of ${model.active.title}`}
      style={{ cursor: cam.kind === 'free' ? 'grab' : 'crosshair' }}
      onPointerMove={(e) => {
        if (!gestures.isDragging() && cam.kind === 'free') onHover(pickPlace(e.clientX, e.clientY));
      }}
      onPointerLeave={() => onHover(undefined)}
      onClick={(e) => {
        if (gestures.moved()) return;
        onPickSubject(vpRef.current?.pickSubject(e.clientX, e.clientY));
      }}
      onDoubleClick={(e) => {
        if (vpRef.current?.pickSubject(e.clientX, e.clientY)) return;
        const id = pickPlace(e.clientX, e.clientY);
        if (id) onOpen(id);
      }}
    />
  );
}
