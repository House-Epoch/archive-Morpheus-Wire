import * as THREE from 'three';
import { GLTFLoader, type GLTF } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { clone as cloneSkeleton } from 'three/examples/jsm/utils/SkeletonUtils.js';
import { centreHips } from './clip_fit.js';
import { BODY_SURFACE, figureColors } from './figure_paint.js';

export interface SPXActorCommand {
  base?: string;
  pos?: [number, number, number];
  headingDeg?: number;
  speed?: number;
  spineLeanDeg?: number;
  spineRollDeg?: number;
  pelvis?: {
    relation?: string;
    targetSocket?: string | null;
    seatElevationM?: number;
    offset?: [number, number, number];
  };
  leftHand?: {
    op?: string;
    target?: string | null;
    targetPos?: [number, number, number];
    liftZ?: number;
  };
  rightHand?: {
    op?: string;
    target?: string | null;
    targetPos?: [number, number, number];
    liftZ?: number;
  };
  gaze?: {
    op?: string;
    target?: string | null;
    targetPos?: [number, number, number];
  };
  feet?: {
    op?: string;
  };
}

let sharedMannequinPromise: Promise<GLTF | null> | null = null;

function loadSharedMannequinGLB(): Promise<GLTF | null> {
  if (typeof window === 'undefined') return Promise.resolve(null);
  if (!sharedMannequinPromise) {
    const loader = new GLTFLoader();
    sharedMannequinPromise = new Promise((resolve) => {
      loader.load(
        '/models/mannequin.glb',
        (gltf) => {
          // Strip horizontal XZ root drift on Hips translation tracks so walk/run stay locked to actor pos
          for (const clip of gltf.animations || []) {
            for (const track of clip.tracks) {
              if (track.name.includes('Hips.position')) {
                const vals = track.values;
                for (let i = 0; i < vals.length; i += 3) {
                  vals[i] = 0;
                  vals[i + 2] = 0;
                }
              }
            }
          }
          resolve(gltf);
        },
        undefined,
        () => resolve(null)
      );
    });
  }
  return sharedMannequinPromise;
}

/**
 * The animation library (public/animations/index.json, made by `spx anim`): Meshy clips plus the
 * rigged body they were made on. When it exists, every actor wears that body and plays clips by
 * pose name, so `<Pose base="BOW">` plays the BOW clip. Loaded once and shared by all actors.
 */
interface AnimationLibrary {
  body: GLTF;
  /** hipsM: the clip's average pelvis height in metres (standing is about 0.95; seated clips are lower) */
  clips: Map<string, { loop: boolean; clip: THREE.AnimationClip; hipsM: number }>;
}

/** A seated clip's pelvis rests this far above the surface it sits on */
const HIPS_ABOVE_SEAT = 0.12;
/** Below this pelvis height a clip counts as seated and is fitted to the real seat */
const SEATED_HIPS_M = 0.8;

let libraryPromise: Promise<AnimationLibrary | null> | null = null;

/** Pose names scenes already use, and the library clips that play them, best first */
const POSE_CLIPS: Record<string, string[]> = {
  IDLE_STAND: ['IDLE_STAND', 'IDLE_CALM'],
  SIT_WORK: ['SIT_WORK', 'SIT_RELAXED'],
  SIT_RELAXED: ['SIT_RELAXED', 'SIT_WORK'],
  LIE_SUPINE: ['LIE_SUPINE', 'LIE_DOWN'],
  LEAN: ['IDLE_SHIFT', 'IDLE_STAND'],
  WALK: ['WALK'],
  RUN: ['RUN', 'RUN_FAST'],
  FLY: ['IDLE_STAND', 'IDLE_CALM'],
};

function loadAnimationLibrary(): Promise<AnimationLibrary | null> {
  if (typeof window === 'undefined') return Promise.resolve(null);
  if (!libraryPromise) {
    libraryPromise = (async () => {
      const res = await fetch('/animations/index.json').catch(() => null);
      if (!res?.ok) return null;
      const index = (await res.json()) as any;
      if (!index.rig?.body) return null;
      const loader = new GLTFLoader();
      const body = await loader.loadAsync(`/${index.rig.body}`).catch((err) => {
        console.warn('[animation-library] rigged body failed to load; using the built-in mannequin', err);
        return null;
      });
      if (!body) return null;
      const clips: AnimationLibrary['clips'] = new Map();
      await Promise.all(
        Object.values<{ id: string; file: string; loop: boolean }>(index.clips ?? {}).map(async (e) => {
          const g = await loader.loadAsync(`/${e.file}`).catch((err) => {
            console.warn(`[animation-library] clip ${e.id} failed to load`, err);
            return null;
          });
          const clip = g?.animations?.[0];
          if (!clip) return;
          clip.name = e.id;
          let hipsY = NaN;
          for (const track of clip.tracks) {
            if (/Hips\.position$/.test(track.name)) hipsY = centreHips(track.values);
          }
          clips.set(e.id, { loop: Boolean(e.loop), clip, hipsM: hipsY });
        })
      );
      // Raw hip heights are in the rig's units; the standing idle sets the metre scale
      const ref = clips.get('IDLE_STAND')?.hipsM ?? clips.get('WALK')?.hipsM;
      for (const c of clips.values()) c.hipsM = ref && Number.isFinite(c.hipsM) ? (c.hipsM / ref) * 0.95 : 0.95;
      return { body, clips };
    })();
  }
  return libraryPromise;
}

/**
 * How people are drawn. "mannequin" (default): the rigged Meshy figure with library clips + hybrid IK/gaze.
 * "pill" (?body=pill): a capsule body, a sphere head and a cap whose brim shows the facing.
 */
export const DEFAULT_BODY_STYLE: 'pill' | 'mannequin' =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('body') === 'pill' ? 'pill' : 'mannequin';
const SEATED_POSE = /SIT|WRITE|PLACE_STONE|HAND_ON_BOARD|ASTONISHED|KNEEL|CROSS/;
const LYING_POSE = /LIE|SLEEP|RECLINE/;
const FLYING_POSE = /FLY|HOVER|GLIDE|SOAR/;

/** Resolves once the cast's model (the library body, or the shared mannequin) has loaded */
export const mannequinReady = (): Promise<boolean> =>
  Promise.all([loadSharedMannequinGLB(), loadAnimationLibrary()]).then(([g, lib]) => g !== null || lib !== null);

const Q_ARM_L_RELAXED = new THREE.Quaternion(0.01, 0.838, -0.495, 0.225).normalize();
const Q_ARM_R_RELAXED = new THREE.Quaternion(0.22, -0.835, 0.405, 0.295).normalize();
const Q_FORE_L_RELAXED = new THREE.Quaternion(0.068, 0.043, 0.068, 0.994).normalize();
const Q_FORE_R_RELAXED = new THREE.Quaternion(0.142, -0.051, -0.142, 0.978).normalize();

function qRotX(deg: number): THREE.Quaternion {
  return new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), THREE.MathUtils.degToRad(deg));
}

function qRotZ(deg: number): THREE.Quaternion {
  return new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 0, 1), THREE.MathUtils.degToRad(deg));
}

export class SPXCharacterActor {
  public id: string;
  public height: number;
  public accentColor: number;
  public suitColor: number;
  public limbColor: number;
  public skinColor: number;
  public group: THREE.Group;
  public command: Required<SPXActorCommand>;
  private lengths: Record<string, number>;
  private current: {
    pelvisWorld: THREE.Vector3;
    headingRad: number;
    spinePitchRad: number;
    spineRollRad: number;
    handLWorld: THREE.Vector3;
    handRWorld: THREE.Vector3;
    footLWorld: THREE.Vector3;
    footRWorld: THREE.Vector3;
    gazeWorld: THREE.Vector3;
    locomotionPhase: number;
  };
  public telemetry: {
    activeState: string;
    spineLeanDeg: number;
    leftArmReachM: number;
    rightArmReachM: number;
    leftReachStatus: string;
    rightReachStatus: string;
    pelvisElevationM: number;
    lintErrors: string[];
  };
  private procBodyGroup!: THREE.Group;
  private joints!: Record<string, THREE.Object3D>;
  private bones!: Record<string, THREE.Object3D>;
  private groundRing!: THREE.Object3D;

  // Meshy Monochrome Mannequin GLB state
  private glbHolder: THREE.Group | null = null;
  private mixer: THREE.AnimationMixer | null = null;
  private walkAction: THREE.AnimationAction | null = null;
  private runAction: THREE.AnimationAction | null = null;
  private mixamoBones: Record<string, THREE.Object3D> = {};
  private mixamoRestQuats: Record<string, THREE.Quaternion> = {};
  private glbScale = 1.0;
  /** Library clips on the rigged body, and which one is playing */
  private library: AnimationLibrary | null = null;
  private readonly libActions = new Map<string, THREE.AnimationAction>();
  private libCurrent: string | null = null;

  public bodyStyle: 'pill' | 'mannequin';

  constructor(options: {
    id?: string;
    height?: number;
    accentColor?: number;
    suitColor?: number;
    limbColor?: number;
    skinColor?: number;
    bodyStyle?: 'pill' | 'mannequin';
  } = {}) {
    this.id = options.id || 'actor_01';
    this.height = options.height || 1.74;
    this.accentColor = options.accentColor ?? 0x00e5ff;
    this.suitColor = options.suitColor ?? 0xd0d7de;
    this.limbColor = options.limbColor ?? 0xc4cdd6;
    this.skinColor = options.skinColor ?? 0xdde3ea;
    this.bodyStyle = options.bodyStyle ?? DEFAULT_BODY_STYLE;

    this.lengths = {
      upperArm: 0.3,
      forearm: 0.28,
      thigh: 0.43,
      calf: 0.42,
      spineLower: 0.2,
      spineUpper: 0.26,
      neck: 0.1,
      shoulderHalfWidth: 0.2,
      hipHalfWidth: 0.105,
    };

    this.command = {
      base: 'IDLE_STAND',
      pos: [0, 0, 0],
      headingDeg: 0,
      speed: 1.4,
      spineLeanDeg: 4,
      spineRollDeg: 0,
      pelvis: { relation: 'floor', targetSocket: null, seatElevationM: 0.45, offset: [0, 0, 0] },
      leftHand: { op: 'NONE', target: null, liftZ: 0 },
      rightHand: { op: 'NONE', target: null, liftZ: 0 },
      gaze: { op: 'FORWARD', target: null },
      feet: { op: 'AUTO' },
    };

    this.current = {
      pelvisWorld: new THREE.Vector3(0, 0.88, 0),
      headingRad: 0,
      spinePitchRad: 0.07,
      spineRollRad: 0,
      handLWorld: new THREE.Vector3(-0.24, 0.85, 0),
      handRWorld: new THREE.Vector3(0.24, 0.85, 0),
      footLWorld: new THREE.Vector3(-0.12, 0.03, 0),
      footRWorld: new THREE.Vector3(0.12, 0.03, 0),
      gazeWorld: new THREE.Vector3(0, 1.55, 2.0),
      locomotionPhase: 0,
    };

    this.telemetry = {
      activeState: 'IDLE_STAND',
      spineLeanDeg: 4.0,
      leftArmReachM: 0.0,
      rightArmReachM: 0.0,
      leftReachStatus: 'COMFORT',
      rightReachStatus: 'COMFORT',
      pelvisElevationM: 0.88,
      lintErrors: [],
    };

    this.group = new THREE.Group();
    this.group.name = `SPXActor_${this.id}`;
    this.group.userData.actorId = this.id;
    this._buildProceduralMeshRig();
    if (this.bodyStyle === 'pill') this._mountPill();
    else this._mountMannequinGLB();
  }

  public setBodyStyle(style: 'pill' | 'mannequin') {
    if (this.bodyStyle === style) return;
    this.bodyStyle = style;
    if (style === 'pill') {
      if (!this.pill) this._mountPill();
      if (this.pill) this.pill.root.visible = true;
      if (this.glbHolder) this.glbHolder.visible = false;
      if (this.procBodyGroup) this.procBodyGroup.visible = false;
    } else {
      if (this.pill) this.pill.root.visible = false;
      if (this.glbHolder) {
        this.glbHolder.visible = true;
      } else {
        if (this.procBodyGroup) this.procBodyGroup.visible = true;
        this._mountMannequinGLB();
      }
    }
  }

  /** The pill stand-in: body, head and cap, in a root that turns with the actor's heading */
  private pill: { root: THREE.Group; body: THREE.Mesh; head: THREE.Group; standH: number; bodyLen: number; headR: number; bodyR: number } | null = null;

  private _mountPill() {
    const s = this.height / 1.7;
    const headR = 0.115 * s;
    const bodyR = 0.19 * s;
    const bodyLen = this.height - 2 * headR - 0.04 * s;
    const mat = this._mannequinMaterial();
    const accent = new THREE.MeshStandardMaterial({ color: this.accentColor, roughness: 0.45, metalness: 0.05 });
    const root = new THREE.Group();
    root.name = `Pill_${this.id}`;
    const body = new THREE.Mesh(new THREE.CapsuleGeometry(bodyR, Math.max(0.05, bodyLen - 2 * bodyR), 8, 24), mat);
    body.position.y = bodyLen / 2;
    const head = new THREE.Group();
    head.position.y = bodyLen + 0.04 * s + headR;
    const skull = new THREE.Mesh(new THREE.SphereGeometry(headR, 28, 20), mat);
    // The cap: a crown on the head and a brim pointing the way the person faces (+z is forward)
    const crown = new THREE.Mesh(new THREE.SphereGeometry(headR * 1.05, 28, 12, 0, Math.PI * 2, 0, Math.PI / 2.1), accent);
    crown.position.y = headR * 0.12;
    // A long brim, so facing reads at a glance from any angle
    const brim = new THREE.Mesh(new THREE.CylinderGeometry(headR * 1.15, headR * 1.15, 0.016 * s, 32, 1, false, -Math.PI / 2, Math.PI), accent);
    brim.position.set(0, headR * 0.36, headR * 0.62);
    brim.scale.set(0.95, 1, 1.45);
    head.add(skull, crown, brim);
    // Two eyes on the face (white eyeball, dark pupil): crude, but they tell the video model which way the person looks
    const eyeWhite = new THREE.MeshStandardMaterial({ color: 0xf7f7f2, roughness: 0.35 });
    const pupil = new THREE.MeshStandardMaterial({ color: 0x111316, roughness: 0.3 });
    for (const side of [-1, 1]) {
      const dir = new THREE.Vector3(side * 0.38, -0.2, 0.9).normalize();
      const eye = new THREE.Mesh(new THREE.SphereGeometry(headR * 0.21, 16, 12), eyeWhite);
      eye.position.copy(dir).multiplyScalar(headR * 0.96);
      const dot = new THREE.Mesh(new THREE.SphereGeometry(headR * 0.1, 12, 10), pupil);
      dot.position.copy(dir).multiplyScalar(headR * 0.96 + headR * 0.15);
      head.add(eye, dot);
    }
    root.add(body, head);
    root.traverse((o) => {
      const m = o as THREE.Mesh;
      if (m.isMesh) {
        m.castShadow = true;
        m.receiveShadow = true;
      }
    });
    this.group.add(root);
    this.pill = { root, body, head, standH: this.height, bodyLen, headR, bodyR };
    if (this.procBodyGroup) this.procBodyGroup.visible = false;
  }

  /** Place, turn and seat the pill: it glides on its mark; seated it rests on the real seat, lying it lies flat */
  private _updatePill(rawBase: string, basePos: THREE.Vector3, k: number) {
    const p = this.pill!;
    const seated = SEATED_POSE.test(rawBase);
    const lying = LYING_POSE.test(rawBase);
    const seat = this.command.pelvis?.seatElevationM ?? 0;
    // Seated, the head sits about 0.85 m above the seat, as it does for a seated person
    const squash = seated ? Math.max(0.25, (0.85 * (p.standH / 1.7) - 2 * p.headR - 0.04 * (p.standH / 1.7)) / p.bodyLen) : 1;
    p.body.scale.y += (squash - p.body.scale.y) * k;
    p.body.position.y = (p.bodyLen * p.body.scale.y) / 2;
    const headY = p.bodyLen * p.body.scale.y + 0.04 * (p.standH / 1.7) + p.headR;
    p.head.position.y += (headY - p.head.position.y) * k;
    const lift = seated || lying ? seat : 0;
    p.root.position.set(basePos.x, p.root.position.y + (lift + (lying ? p.bodyR : 0) - p.root.position.y) * k, basePos.z);
    p.root.rotation.set(lying ? -Math.PI / 2 : 0, this.current.headingRad, 0, 'YXZ');
  }

  public spxToThree(arr?: [number, number, number]): THREE.Vector3 {
    if (!arr || arr.length < 3) return new THREE.Vector3();
    return new THREE.Vector3(arr[0], arr[2], arr[1]);
  }

  private _mountMannequinGLB() {
    loadAnimationLibrary().then((lib) => (lib ? this._mountLibraryBody(lib) : this._mountLegacyMannequin()));
  }

  private _mannequinMaterial() {
    const baseCol = new THREE.Color(0xdce2e9).lerp(new THREE.Color(this.accentColor), 0.24);
    return new THREE.MeshStandardMaterial({
      color: baseCol,
      roughness: 0.34,
      metalness: 0.14,
      emissive: new THREE.Color(this.accentColor),
      emissiveIntensity: 0.06,
    });
  }

  /** The rigged body every library clip was made on, scaled to the actor's height */
  private _mountLibraryBody(lib: AnimationLibrary) {
    const cloned = cloneSkeleton(lib.body.scene) as THREE.Group;
    const box = new THREE.Box3().setFromObject(cloned);
    const bodyH = box.max.y - box.min.y;
    this.glbScale = bodyH > 0.1 ? this.height / bodyH : 1;
    cloned.scale.setScalar(this.glbScale);
    const mat = this._mannequinMaterial();
    mat.color.set(0xffffff);
    mat.vertexColors = true;
    mat.emissiveIntensity = 0;
    mat.roughness = BODY_SURFACE.roughness;
    mat.metalness = BODY_SURFACE.metalness;
    cloned.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (!mesh.isMesh) return;
      const body = mesh.geometry as THREE.BufferGeometry;
      if (!body.getAttribute('color')) {
        body.setAttribute('color', new THREE.BufferAttribute(figureColors(body.getAttribute('position').array, body.getAttribute('normal').array), 3));
      }
      mesh.material = mat;
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      mesh.frustumCulled = false;
    });
    this.mixer = new THREE.AnimationMixer(cloned);
    for (const [id, c] of lib.clips) {
      const action = this.mixer.clipAction(c.clip);
      action.setLoop(c.loop ? THREE.LoopRepeat : THREE.LoopOnce, Infinity);
      action.clampWhenFinished = !c.loop;
      this.libActions.set(id, action);
    }
    this.library = lib;
    const holder = new THREE.Group();
    holder.name = `MannequinLibrary_${this.id}`;
    holder.add(cloned);
    this.glbHolder = holder;
    this.group.add(holder);
    if (this.procBodyGroup) this.procBodyGroup.visible = false;
  }

  private readonly partBones = new Map<string, THREE.Object3D | null>();

  private _bone(name: string): THREE.Object3D | null {
    if (!this.partBones.has(name)) {
      const re = new RegExp(`(^|mixamorig:?)${name}$`);
      let hit: THREE.Object3D | null = null;
      this.glbHolder?.traverse((o) => {
        if (!hit && re.test(o.name)) hit = o;
      });
      if (hit || this.glbHolder) this.partBones.set(name, hit);
      return hit;
    }
    return this.partBones.get(name) ?? null;
  }

  /**
   * World position of a body part, for cameras that aim at people: head, face, chest, hips,
   * hands (between both), lhand, rhand, feet. Read after the pose for this frame is applied.
   */
  public partWorld(part: string): THREE.Vector3 {
    if (this.bodyStyle === 'pill' && this.pill) return this._pillPart(part);
    const at = (name: string) => this._bone(name)?.getWorldPosition(new THREE.Vector3()) ?? null;
    const base = this.group.getWorldPosition(new THREE.Vector3());
    const up = (k: number) => base.clone().add(new THREE.Vector3(0, this.height * k, 0));
    const fwd = new THREE.Vector3(Math.sin(this.current.headingRad), 0, Math.cos(this.current.headingRad));
    switch (part) {
      case 'face': {
        const h = at('Head');
        return h ? h.add(new THREE.Vector3(0, 0.07 * (this.height / 1.7), 0)).addScaledVector(fwd, 0.07) : up(0.92);
      }
      case 'head':
        return at('Head')?.add(new THREE.Vector3(0, 0.06 * (this.height / 1.7), 0)) ?? up(0.92);
      case 'chest':
        return at('Spine2') ?? at('Spine1') ?? at('Spine')?.add(new THREE.Vector3(0, 0.12, 0)) ?? up(0.72);
      case 'hips':
        return at('Hips') ?? up(0.55);
      case 'lhand':
        return at('LeftHand') ?? up(0.5);
      case 'rhand':
        return at('RightHand') ?? up(0.5);
      case 'hands': {
        const l = at('LeftHand');
        const r = at('RightHand');
        return l && r ? l.add(r).multiplyScalar(0.5) : l ?? r ?? up(0.5);
      }
      case 'feet': {
        const l = at('LeftFoot');
        const r = at('RightFoot');
        return l && r ? l.add(r).multiplyScalar(0.5) : up(0.05);
      }
      default:
        return up(0.55);
    }
  }

  /** Body parts on the pill: the head sphere, the face under the brim, the chest and base of the capsule */
  private _pillPart(part: string): THREE.Vector3 {
    const p = this.pill!;
    p.root.updateWorldMatrix(true, false);
    const local = (x: number, y: number, z: number) => p.root.localToWorld(new THREE.Vector3(x, y, z));
    const top = p.bodyLen * p.body.scale.y;
    switch (part) {
      case 'face':
        return local(0, p.head.position.y, p.headR * 0.9);
      case 'head':
        return local(0, p.head.position.y, 0);
      case 'chest':
        return local(0, top * 0.78, 0);
      case 'hands':
      case 'lhand':
      case 'rhand':
        return local(0, top * 0.55, p.bodyR);
      case 'hips':
        return local(0, top * 0.4, 0);
      case 'feet':
        return local(0, 0.05, 0);
      default:
        return local(0, top * 0.55, 0);
    }
  }

  /** Cross-fade to the clip for a pose: its own name first, then the clips that stand in for it */
  private _playLibraryClip(rawBase: string, base: string) {
    const want = [rawBase, ...(POSE_CLIPS[base] ?? []), ...POSE_CLIPS.IDLE_STAND].find((id) => this.libActions.has(id));
    if (!want || want === this.libCurrent) return;
    const next = this.libActions.get(want)!;
    const prev = this.libCurrent ? this.libActions.get(this.libCurrent) : undefined;
    next.reset().play();
    if (prev) next.crossFadeFrom(prev, 0.3, false);
    this.libCurrent = want;
  }

  private _mountLegacyMannequin() {
    loadSharedMannequinGLB().then((gltf) => {
      if (!gltf || !gltf.scene) return;
      const cloned = cloneSkeleton(gltf.scene) as THREE.Group;
      this.glbScale = this.height / 1.66;
      cloned.scale.setScalar(this.glbScale);
      const mannequinMat = this._mannequinMaterial();

      cloned.traverse((obj) => {
        // GLTFLoader sanitizes node names ("mixamorig:Hips" arrives as "mixamorigHips"); accept both
        const bone = /^mixamorig:?(.+)$/.exec(obj.name || '');
        if (bone) {
          const shortName = bone[1];
          this.mixamoBones[shortName] = obj;
          this.mixamoRestQuats[shortName] = obj.quaternion.clone();
        }
        const mesh = obj as THREE.Mesh;
        if (mesh.isMesh) {
          mesh.geometry = mesh.geometry.clone();
          mesh.geometry.computeVertexNormals();
          mesh.material = mannequinMat;
          mesh.castShadow = true;
          mesh.receiveShadow = true;
          mesh.frustumCulled = false;
        }
      });

      this.mixer = new THREE.AnimationMixer(cloned);
      const walkClip = (gltf.animations || []).find((a) => /walk/i.test(a.name));
      const runClip = (gltf.animations || []).find((a) => /run/i.test(a.name));
      if (walkClip) {
        this.walkAction = this.mixer.clipAction(walkClip);
        this.walkAction.play();
        this.walkAction.enabled = false;
      }
      if (runClip) {
        this.runAction = this.mixer.clipAction(runClip);
        this.runAction.play();
        this.runAction.enabled = false;
      }

      const holder = new THREE.Group();
      holder.name = `MannequinGLB_${this.id}`;
      holder.add(cloned);
      this.glbHolder = holder;
      this.group.add(holder);

      // Hide procedural fallback body once smooth GLB mannequin is mounted
      if (this.procBodyGroup) {
        this.procBodyGroup.visible = false;
      }
    });
  }

  private _buildProceduralMeshRig() {
    this.procBodyGroup = new THREE.Group();
    this.group.add(this.procBodyGroup);

    const monochromeBase = new THREE.Color(0xd8dee6).lerp(new THREE.Color(this.accentColor), 0.2);
    const matSuit = new THREE.MeshStandardMaterial({ color: monochromeBase, roughness: 0.34, metalness: 0.14 });
    const matLimb = new THREE.MeshStandardMaterial({ color: monochromeBase.clone().multiplyScalar(0.95), roughness: 0.38, metalness: 0.12 });
    const matSkin = new THREE.MeshStandardMaterial({ color: 0xe6ebf0, roughness: 0.32, metalness: 0.1 });
    const matAccent = new THREE.MeshStandardMaterial({
      color: this.accentColor,
      emissive: this.accentColor,
      emissiveIntensity: 0.35,
      roughness: 0.22,
    });
    const matVisor = new THREE.MeshStandardMaterial({ color: 0x111827, roughness: 0.15, metalness: 0.85 });
    const matSole = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.45, metalness: 0.1 });

    const makeJoint = (r: number, mat: THREE.Material = matLimb) => {
      const geo = new THREE.SphereGeometry(r, 28, 24);
      geo.computeVertexNormals();
      const m = new THREE.Mesh(geo, mat);
      m.castShadow = true;
      m.receiveShadow = true;
      return m;
    };

    const makeSmoothSegment = (
      rTopX: number,
      rTopZ: number,
      rBotX: number,
      rBotZ: number,
      len: number,
      mat: THREE.Material,
      options: { muscleSwirl?: boolean; calfCurve?: boolean } = {}
    ) => {
      const holder = new THREE.Group();
      const geo = new THREE.CylinderGeometry(rTopX, rBotX, len, 28, 8, false);
      geo.translate(0, len * 0.5, 0);
      geo.computeVertexNormals();
      const mesh = new THREE.Mesh(geo, mat);
      mesh.scale.set(1.0, 1.0, (rTopZ + rBotZ) / (rTopX + rBotX || 1));
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      holder.add(mesh);

      if (options.muscleSwirl) {
        const bellyGeo = new THREE.SphereGeometry((rTopX + rBotX) * 0.52, 24, 20);
        bellyGeo.computeVertexNormals();
        const belly = new THREE.Mesh(bellyGeo, mat);
        belly.scale.set(0.92, len * 3.2, 0.88);
        belly.position.set(0, len * 0.52, (rTopZ + rBotZ) * 0.08);
        belly.castShadow = true;
        holder.add(belly);
      }

      if (options.calfCurve) {
        const gastrocGeo = new THREE.SphereGeometry((rTopX + rBotX) * 0.5, 24, 20);
        gastrocGeo.computeVertexNormals();
        const gastroc = new THREE.Mesh(gastrocGeo, mat);
        gastroc.scale.set(0.88, 1.5, 0.82);
        gastroc.position.set(0, len * 0.62, -(rTopZ + rBotZ) * 0.25);
        gastroc.castShadow = true;
        holder.add(gastroc);
      }

      return holder;
    };

    this.joints = {
      pelvis: makeJoint(0.096, matSuit),
      waist: makeJoint(0.088, matSuit),
      chest: makeJoint(0.112, matSuit),
      neck: makeJoint(0.052, matSkin),
      head: new THREE.Group(),
      shL: makeJoint(0.062, matSuit),
      shR: makeJoint(0.062, matSuit),
      elbL: makeJoint(0.044, matLimb),
      elbR: makeJoint(0.044, matLimb),
      handL: new THREE.Group(),
      handR: new THREE.Group(),
      hipL: makeJoint(0.072, matSuit),
      hipR: makeJoint(0.072, matSuit),
      kneeL: new THREE.Group(),
      kneeR: new THREE.Group(),
      ankleL: makeJoint(0.042, matLimb),
      ankleR: makeJoint(0.042, matLimb),
    };

    // 1. Smooth Contoured Mannequin Head (High-subdivision ovoid cranium + jawline + directional visor)
    const craniumGeo = new THREE.SphereGeometry(0.112, 32, 28);
    craniumGeo.computeVertexNormals();
    const cranium = new THREE.Mesh(craniumGeo, matSkin);
    cranium.scale.set(0.88, 1.15, 1.02);
    cranium.castShadow = true;

    const jawGeo = new THREE.SphereGeometry(0.086, 28, 24);
    jawGeo.computeVertexNormals();
    const jaw = new THREE.Mesh(jawGeo, matSkin);
    jaw.scale.set(0.82, 0.95, 0.92);
    jaw.position.set(0, -0.042, 0.025);
    jaw.castShadow = true;

    const noseBridge = new THREE.Mesh(new THREE.CapsuleGeometry(0.011, 0.032, 12, 16), matSkin);
    noseBridge.rotation.x = -0.22;
    noseBridge.position.set(0, -0.008, 0.112);

    const visorGeo = new THREE.CapsuleGeometry(0.022, 0.1, 16, 24);
    visorGeo.rotateZ(Math.PI / 2);
    const visor = new THREE.Mesh(visorGeo, matVisor);
    visor.scale.set(1.0, 0.85, 0.65);
    visor.position.set(0, 0.018, 0.088);

    const visorAccent = new THREE.Mesh(new THREE.CapsuleGeometry(0.007, 0.095, 12, 16), matAccent);
    visorAccent.rotation.z = Math.PI / 2;
    visorAccent.position.set(0, 0.018, 0.104);

    this.joints.head.add(cranium, jaw, noseBridge, visor, visorAccent);

    // 2. Smooth Sculpted Hands
    const buildHand = (isLeft: boolean) => {
      const g = new THREE.Group();
      const palm = new THREE.Mesh(new THREE.SphereGeometry(0.036, 20, 16), matSkin);
      palm.scale.set(0.85, 0.45, 1.25);
      palm.position.set(0, 0, 0.025);
      palm.castShadow = true;
      const thumb = new THREE.Mesh(new THREE.CapsuleGeometry(0.01, 0.024, 8, 12), matSkin);
      thumb.rotation.x = Math.PI / 2;
      thumb.rotation.y = isLeft ? 0.4 : -0.4;
      thumb.position.set(isLeft ? 0.028 : -0.028, 0, 0.02);
      g.add(palm, thumb);
      return g;
    };
    this.joints.handL.add(buildHand(true));
    this.joints.handR.add(buildHand(false));

    // 3. Smooth Knee Joints with Contoured Patella
    const buildKnee = () => {
      const g = new THREE.Group();
      const ball = makeJoint(0.052, matLimb);
      const patella = new THREE.Mesh(new THREE.SphereGeometry(0.036, 20, 16), matSuit);
      patella.scale.set(0.85, 1.1, 0.6);
      patella.position.set(0, 0, 0.032);
      g.add(ball, patella);
      return g;
    };
    this.joints.kneeL.add(buildKnee());
    this.joints.kneeR.add(buildKnee());

    // 4. Smooth Contoured Footwear
    const buildShoe = () => {
      const g = new THREE.Group();
      const upper = new THREE.Mesh(new THREE.CapsuleGeometry(0.044, 0.11, 16, 24), matSuit);
      upper.rotation.x = Math.PI / 2;
      upper.scale.set(1.05, 1.0, 0.72);
      upper.position.set(0, 0.034, 0.02);
      upper.castShadow = true;
      const sole = new THREE.Mesh(new THREE.CapsuleGeometry(0.048, 0.12, 12, 20), matSole);
      sole.rotation.x = Math.PI / 2;
      sole.scale.set(1.08, 1.02, 0.28);
      sole.position.set(0, 0.012, 0.022);
      sole.receiveShadow = true;
      g.add(upper, sole);
      return g;
    };

    // 5. Smooth Contoured Upper & Lower Torso
    const upperTorsoGroup = makeSmoothSegment(0.155, 0.115, 0.125, 0.098, 1.0, matSuit, { muscleSwirl: true });
    const collarRing = new THREE.Mesh(new THREE.TorusGeometry(0.078, 0.012, 16, 32), matAccent);
    collarRing.rotation.x = Math.PI / 2;
    collarRing.position.set(0, 0.92, 0.01);
    upperTorsoGroup.add(collarRing);

    const lowerTorsoGroup = makeSmoothSegment(0.125, 0.098, 0.112, 0.092, 1.0, matSuit, { muscleSwirl: true });
    const pelvisBarGroup = makeSmoothSegment(0.052, 0.052, 0.052, 0.052, 1.0, matSuit);

    this.bones = {
      lowerTorso: lowerTorsoGroup,
      upperTorso: upperTorsoGroup,
      clavicleBar: makeSmoothSegment(0.042, 0.042, 0.042, 0.042, 1.0, matSuit),
      pelvisBar: pelvisBarGroup,
      upperArmL: makeSmoothSegment(0.052, 0.048, 0.042, 0.038, 1.0, matSuit, { muscleSwirl: true }),
      forearmL: makeSmoothSegment(0.042, 0.038, 0.032, 0.028, 1.0, matSkin, { muscleSwirl: true }),
      upperArmR: makeSmoothSegment(0.052, 0.048, 0.042, 0.038, 1.0, matSuit, { muscleSwirl: true }),
      forearmR: makeSmoothSegment(0.042, 0.038, 0.032, 0.028, 1.0, matSkin, { muscleSwirl: true }),
      thighL: makeSmoothSegment(0.078, 0.072, 0.054, 0.05, 1.0, matLimb, { muscleSwirl: true }),
      calfL: makeSmoothSegment(0.052, 0.048, 0.038, 0.035, 1.0, matLimb, { calfCurve: true }),
      thighR: makeSmoothSegment(0.078, 0.072, 0.054, 0.05, 1.0, matLimb, { muscleSwirl: true }),
      calfR: makeSmoothSegment(0.052, 0.048, 0.038, 0.035, 1.0, matLimb, { calfCurve: true }),
      shoeL: buildShoe(),
      shoeR: buildShoe(),
    };

    Object.values(this.joints).forEach((j) => this.procBodyGroup.add(j));
    Object.values(this.bones).forEach((b) => this.procBodyGroup.add(b));

    const ringGeo = new THREE.RingGeometry(0.28, 0.33, 48);
    ringGeo.rotateX(-Math.PI / 2);
    const ringMesh = new THREE.Mesh(
      ringGeo,
      new THREE.MeshBasicMaterial({ color: this.accentColor, side: THREE.DoubleSide, transparent: true, opacity: 0.85 })
    );

    const arrowGeo = new THREE.ConeGeometry(0.075, 0.16, 4);
    arrowGeo.rotateX(Math.PI / 2);
    const arrowMesh = new THREE.Mesh(
      arrowGeo,
      new THREE.MeshBasicMaterial({ color: this.accentColor, side: THREE.DoubleSide })
    );
    arrowMesh.position.set(0, 0.008, 0.38);

    const ringHolder = new THREE.Group();
    ringHolder.add(ringMesh, arrowMesh);
    this.groundRing = ringHolder;
    this.group.add(this.groundRing);
  }

  private _alignBone(boneGroup: THREE.Object3D, pA: THREE.Vector3, pB: THREE.Vector3) {
    const dir = new THREE.Vector3().subVectors(pB, pA);
    const len = dir.length();
    if (len < 1e-4) return;
    boneGroup.position.copy(pA);
    boneGroup.scale.set(1, len, 1);
    boneGroup.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  }

  public solveTwoBoneIK(
    rootPos: THREE.Vector3,
    targetPos: THREE.Vector3,
    l1: number,
    l2: number,
    poleVector: THREE.Vector3
  ) {
    const diff = new THREE.Vector3().subVectors(targetPos, rootPos);
    const rawDist = diff.length();
    const maxReach = l1 + l2 - 0.003;
    const minReach = Math.abs(l1 - l2) + 0.01;
    const d = Math.max(minReach, Math.min(rawDist, maxReach));

    const effTarget = rootPos.clone().add(diff.clone().normalize().multiplyScalar(d));
    const cosAngle = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d);
    const angle = Math.acos(Math.max(-1, Math.min(1, cosAngle)));

    const u = new THREE.Vector3().subVectors(effTarget, rootPos).normalize();
    const poleProj = poleVector.clone().sub(u.clone().multiplyScalar(poleVector.dot(u)));
    if (poleProj.lengthSq() < 1e-5) poleProj.set(0, 0, 1);
    poleProj.normalize();

    const midPos = rootPos
      .clone()
      .add(u.clone().multiplyScalar(Math.cos(angle) * l1))
      .add(poleProj.clone().multiplyScalar(Math.sin(angle) * l1));

    return {
      mid: midPos,
      end: effTarget,
      rawDist,
      clamped: rawDist > maxReach,
    };
  }

  public applyMetadataCommand(cmd: SPXActorCommand) {
    this.command = {
      ...this.command,
      ...cmd,
      pelvis: { ...this.command.pelvis, ...(cmd.pelvis || {}) },
      leftHand: { ...this.command.leftHand, ...(cmd.leftHand || {}) },
      rightHand: { ...this.command.rightHand, ...(cmd.rightHand || {}) },
      gaze: { ...this.command.gaze, ...(cmd.gaze || {}) },
      feet: { ...this.command.feet, ...(cmd.feet || {}) },
    };
    return this.telemetry;
  }

  public update(dt = 0.016, elapsedTime = 0) {
    const cmd = this.command;
    const rawBase = (cmd.base || 'IDLE_STAND').toUpperCase();
    const base =
      rawBase === 'SIT' || rawBase === 'SITTING' || rawBase === 'SEATED_WORK' || rawBase === 'SIT_WORK'
        ? 'SIT_WORK'
        : rawBase === 'SEATED_RELAXED' || rawBase === 'SIT_RELAXED' || rawBase === 'SIT_RELAX'
        ? 'SIT_RELAXED'
        : rawBase === 'LEAN' || rawBase === 'LEANING'
        ? 'LEAN'
        : rawBase === 'RECLINED_SLEEP' || rawBase === 'LIE_SUPINE' || rawBase === 'LIE' || rawBase === 'LAY' || rawBase === 'LYING'
        ? 'LIE_SUPINE'
        : FLYING_POSE.test(rawBase)
        ? 'FLY'
        : rawBase === 'WALK_CARRY' || rawBase === 'WALK_PATH'
        ? 'WALK'
        : rawBase;

    const lerpFactor = Math.min(1, dt * 12);

    const targetHeadingRad = ((cmd.headingDeg || 0) * Math.PI) / 180;
    // Turn the short way round, so a heading across ±180° never spins the actor a full circle
    const turn = Math.atan2(Math.sin(targetHeadingRad - this.current.headingRad), Math.cos(targetHeadingRad - this.current.headingRad));
    // Pills turn gently (about half a second), so a new gaze never whips the stand-in round on screen
    this.current.headingRad += turn * (this.bodyStyle === 'pill' ? Math.min(1, dt * 5) : lerpFactor);
    const fwd = new THREE.Vector3(Math.sin(this.current.headingRad), 0, Math.cos(this.current.headingRad));
    const right = new THREE.Vector3(fwd.z, 0, -fwd.x);

    const basePos = cmd.pos ? this.spxToThree(cmd.pos) : new THREE.Vector3(0, 0, 0);
    if (this.bodyStyle === 'pill' && this.pill) {
      // The cap's brim shows facing; the mannequin's ground ring would sit unmoved at the origin
      this.groundRing.visible = false;
      // Height changes (sit, stand, lie) settle over about a third of a second, never in a frame or two
      this._updatePill(rawBase, basePos, Math.min(1, dt * 3));
      this.telemetry.activeState = base;
      return;
    }
    this.groundRing.visible = base !== 'FLY';
    const targetPelvis = new THREE.Vector3(basePos.x, 0.88, basePos.z);
    const targetFootL = new THREE.Vector3();
    const targetFootR = new THREE.Vector3();
    let targetHandL = new THREE.Vector3();
    let targetHandR = new THREE.Vector3();
    let targetGaze = new THREE.Vector3();
    let targetSpinePitch = ((cmd.spineLeanDeg ?? 4) * Math.PI) / 180;
    const targetSpineRoll = ((cmd.spineRollDeg ?? 0) * Math.PI) / 180;
    let isLying = false;

    const breath = Math.sin(elapsedTime * 2.4) * 0.012;

    if (base === 'FLY') {
      const hover = Math.sin(elapsedTime * 3.1) * 0.04;
      targetPelvis.set(basePos.x, 0.92 + hover, basePos.z);
      targetSpinePitch = ((cmd.spineLeanDeg ?? 22) * Math.PI) / 180;
      targetFootL.copy(basePos).addScaledVector(right, -0.13).addScaledVector(fwd, -0.24).setY(0.14 + hover * 0.6);
      targetFootR.copy(basePos).addScaledVector(right, 0.13).addScaledVector(fwd, -0.32).setY(0.2 + hover * 0.6);
      targetHandL.copy(targetPelvis).addScaledVector(right, -0.28).addScaledVector(fwd, -0.06).add(new THREE.Vector3(0, -0.04, 0));
      targetHandR.copy(targetPelvis).addScaledVector(right, 0.28).addScaledVector(fwd, -0.06).add(new THREE.Vector3(0, -0.04, 0));
      targetGaze.copy(targetPelvis).addScaledVector(fwd, 3.2).add(new THREE.Vector3(0, 0.72, 0));
    } else if (base === 'SIT_WORK' || base === 'SIT_RELAXED') {
      const seatZ = cmd.pelvis?.seatElevationM ?? (basePos.y > 0.1 ? basePos.y : 0.46);
      const relaxLean = base === 'SIT_RELAXED' ? -12 : 6;
      targetSpinePitch = ((cmd.spineLeanDeg ?? relaxLean) * Math.PI) / 180;
      targetPelvis.set(basePos.x, seatZ, basePos.z);
      targetFootL.copy(basePos).addScaledVector(right, -0.14).addScaledVector(fwd, 0.42).setY(0.03);
      targetFootR.copy(basePos).addScaledVector(right, 0.14).addScaledVector(fwd, 0.42).setY(0.03);

      const typeJitter = Math.sin(elapsedTime * 14) * 0.012;
      targetHandL.copy(basePos).addScaledVector(right, -0.16).addScaledVector(fwd, 0.46).setY(0.76 + typeJitter);
      targetHandR.copy(basePos).addScaledVector(right, 0.18).addScaledVector(fwd, 0.46).setY(0.76 - typeJitter);
      targetGaze.copy(basePos).addScaledVector(fwd, 1.5).setY(1.15);
    } else if (base === 'LEAN') {
      const leanZ = cmd.pelvis?.seatElevationM ?? 0.82;
      targetSpinePitch = ((cmd.spineLeanDeg ?? -8) * Math.PI) / 180;
      targetPelvis.set(basePos.x, leanZ, basePos.z).addScaledVector(fwd, -0.08);
      targetFootL.copy(basePos).addScaledVector(right, -0.16).addScaledVector(fwd, 0.18).setY(0.03);
      targetFootR.copy(basePos).addScaledVector(right, 0.14).addScaledVector(fwd, 0.05).setY(0.03);
      targetHandL.copy(basePos).addScaledVector(right, -0.22).addScaledVector(fwd, 0.25).setY(0.88);
      targetHandR.copy(basePos).addScaledVector(right, 0.22).addScaledVector(fwd, 0.25).setY(0.88);
      targetGaze.copy(basePos).addScaledVector(fwd, 2.5).setY(1.35);
    } else if (base === 'LIE_SUPINE') {
      isLying = true;
      const mattressZ = cmd.pelvis?.seatElevationM ?? 0.56;
      targetPelvis.set(basePos.x, mattressZ, basePos.z);
      targetSpinePitch = (-86 * Math.PI) / 180;
      targetFootL.copy(basePos).addScaledVector(right, -0.13).addScaledVector(fwd, 0.78).setY(mattressZ - 0.02);
      targetFootR.copy(basePos).addScaledVector(right, 0.13).addScaledVector(fwd, 0.78).setY(mattressZ - 0.02);
      targetHandL.copy(basePos).addScaledVector(right, -0.24).addScaledVector(fwd, 0.05).setY(mattressZ + 0.06);
      targetHandR.copy(basePos).addScaledVector(right, 0.24).addScaledVector(fwd, 0.05).setY(mattressZ + 0.06);
      targetGaze.copy(basePos).setY(2.8);
    } else if (base === 'WALK' || base === 'RUN') {
      const isRun = base === 'RUN';
      const freq = isRun ? 10.5 : 6.4;
      const strideLen = isRun ? 0.44 : 0.26;
      const footLift = isRun ? 0.2 : 0.1;
      const bobAmp = isRun ? 0.07 : 0.035;
      this.current.locomotionPhase += dt * freq;
      const ph = this.current.locomotionPhase;

      const bob = Math.abs(Math.sin(ph)) * bobAmp;
      targetPelvis.set(basePos.x, (isRun ? 0.84 : 0.88) + bob, basePos.z);
      targetSpinePitch = ((isRun ? 16 : 7) * Math.PI) / 180;

      const sL = Math.sin(ph) * strideLen;
      const sR = -Math.sin(ph) * strideLen;
      const lL = Math.max(0, Math.cos(ph)) * footLift;
      const lR = Math.max(0, -Math.cos(ph)) * footLift;

      targetFootL.copy(basePos).addScaledVector(right, -0.12).addScaledVector(fwd, sL).setY(0.03 + lL);
      targetFootR.copy(basePos).addScaledVector(right, 0.12).addScaledVector(fwd, sR).setY(0.03 + lR);

      const armSwing = isRun ? 0.32 : 0.2;
      targetHandL.copy(targetPelvis).addScaledVector(right, -0.23).addScaledVector(fwd, -sL * armSwing).add(new THREE.Vector3(0, 0.05, 0));
      targetHandR.copy(targetPelvis).addScaledVector(right, 0.23).addScaledVector(fwd, -sR * armSwing).add(new THREE.Vector3(0, 0.05, 0));
      targetGaze.copy(targetPelvis).addScaledVector(fwd, 3.0).add(new THREE.Vector3(0, 0.65, 0));
    } else {
      targetPelvis.set(basePos.x, 0.88 + breath, basePos.z);
      targetFootL.copy(basePos).addScaledVector(right, -0.13).setY(0.03);
      targetFootR.copy(basePos).addScaledVector(right, 0.13).setY(0.03);
      targetHandL.copy(targetPelvis).addScaledVector(right, -0.23).addScaledVector(fwd, 0.06).add(new THREE.Vector3(0, -0.02, 0));
      targetHandR.copy(targetPelvis).addScaledVector(right, 0.23).addScaledVector(fwd, 0.06).add(new THREE.Vector3(0, -0.02, 0));
      targetGaze.copy(targetPelvis).addScaledVector(fwd, 2.0).add(new THREE.Vector3(0, 0.68, 0));
    }

    let autoLeanAddRad = 0;
    const checkEffectorOverride = (
      handCmd: SPXActorCommand['leftHand'],
      defaultVec: THREE.Vector3,
      isLeft: boolean
    ) => {
      if (!handCmd || handCmd.op === 'NONE' || !handCmd.targetPos) return defaultVec;
      const tVec = this.spxToThree(handCmd.targetPos);
      tVec.y += handCmd.liftZ || 0;
      const approxSh = targetPelvis
        .clone()
        .add(new THREE.Vector3(0, 0.44, 0))
        .addScaledVector(right, isLeft ? -0.2 : 0.2);
      const dist = approxSh.distanceTo(tVec);
      if (dist > 0.52 && dist <= 0.78) {
        autoLeanAddRad = Math.max(autoLeanAddRad, Math.min(0.48, (dist - 0.5) * 1.35));
      }
      return tVec;
    };

    targetHandL = checkEffectorOverride(cmd.leftHand, targetHandL, true);
    targetHandR = checkEffectorOverride(cmd.rightHand, targetHandR, false);
    if (cmd.gaze?.targetPos && cmd.gaze.op !== 'FORWARD') {
      targetGaze = this.spxToThree(cmd.gaze.targetPos);
    }

    targetSpinePitch += autoLeanAddRad;

    this.current.pelvisWorld.lerp(targetPelvis, lerpFactor);
    this.current.spinePitchRad += (targetSpinePitch - this.current.spinePitchRad) * lerpFactor;
    this.current.spineRollRad += (targetSpineRoll - this.current.spineRollRad) * lerpFactor;
    this.current.handLWorld.lerp(targetHandL, lerpFactor);
    this.current.handRWorld.lerp(targetHandR, lerpFactor);
    this.current.footLWorld.lerp(targetFootL, lerpFactor);
    this.current.footRWorld.lerp(targetFootR, lerpFactor);
    this.current.gazeWorld.lerp(targetGaze, lerpFactor);

    const pelvis = this.current.pelvisWorld;
    const pitch = this.current.spinePitchRad;
    const spineUpDir = new THREE.Vector3(
      fwd.x * Math.sin(pitch),
      Math.cos(pitch),
      fwd.z * Math.sin(pitch)
    ).normalize();

    const waist = pelvis.clone().addScaledVector(spineUpDir, this.lengths.spineLower);
    const chest = waist.clone().addScaledVector(spineUpDir, this.lengths.spineUpper);
    const neck = chest.clone().addScaledVector(spineUpDir, this.lengths.neck);
    const headPos = neck.clone().addScaledVector(spineUpDir, 0.12);

    const shL = chest.clone().addScaledVector(right, -this.lengths.shoulderHalfWidth);
    const shR = chest.clone().addScaledVector(right, this.lengths.shoulderHalfWidth);
    const hipL = pelvis.clone().addScaledVector(right, -this.lengths.hipHalfWidth);
    const hipR = pelvis.clone().addScaledVector(right, this.lengths.hipHalfWidth);

    const kneePole = isLying ? new THREE.Vector3(0, 1, 0) : fwd.clone().add(new THREE.Vector3(0, 0.2, 0)).normalize();
    const elbowPoleL = fwd.clone().multiplyScalar(-0.6).addScaledVector(right, -0.5).add(new THREE.Vector3(0, -0.5, 0)).normalize();
    const elbowPoleR = fwd.clone().multiplyScalar(-0.6).addScaledVector(right, 0.5).add(new THREE.Vector3(0, -0.5, 0)).normalize();

    const legLIK = this.solveTwoBoneIK(hipL, this.current.footLWorld, this.lengths.thigh, this.lengths.calf, kneePole);
    const legRIK = this.solveTwoBoneIK(hipR, this.current.footRWorld, this.lengths.thigh, this.lengths.calf, kneePole);
    const armLIK = this.solveTwoBoneIK(shL, this.current.handLWorld, this.lengths.upperArm, this.lengths.forearm, elbowPoleL);
    const armRIK = this.solveTwoBoneIK(shR, this.current.handRWorld, this.lengths.upperArm, this.lengths.forearm, elbowPoleR);

    this.joints.pelvis.position.copy(pelvis);
    this.joints.waist.position.copy(waist);
    this.joints.chest.position.copy(chest);
    this.joints.neck.position.copy(neck);
    this.joints.head.position.copy(headPos);
    this.joints.head.lookAt(this.current.gazeWorld);

    this.joints.shL.position.copy(shL);
    this.joints.shR.position.copy(shR);
    this.joints.elbL.position.copy(armLIK.mid);
    this.joints.elbR.position.copy(armRIK.mid);
    this.joints.handL.position.copy(armLIK.end);
    this.joints.handR.position.copy(armRIK.end);

    this.joints.hipL.position.copy(hipL);
    this.joints.hipR.position.copy(hipR);
    this.joints.kneeL.position.copy(legLIK.mid);
    this.joints.kneeR.position.copy(legRIK.mid);
    this.joints.ankleL.position.copy(legLIK.end);
    this.joints.ankleR.position.copy(legRIK.end);

    this._alignBone(this.bones.lowerTorso, pelvis, waist);
    this._alignBone(this.bones.upperTorso, waist, chest);
    this._alignBone(this.bones.clavicleBar, shL, shR);
    this._alignBone(this.bones.pelvisBar, hipL, hipR);

    this._alignBone(this.bones.upperArmL, shL, armLIK.mid);
    this._alignBone(this.bones.forearmL, armLIK.mid, armLIK.end);
    this._alignBone(this.bones.upperArmR, shR, armRIK.mid);
    this._alignBone(this.bones.forearmR, armRIK.mid, armRIK.end);

    this._alignBone(this.bones.thighL, hipL, legLIK.mid);
    this._alignBone(this.bones.calfL, legLIK.mid, legLIK.end);
    this._alignBone(this.bones.thighR, hipR, legRIK.mid);
    this._alignBone(this.bones.calfR, legRIK.mid, legRIK.end);

    this.bones.shoeL.position.copy(legLIK.end).addScaledVector(fwd, 0.05);
    this.bones.shoeL.rotation.set(0, this.current.headingRad, 0);
    this.bones.shoeR.position.copy(legRIK.end).addScaledVector(fwd, 0.05);
    this.bones.shoeR.rotation.set(0, this.current.headingRad, 0);

    this.groundRing.position.set(pelvis.x, 0.01, pelvis.z);
    this.groundRing.rotation.set(0, this.current.headingRad, 0);

    // Update Meshy Monochrome Mannequin GLB if loaded
    if (this.glbHolder && this.mixer) {
      this.glbHolder.position.set(basePos.x, 0, basePos.z);
      const flightPitch = base === 'FLY' ? this.current.spinePitchRad * 0.45 : 0;
      const flightRoll = base === 'FLY' ? -this.current.spineRollRad : 0;
      this.glbHolder.rotation.set(flightPitch, this.current.headingRad, flightRoll, 'YXZ');

      const b = this.mixamoBones;
      const r = this.mixamoRestQuats;

      if (this.library) {
        // Library clips drive every bone of the rigged body
        this._playLibraryClip(rawBase, base);
        this.mixer.update(dt);
        // A seated clip sits on an imagined chair of its own; fit its pelvis to the real seat below
        // (a stool, a chair, a cushion or the floor itself), so nobody floats or sinks
        const hipsM = (this.libCurrent && this.library.clips.get(this.libCurrent)?.hipsM) || 0.95;
        const scale = this.height / 1.7;
        const lift = hipsM < SEATED_HIPS_M ? ((cmd.pelvis?.seatElevationM ?? 0) + HIPS_ABOVE_SEAT - hipsM) * scale : 0;
        this.glbHolder.position.y += (lift - this.glbHolder.position.y) * lerpFactor;
      } else if (base === 'WALK' || base === 'RUN') {
        const isRun = base === 'RUN';
        if (this.walkAction) {
          this.walkAction.enabled = !isRun;
          this.walkAction.weight = isRun ? 0 : 1;
        }
        if (this.runAction) {
          this.runAction.enabled = isRun;
          this.runAction.weight = isRun ? 1 : 0;
        }
        this.mixer.update(dt);
        if (b.Hips) {
          b.Hips.position.x = 0;
          b.Hips.position.z = 0;
        }
      } else {
        if (this.walkAction) this.walkAction.enabled = false;
        if (this.runAction) this.runAction.enabled = false;

        if (base === 'SIT_WORK' || base === 'SIT_RELAXED') {
          const seatZ = cmd.pelvis?.seatElevationM ?? (basePos.y > 0.1 ? basePos.y : 0.46);
          if (b.Hips && r.Hips) {
            b.Hips.position.lerp(new THREE.Vector3(0, (seatZ + 0.02) / this.glbScale, -0.04), lerpFactor);
            b.Hips.quaternion.slerp(r.Hips, lerpFactor);
          }
          if (b.LeftUpLeg && r.LeftUpLeg) {
            b.LeftUpLeg.quaternion.slerp(r.LeftUpLeg.clone().multiply(qRotX(-86)), lerpFactor);
          }
          if (b.RightUpLeg && r.RightUpLeg) {
            b.RightUpLeg.quaternion.slerp(r.RightUpLeg.clone().multiply(qRotX(-86)), lerpFactor);
          }
          if (b.LeftLeg) b.LeftLeg.quaternion.slerp(qRotX(86), lerpFactor);
          if (b.RightLeg) b.RightLeg.quaternion.slerp(qRotX(86), lerpFactor);
          if (b.LeftFoot && r.LeftFoot) b.LeftFoot.quaternion.slerp(r.LeftFoot, lerpFactor);
          if (b.RightFoot && r.RightFoot) b.RightFoot.quaternion.slerp(r.RightFoot, lerpFactor);

          if (b.Spine && r.Spine) {
            const leanDeg = base === 'SIT_RELAXED' ? -10 : 6;
            b.Spine.quaternion.slerp(r.Spine.clone().multiply(qRotX(leanDeg)), lerpFactor);
          }
          if (b.LeftArm) b.LeftArm.quaternion.slerp(Q_ARM_L_RELAXED, lerpFactor);
          if (b.RightArm) b.RightArm.quaternion.slerp(Q_ARM_R_RELAXED, lerpFactor);

          const microWork = Math.sin(elapsedTime * 5.0) * 3.5;
          if (b.LeftForeArm) b.LeftForeArm.quaternion.slerp(qRotZ(74 + microWork), lerpFactor);
          if (b.RightForeArm) b.RightForeArm.quaternion.slerp(qRotZ(-74 - microWork), lerpFactor);
        } else {
          // IDLE_STAND / LEAN / LIE_SUPINE / FLY
          const isLean = base === 'LEAN';
          const isFly = base === 'FLY';
          const standY = isLean ? 0.84 : 0.90 + breath;
          if (b.Hips && r.Hips) {
            b.Hips.position.lerp(new THREE.Vector3(0, standY / this.glbScale, isLean ? -0.07 : 0), lerpFactor);
            b.Hips.quaternion.slerp(r.Hips, lerpFactor);
          }
          if (b.LeftUpLeg && r.LeftUpLeg) b.LeftUpLeg.quaternion.slerp(isFly ? r.LeftUpLeg.clone().multiply(qRotX(16)) : r.LeftUpLeg, lerpFactor);
          if (b.RightUpLeg && r.RightUpLeg) b.RightUpLeg.quaternion.slerp(isFly ? r.RightUpLeg.clone().multiply(qRotX(22)) : r.RightUpLeg, lerpFactor);
          if (b.LeftLeg && r.LeftLeg) b.LeftLeg.quaternion.slerp(isFly ? qRotX(28) : r.LeftLeg, lerpFactor);
          if (b.RightLeg && r.RightLeg) b.RightLeg.quaternion.slerp(isFly ? qRotX(36) : r.RightLeg, lerpFactor);
          if (b.LeftFoot && r.LeftFoot) b.LeftFoot.quaternion.slerp(r.LeftFoot, lerpFactor);
          if (b.RightFoot && r.RightFoot) b.RightFoot.quaternion.slerp(r.RightFoot, lerpFactor);

          if (b.Spine && r.Spine) {
            b.Spine.quaternion.slerp(r.Spine.clone().multiply(qRotX(isLean ? -8 : isFly ? 12 : 2)), lerpFactor);
          }
          if (b.LeftArm) b.LeftArm.quaternion.slerp(Q_ARM_L_RELAXED, lerpFactor);
          if (b.RightArm) b.RightArm.quaternion.slerp(Q_ARM_R_RELAXED, lerpFactor);
          if (b.LeftForeArm) b.LeftForeArm.quaternion.slerp(isLean ? qRotZ(52) : Q_FORE_L_RELAXED, lerpFactor);
          if (b.RightForeArm) b.RightForeArm.quaternion.slerp(isLean ? qRotZ(-52) : Q_FORE_R_RELAXED, lerpFactor);
        }
      }

      // Hybrid post-mixer upper-body <Gaze> head tracking on the GLB rig
      const headBone = this._bone('Head');
      if (headBone && cmd.gaze?.targetPos && cmd.gaze.op !== 'FORWARD') {
        const headWorld = headBone.getWorldPosition(new THREE.Vector3());
        const toTarget = this.current.gazeWorld.clone().sub(headWorld);
        const flatLen = Math.hypot(toTarget.x, toTarget.z);
        if (flatLen > 0.05) {
          const targetYaw = Math.atan2(toTarget.x, toTarget.z);
          const relYaw = THREE.MathUtils.clamp(
            Math.atan2(Math.sin(targetYaw - this.current.headingRad), Math.cos(targetYaw - this.current.headingRad)),
            -1.05,
            1.05
          );
          const relPitch = THREE.MathUtils.clamp(-Math.atan2(toTarget.y, flatLen), -0.65, 0.65);
          const gazeQuat = new THREE.Quaternion().setFromEuler(new THREE.Euler(relPitch * 0.7, relYaw * 0.75, 0, 'YXZ'));
          headBone.quaternion.multiply(gazeQuat);
        }
      }
    }

    // Update telemetry
    this.telemetry.activeState = base;
    this.telemetry.pelvisElevationM = +pelvis.y.toFixed(3);
    this.telemetry.spineLeanDeg = +((pitch * 180) / Math.PI).toFixed(1);
    this.telemetry.leftArmReachM = +armLIK.rawDist.toFixed(3);
    this.telemetry.rightArmReachM = +armRIK.rawDist.toFixed(3);
  }
}
