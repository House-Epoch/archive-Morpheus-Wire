export const NAMED_CAST_SKELETON_PRESET_VERSION = '1.0.0';

export const NAMED_CAST_CATALOG_POSE_CODES = Object.freeze([
  'sit',
  'run',
  'walk',
  'lean',
  'idle',
  'gst',
  'war',
]);

export const NAMED_CAST_DERIVED_POSE_CODES = Object.freeze(['lay', 'kne']);

export const NAMED_CAST_INDEXED_POSE_VARIANTS = Object.freeze({
  gst: Object.freeze(['wave', 'point', 'open-arms']),
  war: Object.freeze(['guard', 'strike', 'wide-guard']),
});

export const NAMED_CAST_CONTACT_CALIBRATION = Object.freeze({
  seat: Object.freeze({ hipsAboveSurfaceM: 0.215 }),
  support: Object.freeze({ surfaceGapM: 0.01 }),
});

const IDENTITY_QUATERNION = Object.freeze([0, 0, 0, 1]);

function frozenQuaternion(values) {
  return Object.freeze(values.map(Number));
}

function frozenBones(values = {}) {
  return Object.freeze(Object.fromEntries(
    Object.entries(values).map(([bone, quaternion]) => [bone, frozenQuaternion(quaternion)]),
  ));
}

function staticVariant(id, bones = {}, options = {}) {
  return Object.freeze({
    id,
    kind: 'static',
    bones: frozenBones(bones),
    rootQuaternion: frozenQuaternion(options.rootQuaternion ?? IDENTITY_QUATERNION),
  });
}

function clipVariant(id, clip, sampleTimeS) {
  return Object.freeze({
    id,
    kind: 'clip-sample',
    clip: Object.freeze({ name: clip, sampleTimeS }),
    stripRootMotionXZ: true,
    bones: frozenBones(),
    rootQuaternion: IDENTITY_QUATERNION,
  });
}

function pose(base, contact, variants) {
  return Object.freeze({ base, contact, variants: Object.freeze(variants) });
}

const IDLE_BONES = frozenBones({
  LeftArm: [0.741780, 0.000606, 0.039398, 0.669485],
  LeftForeArm: [-0.039002, -0.044567, 0.012605, 0.998165],
  RightArm: [0.741739, 0.001170, -0.037937, 0.669614],
  RightForeArm: [-0.039029, 0.044490, -0.012521, 0.998169],
});

const GUARD_LEFT = {
  LeftUpLeg: [0.969022, 0.149071, -0.089455, 0.175419],
  LeftLeg: [0.182879, 0.023696, 0.100652, 0.977682],
  RightUpLeg: [0.982720, -0.002095, -0.027438, 0.183044],
  RightLeg: [0.183142, -0.029784, -0.100172, 0.977516],
  LeftArm: [0.229504, -0.000755, 0.626494, 0.744871],
  LeftForeArm: [-0.428464, -0.038171, 0.439003, 0.788821],
};

const POSES = Object.freeze({
  idle: pose('bind', 'feet', [staticVariant('relaxed', IDLE_BONES)]),
  sit: pose('idle', 'seat', [staticVariant('seated', {
    LeftUpLeg: [0.715728, 0.149166, -0.018487, 0.682013],
    LeftLeg: [0.643656, 0.029113, 0.062960, 0.762165],
    LeftFoot: [-0.699667, -0.013302, -0.019935, 0.714067],
    RightUpLeg: [0.723582, 0.040559, -0.002237, 0.689042],
    RightLeg: [0.643190, -0.036074, -0.067550, 0.761868],
    RightFoot: [-0.699416, 0.017282, 0.027419, 0.713980],
  })]),
  lean: pose('idle', 'feet', [staticVariant('forward-lean', {
    Spine02: [0.112780, 0.067857, 0.066872, 0.989042],
    neck: [-0.130738, 0.016095, -0.015937, 0.991158],
    LeftArm: [0.716845, -0.003928, 0.217148, 0.662544],
    LeftForeArm: [-0.040871, -0.045050, 0.003092, 0.998144],
    RightArm: [0.716607, 0.005635, -0.215675, 0.663270],
    RightForeArm: [-0.040878, 0.044977, -0.003005, 0.998147],
  })]),
  run: pose('bind', 'feet', [clipVariant('running-stride', 'Running', 0.433333)]),
  walk: pose('bind', 'feet', [clipVariant('walking-stride', 'Walking', 0.733333)]),
  gst: pose('idle', 'feet', [
    staticVariant('wave', {
      RightArm: [0.146183, 0.595273, -0.543962, 0.573049],
      RightForeArm: [-0.000046, 0.023580, -0.427253, 0.903825],
    }),
    staticVariant('point', {
      RightArm: [0.524374, 0.490407, -0.468727, 0.514614],
      RightForeArm: [0.042256, 0.042894, -0.026868, 0.997824],
    }),
    staticVariant('open-arms', {
      LeftArm: [0.121792, 0.016651, 0.310247, 0.942675],
      LeftForeArm: [-0.019831, -0.043703, 0.010239, 0.998795],
      RightArm: [0.121813, -0.016348, -0.307116, 0.943702],
      RightForeArm: [-0.019834, 0.043588, -0.010232, 0.998800],
    }),
  ]),
  war: pose('idle', 'feet', [
    staticVariant('guard', {
      ...GUARD_LEFT,
      RightArm: [0.229312, 0.001295, -0.624077, 0.746955],
      RightForeArm: [-0.428384, 0.038794, -0.439082, 0.788790],
    }),
    staticVariant('strike', {
      ...GUARD_LEFT,
      RightArm: [0.097504, 0.133596, -0.696589, 0.698147],
      RightForeArm: [0.036912, 0.012598, -0.029419, 0.998806],
    }),
    staticVariant('wide-guard', {
      LeftUpLeg: [0.956130, 0.191333, -0.088377, 0.203460],
      LeftLeg: [0.174163, 0.022044, 0.157867, 0.971730],
      RightUpLeg: [0.975026, -0.040967, -0.023408, 0.217021],
      RightLeg: [0.174505, -0.028204, -0.157488, 0.971571],
      LeftArm: [-0.106859, 0.019098, 0.393841, 0.912746],
      LeftForeArm: [0.195758, -0.021876, 0.225629, 0.954092],
      RightArm: [-0.106743, -0.019332, -0.390810, 0.914057],
      RightForeArm: [0.195699, 0.021373, -0.225680, 0.954104],
    }),
  ]),
  lay: pose('idle', 'support', [staticVariant('supine', {}, {
    rootQuaternion: [-0.707107, 0, 0, 0.707107],
  })]),
  kne: pose('idle', 'support', [staticVariant('kneeling', {
    LeftUpLeg: [0.969135, 0.115471, -0.051709, 0.211590],
    LeftLeg: [0.830898, 0.030282, -0.009057, 0.555526],
    LeftFoot: [-0.984785, -0.006098, 0.001655, 0.173660],
    RightUpLeg: [0.974309, 0.062234, -0.015328, 0.215901],
    RightLeg: [0.830591, -0.036882, 0.005237, 0.555635],
    RightFoot: [-0.984776, 0.007027, 0.005137, 0.173612],
  })]),
});

const JOINTS = Object.freeze({
  hips: 'Hips',
  leftUpperLeg: 'LeftUpLeg',
  leftLowerLeg: 'LeftLeg',
  leftFoot: 'LeftFoot',
  leftToe: 'LeftToeBase',
  rightUpperLeg: 'RightUpLeg',
  rightLowerLeg: 'RightLeg',
  rightFoot: 'RightFoot',
  rightToe: 'RightToeBase',
  spineLower: 'Spine02',
  spineMid: 'Spine01',
  chest: 'Spine',
  leftShoulder: 'LeftShoulder',
  leftUpperArm: 'LeftArm',
  leftLowerArm: 'LeftForeArm',
  leftHand: 'LeftHand',
  rightShoulder: 'RightShoulder',
  rightUpperArm: 'RightArm',
  rightLowerArm: 'RightForeArm',
  rightHand: 'RightHand',
  neck: 'neck',
  head: 'Head',
  headEnd: 'head_end',
  faceCue: 'headfront',
});

const JOINT_ORDER = Object.freeze([
  'Hips',
  'LeftUpLeg',
  'LeftLeg',
  'LeftFoot',
  'LeftToeBase',
  'RightUpLeg',
  'RightLeg',
  'RightFoot',
  'RightToeBase',
  'Spine02',
  'Spine01',
  'Spine',
  'LeftShoulder',
  'LeftArm',
  'LeftForeArm',
  'LeftHand',
  'RightShoulder',
  'RightArm',
  'RightForeArm',
  'RightHand',
  'neck',
  'Head',
  'head_end',
  'headfront',
]);

export const NAMED_CAST_SKELETON_PRESET = Object.freeze({
  format: 'spatiallang-humanoid-skeleton-preset',
  formatVersion: NAMED_CAST_SKELETON_PRESET_VERSION,
  assetSha256: 'eb1a60970c243519b0afc203a4b758bba0449c8806d6d40c93e08694c813e27f',
  jointSignature: '5e23839abfa03eacb9b192f15bfd03af3a272897c6ad1b3997d9e30268383c0e',
  authoredHeightM: 1.65,
  armatureScale: 0.01,
  axes: Object.freeze({ up: '+Y', forward: '+Z', right: '+X' }),
  joints: JOINTS,
  jointOrder: JOINT_ORDER,
  catalogPoseCodes: NAMED_CAST_CATALOG_POSE_CODES,
  derivedPoseCodes: NAMED_CAST_DERIVED_POSE_CODES,
  indexedPoseVariants: NAMED_CAST_INDEXED_POSE_VARIANTS,
  contactCalibration: NAMED_CAST_CONTACT_CALIBRATION,
  poses: POSES,
});

const POSE_ALIASES = Object.freeze({ cbt: 'war', knl: 'kne' });

export function resolveNamedCastSkeletonPose(poseValue = null) {
  const rawCode = typeof poseValue === 'string' ? poseValue : poseValue?.code;
  const canonicalCode = POSE_ALIASES[rawCode] ?? rawCode;
  const code = Object.hasOwn(POSES, canonicalCode) ? canonicalCode : 'idle';
  const poseEntry = POSES[code];
  const rawIndex = typeof poseValue === 'object' ? poseValue?.index : null;
  const authoredIndex = Number.isSafeInteger(rawIndex) && rawIndex >= 0 ? rawIndex : null;
  const variantIndex = authoredIndex != null && authoredIndex < poseEntry.variants.length ? authoredIndex : 0;
  const variant = poseEntry.variants[variantIndex];
  const baseBones = poseEntry.base === 'idle' ? IDLE_BONES : frozenBones();
  const bones = Object.freeze({ ...baseBones, ...variant.bones });

  return Object.freeze({
    code,
    authoredIndex,
    variantIndex,
    variant: variant.id,
    kind: variant.kind,
    contact: poseEntry.contact,
    clip: variant.clip ?? null,
    stripRootMotionXZ: Boolean(variant.stripRootMotionXZ),
    rootQuaternion: variant.rootQuaternion,
    bones,
    fallbackBones: variant.kind === 'clip-sample' ? IDLE_BONES : bones,
  });
}

function supportPartPriority(poseCode, primitive) {
  const id = String(primitive?.id ?? '').toLowerCase();
  const part = id.includes(':') ? id.slice(id.lastIndexOf(':') + 1) : id;
  if (/(?:^|[-_])(?:back|headboard|tank|side)(?:$|[-_])/u.test(part)) return -100;

  if (poseCode === 'sit') {
    if (/^(?:seat|cushion)$/u.test(part)) return 100;
    if (/^(?:bowl|rim)$/u.test(part)) return 90;
  }
  if (poseCode === 'lay') {
    if (part === 'mattress') return 100;
    if (/^(?:seat|cushion)$/u.test(part)) return 90;
    if (part === 'well') return 85;
    if (part === 'rim') return 80;
  }
  if (poseCode === 'kne') {
    if (/^(?:mattress|seat|cushion|top|deck|well|rim|counter|cap)$/u.test(part)) return 80;
    if (/^(?:shelf|step|platform)-/u.test(part)) return 75;
  }
  return 0;
}

function supportSurfaceRank(poseCode, candidate) {
  const size = candidate?.size ?? { x: 0, y: Infinity, z: 0 };
  const minHorizontal = Math.max(1e-9, Math.min(Number(size.x) || 0, Number(size.z) || 0));
  const horizontal = Number(size.y) <= Math.max(0.12, minHorizontal * 0.5) ? 1 : 0;
  const top = Number(candidate?.bounds?.max?.y ?? -Infinity);
  const area = Math.max(0, Number(size.x) || 0) * Math.max(0, Number(size.z) || 0);
  return [supportPartPriority(poseCode, candidate?.primitive), horizontal, top, area];
}

/** Select one deterministic physical contact surface from a target's mesh parts. */
export function selectNamedCastSupportSurface(poseCode, candidates = []) {
  let selected = null;
  let selectedRank = null;
  for (const candidate of candidates) {
    const rank = supportSurfaceRank(poseCode, candidate);
    const id = String(candidate?.primitive?.id ?? '');
    const selectedId = String(selected?.primitive?.id ?? '');
    let comparison = 0;
    if (selectedRank) {
      for (let index = 0; index < rank.length && comparison === 0; index += 1) {
        comparison = rank[index] - selectedRank[index];
      }
      // Compare UTF-16 code units directly so selection is independent of the
      // host locale and remains stable across browsers and Node runtimes.
      if (comparison === 0) comparison = selectedId < id ? -1 : selectedId > id ? 1 : 0;
    }
    if (!selected || comparison > 0) {
      selected = candidate;
      selectedRank = rank;
    }
  }
  return selected;
}

/** Align a seated pelvis to its support without ever pushing the body below the support's base plane. */
export function namedCastSeatVerticalOffset({
  actorScale,
  posedMinY,
  hipsY,
  supportTopY,
  supportBaseY,
}) {
  const contactOffset = Number(supportTopY)
    + NAMED_CAST_CONTACT_CALIBRATION.seat.hipsAboveSurfaceM * Number(actorScale)
    - Number(hipsY);
  const groundedOffset = Number(supportBaseY) - Number(posedMinY);
  return Math.max(contactOffset, groundedOffset);
}
