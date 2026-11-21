import React, { useEffect, useRef, useState } from 'react';
import { Aperture, Camera, Clapperboard, Crosshair, Diamond, Eye, Minus, Navigation, Orbit, Plane, Plus, Sparkles, Trash2, User, Video } from 'lucide-react';
import { KEY_SNAP, LENSES, RIG_TYPES, sortedKeys, summarizeRig, type CameraRig, type RigType } from '../core/camera_rigs.js';

const TYPE_LABEL: Record<RigType, string> = {
  tripod: 'Tripod',
  dolly: 'Dolly',
  fly: 'Fly cam',
  tracking: 'Tracking',
  follow: 'Follow',
  orbital: 'Orbital',
};
const TYPE_ICON: Record<RigType, React.ComponentType<{ size?: number; 'aria-hidden'?: boolean | 'true' | 'false' }>> = {
  tripod: Camera,
  dolly: Video,
  fly: Plane,
  tracking: Crosshair,
  follow: Navigation,
  orbital: Orbit,
};
const TYPE_HINT: Record<RigType, string> = {
  tripod: 'Stays put. Key it at different times to pan, tilt or change lens.',
  dolly: 'Rides a straight track. Key the start, scrub, move the camera, key the end.',
  fly: 'Glides through every key on a smooth curve, like a crane or drone.',
  tracking: 'Stands in place and turns to keep its target centred in frame.',
  follow: 'Follows behind/beside its target with spring damping.',
  orbital: 'Circles smoothly around its target at a chosen radius and speed.',
};

export interface CameraPanelProps {
  rigs: CameraRig[];
  activeId: string | null;
  /** The rig you are looking through, if any */
  viewingId: string | null;
  newType: RigType;
  onNewType: (t: RigType) => void;
  onDrop: () => void;
  onSelect: (id: string) => void;
  onLook: (id: string) => void;
  onSetKey: () => void;
  onDeleteKey: (t: number) => void;
  onGoToKey: (t: number) => void;
  onType: (id: string, t: RigType) => void;
  onUpdateRig?: (id: string, patch: Partial<CameraRig>) => void;
  onSyncToScene?: (rig: CameraRig) => void;
  onDelete: (id: string) => void;
  onRender: (id: string) => void;
  onLens: (fov: number) => void;
  lensFov: number;
  /** Scene length for the key track (0 = no scene playing: keys sit at time 0) */
  duration: number;
  time: () => number;
  open: boolean;
  onOpen: (open: boolean) => void;
  error?: string;
  busy?: string | null;
  /** What a camera can aim at: cast members (people) and placed things */
  targets: Array<{ value: string; name: string; person: boolean }>;
  /** Target for the next camera you drop ("" = none: it keeps its own heading) */
  newAim: string;
  onNewAim: (aim: string) => void;
  /** Change the selected camera's target */
  onAim: (id: string, aim: string) => void;
  /** Raycast callback for the 3D Drag-Pointer Target Whip */
  onPickAimTarget?: (clientX: number, clientY: number) => { aim: string; label: string } | null;
  /** Character rig body style toggle (mannequin GLB vs pill) */
  bodyStyle?: 'mannequin' | 'pill';
  onBodyStyle?: (style: 'mannequin' | 'pill') => void;
}

const PARTS = [
  ['face', 'Face'],
  ['head', 'Head'],
  ['chest', 'Chest'],
  ['hips', 'Hips'],
  ['hands', 'Hands'],
  ['lhand', 'L-Hand'],
  ['rhand', 'R-Hand'],
  ['feet', 'Feet'],
] as const;

/** Who or what a camera centres on, and for a person which part: "mei:face", "#go_board" or "" */
function AimPicker({
  value: raw,
  onChange,
  targets = [],
  label,
  onPickAimTarget,
}: {
  value?: string;
  onChange: (v: string) => void;
  targets?: CameraPanelProps['targets'];
  label: string;
  onPickAimTarget?: CameraPanelProps['onPickAimTarget'];
}) {
  const value = raw ?? '';
  const thing = value.startsWith('#') || value.startsWith('/');
  const [who, part = 'face'] = thing ? [value] : value.split(':');
  const person = targets.find((t) => t.value === who)?.person ?? !thing;
  const whipBtnRef = useRef<HTMLButtonElement>(null);
  const [whip, setWhip] = useState<{ x0: number; y0: number; x1: number; y1: number; hit: { aim: string; label: string } | null } | null>(null);

  useEffect(() => {
    if (!whip) return;
    const onMove = (e: PointerEvent) => {
      const hit = onPickAimTarget?.(e.clientX, e.clientY) ?? null;
      setWhip((w) => (w ? { ...w, x1: e.clientX, y1: e.clientY, hit } : null));
    };
    const onUp = (e: PointerEvent) => {
      const hit = onPickAimTarget?.(e.clientX, e.clientY) ?? null;
      if (hit) onChange(hit.aim);
      setWhip(null);
    };
    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp, { once: true });
    return () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
    };
  }, [whip, onPickAimTarget, onChange]);

  return (
    <div className="cam-aim" role="group" aria-label={label}>
      <select
        aria-label="Target"
        value={who ?? ''}
        onChange={(e) => {
          const v = e.target.value;
          const t = targets.find((x) => x.value === v);
          onChange(!v ? '' : t?.person ? `${v}:${part}` : v);
        }}
      >
        <option value="">No target</option>
        {targets.map((t) => (
          <option key={t.value} value={t.value}>
            {t.name}
          </option>
        ))}
      </select>
      {who && person && (
        <select aria-label="Frame on" value={part} onChange={(e) => onChange(`${who}:${e.target.value}`)}>
          {PARTS.map(([v, n]) => (
            <option key={v} value={v}>
              {n}
            </option>
          ))}
        </select>
      )}
      {onPickAimTarget && (
        <button
          ref={whipBtnRef}
          type="button"
          className="key cam-whip-btn"
          title="Drag onto any 3D actor bone (head, chest, hands, feet) or object to lock camera focus"
          aria-label="Drag pointer to 3D target"
          onPointerDown={(e) => {
            e.preventDefault();
            e.stopPropagation();
            const r = whipBtnRef.current?.getBoundingClientRect();
            const x0 = r ? r.left + r.width / 2 : e.clientX;
            const y0 = r ? r.top + r.height / 2 : e.clientY;
            setWhip({ x0, y0, x1: e.clientX, y1: e.clientY, hit: null });
          }}
        >
          <Crosshair size={14} />
        </button>
      )}
      {whip && (
        <svg className="cam-whip-overlay" aria-hidden="true">
          <line x1={whip.x0} y1={whip.y0} x2={whip.x1} y2={whip.y1} className="cam-whip-line" />
          <circle cx={whip.x0} cy={whip.y0} r={4} className="cam-whip-origin" />
          <circle cx={whip.x1} cy={whip.y1} r={whip.hit ? 10 : 6} className={whip.hit ? 'cam-whip-target hit' : 'cam-whip-target'} />
          {whip.hit && (
            <text x={whip.x1 + 14} y={whip.y1 - 10} className="cam-whip-label">
              {whip.hit.label}
            </text>
          )}
        </svg>
      )}
    </div>
  );
}

/**
 * The camera panel: drop a camera where you are, pick how it moves, then key it against the scene
 * clock. Docked on the left of the 3D viewport; collapses to a single pill so the shot stays clear.
 */
export default function CameraPanel(p: CameraPanelProps) {
  const active = p.rigs.find((r) => r.id === p.activeId) ?? null;

  if (!p.open) {
    return (
      <button className="key cam-pill" onClick={() => p.onOpen(true)} title="Show cameras">
        <Aperture size={16} />
        Cameras
        {p.rigs.length > 0 && <span className="cam-count">{p.rigs.length}</span>}
      </button>
    );
  }

  return (
    <section className="cam-panel" aria-label="Cameras" onWheel={(e) => e.stopPropagation()} onPointerDown={(e) => e.stopPropagation()}>
      <header className="cam-head">
        <Aperture size={16} aria-hidden="true" />
        <strong>Cameras</strong>
        {p.onBodyStyle && (
          <button
            type="button"
            className="key cam-rig-style"
            onClick={() => p.onBodyStyle!(p.bodyStyle === 'pill' ? 'mannequin' : 'pill')}
            title="Switch cast between Rigged Mannequin GLB and Pill silhouette"
          >
            <User size={13} />
            {p.bodyStyle === 'pill' ? 'Pill' : 'Rig'}
          </button>
        )}
        <button className="cam-icon" onClick={() => p.onOpen(false)} aria-label="Hide cameras" title="Hide">
          <Minus size={16} />
        </button>
      </header>

      <div className="cam-drop">
        <div className="segmented cam-types cam-types-grid" role="group" aria-label="New camera type">
          {RIG_TYPES.map((t) => {
            const Icon = TYPE_ICON[t];
            return (
              <button key={t} className="key" aria-pressed={p.newType === t} onClick={() => p.onNewType(t)} title={TYPE_HINT[t]}>
                <Icon size={13} />
                {TYPE_LABEL[t]}
              </button>
            );
          })}
        </div>
        <AimPicker label="Target for the next camera" value={p.newAim} onChange={p.onNewAim} targets={p.targets} onPickAimTarget={p.onPickAimTarget} />
        <button className="key cam-primary" onClick={p.onDrop} title="Place a camera where you are looking from (C)">
          <Plus size={16} />
          Drop camera here
        </button>
      </div>
      {active && (
        <div className="cam-drop">
          <AimPicker
            label={`Target for ${active.label ?? active.id}`}
            value={active.aim ?? ''}
            onChange={(v) => p.onAim(active.id, v)}
            targets={p.targets}
            onPickAimTarget={p.onPickAimTarget}
          />
        </div>
      )}

      {p.error && <p className="cam-error">{p.error}</p>}

      {p.rigs.length > 0 && (
        <ul className="cam-list">
          {p.rigs.map((r) => {
            const Icon = TYPE_ICON[r.type];
            return (
              <li key={r.id} aria-current={r.id === p.activeId}>
                <button className="cam-row" onClick={() => p.onSelect(r.id)}>
                  <Icon size={14} aria-hidden="true" />
                  <span className="cam-name">{r.label ?? r.id}</span>
                  <span className="cam-sub">
                    {TYPE_LABEL[r.type]} · {r.keys.length} key{r.keys.length > 1 ? 's' : ''}
                  </span>
                </button>
                <button
                  className="cam-icon"
                  aria-pressed={r.id === p.viewingId}
                  onClick={() => p.onLook(r.id)}
                  aria-label={`Look through ${r.label ?? r.id}`}
                  title="Look through"
                >
                  <Eye size={15} />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {active && (
        <div className="cam-detail">
          <div className="segmented cam-types cam-types-grid" role="group" aria-label="Camera type">
            {RIG_TYPES.map((t) => (
              <button key={t} className="key" aria-pressed={active.type === t} onClick={() => p.onType(active.id, t)}>
                {TYPE_LABEL[t]}
              </button>
            ))}
          </div>

          {active.type === 'follow' && p.onUpdateRig && (
            <div className="cam-params" aria-label="Follow camera settings">
              <label>
                <span>Dist {(active.followDistance ?? 4.5).toFixed(1)}m</span>
                <input
                  type="range"
                  min={0.8}
                  max={25}
                  step={0.2}
                  value={active.followDistance ?? 4.5}
                  onChange={(e) => p.onUpdateRig!(active.id, { followDistance: Number(e.target.value) })}
                />
              </label>
              <label>
                <span>Height {(active.followHeight ?? 1.4).toFixed(1)}m</span>
                <input
                  type="range"
                  min={-2}
                  max={12}
                  step={0.2}
                  value={active.followHeight ?? 1.4}
                  onChange={(e) => p.onUpdateRig!(active.id, { followHeight: Number(e.target.value) })}
                />
              </label>
              <label>
                <span>Side {(active.followSide ?? 0).toFixed(1)}m</span>
                <input
                  type="range"
                  min={-8}
                  max={8}
                  step={0.2}
                  value={active.followSide ?? 0}
                  onChange={(e) => p.onUpdateRig!(active.id, { followSide: Number(e.target.value) })}
                />
              </label>
              <label>
                <span>Damp {(active.damping ?? 0.25).toFixed(2)}s</span>
                <input
                  type="range"
                  min={0.05}
                  max={1.2}
                  step={0.05}
                  value={active.damping ?? 0.25}
                  onChange={(e) => p.onUpdateRig!(active.id, { damping: Number(e.target.value) })}
                />
              </label>
            </div>
          )}

          {active.type === 'orbital' && p.onUpdateRig && (
            <div className="cam-params" aria-label="Orbital camera settings">
              <label>
                <span>Radius {(active.orbitRadius ?? 4.5).toFixed(1)}m</span>
                <input
                  type="range"
                  min={1}
                  max={30}
                  step={0.5}
                  value={active.orbitRadius ?? 4.5}
                  onChange={(e) => p.onUpdateRig!(active.id, { orbitRadius: Number(e.target.value) })}
                />
              </label>
              <label>
                <span>Speed {(active.orbitSpeed ?? 18).toFixed(0)}°/s</span>
                <input
                  type="range"
                  min={-90}
                  max={90}
                  step={2}
                  value={active.orbitSpeed ?? 18}
                  onChange={(e) => p.onUpdateRig!(active.id, { orbitSpeed: Number(e.target.value) })}
                />
              </label>
              <label>
                <span>Elev {(active.orbitElevation ?? 1.4).toFixed(1)}m</span>
                <input
                  type="range"
                  min={-2}
                  max={15}
                  step={0.2}
                  value={active.orbitElevation ?? 1.4}
                  onChange={(e) => p.onUpdateRig!(active.id, { orbitElevation: Number(e.target.value) })}
                />
              </label>
            </div>
          )}

          <KeyTrack rig={active} duration={p.duration} time={p.time} onGoTo={p.onGoToKey} />

          <div className="cam-actions">
            <button className="key cam-primary" onClick={p.onSetKey} title="Key this camera at the current time (K)">
              <Diamond size={14} />
              Set key
            </button>
            <button className="key" onClick={() => p.onDeleteKey(p.time())} disabled={!keyAt(active, p.time()) || active.keys.length < 2} title="Delete the key at the current time">
              Delete key
            </button>
          </div>

          <div className="cam-lens" role="group" aria-label="Lens">
            {LENSES.map((l) => (
              <button key={l.mm} className="key" aria-pressed={Math.abs(p.lensFov - l.fov) < 0.5} onClick={() => p.onLens(l.fov)} title={`${l.mm} mm`}>
                {l.mm}
              </button>
            ))}
            <span className="cam-unit">mm</span>
          </div>

          <div className="cam-actions">
            <button className="key" aria-pressed={active.id === p.viewingId} onClick={() => p.onLook(active.id)}>
              <Eye size={14} />
              Look through
            </button>
            <button className="key" onClick={() => p.onRender(active.id)} disabled={Boolean(p.busy)} title="Render full frames of this camera to .spatial/shots">
              <Clapperboard size={14} />
              {p.busy === active.id ? 'Rendering…' : 'Render'}
            </button>
            {p.onSyncToScene && (
              <button className="key" onClick={() => p.onSyncToScene!(active)} title="Sync this camera rig into the active scene's <Shot> timeline">
                <Sparkles size={14} />
                Sync Shot
              </button>
            )}
            <button className="cam-icon" onClick={() => p.onDelete(active.id)} aria-label="Delete camera" title="Delete camera">
              <Trash2 size={15} />
            </button>
          </div>
          <p className="cam-motion">{active.keys.length > 1 ? summarizeRig(active).motion : TYPE_HINT[active.type]}</p>
        </div>
      )}

      <p className="cam-help">
        Fly: <kbd>W</kbd>
        <kbd>A</kbd>
        <kbd>S</kbd>
        <kbd>D</kbd> · <kbd>Q</kbd>
        <kbd>E</kbd> down/up · right-drag to look · <kbd>K</kbd> key · <kbd>Space</kbd> play
      </p>
    </section>
  );
}

const keyAt = (rig: CameraRig, t: number) => rig.keys.some((k) => Math.abs(k.t - t) < KEY_SNAP * 2);

/** The rig's keys on the scene timeline, with the playhead; click a key to go to it */
function KeyTrack({ rig, duration, time, onGoTo }: { rig: CameraRig; duration: number; time: () => number; onGoTo: (t: number) => void }) {
  const headRef = useRef<HTMLDivElement>(null);
  const keys = sortedKeys(rig);
  const span = Math.max(duration, keys[keys.length - 1].t, 0.001);
  useEffect(() => {
    let raf = 0;
    const tick = () => {
      raf = requestAnimationFrame(tick);
      if (headRef.current) headRef.current.style.left = `${Math.min(100, (time() / span) * 100)}%`;
    };
    tick();
    return () => cancelAnimationFrame(raf);
  }, [time, span]);
  return (
    <div className="cam-track" aria-label="Keys">
      {keys.length > 1 && (
        <span
          className="cam-span"
          style={{ left: `${(keys[0].t / span) * 100}%`, width: `${((keys[keys.length - 1].t - keys[0].t) / span) * 100}%` }}
        />
      )}
      {keys.map((k, i) => (
        <button
          key={k.t}
          className="cam-key"
          style={{ left: `${(k.t / span) * 100}%` }}
          onClick={() => onGoTo(k.t)}
          title={`Key ${i + 1} at ${k.t.toFixed(2)} s`}
          aria-label={`Go to key ${i + 1} at ${k.t.toFixed(2)} seconds`}
        />
      ))}
      <div className="cam-playhead" ref={headRef} />
    </div>
  );
}
