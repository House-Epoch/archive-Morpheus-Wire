import * as THREE from 'three';
import { mergeGeometries } from 'three/examples/jsm/utils/BufferGeometryUtils.js';
import { MATERIAL_REGISTRY } from '../core/registry.js';
import type { ComposedScope } from '../core/nesting.js';
import { formatCalloutCode, getStickerDimensions, getStickerSupports, type Frame, type ScopeNode, type Sticker } from '../core/schema.js';
import { resolvePlacement } from '../core/nesting.js';
import { buildStickerMesh, getProceduralMaterialTexture } from './hydration3D.js';
import { floorLookOf, tileRepeat, wallLookOf, type SurfaceLook } from './surface_look.js';
import { roofGeometry } from './roof3d.js';
import { buildMacro, buildTerrain, builtRects } from './terrain3d.js';
import { biomeColor, SEMANTIC_BRUSH_STYLES } from './surfaces.js';
import { DEFAULT_BODY_STYLE, SPXCharacterActor } from './SPXCharacterActor.js';
import { stairClimbsNorth } from './walk.js';
import { floorOpenings, TOP_PITCH, type Scopes, type ViewState, type WallMode } from './world.js';
import { aimAt, evalRig, sortedKeys, type CameraRig, type RigTargetPoint } from '../core/camera_rigs.js';
import { DOOR_H, firstClearPoint, personBlocksRay, portalBox, portalTagText, sampleBox, SILL_H } from './tag_anchor.js';
import { cameraMayHide } from './cameras.js';

const FOV = 40;
/** Where a person's tag can go, best first, so a framing that crops the feet or chest still tags them */
const TAG_BODY_PARTS = ['chest', 'head', 'hips', 'face', 'lhand', 'rhand', 'feet'] as const;
const SLAB = 0.12;
const STUB_H = 0.55;
const FURNITURE_GREY = new THREE.Color('#a9adb1');

const GROUND: Record<string, string> = {
  URBAN_CORE: '#b9b5ad',
  INTERIOR_SLAB: '#c4c6c8',
  TEMPERATE_GRASSLAND: '#a3ab96',
  LUSH_COASTAL: '#9aa792',
  OCEAN_DEEP: '#5d7f99',
};

type Side = 'N' | 'S' | 'W' | 'E';
const OUTWARD: Record<Side, [number, number]> = { N: [0, -1], S: [0, 1], W: [-1, 0], E: [1, 0] };

interface WallBucket {
  mesh: THREE.Mesh;
  /** Outward wall normal in active-scope plan coordinates */
  nx: number;
  nz: number;
}

/** A solid, matte architectural model of the composed world, framed by the shared ViewState */
export class WorldViewport {
  readonly renderer: THREE.WebGLRenderer;
  readonly scene = new THREE.Scene();
  readonly camera = new THREE.PerspectiveCamera(FOV, 1, 0.1, 5000);
  /** Straight-down view is orthographic so it matches the 2D plan exactly */
  readonly planCamera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 2000);
  private aspect = 1;
  private readonly root = new THREE.Group();
  private readonly sun = new THREE.DirectionalLight('#ffffff', 1.7);
  private readonly materials = new Map<string, THREE.Material>();
  private buckets: WallBucket[] = [];
  private occludables: THREE.Object3D[] = [];
  private readonly hiddenByCamera = new Set<THREE.Object3D>();
  private scatterMeshes: THREE.InstancedMesh[] = [];
  private fineStickers: Array<{ mesh: THREE.Object3D; sphere: THREE.Sphere }> = [];
  private readonly frustum = new THREE.Frustum();
  private readonly projScreenMatrix = new THREE.Matrix4();
  private lodFrameTick = 0;
  private view: ViewState = { cx: 0, cy: 0, span: 40, yaw: 0, pitch: TOP_PITCH };
  private targetY = 0;
  private wallMode: WallMode = 'up';
  private bodyStyle: 'mannequin' | 'pill' = DEFAULT_BODY_STYLE;
  private raf = 0;
  private readonly resizeObserver: ResizeObserver;
  private readonly raycaster = new THREE.Raycaster();
  private allScopes: Scopes = {};
  private roofOptions: RoofOptions = { show: true, hideOver: new Set() };
  private roofs: THREE.Mesh[] = [];
  /** The playing scene's cast: one rig per actor, posed every frame from the scene */
  private readonly actors = new Map<string, { rig: SPXCharacterActor; holder: THREE.Group; pose: ActorPose | null }>();
  private castMeta: Record<string, { calloutId?: string; descriptor?: string }> = {};
  private readonly calloutCodes = new Map<string, string>();
  private nextCalloutSeq = 0;
  private brushTagTargets: Array<{ key: string; code: string; label: string; desc: string; semantic: string; box: THREE.Box3 }> = [];
  private portalTagTargets: Array<{ key: string; code: string; label: string; desc: string; semantic: string; box: THREE.Box3; walls: THREE.Mesh[] }> = [];
  private poseSource: (() => Record<string, ActorPose>) | null = null;
  private sceneShotSource: (() => Shot | null) | null = null;
  /** Where the playing scene has moved props to (subject key -> 3D pose in the prop's scope) */
  private propSource: (() => Record<string, MovedPropPose>) | null = null;
  private readonly movedProps = new Map<string, { x: number; y: number; z: number; rx: number; ry: number; rz: number }>();
  private readonly boundVehicleScopes = new Map<string, { group: THREE.Group; baseMatrix: THREE.Matrix4; vehicleKey: string }>();
  /** The eased aim point of the rig being looked through */
  private aimEased: THREE.Vector3 | null = null;
  /** What the current framed shot is about: never cut away as if it were in the way */
  private focusObj: THREE.Object3D | null = null;
  /** The angle a framed shot settled on at its first frame, kept for the whole cut so it never flips */
  private frameSwing: { key: string; swing: number } | null = null;
  private aimRig: string | null = null;
  private lastSceneCut = '';
  private castMaxZ = Infinity;
  private readonly clock = new THREE.Clock();
  /** What the model camera is doing: the plan-mirrored view, free flight, a fixed shot or a follow rig */
  private shot: Shot = { kind: 'orbit' };
  private readonly fly = { pos: new THREE.Vector3(), yaw: 0, pitch: -20, fov: FOV + 15 };
  /** Free-flight speed in m/s, set with the mouse wheel; Shift triples it */
  private flySpeed = 6;
  /** Camera rigs placed in this scope, the clock that drives their keys, and their on-set markers */
  private rigs: CameraRig[] = [];
  private rigTime: () => number = () => 0;
  private activeRig: string | null = null;
  private readonly rigGroup = new THREE.Group();
  private readonly rigMarkers = new Map<string, RigMarker>();
  private markersHidden = false;
  /** Frame-stepped video capture: the live loop stands still and each step advances by exactly dt */
  private capturing: { elapsed: number; hidden: boolean } | null = null;
  /** Fly keys currently held (w a s d q e shift) */
  readonly keys = new Set<string>();
  /** Things a camera can follow or that can be selected: the visitor and every sticker */
  private readonly subjects = new Map<string, THREE.Object3D>();
  private selection: { key: string; box: THREE.BoxHelper } | null = null;
  private pendingSelect: string | null = null;
  private followPos: THREE.Vector3 | null = null;
  private readonly followVel = new THREE.Vector3();
  private readonly followLook = new THREE.Vector3();
  private readonly lookTarget = new THREE.Vector3();

  constructor(private readonly host: HTMLElement) {
    this.renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    host.appendChild(this.renderer.domElement);

    this.scene.background = new THREE.Color('#aeb2b6');
    this.scene.add(new THREE.HemisphereLight('#f5f6f7', '#7f858b', 1.25));
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0004;
    // Keeps large lit floors free of shadow-acne stripes at grazing sun angles
    this.sun.shadow.normalBias = 0.03;
    this.scene.add(this.sun, this.sun.target, this.root, this.rigGroup);

    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(host);
    this.resize();

    const loop = () => {
      this.raf = requestAnimationFrame(loop);
      const dt = Math.min(0.05, this.clock.getDelta());
      if (this.capturing) return;
      this.updateCast(dt);
      this.updateShot(dt);
      this.updateRigMarkers();
      this.selection?.box.update();
      this.render();
    };
    loop();
  }

  render() {
    this.updateWalls();
    this.updateCameraLOD();
    this.renderer.render(this.scene, this.activeCamera);
  }

  dispose() {
    cancelAnimationFrame(this.raf);
    this.resizeObserver.disconnect();
    this.setCast([], null);
    for (const m of this.rigMarkers.values()) disposeTree(m.root);
    this.rigMarkers.clear();
    this.clear();
    this.materials.forEach((m) => m.dispose());
    this.renderer.dispose();
    this.renderer.domElement.remove();
  }

  get width() {
    return this.host.clientWidth || 1;
  }

  get activeCamera(): THREE.Camera {
    if (this.shot.kind !== 'orbit') return this.camera;
    return this.view.pitch >= TOP_PITCH - 0.01 ? this.planCamera : this.camera;
  }

  get shotKind() {
    return this.shot.kind;
  }

  /** Switch camera: back to the plan-mirrored view, into free flight from wherever it is now, or onto a shot */
  setShot(shot: Shot) {
    if (shot.kind === 'fly' && this.shot.kind !== 'fly') {
      const pose = this.pose();
      this.fly.pos.set(pose.x, pose.z + SLAB, pose.y);
      this.fly.yaw = pose.yaw;
      this.fly.pitch = Math.max(-89, Math.min(89, pose.pitch));
      this.fly.fov = pose.fov;
    }
    const same = JSON.stringify(shot) === JSON.stringify(this.shot);
    if (!same && (shot.kind !== 'follow' || this.shot.kind !== 'follow' || shot.subject !== this.shot.subject)) this.followPos = null;
    this.shot = shot;
    if (shot.kind === 'orbit') this.setView(this.view);
  }

  /** Where the model camera is: plan x/y, height z above the floor, YXZ yaw/pitch in degrees, vertical fov */
  /** Captures a base64 PNG data URL of the current 3D viewport canvas */
  captureSnapshot(format = "image/png"): string {
    this.render();
    return this.renderer.domElement.toDataURL(format);
  }
  pose(): CameraPose {
    const cam = this.activeCamera as THREE.PerspectiveCamera;
    const e = new THREE.Euler().setFromQuaternion(cam.quaternion, 'YXZ');
    const r = (v: number) => Math.round(v * 100) / 100;
    return {
      x: r(cam.position.x),
      y: r(cam.position.z),
      z: r(cam.position.y - SLAB),
      yaw: r(THREE.MathUtils.radToDeg(e.y)),
      pitch: r(THREE.MathUtils.radToDeg(e.x)),
      fov: cam.isPerspectiveCamera ? Math.round(cam.fov) : FOV,
    };
  }

  /** Turn the flying camera (dragging looks around while flying or on a shot) */
  look(dx: number, dy: number) {
    if (this.shot.kind !== 'fly') this.setShot({ kind: 'fly' });
    this.fly.yaw -= dx * 0.25;
    this.fly.pitch = Math.max(-89, Math.min(89, this.fly.pitch - dy * 0.25));
  }

  /** Move the flying camera along its view */
  dolly(meters: number) {
    if (this.shot.kind !== 'fly') this.setShot({ kind: 'fly' });
    this.fly.pos.addScaledVector(this.forward(), meters);
  }

  /** Feet position and heading of a subject, in active-scope three.js space */
  subjectPose(key: string): { pos: THREE.Vector3; heading: number; size: number } | null {
    const actor = this.actors.get(key);
    if (actor) {
      const p = actor.pose;
      return p ? { pos: new THREE.Vector3(p.x, p.z + SLAB, p.y), heading: THREE.MathUtils.degToRad(p.headingDeg), size: 1.8 } : null;
    }
    const obj = this.subjects.get(key);
    if (!obj) return null;
    const pos = obj.getWorldPosition(new THREE.Vector3());
    const e = new THREE.Euler().setFromQuaternion(obj.getWorldQuaternion(new THREE.Quaternion()), 'YXZ');
    if (typeof obj.userData?.subjectSize === 'number') {
      return { pos, heading: e.y, size: obj.userData.subjectSize };
    }
    const size = new THREE.Box3().setFromObject(obj).getSize(new THREE.Vector3());
    return { pos, heading: e.y, size: Math.max(size.x, size.y, size.z, 0.5) };
  }

  /** The camera's offset from a subject in the subject's own frame: [behind, right, above] */
  offsetFrom(key: string): [number, number, number] | null {
    const s = this.subjectPose(key);
    if (!s) return null;
    const cam = this.activeCamera.position;
    const fwd = new THREE.Vector3(Math.sin(s.heading), 0, Math.cos(s.heading));
    const right = new THREE.Vector3(fwd.z, 0, -fwd.x);
    const d = cam.clone().sub(s.pos);
    const r = (v: number) => Math.round(v * 100) / 100;
    return [r(-d.dot(fwd)), r(d.dot(right)), r(d.y)];
  }

  /** The subject (a cast actor, a sticker, or a camera rig as `rig:<id>`) under a viewport pixel */
  pickSubject(clientX: number, clientY: number): string | undefined {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.activeCamera);
    const rigHit = this.raycaster.intersectObjects([...this.rigMarkers.values()].filter((m) => m.root.visible).map((m) => m.root), true)[0];
    for (let o: THREE.Object3D | null = rigHit?.object ?? null; o; o = o.parent) {
      if (o.userData.rigId) return `rig:${o.userData.rigId}`;
    }
    const targets = [...this.subjects.values()];
    for (const a of this.actors.values()) if (a.holder.visible) targets.push(a.holder);
    const hit = this.raycaster.intersectObjects(targets, true)[0];
    for (let o: THREE.Object3D | null = hit?.object ?? null; o; o = o.parent) {
      if (o.userData.subject) return o.userData.subject as string;
    }
    return undefined;
  }

  /**
   * Raycast for the 3D Drag-Pointer Target Whip: picks an actor body part (`<actor>:<part>`)
   * or a placed object/vehicle (`#<stickerId>`) directly under the cursor.
   */
  pickAimTarget(clientX: number, clientY: number): { aim: string; label: string } | null {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.activeCamera);
    const targets: THREE.Object3D[] = [...this.subjects.values()];
    for (const a of this.actors.values()) if (a.holder.visible) targets.push(a.holder);
    const hit = this.raycaster.intersectObjects(targets, true)[0];
    if (!hit) return null;
    for (let o: THREE.Object3D | null = hit.object; o; o = o.parent) {
      if (o.userData.subject) {
        const subjectKey = o.userData.subject as string;
        if (subjectKey.startsWith('actor:')) {
          const castId = subjectKey.slice('actor:'.length);
          const actor = this.actors.get(subjectKey);
          if (!actor) return { aim: `${castId}:head`, label: `${castId} (head)` };
          const parts = ['face', 'head', 'chest', 'hips', 'lhand', 'rhand', 'feet'] as const;
          let bestPart: string = 'head';
          let bestDist = Infinity;
          for (const part of parts) {
            const d = actor.rig.partWorld(part).distanceTo(hit.point);
            if (d < bestDist) {
              bestDist = d;
              bestPart = part;
            }
          }
          return { aim: `${castId}:${bestPart}`, label: `${castId} (${bestPart})` };
        }
        const shortId = subjectKey.includes('#') ? `#${subjectKey.split('#')[1]}` : subjectKey;
        const tag = o.userData.tag ?? {};
        return { aim: shortId, label: tag.label ? `${tag.label} (${shortId})` : shortId };
      }
    }
    return null;
  }

  setBodyStyle(style: 'mannequin' | 'pill') {
    this.bodyStyle = style;
    for (const a of this.actors.values()) {
      a.rig.setBodyStyle(style);
    }
  }

  getBodyStyle(): 'mannequin' | 'pill' {
    return this.bodyStyle;
  }

  setCastMeta(meta: Record<string, { calloutId?: string; descriptor?: string }>) {
    this.castMeta = meta;
    for (const [key, m] of Object.entries(meta)) {
      if (m.calloutId) this.calloutCodes.set(key, m.calloutId);
    }
  }

  private ensureCalloutCode(key: string, explicitCode?: string): string {
    if (explicitCode && /^[A-Z]\d{3}$/.test(explicitCode)) {
      this.calloutCodes.set(key, explicitCode);
      return explicitCode;
    }
    const existing = this.calloutCodes.get(key);
    if (existing) return existing;
    const used = new Set(this.calloutCodes.values());
    let code = formatCalloutCode(this.nextCalloutSeq++);
    while (used.has(code)) {
      code = formatCalloutCode(this.nextCalloutSeq++);
    }
    this.calloutCodes.set(key, code);
    return code;
  }

  /** Outline the selected subject */
  select(key: string | null) {
    if (this.selection?.key === key) return;
    if (this.selection) {
      this.scene.remove(this.selection.box);
      this.selection.box.geometry.dispose();
      this.selection = null;
    }
    const obj = key ? (this.actors.get(key)?.holder ?? this.subjects.get(key)) : undefined;
    if (!key) return;
    if (!obj) {
      this.pendingSelect = key;
      return;
    }
    const box = new THREE.BoxHelper(obj, 0x2f6e9e);
    (box.material as THREE.LineBasicMaterial).depthTest = false;
    box.renderOrder = 10;
    this.scene.add(box);
    this.selection = { key, box };
  }

  setView(view: ViewState, targetY = this.targetY) {
    this.view = view;
    this.targetY = targetY;
    // A flying camera or a shot keeps its own pose; the plan view only drives the orbit camera
    if (this.shot.kind !== 'orbit') return;
    const aspect = this.aspect;
    const yawRad = THREE.MathUtils.degToRad(view.yaw);
    const plan = this.planCamera;
    plan.left = -view.span / 2;
    plan.right = view.span / 2;
    plan.top = view.span / (2 * aspect);
    plan.bottom = -view.span / (2 * aspect);
    plan.position.set(view.cx, targetY + 600, view.cy);
    // Screen-up points north (-z), turned with the yaw like the perspective camera
    plan.up.set(-Math.sin(yawRad), 0, -Math.cos(yawRad));
    plan.lookAt(view.cx, targetY, view.cy);
    plan.updateProjectionMatrix();

    const hfov = 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(FOV / 2)) * aspect);
    const dist = view.span / 2 / Math.tan(hfov / 2);
    const p = THREE.MathUtils.degToRad(Math.min(TOP_PITCH, Math.max(12, view.pitch)));
    const y = THREE.MathUtils.degToRad(view.yaw);
    this.camera.position.set(
      view.cx + dist * Math.cos(p) * Math.sin(y),
      targetY + dist * Math.sin(p),
      view.cy + dist * Math.cos(p) * Math.cos(y)
    );
    this.camera.lookAt(view.cx, targetY, view.cy);
    this.camera.far = dist * 6 + 1000;
    this.camera.updateProjectionMatrix();

    const reach = Math.max(30, view.span * 0.9);
    this.sun.position.set(view.cx + reach * 0.45, targetY + reach * 1.1, view.cy + reach * 0.3);
    this.sun.target.position.set(view.cx, targetY, view.cy);
    const cam = this.sun.shadow.camera;
    cam.left = cam.bottom = -reach;
    cam.right = cam.top = reach;
    cam.far = reach * 4;
    cam.updateProjectionMatrix();
  }

  setWallMode(mode: WallMode) {
    this.wallMode = mode;
  }

  /** Scope under a viewport pixel, or undefined over empty ground */
  pick(clientX: number, clientY: number): string | undefined {
    const rect = this.renderer.domElement.getBoundingClientRect();
    const ndc = new THREE.Vector2(((clientX - rect.left) / rect.width) * 2 - 1, -((clientY - rect.top) / rect.height) * 2 + 1);
    this.raycaster.setFromCamera(ndc, this.activeCamera);
    for (const hit of this.raycaster.intersectObjects(this.root.children, true)) {
      let o: THREE.Object3D | null = hit.object;
      while (o && !o.userData.scopeId) o = o.parent;
      if (o && !o.userData.isGround) return o.userData.scopeId as string;
    }
    return undefined;
  }

  /**
   * The playing scene's cast: subject keys of its actors and a source of their poses each frame
   * (active-scope plan metres). Actors above `maxZ` (floors above the focused level) are hidden.
   */
  setCast(keys: string[], source: (() => Record<string, ActorPose>) | null, maxZ = Infinity) {
    this.poseSource = source;
    this.castMaxZ = maxZ;
    for (const [key, a] of this.actors) {
      if (keys.includes(key)) continue;
      this.scene.remove(a.holder);
      a.holder.traverse((o) => (o as THREE.Mesh).geometry?.dispose());
      this.actors.delete(key);
    }
    keys.forEach((key) => {
      this.ensureCalloutCode(key, this.castMeta[key]?.calloutId);
      if (this.actors.has(key)) return;
      const accent = CAST_ACCENTS[this.actors.size % CAST_ACCENTS.length];
      const rig = new SPXCharacterActor({
        id: key,
        accentColor: accent,
        suitColor: 0x4a4f55,
        limbColor: 0x5c6268,
        skinColor: 0xd8c4b0,
        bodyStyle: this.bodyStyle,
      });
      const holder = new THREE.Group();
      holder.add(rig.group);
      holder.userData.subject = key;
      rig.group.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (mesh.isMesh) mesh.castShadow = true;
      });
      holder.visible = false;
      // People are never cut away like a wall when they stand between the camera and the shot
      holder.userData.isCast = true;
      this.scene.add(holder);
      this.actors.set(key, { rig, holder, pose: null });
    });
  }

  /** Props the playing scene moves; each one returns to its world position when the scene stops moving it */
  setPropSource(source: (() => Record<string, MovedPropPose>) | null) {
    this.propSource = source;
    if (!source) this.updateProps();
  }

  private updateProps() {
    const moved = this.propSource?.() ?? {};
    for (const [key, home] of this.movedProps) {
      if (moved[key]) continue;
      const m = this.subjects.get(key);
      if (m) {
        m.position.set(home.x, home.y, home.z);
        m.rotation.set(home.rx, home.ry, home.rz, 'YXZ');
      }
      this.movedProps.delete(key);
    }
    for (const [key, p] of Object.entries(moved)) {
      const m = this.subjects.get(key);
      if (!m) continue;
      if (!this.movedProps.has(key)) {
        this.movedProps.set(key, {
          x: m.position.x,
          y: m.position.y,
          z: m.position.z,
          rx: m.rotation.x,
          ry: m.rotation.y,
          rz: m.rotation.z,
        });
      }
      const home = this.movedProps.get(key)!;
      m.position.set(p.x, p.z !== undefined ? SLAB + p.z : home.y, p.y);
      if (p.headingDeg !== undefined || p.pitchDeg !== undefined || p.bankDeg !== undefined) {
        m.rotation.set(
          THREE.MathUtils.degToRad(p.pitchDeg ?? 0),
          THREE.MathUtils.degToRad(p.headingDeg ?? THREE.MathUtils.radToDeg(home.ry)),
          THREE.MathUtils.degToRad(-(p.bankDeg ?? 0)),
          'YXZ'
        );
      }
    }
    // Synchronize any vehicle-interior scope groups bound to moving/flying vehicles
    for (const [, bound] of this.boundVehicleScopes) {
      const pose = moved[bound.vehicleKey];
      const home = this.movedProps.get(bound.vehicleKey);
      if (!pose || !home) {
        bound.group.matrix.copy(bound.baseMatrix);
        bound.group.matrixWorldNeedsUpdate = true;
        continue;
      }
      const dx = pose.x - home.x;
      const dz = pose.y - home.z;
      const dy = (pose.z !== undefined ? SLAB + pose.z : home.y) - home.y;
      const offsetMat = new THREE.Matrix4().makeTranslation(dx, dy, dz);
      if (pose.headingDeg !== undefined || pose.pitchDeg !== undefined || pose.bankDeg !== undefined) {
        const rot = new THREE.Matrix4().makeRotationFromEuler(
          new THREE.Euler(
            THREE.MathUtils.degToRad(pose.pitchDeg ?? 0),
            THREE.MathUtils.degToRad((pose.headingDeg ?? 0) - THREE.MathUtils.radToDeg(home.ry)),
            THREE.MathUtils.degToRad(-(pose.bankDeg ?? 0)),
            'YXZ'
          )
        );
        const pivot = new THREE.Matrix4().makeTranslation(pose.x, pose.z !== undefined ? SLAB + pose.z : home.y, pose.y);
        const unpivot = new THREE.Matrix4().makeTranslation(-pose.x, -(pose.z !== undefined ? SLAB + pose.z : home.y), -pose.y);
        offsetMat.premultiply(unpivot).premultiply(rot).premultiply(pivot);
      }
      bound.group.matrix.copy(bound.baseMatrix).premultiply(offsetMat);
      bound.group.matrixWorldNeedsUpdate = true;
    }
  }

  setSceneShot(source: (() => Shot | null) | null) {
    this.sceneShotSource = source;
  }

  /**
   * Camera rigs in this scope and the clock that drives their keys. Each rig gets an on-set
   * marker: a camera body with its field of view, on tripod legs, on a dolly cart and track, or
   * as a flying rig with its flight path; key poses show as ghosted cameras.
   */
  setRigs(rigs: CameraRig[], time: () => number, activeId: string | null) {
    this.rigs = rigs;
    this.rigTime = time;
    this.activeRig = activeId;
    for (const m of this.rigMarkers.values()) disposeTree(m.root);
    this.rigMarkers.clear();
    this.rigGroup.clear();
    for (const rig of rigs) {
      const marker = buildRigMarker(rig, rig.id === activeId);
      this.rigGroup.add(marker.root);
      this.rigMarkers.set(rig.id, marker);
    }
    this.updateRigMarkers();
  }

  /** Mouse wheel while flying: up is faster, down is slower (0.5 to 80 m/s) */
  adjustFlySpeed(deltaY: number): number {
    this.flySpeed = Math.min(80, Math.max(0.5, this.flySpeed * Math.pow(0.9985, deltaY)));
    return this.flySpeed;
  }

  /** Set the lens of the camera you are flying (vertical degrees) */
  setLens(fov: number) {
    if (this.shot.kind !== 'fly') this.setShot({ kind: 'fly' });
    this.fly.fov = fov;
  }

  /**
   * Render one clean frame at an exact size from the current shot: no camera markers, no
   * selection outline, follow cameras snapped onto their mark. Returns a PNG data URL.
   */
  captureFrame(width: number, height: number): string {
    const hidden = this.markersHidden;
    this.markersHidden = true;
    const box = this.selection?.box;
    if (box) box.visible = false;
    this.followPos = null;
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height, false);
    this.aspect = width / height;
    this.camera.aspect = this.aspect;
    this.setView(this.view);
    try {
      this.updateCast(0);
      this.updateShot(1 / 30);
      this.updateRigMarkers();
      this.render();
      return this.renderer.domElement.toDataURL('image/png');
    } finally {
      this.markersHidden = hidden;
      if (box) box.visible = true;
      this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
      this.resize();
    }
  }

  /**
   * Start a frame-stepped capture at an exact size. Until endCapture() the live loop stops
   * advancing the cast and camera; stepCapture(dt) moves walk cycles, pose blends and follow-camera
   * damping by exactly dt, so a video's motion matches its scene clock however slow frames save.
   */
  beginCapture(width: number, height: number) {
    this.capturing = { elapsed: 0, hidden: this.markersHidden };
    this.markersHidden = true;
    if (this.selection) this.selection.box.visible = false;
    this.followPos = null;
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height, false);
    this.aspect = width / height;
    this.camera.aspect = this.aspect;
    this.setView(this.view);
  }

  /** Advance one video frame by dt seconds and return it as a JPEG data URL */
  stepCapture(dt: number, quality = 0.92): string {
    if (!this.capturing) throw new Error('stepCapture() needs beginCapture() first');
    this.capturing.elapsed += dt;
    this.updateCast(dt);
    this.updateShot(dt);
    this.updateRigMarkers();
    this.render();
    return this.renderer.domElement.toDataURL('image/jpeg', quality);
  }

  endCapture() {
    if (!this.capturing) return;
    this.markersHidden = this.capturing.hidden;
    this.capturing = null;
    if (this.selection) this.selection.box.visible = true;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    this.resize();
  }

  /**
   * Camera-aware tag candidates: every cast member and placed thing whose surface this camera sees
   * right now (in frame, big enough to read, not hidden behind world geometry), in pixel coords of
   * a width x height frame. Call after a capture step so the camera is posed for that frame.
   */
  tagCandidates(width: number, height: number, names: Record<string, string> = {}, minAreaPx = 64) {
    const cam = this.activeCamera as THREE.PerspectiveCamera;
    const aspect = cam.isPerspectiveCamera ? cam.aspect : null;
    if (aspect !== null) {
      cam.aspect = width / height;
      cam.updateProjectionMatrix();
    }
    cam.updateMatrixWorld();
    try {
      return this.tagCandidatesFrom(cam, width, height, names, minAreaPx);
    } finally {
      if (aspect !== null) {
        cam.aspect = aspect;
        cam.updateProjectionMatrix();
      }
    }
  }

  private tagCandidatesFrom(cam: THREE.PerspectiveCamera, width: number, height: number, names: Record<string, string>, minAreaPx: number) {
    const box = new THREE.Box3();
    const centre = new THREE.Vector3();
    const v = new THREE.Vector3();
    const people = [...this.actors]
      .filter(([, a]) => a.holder.visible && a.pose)
      .map(([key, a]) => ({ key, feet: a.rig.partWorld('feet'), head: a.rig.partWorld('head') }));
    const shown = (o: THREE.Object3D | null) => {
      for (let p = o; p; p = p.parent) if (!p.visible) return false;
      return true;
    };
    const inFrame = (p: THREE.Vector3) => {
      v.copy(p).project(cam);
      if (v.z > 1) return false;
      const px = ((v.x + 1) / 2) * width;
      const py = ((1 - v.y) / 2) * height;
      return px >= 4 && px <= width - 4 && py >= 4 && py <= height - 4;
    };
    const blockedFor = (p: THREE.Vector3, selfKey: string, self: THREE.Object3D | null) => {
      // People stand outside the world root, so they are checked apart from it
      if (people.some((other) => other.key !== selfKey && personBlocksRay(cam.position, p, other))) return true;
      const dir = p.clone().sub(cam.position);
      const dist = dir.length();
      this.raycaster.set(cam.position, dir.normalize());
      this.raycaster.far = dist;
      const hit = this.raycaster.intersectObjects(this.root.children, true).find((h) => shown(h.object) && !(self && isInside(h.object, self)));
      this.raycaster.far = Infinity;
      return Boolean(hit && hit.distance < dist - 0.35);
    };
    const entries: Array<{ key: string; obj: THREE.Object3D; person: boolean }> = [
      ...[...this.actors].filter(([, a]) => a.holder.visible && a.pose).map(([key, a]) => ({ key, obj: a.holder as THREE.Object3D, person: true })),
      ...[...this.subjects].map(([key, obj]) => ({ key, obj, person: false })),
    ];
    const out: Array<{
      id: string;
      code: string;
      label: string;
      description: string;
      descriptor: string;
      kind: 'person' | 'object';
      role: string;
      semanticId: string;
      proj: { x: number; y: number };
      x: number;
      y: number;
      area: number;
    }> = [];
    for (const { key, obj, person } of entries) {
      if (!shown(obj)) continue;
      // A posed body is measured from its bones: the bounding box of a skinned mesh does not follow the pose
      const rig = person ? this.actors.get(key)?.rig : null;
      if (rig) {
        box.makeEmpty();
        for (const part of TAG_BODY_PARTS) box.expandByPoint(rig.partWorld(part));
        box.expandByScalar(0.2);
      } else {
        visibleBox(obj, box);
      }
      if (box.isEmpty()) continue;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, front = 0;
      for (let i = 0; i < 8; i++) {
        v.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).project(cam);
        if (v.z > 1) continue;
        front++;
        const px = ((v.x + 1) / 2) * width;
        const py = ((1 - v.y) / 2) * height;
        x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
      }
      if (!front) continue;
      const cx0 = Math.max(0, x0), cx1 = Math.min(width, x1), cy0 = Math.max(0, y0), cy1 = Math.min(height, y1);
      const area = Math.max(0, cx1 - cx0) * Math.max(0, cy1 - cy0);
      // Tiny things and things that fill the frame (a floor, a wall) are not tagged, unless they are what
      // the shot is about: a far figure on a balcony is still the subject of its shot
      const focus = obj === this.focusObj;
      if (!focus && (area < minAreaPx || (!person && area > width * height * 0.9))) continue;
      if (focus && area <= 0) continue;
      // Anchor on a part of the thing the camera can see; people at chest height when it shows
      const blocked = (p: THREE.Vector3) => blockedFor(p, key, obj);
      // A prop's box holds empty space (under a table top), so a tag only goes where the ray meets the prop itself
      const missesItself = (p: THREE.Vector3) => {
        this.raycaster.set(cam.position, p.clone().sub(cam.position).normalize());
        return this.raycaster.intersectObject(obj, true).length === 0;
      };
      const anchor = rig
        ? firstClearPoint(TAG_BODY_PARTS.map((part) => rig.partWorld(part)), inFrame, blocked)
        : firstClearPoint(sampleBox(box), inFrame, (p) => missesItself(p) || blocked(p));
      if (!anchor) continue;
      v.copy(anchor).project(cam);
      const x = ((v.x + 1) / 2) * width;
      const y = ((1 - v.y) / 2) * height;
      const tag = obj.userData.tag ?? {};
      const castId = key.replace(/^actor:/, '');
      const meta = person ? this.castMeta[key] : undefined;
      const code = this.ensureCalloutCode(key, person ? meta?.calloutId : tag.code);
      const desc = person ? meta?.descriptor || 'person, cast member' : tag.desc ?? '';
      out.push({
        id: key,
        code,
        label: person ? names[key] ?? castId.replace(/_/g, ' ') : tag.label ?? key.replace(/^.*#/, ''),
        description: desc,
        descriptor: desc,
        kind: person ? 'person' : 'object',
        role: person ? 'person' : 'furnishing',
        semanticId: person ? `actor.${castId}` : tag.semantic ?? 'object',
        proj: { x, y },
        x,
        y,
        area,
      });
    }
    // Doors and windows are gaps in a wall with no mesh of their own, and go when that wall comes away
    for (const po of this.portalTagTargets) {
      if (po.walls.some((w) => !shown(w))) continue;
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, front = 0;
      for (let i = 0; i < 8; i++) {
        v.set(i & 1 ? po.box.max.x : po.box.min.x, i & 2 ? po.box.max.y : po.box.min.y, i & 4 ? po.box.max.z : po.box.min.z).project(cam);
        if (v.z > 1) continue;
        front++;
        const px = ((v.x + 1) / 2) * width;
        const py = ((1 - v.y) / 2) * height;
        x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
      }
      if (!front) continue;
      const area = Math.max(0, Math.min(width, x1) - Math.max(0, x0)) * Math.max(0, Math.min(height, y1) - Math.max(0, y0));
      if (area < minAreaPx) continue;
      const anchor = firstClearPoint(sampleBox(po.box), inFrame, (p) => blockedFor(p, po.key, null));
      if (!anchor) continue;
      v.copy(anchor).project(cam);
      const x = ((v.x + 1) / 2) * width;
      const y = ((1 - v.y) / 2) * height;
      out.push({
        id: po.key,
        code: po.code,
        label: po.label,
        description: po.desc,
        descriptor: po.desc,
        kind: 'object',
        role: 'furnishing',
        semanticId: po.semantic,
        proj: { x, y },
        x,
        y,
        area,
      });
    }
    // Include painted semantic brush / zone regions as unified single-tag callouts when visible
    for (const br of this.brushTagTargets) {
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, front = 0;
      for (let i = 0; i < 8; i++) {
        v.set(i & 1 ? br.box.max.x : br.box.min.x, i & 2 ? br.box.max.y : br.box.min.y, i & 4 ? br.box.max.z : br.box.min.z).project(cam);
        if (v.z > 1) continue;
        front++;
        const px = ((v.x + 1) / 2) * width;
        const py = ((1 - v.y) / 2) * height;
        x0 = Math.min(x0, px); x1 = Math.max(x1, px); y0 = Math.min(y0, py); y1 = Math.max(y1, py);
      }
      if (!front) continue;
      const cx0 = Math.max(0, x0), cx1 = Math.min(width, x1), cy0 = Math.max(0, y0), cy1 = Math.min(height, y1);
      const area = Math.max(0, cx1 - cx0) * Math.max(0, cy1 - cy0);
      if (area < minAreaPx * 2 || area > width * height * 0.92) continue;
      br.box.getCenter(centre);
      v.copy(centre).project(cam);
      if (v.z > 1) continue;
      const x = Math.min(cx1 - 8, Math.max(cx0 + 8, ((v.x + 1) / 2) * width));
      const y = Math.min(cy1 - 8, Math.max(cy0 + 8, ((1 - v.y) / 2) * height));
      out.push({
        id: br.key,
        code: br.code,
        label: br.label,
        description: br.desc,
        descriptor: br.desc,
        kind: 'object',
        role: 'region',
        semanticId: br.semantic,
        proj: { x, y },
        x,
        y,
        area: Math.min(area, 4800),
      });
    }
    return out;
  }

  private readonly resolveRigTarget = (aimSpec: string): RigTargetPoint | null => {
    const pt = this.targetPoint(aimSpec);
    if (!pt) return null;
    const facing = this.facingOf(aimSpec);
    const yaw = THREE.MathUtils.radToDeg(Math.atan2(-facing.x, -facing.z));
    return { x: pt.x, y: pt.z, z: pt.y - SLAB, yaw };
  };

  private updateRigMarkers() {
    if (!this.rigMarkers.size) return;
    const t = this.rigTime();
    const viewing = this.shot.kind === 'rig' ? this.shot.id : null;
    const camPos = this.camera.position;
    for (const rig of this.rigs) {
      const m = this.rigMarkers.get(rig.id);
      if (!m) continue;
      const p = evalRig(rig, t, this.resolveRigTarget);
      const head = new THREE.Vector3(p.x, p.z + SLAB, p.y);
      // Hidden while you look through it, or while the camera sits inside it
      m.root.visible = !this.markersHidden && rig.id !== viewing && head.distanceTo(camPos) > 0.6;
      m.head.position.copy(head);
      m.head.rotation.set(THREE.MathUtils.degToRad(p.pitch), THREE.MathUtils.degToRad(p.yaw), 0, 'YXZ');
      m.frustum.scale.set(Math.tan(THREE.MathUtils.degToRad(p.fov / 2)) * (16 / 9), Math.tan(THREE.MathUtils.degToRad(p.fov / 2)), 1);
      const height = Math.max(0.05, p.z);
      if (m.stand) {
        m.stand.position.set(p.x, SLAB, p.y);
        m.stand.scale.set(1, height, 1);
      }
      if (m.cart) m.cart.position.set(p.x, SLAB, p.y);
    }
  }

  build(scopes: ComposedScope[], rootDepth: number, allScopes: Scopes = {}, roofs: RoofOptions = { show: true, hideOver: new Set() }) {
    this.allScopes = allScopes;
    this.roofOptions = roofs;
    this.clear();
    for (const entry of scopes) {
      const t = entry.transform;
      const group = new THREE.Group();
      group.matrixAutoUpdate = false;
      group.matrix.set(t.a, 0, t.c, t.e, 0, 1, 0, t.z, t.b, 0, t.d, t.f, 0, 0, 0, 1);
      group.userData.scopeId = entry.scope.id;
      this.root.add(group);
      this.buildScope(entry, group, entry.depth === rootDepth);
      const bindVehicle = entry.bindVehicle ?? entry.scope.bindVehicle;
      if (bindVehicle) {
        const vehicleKey = bindVehicle.includes('#')
          ? bindVehicle
          : [...this.subjects.keys()].find((k) => k.endsWith(`#${bindVehicle}`)) ?? bindVehicle;
        this.boundVehicleScopes.set(entry.scope.id, {
          group,
          baseMatrix: group.matrix.clone(),
          vehicleKey,
        });
      }
    }
    this.root.traverse((o) => {
      const inst = o as THREE.InstancedMesh;
      if (inst.isInstancedMesh && inst.userData?.scatterLOD) {
        this.scatterMeshes.push(inst);
      }
    });
  }

  private resize() {
    // A capture owns the canvas size: the page relaying out mid-video must not change the frame
    if (this.capturing) return;
    const w = this.host.clientWidth || 1;
    const h = this.host.clientHeight || 1;
    this.renderer.setSize(w, h);
    this.aspect = w / h;
    this.camera.aspect = this.aspect;
    this.setView(this.view);
  }

  private clear() {
    this.root.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (!mesh.isMesh) return;
      mesh.geometry.dispose();
      const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
      mats.forEach((m) => {
        if (![...this.materials.values()].includes(m)) m.dispose();
      });
    });
    this.root.clear();
    this.buckets = [];
    this.occludables = [];
    this.hiddenByCamera.clear();
    this.scatterMeshes = [];
    this.fineStickers = [];
    this.brushTagTargets = [];
    this.portalTagTargets = [];
    this.boundVehicleScopes.clear();
    this.roofs = [];
    this.subjects.clear();
    // Live data refreshes rebuild the scene; keep the selection across them
    const kept = this.selection?.key ?? this.pendingSelect;
    this.select(null);
    this.pendingSelect = kept ?? null;
  }

  /** The material of one wall or floor of this size, from its look */
  private surfaceMaterial(look: SurfaceLook, flat: string, roughness: number, across: number, up: number): THREE.Material {
    if (look.kind === 'glass') {
      return new THREE.MeshStandardMaterial({ color: '#bcd7e6', transparent: true, opacity: 0.22, roughness: 0.08, metalness: 0.3, depthWrite: false });
    }
    if (look.kind === 'flat') return this.material(flat, roughness);
    const map = getProceduralMaterialTexture(look.pattern, look.color, look.accent).clone();
    map.repeat.set(...tileRepeat(across, up));
    map.needsUpdate = true;
    return new THREE.MeshStandardMaterial({ color: '#ffffff', map, roughness });
  }

  private material(color: string, roughness = 0.9, metalness = 0): THREE.Material {
    const key = `${color}|${roughness}|${metalness}`;
    let m = this.materials.get(key);
    if (!m) {
      m = new THREE.MeshStandardMaterial({ color, roughness, metalness });
      this.materials.set(key, m);
    }
    return m;
  }

  /** Merge the geometries per material into one mesh each */
  private addMerged(target: THREE.Group, byMat: Map<string, THREE.BufferGeometry[]>, receive = true, cast = false) {
    byMat.forEach((geos, key) => {
      if (!geos.length) return;
      const [color, rough, metal] = key.split('|');
      const mesh = new THREE.Mesh(mergeGeometries(geos), this.material(color, Number(rough), Number(metal)));
      geos.forEach((g) => g.dispose());
      mesh.receiveShadow = receive;
      mesh.castShadow = cast;
      target.add(mesh);
    });
  }

  private buildScope({ scope, transform: t, filledSlots: filled }: ComposedScope, group: THREE.Group, isRoot: boolean) {
    // The outermost scope lays the ground: biome terrain for a world (or anything with regions),
    // a flat slab otherwise. Painted areas, zones, world edges and routes sit on top of it.
    let heightAt = (_x: number, _y: number) => 0;
    if (isRoot && (scope.tag === 'World' || (scope.regions?.length ?? 0) > 0)) {
      const terrain = buildTerrain(scope, builtRects(scope));
      terrain.group.traverse((o) => (o.userData = { scopeId: scope.id, isGround: true }));
      group.add(terrain.group);
      heightAt = terrain.heightAt;
    } else if (isRoot) {
      const ground = new THREE.Mesh(
        new THREE.BoxGeometry(scope.w, 0.3, scope.d),
        this.material(GROUND[scope.baseBiome] || biomeColor(scope.baseBiome), 1)
      );
      ground.position.set(scope.w / 2, -0.15, scope.d / 2);
      ground.receiveShadow = true;
      ground.userData = { scopeId: scope.id, isGround: true };
      group.add(ground);
    }
    group.add(buildMacro(scope, heightAt, (c, r = 0.9, m = 0) => this.material(c, r, m)));

    // Register unified callout tags for painted semantic brush regions and zones
    const scopeMat = group.matrix;
    for (const r of scope.brushRegions || []) {
      const style = r.brush ? SEMANTIC_BRUSH_STYLES[r.brush] : undefined;
      if (!style && !r.calloutId && !r.descriptor) continue;
      if (!r.polygon.length) continue;
      const key = `${scope.id}#brush:${r.id}`;
      const code = this.ensureCalloutCode(key, r.calloutId);
      let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
      for (const [px, py] of r.polygon) {
        x0 = Math.min(x0, px); x1 = Math.max(x1, px);
        y0 = Math.min(y0, py); y1 = Math.max(y1, py);
      }
      const b = new THREE.Box3(
        new THREE.Vector3(x0, 0, y0),
        new THREE.Vector3(x1, 2.5, y1)
      ).applyMatrix4(scopeMat);
      this.brushTagTargets.push({
        key,
        code,
        label: r.label || style?.label || r.brush || r.fill,
        desc: r.descriptor || style?.label || r.fill,
        semantic: r.brush ? `brush.${r.brush}` : `region.${r.fill}`,
        box: b,
      });
    }
    for (const z of scope.zones || []) {
      const style = z.brush ? SEMANTIC_BRUSH_STYLES[z.brush] : undefined;
      if (!style && !z.calloutId && !z.descriptor) continue;
      const key = `${scope.id}#zone:${z.id}`;
      const code = this.ensureCalloutCode(key, z.calloutId);
      let x0 = z.x, y0 = z.y, x1 = z.x + (z.w ?? 4), y1 = z.y + (z.d ?? 4);
      if (z.shape === 'circle' && z.r) {
        x0 = z.x - z.r; x1 = z.x + z.r;
        y0 = z.y - z.r; y1 = z.y + z.r;
      } else if (z.polygon && z.polygon.length) {
        x0 = Infinity; y0 = Infinity; x1 = -Infinity; y1 = -Infinity;
        for (const [px, py] of z.polygon) {
          x0 = Math.min(x0, px); x1 = Math.max(x1, px);
          y0 = Math.min(y0, py); y1 = Math.max(y1, py);
        }
      }
      const b = new THREE.Box3(new THREE.Vector3(x0, 0, y0), new THREE.Vector3(x1, 2.5, y1)).applyMatrix4(scopeMat);
      this.brushTagTargets.push({
        key,
        code,
        label: style?.label || z.brush || z.zoneType,
        desc: z.descriptor || style?.label || z.zoneType,
        semantic: z.brush ? `brush.${z.brush}` : `zone.${z.zoneType}`,
        box: b,
      });
    }

    // A floor is one continuous slab across the building, open only at stairwells and voids
    if (scope.tag === 'Floor') {
      const outline = new THREE.Shape([
        new THREE.Vector2(0, 0),
        new THREE.Vector2(scope.w, 0),
        new THREE.Vector2(scope.w, scope.d),
        new THREE.Vector2(0, scope.d),
      ]);
      for (const o of floorOpenings(scope)) {
        outline.holes.push(
          new THREE.Path([
            new THREE.Vector2(o.x, o.y),
            new THREE.Vector2(o.x, o.y + o.d),
            new THREE.Vector2(o.x + o.w, o.y + o.d),
            new THREE.Vector2(o.x + o.w, o.y),
          ])
        );
        // Waist-high rails along the long sides of every opening
        const rail = this.material('#8f9aa3', 0.4, 0.2);
        const along = o.w >= o.d;
        const sides = along
          ? [[o.x + o.w / 2, o.y], [o.x + o.w / 2, o.y + o.d]]
          : [[o.x, o.y + o.d / 2], [o.x + o.w, o.y + o.d / 2]];
        for (const [rx, rz] of sides) {
          const r = new THREE.Mesh(new THREE.BoxGeometry(along ? o.w : 0.06, 1, along ? 0.06 : o.d), rail);
          r.position.set(rx, SLAB + 0.5, rz);
          r.castShadow = true;
          group.add(r);
        }
      }
      // Shape space (x, y) -> plan (x, z); extruded downward from the floor surface
      const slab = new THREE.Mesh(
        new THREE.ExtrudeGeometry(outline, { depth: 0.3, bevelEnabled: false }).rotateX(Math.PI / 2).translate(0, SLAB * 0.5, 0),
        this.material(GROUND.INTERIOR_SLAB, 0.95)
      );
      slab.castShadow = true;
      slab.receiveShadow = true;
      group.add(slab);
    }

    const surfaces = new Map<string, THREE.BufferGeometry[]>();
    const put = (map: Map<string, THREE.BufferGeometry[]>, key: string, g: THREE.BufferGeometry) => {
      if (!map.has(key)) map.set(key, []);
      map.get(key)!.push(g);
    };
    const box = (w: number, h: number, d: number, x: number, y: number, z: number) =>
      new THREE.BoxGeometry(w, h, d).translate(x, y, z);

    // Walls grouped by facing and material, so the cutaway can lower the ones facing the camera
    for (const f of scope.frames || []) {
      if (filled.has(f.id)) continue;
      // A landing is the top of a stair from below: it is the opening, not a pad
      if (f.isLanding || f.fill === 'ceiling_cutout_void') continue;
      const mat = MATERIAL_REGISTRY[f.fill];
      const isWater = f.fill.includes('water');
      const floorKey = `${f.color || mat?.color || '#c9c3b8'}|${isWater ? 0.25 : 0.9}|${isWater ? 0.15 : 0}`;
      if (f.isVerticalConnector) {
        // A full floor-to-floor flight between this floor and the one it links; going down sinks below
        // the slab. It climbs toward the end that meets a hallway upstairs (the walker uses the same rule)
        const total = stairRise(scope, f);
        const other = f.childScope ? this.allScopes[f.childScope] : undefined;
        const climbsNorth = other ? stairClimbsNorth(total > 0 ? scope : other, total > 0 ? other : scope, f) : true;
        const lowZ = Math.min(0, total);
        const steps = Math.max(8, Math.round(Math.abs(total) / 0.18));
        const tread = f.d / steps;
        for (let s = 0; s < steps; s++) {
          const top = SLAB + lowZ + (Math.abs(total) * (s + 1)) / steps;
          const h = Math.min(Math.abs(total) / steps * 3, top - (SLAB + lowZ) + 0.1);
          const along = (s + 0.5) * tread;
          put(surfaces, '#9ea3a8|0.8|0', box(f.w * 0.9, h, tread, f.x + f.w / 2, top - h / 2, climbsNorth ? f.y + f.d - along : f.y + along));
        }
        continue;
      }
      const floorLook = floorLookOf(f, mat);
      if (floorLook.kind === 'flat') put(surfaces, floorKey, box(f.w, SLAB, f.d, f.x + f.w / 2, isWater ? -0.05 : SLAB / 2, f.y + f.d / 2));
      else {
        const floor = new THREE.Mesh(box(f.w, SLAB, f.d, f.x + f.w / 2, SLAB / 2, f.y + f.d / 2), this.surfaceMaterial(floorLook, floorKey, 0.8, f.w, f.d));
        floor.receiveShadow = true;
        group.add(floor);
      }

      if (f.stroke === 'none') continue;

      const stroke = MATERIAL_REGISTRY[f.stroke] || MATERIAL_REGISTRY.wall_drywall;
      const h = f.enclosure === 'outdoor_deck' ? 1.1 : f.heightZ || stroke.defaultHeightZ || 3;
      const th = Math.max(0.12, stroke.defaultThickness || 0.14);
      const railing = f.stroke.startsWith('railing_');
      const portalWalls = new Map<Side, THREE.Mesh[]>();
      for (const p of f.portals || []) {
        const key = `${scope.id}#portal:${p.id}`;
        const walls: THREE.Mesh[] = [];
        if (!portalWalls.has(p.edge as Side)) portalWalls.set(p.edge as Side, walls);
        const { label, desc } = portalTagText(p);
        this.portalTagTargets.push({
          key,
          code: this.ensureCalloutCode(key, p.calloutId),
          label,
          desc,
          semantic: p.type,
          box: portalBox(f, p).translate(new THREE.Vector3(0, SLAB, 0)).applyMatrix4(group.matrix),
          walls: portalWalls.get(p.edge as Side)!,
        });
      }
      (['N', 'S', 'W', 'E'] as Side[]).forEach((side) => {
        for (const g of railing ? railingSegments(f, side, h) : wallSegments(f, side, h, th)) {
          const look = wallLookOf(stroke, { railing });
          g.computeBoundingBox();
          const size = g.boundingBox!.getSize(new THREE.Vector3());
          const mesh = new THREE.Mesh(g, this.surfaceMaterial(look, stroke.color, 0.85, Math.max(size.x, size.z), size.y));
          portalWalls.get(side)?.push(mesh);
          mesh.castShadow = look.casts;
          mesh.receiveShadow = true;
          mesh.userData = { occludableRoot: mesh, isWall: true, frameId: f.id, side };
          group.add(mesh);
          const [nx, nz] = OUTWARD[side];
          this.buckets.push({ mesh, nx: t.a * nx + t.c * nz, nz: t.b * nx + t.d * nz });
          this.occludables.push(mesh);
        }
      });
    }
    this.addMerged(group, surfaces);

    this.buildShellsAndRoofs(scope, group, filled);

    for (const s of scope.stickers || []) {
      const m = buildStickerMesh(s, 'LIT', false);
      // A stacked prop rests on its support's real top (or the highest support when resting across multiple crates/tables)
      const supportIds = getStickerSupports(s);
      const supportHeights = supportIds
        .map((sid) => (scope.stickers || []).find((o) => o.id === sid))
        .filter((o): o is Sticker => Boolean(o))
        .map((o) => (o.z ?? 0) + getStickerDimensions(o).h);
      const baseElev =
        SLAB +
        (supportIds.length > 0
          ? supportHeights.length > 0
            ? Math.max(...supportHeights)
            : s.z ?? 0.75
          : s.z ?? 0);
      m.position.set(s.x, baseElev, s.y);
      m.traverse((o) => {
        const mesh = o as THREE.Mesh;
        if (!mesh.isMesh) return;
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        // Furniture reads as part of a grey model: keep its hue, drop most of its saturation
        const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        mats.forEach((mt) => !mt.userData?.keepColor && (mt as THREE.MeshStandardMaterial).color?.lerp(FURNITURE_GREY, 0.18));
      });
      // Every sticker can be selected and followed by a camera
      const key = `${scope.id}#${s.id}`;
      const code = this.ensureCalloutCode(key, s.calloutId);
      m.userData.subject = key;
      // What the camera-aware tag legend says about this thing
      m.userData.tag = {
        code,
        label: s.label || s.type.replace(/_/g, ' ').toLowerCase(),
        semantic: s.type,
        desc: s.descriptor || s.assetPrompt || '',
      };
      m.userData.occludableRoot = m;
      m.traverse((o) => { o.userData.occludableRoot = m; });
      this.subjects.set(key, m);
      this.occludables.push(m);
      group.add(m);
      const dims = getStickerDimensions(s);
      const maxDim = Math.max(dims.w, dims.d, dims.h);
      if (maxDim < 1.35) {
        const worldCenter = new THREE.Vector3(s.x, baseElev + dims.h / 2, s.y).applyMatrix4(group.matrix);
        this.fineStickers.push({ mesh: m, sphere: new THREE.Sphere(worldCenter, maxDim * 0.85) });
      }
    }

    // Register scope.actors so static actors in the place can be rendered and targeted even without an active scene
    for (const a of scope.actors || []) {
      const key = `${scope.id}#${a.id}`;
      if (this.subjects.has(key)) continue;
      const actorSticker: Sticker = {
        id: a.id,
        type: a.type || 'ACTOR_PERSON',
        x: a.x,
        y: a.y,
        z: a.z ?? 0,
        facing: a.facing || 'S',
        layer: 'L5',
        label: a.name || a.id,
      };
      const m = buildStickerMesh(actorSticker, 'LIT', false);
      m.position.set(a.x, SLAB + (a.z ?? 0), a.y);
      const code = this.ensureCalloutCode(key, undefined);
      m.userData.subject = key;
      m.userData.tag = {
        code,
        label: a.name || a.id,
        semantic: a.type || 'ACTOR_PERSON',
        desc: a.poseBase || '',
      };
      this.subjects.set(key, m);
      group.add(m);
    }

    // Register frame and scope anchors so spatial_camera_shots can also target rooms or place overviews
    for (const f of scope.frames || []) {
      const key = `${scope.id}#${f.id}`;
      if (this.subjects.has(key)) continue;
      const anchor = new THREE.Object3D();
      anchor.position.set(f.x + f.w / 2, SLAB + (f.elevationZ ?? 0), f.y + f.d / 2);
      anchor.userData.subject = key;
      anchor.userData.subjectSize = Math.max(f.w, f.d, f.heightZ || 3) * 0.55;
      this.subjects.set(key, anchor);
      group.add(anchor);
    }
    const scopeSlug = scope.id.split('/').filter(Boolean).pop() || 'world';
    for (const k of [`${scope.id}#${scopeSlug}`, `${scope.id}#overview`]) {
      if (!this.subjects.has(k)) {
        const anchor = new THREE.Object3D();
        anchor.position.set(scope.w / 2, SLAB, scope.d / 2);
        anchor.userData.subject = k;
        anchor.userData.subjectSize = Math.max(scope.w, scope.d, 6) * 0.55;
        this.subjects.set(k, anchor);
        group.add(anchor);
      }
    }
  }

  /**
   * Multi-storey buildings keep their slot as the outer shell (full height, doors at ground), and
   * every declared roof is raised: over a building slot it sits above the top floor. A roof is left
   * off while you are inside the space it covers, or while a single level is in focus.
   */
  private buildShellsAndRoofs(scope: ScopeNode, group: THREE.Group, filled: Set<string>) {
    const walls = new Map<string, THREE.BufferGeometry[]>();
    for (const f of scope.frames || []) {
      const child = filled.has(f.id) && f.childScope ? this.allScopes[f.childScope] : undefined;
      const stack = child ? storeyTop(child, this.allScopes) : 0;
      if (child && stack > 0 && f.stroke !== 'none') {
        const stroke = MATERIAL_REGISTRY[f.stroke] || MATERIAL_REGISTRY.wall_drywall;
        const th = Math.max(0.12, stroke.defaultThickness || 0.14);
        (['N', 'S', 'W', 'E'] as Side[]).forEach((side) => {
          const key = `${side}|${stroke.color}`;
          if (!walls.has(key)) walls.set(key, []);
          walls.get(key)!.push(...wallSegments(f, side, stack, th));
        });
      }

      if (!f.roof || !this.roofOptions.show) continue;
      if (child ? this.roofOptions.hideOver.has(child.id) : this.roofOptions.hideOver.has(scope.id) && f.w * f.d > scope.w * scope.d * 0.6) {
        continue;
      }
      const eave =
        f.roof.baseZ ??
        (child ? (stack > 0 ? stack : Math.max(...(child.frames || []).filter((cf) => cf.stroke !== 'none').map((cf) => cf.heightZ || 3), 3)) : f.heightZ || 3);
      const mat = MATERIAL_REGISTRY[f.roof.material] || MATERIAL_REGISTRY.roof_tile_grey;
      const roof = new THREE.Mesh(
        roofGeometry(f, f.roof, SLAB + (f.elevationZ ?? 0) + eave),
        new THREE.MeshStandardMaterial({ color: mat.color, roughness: mat.roughness, metalness: mat.metalness, side: THREE.DoubleSide })
      );
      roof.castShadow = true;
      roof.receiveShadow = true;
      group.add(roof);
      this.roofs.push(roof);
    }
    walls.forEach((geos, key) => {
      const [side, color] = key.split('|') as [Side, string];
      const mesh = new THREE.Mesh(mergeGeometries(geos), this.material(color, 0.85));
      geos.forEach((g) => g.dispose());
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      group.add(mesh);
      // Shell walls lower with the cutaway like any other wall facing the camera
      const t = group.matrix.elements;
      const [nx, nz] = OUTWARD[side];
      this.buckets.push({ mesh, nx: t[0] * nx + t[8] * nz, nz: t[2] * nx + t[10] * nz });
    });
  }

  private updateCast(dt: number) {
    if (this.pendingSelect) {
      const key = this.pendingSelect;
      this.pendingSelect = null;
      this.select(key);
    }
    this.updateProps();
    if (!this.actors.size) return;
    this.lodFrameTick++;
    const poses = separatePeople(this.poseSource?.() ?? {});
    const t = this.capturing ? this.capturing.elapsed : this.clock.elapsedTime;
    const camPos = this.activeCamera.position;
    for (const [key, a] of this.actors) {
      const pose = poses[key] ?? null;
      a.pose = pose;
      a.holder.visible = Boolean(pose) && pose!.z <= this.castMaxZ + 0.5;
      if (!pose) continue;
      // The rig stands on y = 0 in its own space; the holder lifts it to the floor (or stair/flight) height
      a.holder.position.set(0, pose.z + SLAB, 0);
      const seat = pose.walking || pose.flying ? 0 : this.seatBelow(pose);
      a.rig.applyMetadataCommand({
        base: pose.flying ? 'FLY' : pose.walking ? 'WALK' : pose.pose || 'IDLE_STAND',
        pos: [pose.x, pose.y, 0],
        headingDeg: pose.headingDeg,
        spineLeanDeg: pose.flying ? (pose.pitchDeg ?? 20) : undefined,
        spineRollDeg: pose.bankDeg ?? 0,
        pelvis: { seatElevationM: seat },
      } as any);
      // Camera-sensitive character LOD: throttle full bone/mixer updates for distant actors (>85m)
      const dist = Math.hypot(pose.x - camPos.x, pose.y - camPos.z);
      if (!this.capturing && dist > 85 && a.holder !== this.focusObj && this.lodFrameTick % 4 !== 0) {
        continue;
      }
      a.rig.update(dt, t);
    }
  }

  /**
   * Solve a framed shot from where its people and things are right now: the camera's place, what it
   * looks at and its lens. Sizes set distance and the default body part; side, push and orbit adjust it.
   */
  private frame(s: Extract<Shot, { kind: 'framed' }>): { pos: THREE.Vector3; look: THREE.Vector3; fov: number } | null {
    const F = FRAMING[s.type];
    const prop = s.on.includes('#');
    this.focusObj = this.focusOf(s.on);
    const part = (spec: string, def: string) => (spec.includes('#') ? (/:[a-z]+$/.test(spec) ? spec : `${spec}:top`) : spec.includes(':') ? spec : `${spec}:${def}`);
    const look = this.targetPoint(part(s.on, F.part));
    if (!look) return null;
    const now = this.rigTime();
    const u = s.t1 && s.t1 > (s.t0 ?? 0) ? Math.min(1, Math.max(0, (now - (s.t0 ?? 0)) / (s.t1 - (s.t0 ?? 0)))) : 0;
    const e = u * u * (3 - 2 * u);
    const dist = (s.dist ?? F.dist) * (1 - (s.push ?? 0) * e);
    const fov = s.fov ?? F.fov;
    const up = new THREE.Vector3(0, 1, 0);
    if (s.type === 'top') return { pos: look.clone().add(new THREE.Vector3(0.001, dist, 0)), look, fov };
    if (s.type === 'ots' && s.over) {
      // Behind the near person's shoulder, at shoulder height, looking at the far person
      const near = this.targetPoint(`${s.over}:head`);
      if (!near) return null;
      const d = new THREE.Vector3(look.x - near.x, 0, look.z - near.z).normalize();
      const right = new THREE.Vector3(d.z, 0, -d.x);
      const pos = near.clone().addScaledVector(d, -dist).addScaledVector(right, 0.38 * Math.sign(s.side ?? 1)).add(new THREE.Vector3(0, s.height ?? -0.22, 0));
      return { pos, look, fov };
    }
    let center = look;
    let facing = this.facingOf(s.on);
    let span = 0;
    const sights = [look];
    if (s.type === 'two' && s.with) {
      const other = this.targetPoint(part(s.with, F.part));
      if (!other) return null;
      sights.push(other);
      center = look.clone().add(other).multiplyScalar(0.5);
      const between = new THREE.Vector3(other.x - look.x, 0, other.z - look.z);
      span = between.length();
      facing = new THREE.Vector3(between.z, 0, -between.x).normalize();
    }
    const reach = s.type === 'two' ? Math.max(dist, span * 1.3) : dist;
    // On a prop the camera looks down onto its top a little, so the prop never hides itself from the shot
    const lift = s.height ?? (prop ? Math.max(F.height, reach * 0.55) : F.height);
    const at = (swing: number) => {
      const yaw = THREE.MathUtils.degToRad((s.side ?? F.side) + (s.orbit ?? 0) * e + swing);
      return center.clone().addScaledVector(facing.clone().applyAxisAngle(up, -yaw), reach).add(new THREE.Vector3(0, lift, 0));
    };
    // At its first frame the shot swings round the subject to the first angle that is clear of everyone
    // else (never inside another person) and sees its subjects past the furniture (nothing has to be cut
    // away mid-shot). That angle holds for the whole cut, so the camera never flips between angles.
    const key = JSON.stringify(s);
    if (this.frameSwing?.key !== key) {
      const subjectKey = prop ? null : `actor:${s.on.split(':')[0]}`;
      const propBox = new THREE.Box3();
      const insideProp = (p: THREE.Vector3) =>
        this.occludables.some((o) => !o.userData.isWall && o !== this.focusObj && propBox.setFromObject(o).expandByScalar(0.3).containsPoint(p));
      const clear = (p: THREE.Vector3) =>
        !insideProp(p) && [...this.actors].every(([k, a]) => k === subjectKey || !a.pose || Math.hypot(p.x - a.pose.x, p.z - a.pose.y) > PERSON_CLEARANCE);
      const sees = (p: THREE.Vector3) =>
        sights.every((target) => {
          const dir = target.clone().sub(p);
          const dist = dir.length();
          this.raycaster.set(p, dir.normalize());
          this.raycaster.far = dist;
          const hit = this.raycaster.intersectObjects(this.occludables, true).find((h) => !(this.focusObj && isInside(h.object, this.focusObj)));
          this.raycaster.far = Infinity;
          return !hit || hit.distance > dist - 0.2;
        });
      const swings = [0, 25, -25, 50, -50, 80, -80, 120, -120];
      const swing = swings.find((w) => clear(at(w)) && sees(at(w))) ?? swings.find((w) => clear(at(w))) ?? 0;
      this.frameSwing = { key, swing };
    }
    return { pos: at(this.frameSwing.swing), look: center, fov };
  }

  /** The object a shot is about ("mei", "mei:face", "#go_board", "#go_board:top"): never cut away while shot */
  private focusOf(spec: string): THREE.Object3D | null {
    const ref = spec.split(/:(?=[a-z_]+$)/)[0];
    if (!ref.includes('#')) return this.actors.get(`actor:${ref}`)?.holder ?? null;
    const key = [...this.subjects.keys()].find((k) => k === ref || (ref.startsWith('#') && k.endsWith(ref)));
    return key ? this.subjects.get(key) ?? null : null;
  }

  /** Which way a person (or thing) faces, flat; people use their live heading */
  private facingOf(spec: string): THREE.Vector3 {
    const who = spec.split(':')[0];
    const key = spec.includes('#') ? [...this.subjects.keys()].find((k) => k === spec || (spec.startsWith('#') && k.endsWith(spec))) : `actor:${who}`;
    const s = key ? this.subjectPose(key) : null;
    return s ? new THREE.Vector3(Math.sin(s.heading), 0, Math.cos(s.heading)) : new THREE.Vector3(0, 0, 1);
  }

  /** Where an aimed rig looks at time t: its target, or a slide between two targets across a key pair */
  private aimPoint(rig: CameraRig, t: number): THREE.Vector3 | null {
    const { from, to, w } = aimAt(rig, t);
    const a = from ? this.targetPoint(from) : null;
    const b = to && to !== from ? this.targetPoint(to) : a;
    if (a && b) return a.lerp(b, w);
    return a ?? b;
  }

  /** "<cast id>:<part>" (an actor's body part) or "#id" / "/scope#id" (the centre of a placed thing) */
  private targetPoint(spec: string): THREE.Vector3 | null {
    if (spec.includes('#')) {
      const [ref, part] = spec.split(/:(?=[a-z]+$)/);
      const key = [...this.subjects.keys()].find((k) => k === ref || (ref.startsWith('#') && k.endsWith(ref)));
      const obj = key ? this.subjects.get(key) : undefined;
      if (!obj) return null;
      const box = new THREE.Box3().setFromObject(obj);
      const c = box.getCenter(new THREE.Vector3());
      // The top surface (a board, a table, a counter) is what a camera on a prop usually wants
      return part === 'top' ? c.setY(box.max.y) : c;
    }
    const [who, part = 'head'] = spec.split(':');
    const actor = this.actors.get(`actor:${who}`);
    return actor && actor.holder.visible ? actor.rig.partWorld(part) : null;
  }

  /** Height above the actor's floor of the furniture straight below its pelvis (0 when none) */
  private seatBelow(pose: ActorPose): number {
    const floorY = pose.z + SLAB;
    this.raycaster.set(new THREE.Vector3(pose.x, floorY + 1.2, pose.y), new THREE.Vector3(0, -1, 0));
    this.raycaster.far = 1.25;
    const hit = this.raycaster.intersectObjects([...this.subjects.values()], true)[0];
    this.raycaster.far = Infinity;
    const h = hit ? hit.point.y - floorY : 0;
    return h > 0.02 && h < 1.0 ? h : 0;
  }

  private forward(): THREE.Vector3 {
    const y = THREE.MathUtils.degToRad(this.fly.yaw);
    const p = THREE.MathUtils.degToRad(this.fly.pitch);
    return new THREE.Vector3(-Math.sin(y) * Math.cos(p), Math.sin(p), -Math.cos(y) * Math.cos(p));
  }

  private updateShot(dt: number) {
    const cam = this.camera;
    // On the scene camera, the shot is whatever the scene's director has cut to right now
    let shot: Shot | null = this.shot;
    if (shot.kind === 'scene') {
      shot = this.sceneShotSource?.() ?? null;
      const cut = shot ? JSON.stringify(shot.kind === 'follow' ? [shot.subject, shot.offset] : shot) : '';
      if (cut !== this.lastSceneCut) {
        this.lastSceneCut = cut;
        this.followPos = null;
      }
      if (!shot) return;
    }
    if (shot.kind !== 'framed' && shot.kind !== 'rig') this.focusObj = null;
    if (shot.kind === 'orbit' || shot.kind === 'scene') {
      this.lookTarget.set(this.view.cx, this.targetY, this.view.cy);
      return;
    }
    cam.near = 0.05;
    if (shot.kind === 'fly') {
      // Unreal-style: W/S along the view (pitch included), A/D strafe, Q/E straight down/up
      const y = THREE.MathUtils.degToRad(this.fly.yaw);
      const ahead = this.forward();
      const right = new THREE.Vector3(Math.cos(y), 0, -Math.sin(y));
      const k = this.keys;
      const speed = this.flySpeed * (k.has('shift') ? 3 : 1) * dt;
      if (k.has('w')) this.fly.pos.addScaledVector(ahead, speed);
      if (k.has('s')) this.fly.pos.addScaledVector(ahead, -speed);
      if (k.has('d')) this.fly.pos.addScaledVector(right, speed);
      if (k.has('a')) this.fly.pos.addScaledVector(right, -speed);
      if (k.has('e')) this.fly.pos.y += speed;
      if (k.has('q')) this.fly.pos.y -= speed;
      cam.position.copy(this.fly.pos);
      cam.rotation.set(THREE.MathUtils.degToRad(this.fly.pitch), y, 0, 'YXZ');
      cam.fov = this.fly.fov;
      this.lookTarget.copy(this.fly.pos).addScaledVector(this.forward(), 10);
    } else if (shot.kind === 'fixed' || shot.kind === 'rig') {
      const rig = shot.kind === 'rig' ? this.rigs.find((r) => r.id === shot.id) : null;
      if (shot.kind === 'rig' && !rig) return;
      const p = rig ? evalRig(rig, this.rigTime(), this.resolveRigTarget) : (shot as Extract<Shot, { kind: 'fixed' }>);
      if (rig && (rig.type === 'follow' || rig.type === 'orbital') && (rig.damping ?? 0) > 0) {
        const want = new THREE.Vector3(p.x, p.z + SLAB, p.y);
        if (!this.followPos || this.aimRig !== rig.id) {
          this.followPos = want.clone();
          this.followVel.set(0, 0, 0);
        } else {
          smoothDamp(this.followPos, want, this.followVel, Math.max(0.05, rig.damping ?? 0.25), dt);
        }
        cam.position.copy(this.followPos);
      } else {
        cam.position.set(p.x, p.z + SLAB, p.y);
      }
      cam.rotation.set(THREE.MathUtils.degToRad(p.pitch), THREE.MathUtils.degToRad(p.yaw), 0, 'YXZ');
      cam.fov = p.fov;
      // An aimed rig tracks its target (a body part or a placed thing) every frame instead of a fixed heading
      const own = shot.kind === 'rig' && shot.aim ? this.targetPoint(shot.aim) : null;
      const target = own ?? (rig ? this.aimPoint(rig, this.rigTime()) : null);
      // What an aimed rig looks at is what the shot is about (a slide between two aims: the nearer one)
      const slide = rig && !own ? aimAt(rig, this.rigTime()) : null;
      const aimSpec = shot.kind === 'rig' ? shot.aim ?? (slide ? (slide.w < 0.5 ? slide.from : slide.to) : undefined) : undefined;
      this.focusObj = aimSpec ? this.focusOf(aimSpec) : null;
      // The aim eases after its target (a pill sitting down, a head turning) instead of jerking with it;
      // a new rig starts on its target, so a cut is still a clean cut
      let aim: THREE.Vector3 | null = null;
      if (target) {
        const id = rig?.id ?? '';
        if (this.aimRig !== id || !this.aimEased) this.aimEased = target.clone();
        else this.aimEased.lerp(target, 1 - Math.exp(-dt / 0.2));
        this.aimRig = id;
        aim = this.aimEased;
        cam.lookAt(aim);
      } else this.aimRig = null;
      this.lookTarget.copy(aim ?? cam.position.clone().add(new THREE.Vector3(0, 0, -10).applyEuler(cam.rotation)));
    } else if (shot.kind === 'framed') {
      const f = this.frame(shot);
      if (!f) this.focusObj = null;
      if (!f) return;
      if (!this.followPos) {
        this.followPos = f.pos.clone();
        this.followVel.set(0, 0, 0);
        this.followLook.copy(f.look);
      }
      smoothDamp(this.followPos, f.pos, this.followVel, 0.3, dt);
      this.followLook.lerp(f.look, 1 - Math.exp(-dt / 0.15));
      cam.position.copy(this.followPos);
      cam.lookAt(this.followLook);
      cam.fov = f.fov;
      this.lookTarget.copy(this.followLook);
    } else {
      const s = this.subjectPose(shot.subject);
      if (!s) return;
      const [behind, side, above] = shot.offset;
      const fwd = new THREE.Vector3(Math.sin(s.heading), 0, Math.cos(s.heading));
      const right = new THREE.Vector3(fwd.z, 0, -fwd.x);
      const aim = s.pos.clone().add(new THREE.Vector3(0, Math.min(1.5, s.size * 0.6), 0));
      const want = s.pos.clone().addScaledVector(fwd, -behind).addScaledVector(right, side).add(new THREE.Vector3(0, above, 0));
      // Smooth Phantom Camera: passes cleanly through walls and objects without jerking actor movement.
      // Any wall or object it passes through or that blocks the actor becomes invisible in updateWalls().
      const goal = want;
      if (!this.followPos) {
        this.followPos = goal.clone();
        this.followVel.set(0, 0, 0);
        this.followLook.copy(aim);
      }
      smoothDamp(this.followPos, goal, this.followVel, 0.22, dt);
      this.followLook.lerp(aim, 1 - Math.exp(-dt * 10));
      cam.position.copy(this.followPos);
      cam.lookAt(this.followLook);
      cam.fov = shot.fov;
      this.lookTarget.copy(this.followLook);
    }
    cam.updateProjectionMatrix();
  }

  /**
   * Camera-sensitive LOD & Frustum Culling:
   * - Culls fine/medium instanced scatter (pebbles, shrubs, canopies) beyond camera distance thresholds.
   * - Culls small interior props (<1.35m) when outside the camera frustum and >60m away.
   */
  private updateCameraLOD() {
    const cam = this.activeCamera;
    cam.updateMatrixWorld();
    this.projScreenMatrix.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse);
    this.frustum.setFromProjectionMatrix(this.projScreenMatrix);
    const camPos = cam.position;

    for (const inst of this.scatterMeshes) {
      const tier = inst.userData?.scatterLOD as 'macro' | 'medium' | 'fine' | undefined;
      if (!tier || tier === 'macro') continue;
      const maxDist = tier === 'fine' ? 75 : 155;
      const sphere = inst.boundingSphere;
      if (sphere) {
        const worldCenter = sphere.center.clone().applyMatrix4(inst.matrixWorld);
        const d = worldCenter.distanceTo(camPos) - sphere.radius;
        inst.visible = d <= maxDist;
      }
    }

    for (const item of this.fineStickers) {
      if (!item.mesh.visible || item.mesh === this.focusObj) continue;
      if (this.movedProps.has(item.mesh.userData.subject as string)) continue;
      const dist = item.sphere.center.distanceTo(camPos);
      if (dist > 60 && !this.frustum.intersectsSphere(item.sphere)) {
        item.mesh.visible = false;
        this.hiddenByCamera.add(item.mesh);
      }
    }
  }

  private updateWalls() {
    // 1. Restore any walls/props made invisible by the camera in the previous frame
    for (const obj of this.hiddenByCamera) {
      obj.visible = true;
    }
    this.hiddenByCamera.clear();

    // 2. Roofs come off with the walls, Sims-style
    for (const r of this.roofs) r.visible = this.wallMode !== 'down';
    const camPos = this.camera.position;
    const toCamX = camPos.x - this.lookTarget.x;
    const toCamZ = camPos.z - this.lookTarget.z;
    const len = Math.hypot(toCamX, toCamZ) || 1;
    for (const b of this.buckets) {
      let low = this.wallMode === 'down';
      if (this.wallMode === 'cutaway') low = this.activeCamera === this.camera && (b.nx * toCamX + b.nz * toCamZ) / len > 0.25;
      b.mesh.scale.y = low ? STUB_H / 3.2 : 1;
    }

    // 3. Phantom Camera X-Ray Invisibility: what the camera passes through becomes invisible, and so does what
    // blocks an actor, but in a shot the furniture stays so the set holds from cut to cut
    if (this.activeCamera === this.camera && this.occludables.length > 0) {
      const box = new THREE.Box3();
      const cameraState = { shotKind: this.shot.kind, capturing: Boolean(this.capturing) };
      for (const occ of this.occludables) {
        // A close-up sits inside its own subject's padding: the shot's subject is never hidden
        if (!occ.visible || occ === this.focusObj) continue;
        box.setFromObject(occ).expandByScalar(cameraMayHide(occ.userData, cameraState) ? 0.38 : 0.12);
        if (box.containsPoint(camPos)) {
          occ.visible = false;
          this.hiddenByCamera.add(occ);
        }
      }

      const focusPoints: THREE.Vector3[] = [];
      let activeShot: Shot | null = this.shot;
      if (activeShot.kind === 'scene') activeShot = this.sceneShotSource?.() ?? null;

      const addActorSamplePoints = (actorKey: string) => {
        const sp = this.subjectPose(actorKey);
        if (!sp) return;
        const p = sp.pos;
        focusPoints.push(
          new THREE.Vector3(p.x, p.y + 0.48, p.z),
          new THREE.Vector3(p.x, p.y + 0.95, p.z),
          new THREE.Vector3(p.x, p.y + 1.35, p.z),
          new THREE.Vector3(p.x, p.y + 1.65, p.z),
          new THREE.Vector3(p.x - 0.22, p.y + 1.2, p.z),
          new THREE.Vector3(p.x + 0.22, p.y + 1.2, p.z)
        );
      };

      if (activeShot && activeShot.kind === 'follow') {
        addActorSamplePoints(activeShot.subject);
      }
      if (this.selection?.key && this.actors.has(this.selection.key)) {
        addActorSamplePoints(this.selection.key);
      }
      for (const [key, a] of this.actors) {
        if (a.holder.visible && a.pose) {
          const d = Math.hypot(a.pose.x - this.lookTarget.x, a.pose.y - this.lookTarget.z);
          if (d < 8.5) addActorSamplePoints(key);
        }
      }

      for (const pt of focusPoints) {
        const dir = pt.clone().sub(camPos);
        const dist = dir.length();
        if (dist < 0.25) continue;
        dir.divideScalar(dist);
        this.raycaster.set(camPos, dir);
        this.raycaster.far = dist - 0.16;
        const hits = this.raycaster.intersectObjects(this.occludables, true);
        for (const h of hits) {
          if (h.distance < dist - 0.16) {
            let cur: THREE.Object3D | null = h.object;
            while (cur && !cur.userData?.occludableRoot) cur = cur.parent;
            const rootObj = (cur?.userData?.occludableRoot as THREE.Object3D) || h.object;
            let castHit = false;
            for (let o: THREE.Object3D | null = h.object; o; o = o.parent) if (o.userData?.isCast) castHit = true;
            if (castHit) continue;
            if (this.focusObj && isInside(h.object, this.focusObj)) continue;
            if (!cameraMayHide(rootObj.userData, cameraState)) continue;
            if (rootObj && rootObj.visible) {
              rootObj.visible = false;
              this.hiddenByCamera.add(rootObj);
            }
          }
        }
      }
      this.raycaster.far = Infinity;
    }
  }
}

/**
 * Simple people collision: two pills on the same floor never overlap. Each overlapping pair is
 * pushed apart equally along the line between them, so it is smooth and the same every playback.
 */
const PERSON_GAP = 0.42;
function separatePeople(poses: Record<string, ActorPose>): Record<string, ActorPose> {
  const out: Record<string, ActorPose> = {};
  for (const [k, p] of Object.entries(poses)) out[k] = p ? { ...p } : p;
  const list = Object.values(out).filter(Boolean);
  for (let i = 0; i < list.length; i++) {
    for (let j = i + 1; j < list.length; j++) {
      const a = list[i];
      const b = list[j];
      if (Math.abs(a.z - b.z) > 0.5) continue;
      const dx = b.x - a.x;
      const dy = b.y - a.y;
      const d = Math.hypot(dx, dy);
      if (d >= PERSON_GAP || d < 1e-4) continue;
      const push = (PERSON_GAP - d) / 2;
      a.x -= (dx / d) * push;
      a.y -= (dy / d) * push;
      b.x += (dx / d) * push;
      b.y += (dy / d) * push;
    }
  }
  return out;
}

/**
 * Shot sizes for framed shots: metres from the subject, default body part, lens (vertical degrees),
 * default angle around the subject's front, and camera height above the aimed point.
 */
/** A framed camera keeps at least this far (plan metres) from anyone it is not shooting */
const PERSON_CLEARANCE = 0.45;

const FRAMING: Record<Extract<Shot, { kind: 'framed' }>['type'], { dist: number; part: string; fov: number; side: number; height: number }> = {
  ecu: { dist: 0.5, part: 'face', fov: 28, side: 15, height: 0 },
  cu: { dist: 0.95, part: 'face', fov: 32, side: 20, height: 0.02 },
  mcu: { dist: 1.5, part: 'head', fov: 36, side: 20, height: 0.02 },
  medium: { dist: 2.3, part: 'chest', fov: 40, side: 25, height: 0.15 },
  full: { dist: 3.8, part: 'chest', fov: 42, side: 25, height: 0.3 },
  wide: { dist: 7, part: 'chest', fov: 48, side: 30, height: 1.2 },
  establishing: { dist: 16, part: 'chest', fov: 50, side: 35, height: 6 },
  ots: { dist: 0.95, part: 'face', fov: 38, side: 1, height: -0.22 },
  profile: { dist: 1.2, part: 'face', fov: 34, side: 90, height: 0 },
  two: { dist: 2.6, part: 'chest', fov: 42, side: 0, height: 0.25 },
  top: { dist: 4, part: 'chest', fov: 45, side: 0, height: 0 },
};

/** Bounds of only what is drawn: hidden parts (an unused body rig, cut-away walls) do not count */
function visibleBox(obj: THREE.Object3D, box: THREE.Box3): THREE.Box3 {
  box.makeEmpty();
  const part = new THREE.Box3();
  obj.updateWorldMatrix(true, true);
  obj.traverseVisible((o) => {
    const m = o as THREE.Mesh;
    if (!m.isMesh || !m.geometry) return;
    if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
    box.union(part.copy(m.geometry.boundingBox!).applyMatrix4(m.matrixWorld));
  });
  return box;
}

/** Solid wall pieces along one side of a frame, leaving real openings for its doors and windows */
function wallSegments(f: Frame, side: Side, h: number, th: number): THREE.BufferGeometry[] {
  const along = side === 'N' || side === 'S';
  const len = along ? f.w : f.d;
  const openings = edgeOpenings(f, side, len);
  const pieces: Array<{ a: number; b: number; y0: number; y1: number }> = [];
  let cursor = 0;
  for (const o of openings) {
    if (o.a > cursor) pieces.push({ a: cursor, b: o.a, y0: 0, y1: h });
    // Wall below and above the opening (an upper-storey opening on a full-height shell keeps both)
    if (o.y0 > 0.01) pieces.push({ a: o.a, b: o.b, y0: 0, y1: Math.min(o.y0, h) });
    if (h > o.y1 + 0.05) pieces.push({ a: o.a, b: o.b, y0: o.y1, y1: h });
    cursor = Math.max(cursor, o.b);
  }
  if (cursor < len) pieces.push({ a: cursor, b: len, y0: 0, y1: h });

  return pieces
    .filter((p) => p.b - p.a > 0.01 && p.y1 - p.y0 > 0.01)
    .map((p) => {
      const mid = (p.a + p.b) / 2;
      const span = p.b - p.a;
      const y = SLAB + (p.y0 + p.y1) / 2;
      const hh = p.y1 - p.y0;
      if (along) {
        const z = side === 'N' ? f.y : f.y + f.d;
        return new THREE.BoxGeometry(span, hh, th).translate(f.x + mid, y, z);
      }
      const x = side === 'W' ? f.x : f.x + f.w;
      return new THREE.BoxGeometry(th, hh, span).translate(x, y, f.y + mid);
    });
}

/** A frame's door and window openings along one side, with their bottom and top heights */
function edgeOpenings(f: Frame, side: Side, len: number) {
  return (f.portals || [])
    .filter((p) => p.edge === side)
    .map((p) => {
      const w = p.width || 1;
      const window = /WINDOW/.test(p.type);
      const y0 = p.elevationZ ?? (window ? SILL_H : 0);
      return { a: Math.max(0, p.offset - w / 2), b: Math.min(len, p.offset + w / 2), y0, y1: p.heightZ != null ? y0 + p.heightZ : Math.max(DOOR_H, y0 + 1) };
    })
    .sort((p, q) => p.a - q.a);
}

/** An open railing along one side of a deck: posts, a hand rail and a foot rail, gaps at its openings */
function railingSegments(f: Frame, side: Side, h: number): THREE.BufferGeometry[] {
  const along = side === 'N' || side === 'S';
  const len = along ? f.w : f.d;
  const spans: Array<[number, number]> = [];
  let cursor = 0;
  for (const o of edgeOpenings(f, side, len)) {
    if (o.a > cursor) spans.push([cursor, o.a]);
    cursor = Math.max(cursor, o.b);
  }
  if (cursor < len) spans.push([cursor, len]);
  const line = along ? (side === 'N' ? f.y : f.y + f.d) : side === 'W' ? f.x : f.x + f.w;
  // [length along the edge, height, thickness] centred at distance `at` along it and height y
  const piece = (size: number, hh: number, th: number, at: number, y: number) =>
    along ? new THREE.BoxGeometry(size, hh, th).translate(f.x + at, SLAB + y, line) : new THREE.BoxGeometry(th, hh, size).translate(line, SLAB + y, f.y + at);
  const out: THREE.BufferGeometry[] = [];
  for (const [a, b] of spans) {
    if (b - a < 0.05) continue;
    out.push(piece(b - a, 0.08, 0.1, (a + b) / 2, h - 0.04), piece(b - a, 0.05, 0.07, (a + b) / 2, 0.12));
    const posts = Math.max(1, Math.round((b - a) / 0.45));
    for (let i = 0; i <= posts; i++) out.push(piece(0.045, h - 0.08, 0.045, a + ((b - a) * i) / posts, (h - 0.08) / 2));
  }
  return out;
}

/** Height a stair climbs (negative going down), from its level change and the floor height */
export function stairRise(scope: { heightZ?: number }, f: Frame): number {
  const levels = (f.toLevel ?? 2) - (f.fromLevel ?? 1);
  return levels * (scope.heightZ || 3.2);
}

export interface RoofOptions {
  show: boolean;
  /** Scopes you are inside (the active scope and its parents): their roofs stay off */
  hideOver: Set<string>;
}

/** Height of the top of a building's highest storey above its ground, or 0 if it has no floors */
function storeyTop(building: ScopeNode, scopes: Scopes): number {
  let top = 0;
  for (const s of Object.values(scopes)) {
    if (s.tag !== 'Floor' || resolvePlacement(scopes, s.id)?.parentId !== building.id) continue;
    top = Math.max(top, (s.elevationZ ?? 0) + (s.heightZ || 3.2));
  }
  return top;
}

export type Shot =
  | { kind: 'orbit' }
  | { kind: 'scene' }
  | { kind: 'fly' }
  | { kind: 'fixed'; x: number; y: number; z: number; yaw: number; pitch: number; fov: number }
  /** Looking through a camera rig: its keyed pose at the rig clock's current time */
  | { kind: 'rig'; id: string; aim?: string }
  /** A shot the engine frames from live positions (see FRAMING) */
  | {
      kind: 'framed';
      type: 'ecu' | 'cu' | 'mcu' | 'medium' | 'full' | 'wide' | 'establishing' | 'ots' | 'profile' | 'two' | 'top';
      on: string;
      over?: string;
      with?: string;
      side?: number;
      dist?: number;
      height?: number;
      fov?: number;
      push?: number;
      orbit?: number;
      t0?: number;
      t1?: number;
    }
  | { kind: 'follow'; subject: string; offset: [number, number, number]; fov: number };

export interface CameraPose {
  x: number;
  y: number;
  z: number;
  yaw: number;
  pitch: number;
  fov: number;
}

function isInside(o: THREE.Object3D, ancestor: THREE.Object3D | null | undefined): boolean {
  for (let p: THREE.Object3D | null = o; p; p = p.parent) if (p === ancestor) return true;
  return false;
}

/** Critically damped spring toward a target (Unity-style SmoothDamp), in place */
function smoothDamp(cur: THREE.Vector3, target: THREE.Vector3, vel: THREE.Vector3, smoothTime: number, dt: number) {
  const omega = 2 / Math.max(0.0001, smoothTime);
  const x = omega * dt;
  const decay = 1 / (1 + x + 0.48 * x * x + 0.235 * x * x * x);
  const change = cur.clone().sub(target);
  const temp = vel.clone().addScaledVector(change, omega).multiplyScalar(dt);
  vel.sub(temp.clone().multiplyScalar(omega)).multiplyScalar(decay);
  cur.copy(target).add(change.add(temp).multiplyScalar(decay));
}

/** A cast member's pose for one frame, in active-scope plan metres (z = height above the floor) */
export interface ActorPose {
  x: number;
  y: number;
  z: number;
  headingDeg: number;
  pitchDeg?: number;
  bankDeg?: number;
  flying?: boolean;
  /** Rig pose: IDLE_STAND, SIT_WORK, SIT_RELAXED, LIE_SUPINE, FLY, ... (WALK while moving) */
  pose: string;
  walking: boolean;
}

export interface MovedPropPose {
  x: number;
  y: number;
  z?: number;
  headingDeg?: number;
  pitchDeg?: number;
  bankDeg?: number;
}

const CAST_ACCENTS = [0x2f6e9e, 0x9e5a2f, 0x3f8a5c, 0x7a4f9a, 0xa08a2a];

interface RigMarker {
  root: THREE.Group;
  /** Camera body; posed at the rig's current key pose */
  head: THREE.Group;
  /** Field-of-view lines, scaled to the lens each frame */
  frustum: THREE.LineSegments;
  /** Tripod legs or dolly post: floor to head, stretched to the camera height */
  stand?: THREE.Group;
  /** Dolly cart riding the track */
  cart?: THREE.Group;
}

const RIG_ACCENT = 0x2f6e9e;
const RIG_ACTIVE = 0xe0912f;

function disposeTree(o: THREE.Object3D) {
  o.traverse((c) => {
    const mesh = c as THREE.Mesh;
    mesh.geometry?.dispose();
    const mats = mesh.material ? (Array.isArray(mesh.material) ? mesh.material : [mesh.material]) : [];
    mats.forEach((m) => m.dispose());
  });
}

/** A thin cylinder between two points, baked into its geometry */
function strut(a: THREE.Vector3, b: THREE.Vector3, r: number, mat: THREE.Material): THREE.Mesh {
  const dir = b.clone().sub(a);
  const g = new THREE.CylinderGeometry(r, r, dir.length(), 8).translate(0, dir.length() / 2, 0);
  g.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize()));
  g.translate(a.x, a.y, a.z);
  return new THREE.Mesh(g, mat);
}

/** A cine camera body looking down -z, sized like a real one (about 30 cm long) */
function cameraBody(accent: number, ghost: boolean): THREE.Group {
  const opacity = ghost ? 0.32 : 1;
  const mat = (color: number, rough = 0.6) => new THREE.MeshStandardMaterial({ color, roughness: rough, transparent: ghost, opacity, depthWrite: !ghost });
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.17, 0.3), mat(0x2b2f33));
  const lens = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.068, 0.14, 20).rotateX(Math.PI / 2).translate(0, 0, -0.22), mat(0x15181a, 0.3));
  const ring = new THREE.Mesh(new THREE.CylinderGeometry(0.072, 0.072, 0.025, 20).rotateX(Math.PI / 2).translate(0, 0, -0.28), mat(accent, 0.4));
  const handle = new THREE.Mesh(new THREE.BoxGeometry(0.04, 0.05, 0.2).translate(0, 0.11, 0.01), mat(accent, 0.5));
  const viewfinder = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.05, 0.09).translate(-0.1, 0.04, 0.12), mat(0x3a3f44));
  g.add(body, lens, ring, handle, viewfinder);
  return g;
}

/** On-set marker for a camera rig: the camera, what it sees, and what it stands or rides on */
function buildRigMarker(rig: CameraRig, active: boolean): RigMarker {
  const accent = active ? RIG_ACTIVE : RIG_ACCENT;
  const root = new THREE.Group();
  root.userData.rigId = rig.id;
  root.renderOrder = 2;

  const head = new THREE.Group();
  head.add(cameraBody(accent, false));
  // Unit frustum (tan = 1) one metre deep, scaled per frame by the lens
  const d = 0.9;
  const corners = [
    [-1, 1],
    [1, 1],
    [1, -1],
    [-1, -1],
  ].map(([x, y]) => new THREE.Vector3(x * d, y * d, -d));
  const lens = new THREE.Vector3(0, 0, -0.29);
  const pts: THREE.Vector3[] = [];
  corners.forEach((c, i) => pts.push(lens, c, c, corners[(i + 1) % 4]));
  const frustum = new THREE.LineSegments(
    new THREE.BufferGeometry().setFromPoints(pts),
    new THREE.LineBasicMaterial({ color: accent, transparent: true, opacity: active ? 0.95 : 0.6 })
  );
  head.add(frustum);
  if (rig.type === 'fly' || rig.type === 'follow' || rig.type === 'orbital') {
    // Four rotors over the body
    const rotor = new THREE.MeshStandardMaterial({ color: accent, roughness: 0.5, transparent: true, opacity: 0.75 });
    for (const [x, z] of [[-0.17, -0.17], [0.17, -0.17], [-0.17, 0.17], [0.17, 0.17]]) {
      const disc = new THREE.Mesh(new THREE.CylinderGeometry(0.09, 0.09, 0.012, 20), rotor);
      disc.position.set(x, 0.13, z);
      const arm = strut(new THREE.Vector3(0, 0.09, 0), new THREE.Vector3(x, 0.13, z), 0.012, new THREE.MeshStandardMaterial({ color: 0x2b2f33 }));
      head.add(disc, arm);
    }
  }
  root.add(head);

  const metal = new THREE.MeshStandardMaterial({ color: 0x3a3f44, roughness: 0.45, metalness: 0.4 });
  let stand: THREE.Group | undefined;
  let cart: THREE.Group | undefined;
  if (rig.type === 'tripod' || rig.type === 'tracking' || rig.type === 'dolly') {
    // Built one unit tall (floor at 0, head at 1), stretched to the camera height each frame
    stand = new THREE.Group();
    if (rig.type === 'tripod' || rig.type === 'tracking') {
      for (let i = 0; i < 3; i++) {
        const a = (i / 3) * Math.PI * 2 + Math.PI / 6;
        stand.add(strut(new THREE.Vector3(Math.cos(a) * 0.32, 0, Math.sin(a) * 0.32), new THREE.Vector3(0, 0.92, 0), 0.014, metal));
      }
      stand.add(strut(new THREE.Vector3(0, 0.55, 0), new THREE.Vector3(0, 0.95, 0), 0.022, metal));
    } else {
      stand.add(strut(new THREE.Vector3(0, 0.08, 0), new THREE.Vector3(0, 0.95, 0), 0.035, metal));
    }
    root.add(stand);
  }

  const keys = sortedKeys(rig);
  if (rig.type === 'dolly') {
    cart = new THREE.Group();
    const deck = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.06, 0.45).translate(0, 0.08, 0), new THREE.MeshStandardMaterial({ color: accent, roughness: 0.6 }));
    cart.add(deck);
    for (const [x, z] of [[-0.22, -0.17], [0.22, -0.17], [-0.22, 0.17], [0.22, 0.17]]) {
      const wheel = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.03, 14).rotateZ(Math.PI / 2), metal);
      wheel.position.set(x, 0.045, z);
      cart.add(wheel);
    }
    root.add(cart);
    // Track: twin rails with sleepers along the plan path between keys
    const railMat = new THREE.MeshStandardMaterial({ color: 0x8f969c, roughness: 0.35, metalness: 0.6 });
    const sleeperMat = new THREE.MeshStandardMaterial({ color: 0x5a4a3a, roughness: 0.9 });
    for (let i = 0; i < keys.length - 1; i++) {
      const a = new THREE.Vector3(keys[i].x, SLAB + 0.02, keys[i].y);
      const b = new THREE.Vector3(keys[i + 1].x, SLAB + 0.02, keys[i + 1].y);
      const along = b.clone().sub(a);
      const len = along.length();
      if (len < 0.01) continue;
      const side = new THREE.Vector3(-along.z, 0, along.x).normalize().multiplyScalar(0.2);
      const ext = along.clone().normalize().multiplyScalar(0.3);
      for (const s of [1, -1]) root.add(strut(a.clone().sub(ext).addScaledVector(side, s), b.clone().add(ext).addScaledVector(side, s), 0.012, railMat));
      const count = Math.max(2, Math.round((len + 0.6) / 0.5));
      for (let k = 0; k <= count; k++) {
        const c = a.clone().sub(ext).addScaledVector(along.clone().add(ext.clone().multiplyScalar(2)), k / count);
        const sl = new THREE.Mesh(new THREE.BoxGeometry(0.56, 0.02, 0.07), sleeperMat);
        sl.position.copy(c).setY(SLAB + 0.008);
        sl.rotation.y = Math.atan2(along.x, along.z);
        root.add(sl);
      }
    }
  }

  if (keys.length > 1) {
    // The exact path the lens travels, plus a ghost camera at every key
    const t0 = keys[0].t;
    const t1 = keys[keys.length - 1].t;
    const path: THREE.Vector3[] = [];
    for (let i = 0; i <= 48; i++) {
      const p = evalRig(rig, t0 + ((t1 - t0) * i) / 48);
      path.push(new THREE.Vector3(p.x, p.z + SLAB, p.y));
    }
    const line = new THREE.Line(
      new THREE.BufferGeometry().setFromPoints(path),
      new THREE.LineDashedMaterial({ color: accent, dashSize: 0.18, gapSize: 0.1, transparent: true, opacity: 0.85 })
    );
    line.computeLineDistances();
    root.add(line);
    keys.forEach((k) => {
      const p = evalRig(rig, k.t);
      const ghost = cameraBody(accent, true);
      ghost.position.set(p.x, p.z + SLAB, p.y);
      ghost.rotation.set(THREE.MathUtils.degToRad(p.pitch), THREE.MathUtils.degToRad(p.yaw), 0, 'YXZ');
      const mark = new THREE.Mesh(new THREE.OctahedronGeometry(0.05), new THREE.MeshBasicMaterial({ color: accent }));
      mark.position.set(p.x, p.z + SLAB + 0.22, p.y);
      root.add(ghost, mark);
    });
  }

  root.traverse((o) => (o.userData.rigId = rig.id));
  return { root, head, frustum, stand, cart };
}
