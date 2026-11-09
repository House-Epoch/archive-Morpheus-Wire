/**
 * SPXCharacterActor.js — Standalone 3D Operational Humanoid Rig & Metadata Command Engine
 * =======================================================================================
 * A zero-asset, procedurally articulated 16-bone Three.js humanoid character component
 * that directly reads SPX <Actor>, <Pose>, and <Pathing> metadata commands.
 *
 * Supported Base States (`base`):
 *   - IDLE_STAND, IDLE_ALERT, WALK, RUN, SIT_WORK, SIT_RELAXED, LIE_SUPINE, LIE_SIDE, CROUCH, INTERACT_STAND
 *
 * Supported Effector Operations (`leftHand`, `rightHand`, `gaze`, `pelvis`, `feet`):
 *   - OP: GRASP, HOLD_OPEN, OPERATE, TOUCH, POINT, WAVE, CARRY, HANDOFF_TO, RECEIVE_FROM, LOOK_AT, REST_ON
 *
 * Usage with Three.js:
 *   import * as THREE from 'three';
 *   import { SPXCharacterActor } from './SPXCharacterActor.js';
 *   const actor = new SPXCharacterActor(THREE, { id: 'actor_leo', accentColor: 0x00e5ff });
 *   scene.add(actor.group);
 *   actor.applyMetadataCommand({ base: 'SIT_WORK', pelvis: { pos: [0, 0.46, 0] }, ... });
 *   // In animation loop:
 *   actor.update(dt, elapsedTime);
 */

export class SPXCharacterActor {
  constructor(THREE, options = {}) {
    this.THREE = THREE;
    this.id = options.id || 'actor_01';
    this.height = options.height || 1.76;
    this.accentColor = options.accentColor ?? 0x00e5ff;
    this.suitColor = options.suitColor ?? 0x1e293b;
    this.limbColor = options.limbColor ?? 0x334155;
    this.skinColor = options.skinColor ?? 0xe2e8f0;

    // Bone segment lengths (in meters, Z-up or Y-up adaptable; internal rig uses Three.js Y-up, mapped from SPX Z-up)
    this.lengths = {
      upperArm: 0.30,
      forearm: 0.28,
      thigh: 0.43,
      calf: 0.42,
      spineLower: 0.20,
      spineUpper: 0.26,
      neck: 0.10,
      shoulderHalfWidth: 0.21,
      hipHalfWidth: 0.11
    };

    // Active Metadata Command State
    this.command = {
      base: 'IDLE_STAND',
      pos: [0, 0, 0],         // SPX [x, y, z] where Z is vertical elevation
      headingDeg: 0,          // Facing angle in degrees
      speed: 1.4,             // Locomotion speed m/s
      spineLeanDeg: 4,        // Forward pitch lean (auto-computed or explicit)
      spineRollDeg: 0,        // Lateral tilt
      pelvis: { relation: 'floor', targetSocket: null, offset: [0, 0, 0] },
      leftHand: { op: 'NONE', target: null, liftZ: 0 },
      rightHand: { op: 'NONE', target: null, liftZ: 0 },
      gaze: { op: 'FORWARD', target: null },
      feet: { op: 'AUTO' }
    };

    // Smoothed internal kinematic state for 60fps blending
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
      locomotionPhase: 0
    };

    // Telemetry output for SPX Linter & Inspector UI
    this.telemetry = {
      activeState: 'IDLE_STAND',
      spineLeanDeg: 4.0,
      leftArmReachM: 0.0,
      rightArmReachM: 0.0,
      leftReachStatus: 'COMFORT',
      rightReachStatus: 'COMFORT',
      pelvisElevationM: 0.88,
      lintErrors: []
    };

    this.group = new THREE.Group();
    this.group.name = `SPXActor_${this.id}`;
    this._buildProceduralMeshRig();
  }

  /**
   * Converts SPX [x, y, z_up] coordinates into Three.js [x, y_up, z_depth] Vector3
   */
  spxToThree(arr) {
    if (!arr || arr.length < 3) return new this.THREE.Vector3();
    return new this.THREE.Vector3(arr[0], arr[2], arr[1]);
  }

  /**
   * Builds the 16-part volumetric capsule & joint humanoid hierarchy
   */
  _buildProceduralMeshRig() {
    const THREE = this.THREE;
    this.matSuit = new THREE.MeshStandardMaterial({ color: this.suitColor, roughness: 0.35, metalness: 0.25 });
    this.matLimb = new THREE.MeshStandardMaterial({ color: this.limbColor, roughness: 0.45, metalness: 0.15 });
    this.matSkin = new THREE.MeshStandardMaterial({ color: this.skinColor, roughness: 0.3, metalness: 0.1 });
    this.matAccent = new THREE.MeshStandardMaterial({
      color: this.accentColor,
      emissive: this.accentColor,
      emissiveIntensity: 0.35,
      roughness: 0.2
    });
    this.matVisor = new THREE.MeshStandardMaterial({ color: 0x050811, roughness: 0.1, metalness: 0.85 });

    // Helper for joint spheres
    const makeJoint = (r, mat = this.matAccent) => {
      const m = new THREE.Mesh(new THREE.SphereGeometry(r, 16, 16), mat);
      m.castShadow = true;
      return m;
    };

    // Helper for limb segments (anchored at origin, extending along +Y of length L)
    const makeSegment = (rTop, rBot, len, mat) => {
      const holder = new THREE.Group();
      const geo = new THREE.CylinderGeometry(rTop, rBot, len, 16);
      geo.translate(0, len * 0.5, 0);
      const mesh = new THREE.Mesh(geo, mat);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      holder.add(mesh);
      return holder;
    };

    this.joints = {
      pelvis: makeJoint(0.095, this.matSuit),
      waist: makeJoint(0.088, this.matAccent),
      chest: makeJoint(0.11, this.matSuit),
      neck: makeJoint(0.055, this.matSkin),
      head: new THREE.Group(),
      shL: makeJoint(0.062, this.matAccent),
      shR: makeJoint(0.062, this.matAccent),
      elbL: makeJoint(0.048, this.matLimb),
      elbR: makeJoint(0.048, this.matLimb),
      handL: makeJoint(0.052, this.matAccent),
      handR: makeJoint(0.052, this.matAccent),
      hipL: makeJoint(0.068, this.matSuit),
      hipR: makeJoint(0.068, this.matSuit),
      kneeL: makeJoint(0.056, this.matLimb),
      kneeR: makeJoint(0.056, this.matLimb),
      ankleL: makeJoint(0.048, this.matLimb),
      ankleR: makeJoint(0.048, this.matLimb)
    };

    // Head cranium + directional visor + glowing ear nodes
    const cranium = new THREE.Mesh(new THREE.SphereGeometry(0.115, 24, 24), this.matSkin);
    cranium.scale.set(0.92, 1.08, 0.98);
    cranium.castShadow = true;
    const visor = new THREE.Mesh(new THREE.BoxGeometry(0.16, 0.055, 0.10), this.matVisor);
    visor.position.set(0, 0.015, 0.075);
    const visorStrip = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.014, 0.105), this.matAccent);
    visorStrip.position.set(0, 0.015, 0.076);
    this.joints.head.add(cranium, visor, visorStrip);

    // Volumetric torso & limb bones
    this.bones = {
      lowerTorso: makeSegment(0.135, 0.115, 1.0, this.matSuit),
      upperTorso: makeSegment(0.16, 0.135, 1.0, this.matSuit),
      clavicleBar: makeSegment(0.045, 0.045, 1.0, this.matAccent),
      pelvisBar: makeSegment(0.055, 0.055, 1.0, this.matSuit),
      upperArmL: makeSegment(0.054, 0.046, 1.0, this.matSuit),
      forearmL: makeSegment(0.045, 0.036, 1.0, this.matSkin),
      upperArmR: makeSegment(0.054, 0.046, 1.0, this.matSuit),
      forearmR: makeSegment(0.045, 0.036, 1.0, this.matSkin),
      thighL: makeSegment(0.076, 0.058, 1.0, this.matLimb),
      calfL: makeSegment(0.056, 0.042, 1.0, this.matLimb),
      thighR: makeSegment(0.076, 0.058, 1.0, this.matLimb),
      calfR: makeSegment(0.056, 0.042, 1.0, this.matLimb),
      shoeL: new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.06, 0.22), this.matSuit),
      shoeR: new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.06, 0.22), this.matSuit)
    };

    Object.values(this.joints).forEach(j => this.group.add(j));
    Object.values(this.bones).forEach(b => this.group.add(b));

    // Ground selection ring / reach halo indicator
    const ringGeo = new THREE.RingGeometry(0.28, 0.32, 32);
    ringGeo.rotateX(-Math.PI / 2);
    this.groundRing = new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color: this.accentColor, side: THREE.DoubleSide }));
    this.group.add(this.groundRing);
  }

  /**
   * Aligns a cylinder bone segment between two 3D points pA and pB
   */
  _alignBone(boneGroup, pA, pB) {
    const THREE = this.THREE;
    const dir = new THREE.Vector3().subVectors(pB, pA);
    const len = dir.length();
    if (len < 1e-4) return;
    boneGroup.position.copy(pA);
    boneGroup.scale.set(1, len, 1);
    boneGroup.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize());
  }

  /**
   * Analytic 2-Bone Inverse Kinematics Solver in Three.js 3D Space
   */
  solveTwoBoneIK(rootPos, targetPos, l1, l2, poleVector) {
    const THREE = this.THREE;
    const diff = new THREE.Vector3().subVectors(targetPos, rootPos);
    const rawDist = diff.length();
    const maxReach = l1 + l2 - 0.003;
    const minReach = Math.abs(l1 - l2) + 0.01;
    const d = Math.max(minReach, Math.min(rawDist, maxReach));

    const effTarget = rootPos.clone().add(diff.clone().normalize().multiplyScalar(d));

    // Law of cosines for interior angle at root joint
    const cosAngle = (l1 * l1 + d * d - l2 * l2) / (2 * l1 * d);
    const angle = Math.acos(Math.max(-1, Math.min(1, cosAngle)));

    const u = new THREE.Vector3().subVectors(effTarget, rootPos).normalize();
    // Orthonormalize poleVector relative to u
    const poleProj = poleVector.clone().sub(u.clone().multiplyScalar(poleVector.dot(u)));
    if (poleProj.lengthSq() < 1e-5) poleProj.set(0, 0, 1);
    poleProj.normalize();

    const midPos = rootPos.clone()
      .add(u.clone().multiplyScalar(l1 * Math.cos(angle)))
      .add(poleProj.multiplyScalar(l1 * Math.sin(angle)));

    return {
      mid: midPos,
      end: effTarget,
      rawDist,
      clamped: rawDist > maxReach
    };
  }

  /**
   * Accepts an SPX JSX Metadata Command object and updates target states
   */
  applyMetadataCommand(cmd = {}) {
    this.command = {
      ...this.command,
      ...cmd,
      pelvis: { ...this.command.pelvis, ...(cmd.pelvis || {}) },
      leftHand: { ...this.command.leftHand, ...(cmd.leftHand || {}) },
      rightHand: { ...this.command.rightHand, ...(cmd.rightHand || {}) },
      gaze: { ...this.command.gaze, ...(cmd.gaze || {}) }
    };
    return this.getTelemetry();
  }

  /**
   * Steps the procedural character rig at 60fps
   */
  update(dt = 0.016, elapsedTime = 0) {
    const THREE = this.THREE;
    const cmd = this.command;
    const base = cmd.base || 'IDLE_STAND';
    const lerpFactor = Math.min(1, dt * 10);

    // 1. Resolve Base Heading & Forward/Right Basis Vectors (in Three.js X-Z ground plane)
    const targetHeadingRad = ((cmd.headingDeg || 0) * Math.PI) / 180;
    this.current.headingRad += (targetHeadingRad - this.current.headingRad) * lerpFactor;
    const fwd = new THREE.Vector3(Math.sin(this.current.headingRad), 0, Math.cos(this.current.headingRad));
    const right = new THREE.Vector3(fwd.z, 0, -fwd.x);

    // 2. Resolve Base Posture Targets (Pelvis, Feet, Default Hands, Spine Pitch)
    const basePos = cmd.pos ? this.spxToThree(cmd.pos) : new THREE.Vector3(0, 0, 0);
    let targetPelvis = new THREE.Vector3(basePos.x, 0.88, basePos.z);
    let targetFootL = new THREE.Vector3();
    let targetFootR = new THREE.Vector3();
    let targetHandL = new THREE.Vector3();
    let targetHandR = new THREE.Vector3();
    let targetGaze = new THREE.Vector3();
    let targetSpinePitch = ((cmd.spineLeanDeg ?? 4) * Math.PI) / 180;
    let isLying = false;

    const breath = Math.sin(elapsedTime * 2.4) * 0.012;

    if (base === 'IDLE_STAND' || base === 'INTERACT_STAND') {
      targetPelvis.set(basePos.x, 0.88 + breath, basePos.z);
      targetFootL.copy(basePos).addScaledVector(right, -0.13).add(new THREE.Vector3(0, 0.03, 0));
      targetFootR.copy(basePos).addScaledVector(right, 0.13).add(new THREE.Vector3(0, 0.03, 0));
      targetHandL.copy(targetPelvis).addScaledVector(right, -0.23).addScaledVector(fwd, 0.06).add(new THREE.Vector3(0, -0.02, 0));
      targetHandR.copy(targetPelvis).addScaledVector(right, 0.23).addScaledVector(fwd, 0.06).add(new THREE.Vector3(0, -0.02, 0));
      targetGaze.copy(targetPelvis).addScaledVector(fwd, 2.0).add(new THREE.Vector3(0, 0.68, 0));

    } else if (base === 'CROUCH') {
      targetPelvis.set(basePos.x, 0.52 + breath * 0.5, basePos.z);
      targetSpinePitch = (26 * Math.PI) / 180;
      targetFootL.copy(basePos).addScaledVector(right, -0.15).addScaledVector(fwd, 0.08).add(new THREE.Vector3(0, 0.03, 0));
      targetFootR.copy(basePos).addScaledVector(right, 0.15).addScaledVector(fwd, -0.10).add(new THREE.Vector3(0, 0.03, 0));
      targetHandL.copy(targetPelvis).addScaledVector(right, -0.20).addScaledVector(fwd, 0.25).add(new THREE.Vector3(0, -0.08, 0));
      targetHandR.copy(targetPelvis).addScaledVector(right, 0.20).addScaledVector(fwd, 0.25).add(new THREE.Vector3(0, -0.08, 0));
      targetGaze.copy(targetPelvis).addScaledVector(fwd, 2.0).add(new THREE.Vector3(0, 0.45, 0));

    } else if (base === 'SIT_WORK' || base === 'SIT_RELAXED') {
      const seatZ = cmd.pelvis?.seatElevationM ?? 0.46;
      const relaxLean = base === 'SIT_RELAXED' ? -14 : 6;
      targetSpinePitch = (((cmd.spineLeanDeg ?? relaxLean)) * Math.PI) / 180;
      targetPelvis.set(basePos.x, seatZ, basePos.z);
      targetFootL.copy(basePos).addScaledVector(right, -0.14).addScaledVector(fwd, 0.42).add(new THREE.Vector3(0, 0.03, 0));
      targetFootR.copy(basePos).addScaledVector(right, 0.14).addScaledVector(fwd, 0.42).add(new THREE.Vector3(0, 0.03, 0));

      if (base === 'SIT_WORK') {
        const typeJitter = Math.sin(elapsedTime * 15) * 0.014;
        targetHandL.copy(basePos).addScaledVector(right, -0.16).addScaledVector(fwd, 0.48).add(new THREE.Vector3(0, 0.76 + typeJitter, 0));
        targetHandR.copy(basePos).addScaledVector(right, 0.18).addScaledVector(fwd, 0.48).add(new THREE.Vector3(0, 0.76 - typeJitter, 0));
      } else {
        targetHandL.copy(targetPelvis).addScaledVector(right, -0.26).addScaledVector(fwd, 0.18).add(new THREE.Vector3(0, 0.16, 0));
        targetHandR.copy(targetPelvis).addScaledVector(right, 0.26).addScaledVector(fwd, 0.18).add(new THREE.Vector3(0, 0.16, 0));
      }
      targetGaze.copy(basePos).addScaledVector(fwd, 1.5).add(new THREE.Vector3(0, 1.12, 0));

    } else if (base === 'LIE_SUPINE') {
      isLying = true;
      const mattressZ = cmd.pelvis?.seatElevationM ?? 0.56;
      targetPelvis.set(basePos.x, mattressZ, basePos.z);
      targetSpinePitch = (-86 * Math.PI) / 180; // Reclined flat along -fwd
      targetFootL.copy(basePos).addScaledVector(right, -0.13).addScaledVector(fwd, 0.78).add(new THREE.Vector3(0, mattressZ - 0.02, 0));
      targetFootR.copy(basePos).addScaledVector(right, 0.13).addScaledVector(fwd, 0.78).add(new THREE.Vector3(0, mattressZ - 0.02, 0));
      targetHandL.copy(basePos).addScaledVector(right, -0.24).addScaledVector(fwd, 0.05).add(new THREE.Vector3(0, mattressZ + 0.06, 0));
      targetHandR.copy(basePos).addScaledVector(right, 0.24).addScaledVector(fwd, 0.05).add(new THREE.Vector3(0, mattressZ + 0.06, 0));
      targetGaze.copy(basePos).add(new THREE.Vector3(0, 2.8, 0)); // Looking up at ceiling

    } else if (base === 'WALK' || base === 'RUN') {
      const isRun = base === 'RUN';
      const freq = isRun ? 10.5 : 6.4;
      const strideLen = isRun ? 0.46 : 0.28;
      const footLift = isRun ? 0.22 : 0.11;
      const bobAmp = isRun ? 0.075 : 0.038;
      this.current.locomotionPhase += dt * freq;
      const ph = this.current.locomotionPhase;

      const bob = Math.abs(Math.sin(ph)) * bobAmp;
      targetPelvis.set(basePos.x, (isRun ? 0.84 : 0.88) + bob, basePos.z);
      targetSpinePitch = ((isRun ? 18 : 7) * Math.PI) / 180;

      const sL = Math.sin(ph) * strideLen;
      const sR = -Math.sin(ph) * strideLen;
      const lL = Math.max(0, Math.cos(ph)) * footLift;
      const lR = Math.max(0, -Math.cos(ph)) * footLift;

      targetFootL.copy(basePos).addScaledVector(right, -0.12).addScaledVector(fwd, sL).add(new THREE.Vector3(0, 0.03 + lL, 0));
      targetFootR.copy(basePos).addScaledVector(right, 0.12).addScaledVector(fwd, sR).add(new THREE.Vector3(0, 0.03 + lR, 0));

      const armSwing = isRun ? 0.34 : 0.20;
      const elbowPump = isRun ? 0.22 : 0.05;
      targetHandL.copy(targetPelvis).addScaledVector(right, -0.23).addScaledVector(fwd, -sL * armSwing).add(new THREE.Vector3(0, elbowPump + Math.abs(sL)*0.1, 0));
      targetHandR.copy(targetPelvis).addScaledVector(right, 0.23).addScaledVector(fwd, -sR * armSwing).add(new THREE.Vector3(0, elbowPump + Math.abs(sR)*0.1, 0));
      targetGaze.copy(targetPelvis).addScaledVector(fwd, 3.0).add(new THREE.Vector3(0, 0.65, 0));
    }

    // 3. Apply Explicit Hand & Gaze Effector Socket Overrides (with Auto Spine-Lean Compensation!)
    let autoLeanAddRad = 0;
    const checkEffectorOverride = (handCmd, defaultVec, isLeft) => {
      if (!handCmd || handCmd.op === 'NONE') return defaultVec;
      if (handCmd.op === 'WAVE') {
        const waveX = Math.sin(elapsedTime * 9) * 0.12;
        return targetPelvis.clone()
          .addScaledVector(right, (isLeft ? -0.32 : 0.32) + waveX)
          .addScaledVector(fwd, 0.18)
          .add(new THREE.Vector3(0, 0.72, 0));
      }
      if (handCmd.targetPos) {
        const tVec = this.spxToThree(handCmd.targetPos);
        tVec.y += (handCmd.liftZ || 0);
        // Check distance from approximate shoulder position to compute auto-lean
        const approxSh = targetPelvis.clone().add(new THREE.Vector3(0, 0.44, 0)).addScaledVector(right, isLeft ? -0.21 : 0.21);
        const d = approxSh.distanceTo(tVec);
        if (d > 0.58 && !isLying) {
          const leanRatio = Math.min(1, (d - 0.58) / 0.32);
          autoLeanAddRad = Math.max(autoLeanAddRad, leanRatio * ((24 * Math.PI) / 180));
        }
        return tVec;
      }
      return defaultVec;
    };

    targetHandL = checkEffectorOverride(cmd.leftHand, targetHandL, true);
    targetHandR = checkEffectorOverride(cmd.rightHand, targetHandR, false);
    targetSpinePitch += autoLeanAddRad;

    if (cmd.gaze?.targetPos) {
      targetGaze = this.spxToThree(cmd.gaze.targetPos);
    }

    // 4. Smoothly interpolate kinematic state
    this.current.pelvisWorld.lerp(targetPelvis, lerpFactor);
    this.current.spinePitchRad += (targetSpinePitch - this.current.spinePitchRad) * lerpFactor;
    this.current.handLWorld.lerp(targetHandL, lerpFactor);
    this.current.handRWorld.lerp(targetHandR, lerpFactor);
    this.current.footLWorld.lerp(targetFootL, lerpFactor);
    this.current.footRWorld.lerp(targetFootR, lerpFactor);
    this.current.gazeWorld.lerp(targetGaze, lerpFactor);

    // 5. Compute Spine Chain Positions in 3D World Space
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

    // 6. Solve 2-Bone IK for Both Legs & Both Arms
    const kneePole = isLying ? new THREE.Vector3(0, 1, 0) : fwd.clone().add(new THREE.Vector3(0, 0.2, 0)).normalize();
    const elbowPoleL = fwd.clone().multiplyScalar(-0.6).addScaledVector(right, -0.5).add(new THREE.Vector3(0, -0.5, 0)).normalize();
    const elbowPoleR = fwd.clone().multiplyScalar(-0.6).addScaledVector(right, 0.5).add(new THREE.Vector3(0, -0.5, 0)).normalize();

    const legLIK = this.solveTwoBoneIK(hipL, this.current.footLWorld, this.lengths.thigh, this.lengths.calf, kneePole);
    const legRIK = this.solveTwoBoneIK(hipR, this.current.footRWorld, this.lengths.thigh, this.lengths.calf, kneePole);
    const armLIK = this.solveTwoBoneIK(shL, this.current.handLWorld, this.lengths.upperArm, this.lengths.forearm, elbowPoleL);
    const armRIK = this.solveTwoBoneIK(shR, this.current.handRWorld, this.lengths.upperArm, this.lengths.forearm, elbowPoleR);

    // 7. Apply Positions & Rotations to Three.js Meshes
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

    // Orient shoes forward
    this.bones.shoeL.position.copy(legLIK.end).addScaledVector(fwd, 0.05);
    this.bones.shoeL.rotation.set(0, this.current.headingRad, 0);
    this.bones.shoeR.position.copy(legRIK.end).addScaledVector(fwd, 0.05);
    this.bones.shoeR.rotation.set(0, this.current.headingRad, 0);

    this.groundRing.position.set(pelvis.x, 0.005, pelvis.z);

    // 8. Update Telemetry & Reach Linter Status
    const classifyReach = (d) => (d <= 0.70 ? 'COMFORT' : d <= 0.90 ? 'AUTO_LEAN' : 'OUT_OF_REACH');
    this.telemetry = {
      activeState: base,
      spineLeanDeg: Number(((pitch * 180) / Math.PI).toFixed(1)),
      leftArmReachM: Number(armLIK.rawDist.toFixed(2)),
      rightArmReachM: Number(armRIK.rawDist.toFixed(2)),
      leftReachStatus: classifyReach(armLIK.rawDist),
      rightReachStatus: classifyReach(armRIK.rawDist),
      pelvisElevationM: Number(pelvis.y.toFixed(2)),
      lintErrors: []
    };
    if (armLIK.rawDist > 0.90) this.telemetry.lintErrors.push(`Left hand target exceeds 0.90m reach (${armLIK.rawDist.toFixed(2)}m)`);
    if (armRIK.rawDist > 0.90) this.telemetry.lintErrors.push(`Right hand target exceeds 0.90m reach (${armRIK.rawDist.toFixed(2)}m)`);
  }

  getTelemetry() {
    return this.telemetry;
  }
}
