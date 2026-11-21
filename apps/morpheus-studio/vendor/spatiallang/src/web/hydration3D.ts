import * as THREE from 'three';
import {
  STICKER_REGISTRY,
  MATERIAL_REGISTRY,
  type LayerId,
} from '../core/registry.js';
import {
  getStickerDimensions,
  type ScopeNode,
  type ScopePrompt,
  type Sticker,
  type Frame,
  type Pin,
} from '../core/schema.js';
import { SPXCharacterActor } from './SPXCharacterActor.js';
import { formFromSize, formParts, materialColor, toneColor, TYPE_FORMS, type FormPart } from './object_forms.js';

const textureCache = new Map<string, THREE.CanvasTexture>();

export function getProceduralMaterialTexture(pattern: string, baseHex: string, accentHex: string): THREE.CanvasTexture {
  const key = `${pattern}_${baseHex}_${accentHex}`;
  const cached = textureCache.get(key);
  if (cached) return cached;

  const canvas = document.createElement('canvas');
  canvas.width = 128;
  canvas.height = 128;
  const ctx = canvas.getContext('2d')!;

  ctx.fillStyle = baseHex;
  ctx.fillRect(0, 0, 128, 128);

  ctx.strokeStyle = accentHex;
  ctx.fillStyle = accentHex;

  if (pattern === 'wood') {
    ctx.lineWidth = 2;
    for (let y = 0; y < 128; y += 16) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(128, y);
      ctx.stroke();
      const jointX = (y * 37) % 128;
      ctx.beginPath();
      ctx.moveTo(jointX, y);
      ctx.lineTo(jointX, y + 16);
      ctx.stroke();
    }
  } else if (pattern === 'tile') {
    ctx.lineWidth = 2;
    for (let i = 0; i <= 128; i += 32) {
      ctx.beginPath();
      ctx.moveTo(i, 0);
      ctx.lineTo(i, 128);
      ctx.moveTo(0, i);
      ctx.lineTo(128, i);
      ctx.stroke();
    }
  } else if (pattern === 'marble') {
    ctx.lineWidth = 1.5;
    ctx.globalAlpha = 0.35;
    ctx.beginPath();
    ctx.moveTo(0, 24);
    ctx.bezierCurveTo(42, 40, 80, 12, 128, 64);
    ctx.moveTo(16, 128);
    ctx.bezierCurveTo(64, 88, 96, 110, 128, 92);
    ctx.stroke();
    ctx.globalAlpha = 1.0;
  } else if (pattern === 'brick') {
    ctx.lineWidth = 2;
    for (let y = 0; y < 128; y += 16) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(128, y);
      ctx.stroke();
      const offset = (y / 16) % 2 === 0 ? 0 : 16;
      for (let x = offset; x < 128; x += 32) {
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x, y + 16);
        ctx.stroke();
      }
    }
  } else if (pattern === 'water') {
    // Soft ripple crests
    ctx.lineWidth = 1.5;
    ctx.globalAlpha = 0.45;
    for (let y = 8; y < 128; y += 18) {
      ctx.beginPath();
      for (let x = 0; x <= 128; x += 8) {
        const yy = y + Math.sin((x / 128) * Math.PI * 4 + y) * 3;
        if (x === 0) ctx.moveTo(x, yy);
        else ctx.lineTo(x, yy);
      }
      ctx.stroke();
    }
    ctx.globalAlpha = 1.0;
  } else if (pattern === 'carpet' || pattern === 'grass') {
    ctx.globalAlpha = 0.25;
    for (let i = 0; i < 90; i++) {
      const rx = (i * 73) % 128;
      const ry = (i * 41) % 128;
      ctx.fillRect(rx, ry, 3, 3);
    }
    ctx.globalAlpha = 1.0;
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(2, 2);
  textureCache.set(key, tex);
  return tex;
}

/**
 * The Go game on Mei's board (X black, O white), late in a long game: black holds the corners,
 * white stretches between them, and black's 12-stone centre group has one liberty left: the
 * centre point. White to play there captures it and wins. Checked for legality when authored.
 */
const GO_POSITION = [
  '....XO.......OX....',
  '....XO.......OX....',
  '..X.XO..OXO.XOX.X..',
  '.X..XO.X.O...OX..X.',
  'XXXXXO.......OXXXXX',
  'OOOOOO.......OOOOOO',
  '.X..O....O....X..O.',
  '.....X..OOO....O...',
  '..O....OXXXOO...O..',
  '...O...OX.XXXO.O...',
  '..O....OXXXOXO..O..',
  '...O....OOOOXO..X..',
  '......O.....O..X.O.',
  'OOOOOO..X....OOOOOO',
  'XXXXXO....O..OXXXXX',
  '.X..XO...O..XOX..X.',
  '..X.XOX.OXO..OX.X..',
  '....XO.......OX....',
  '....XO.......OX....',
];

export function buildStickerMesh(
  sticker: Sticker,
  shadingMode: 'LIT' | 'CLAY' | 'WIREFRAME' | 'UNLIT' = 'LIT',
  isColliding = false
): THREE.Group {
  const group = new THREE.Group();
  const def = STICKER_REGISTRY[sticker.type] || STICKER_REGISTRY.CUSTOM;
  const { w, d, h } = getStickerDimensions(sticker);
  const namedColor = materialColor(sticker.meta?.material);
  const colorHex = isColliding ? '#ef4444' : namedColor ?? def.color;

  const makeMat = (hex: string, roughness = 0.45, metalness = 0.15) => {
    const col = isColliding ? '#ef4444' : shadingMode === 'CLAY' ? '#cbd5e1' : hex;
    if (shadingMode === 'UNLIT') {
      return new THREE.MeshBasicMaterial({ color: col, wireframe: false });
    }
    return new THREE.MeshStandardMaterial({
      color: col,
      roughness: shadingMode === 'CLAY' ? 0.8 : roughness,
      metalness: shadingMode === 'CLAY' ? 0.05 : metalness,
      wireframe: shadingMode === 'WIREFRAME',
    });
  };

  const t = sticker.type;
  const namedForm = sticker.meta?.form ?? TYPE_FORMS[t];
  // A CUSTOM prop may name its own primitive in meta.shape3d. Round ones are as asked; a cube is what a prop with no form used to say
  const primitive = (t === 'CUSTOM' && sticker.meta?.shape3d) || def.shape3d;
  const form = namedForm && formParts(namedForm, { w, d, h }) ? namedForm : t === 'CUSTOM' && !sticker.meta?.propRole && primitive === 'cube' ? formFromSize({ w, d, h }) : null;

  const partMesh = (part: FormPart) => {
    const [a, b, c] = part.size;
    const geo =
      part.shape === 'box' ? new THREE.BoxGeometry(a, b, c)
      : part.shape === 'cylinder' ? new THREE.CylinderGeometry(a, c, b, 18)
      : part.shape === 'cone' ? new THREE.ConeGeometry(a, b, 18)
      : new THREE.SphereGeometry(1, 16, 12);
    const glows = part.tone === 'glow';
    const mat = makeMat(toneColor(part.tone, colorHex), part.tone === 'metal' ? 0.35 : 0.6, part.tone === 'metal' ? 0.6 : 0.08);
    if (glows && 'emissive' in mat) {
      mat.emissive.set(toneColor('glow', colorHex));
      mat.emissiveIntensity = 0.5;
    }
    // Its own colour stays: the object says what it is made of, and the painter reads it
    if (namedColor || glows || part.tone === 'leaf' || part.tone === 'bloom') mat.userData.keepColor = true;
    const mesh = new THREE.Mesh(geo, mat);
    if (part.shape === 'sphere') mesh.scale.set(a, b, c);
    if (part.lying) mesh.rotation[part.along === 'x' ? 'z' : 'x'] = Math.PI / 2;
    mesh.position.set(...part.at);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    return mesh;
  };

  if (form) {
    for (const part of formParts(form, { w, d, h })!) group.add(partMesh(part));
  } else if (t === 'FURN_BOOKSHELF') {
    const woodMat = makeMat('#6b4423', 0.55, 0.08);
    const darkWoodMat = makeMat('#4a2f18', 0.65, 0.05);
    const sideThick = 0.045;
    // Left & Right side uprights
    const sideGeo = new THREE.BoxGeometry(sideThick, h, d);
    const sideL = new THREE.Mesh(sideGeo, woodMat);
    sideL.position.set(-w / 2 + sideThick / 2, h / 2, 0);
    const sideR = new THREE.Mesh(sideGeo, woodMat);
    sideR.position.set(w / 2 - sideThick / 2, h / 2, 0);
    // Back panel
    const backPanel = new THREE.Mesh(new THREE.BoxGeometry(w - sideThick * 2, h, 0.03), darkWoodMat);
    backPanel.position.set(0, h / 2, -d / 2 + 0.015);
    group.add(sideL, sideR, backPanel);

    // 5 Shelves + Book clusters
    const shelfCount = 5;
    const innerW = Math.max(0.2, w - sideThick * 2);
    const bookColors = ['#8b2635', '#1e3a5f', '#2d5a3f', '#9c6615', '#3d4852', '#703828'];
    for (let i = 0; i <= shelfCount; i++) {
      const sy = 0.06 + (i / shelfCount) * (h - 0.1);
      const shelf = new THREE.Mesh(new THREE.BoxGeometry(innerW, 0.035, d - 0.02), woodMat);
      shelf.position.set(0, sy, 0.01);
      group.add(shelf);

      if (i < shelfCount) {
        const slotH = (h - 0.1) / shelfCount - 0.05;
        const clusterCount = Math.max(3, Math.floor(innerW / 0.28));
        const stepX = innerW / clusterCount;
        for (let b = 0; b < clusterCount; b++) {
          if ((i + b) % 5 === 3) continue; // natural gap between book clusters
          const bw = stepX * 0.82;
          const bh = slotH * (0.68 + ((i * 7 + b * 13) % 5) * 0.06);
          const bd = (d - 0.08) * 0.78;
          const bCol = bookColors[(i * 3 + b) % bookColors.length];
          const bookBlock = new THREE.Mesh(new THREE.BoxGeometry(bw, bh, bd), makeMat(bCol, 0.6, 0.05));
          bookBlock.position.set(-innerW / 2 + (b + 0.5) * stepX, sy + 0.018 + bh / 2, 0.01);
          group.add(bookBlock);
        }
      }
    }
  } else if (t === 'FURN_RECEPTION_DESK') {
    const bodyMat = makeMat('#475569', 0.45, 0.15);
    const topMat = makeMat('#7c5332', 0.35, 0.1);
    // Main counter base
    const baseMesh = new THREE.Mesh(new THREE.BoxGeometry(w, h * 0.72, d * 0.78), bodyMat);
    baseMesh.position.set(0, (h * 0.72) / 2, -d * 0.06);
    // Raised front transaction counter
    const frontRiser = new THREE.Mesh(new THREE.BoxGeometry(w, h, d * 0.28), bodyMat);
    frontRiser.position.set(0, h / 2, d * 0.36);
    const transTop = new THREE.Mesh(new THREE.BoxGeometry(w + 0.06, 0.05, d * 0.34), topMat);
    transTop.position.set(0, h + 0.025, d * 0.36);
    // Work surface & terminal monitor
    const workTop = new THREE.Mesh(new THREE.BoxGeometry(w - 0.08, 0.04, d * 0.55), topMat);
    workTop.position.set(0, h * 0.72, -d * 0.12);
    const mon = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.3, 0.03), makeMat('#0f172a', 0.2, 0.7));
    mon.position.set(-w * 0.18, h * 0.72 + 0.2, 0.08);
    group.add(baseMesh, frontRiser, transTop, workTop, mon);
  } else if (t === 'DECOR_POTTED_PLANT' || t === 'DECOR_PLANT_POTTED') {
    const potH = h * 0.38;
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(w * 0.36, w * 0.26, potH, 16), makeMat('#b45309', 0.65, 0.05));
    pot.position.y = potH / 2;
    const foliageMat = makeMat('#15803d', 0.75, 0.05);
    const mainLeaf = new THREE.Mesh(new THREE.SphereGeometry(w * 0.44, 18, 16), foliageMat);
    mainLeaf.scale.set(1, 1.25, 1);
    mainLeaf.position.y = potH + (h - potH) * 0.48;
    const sideLeaf1 = new THREE.Mesh(new THREE.SphereGeometry(w * 0.32, 14, 14), foliageMat);
    sideLeaf1.position.set(w * 0.18, potH + (h - potH) * 0.35, w * 0.12);
    const sideLeaf2 = new THREE.Mesh(new THREE.SphereGeometry(w * 0.3, 14, 14), foliageMat);
    sideLeaf2.position.set(-w * 0.16, potH + (h - potH) * 0.38, -w * 0.14);
    group.add(pot, mainLeaf, sideLeaf1, sideLeaf2);
  } else if (t === 'FURN_DESK' || t === 'FURN_DINING_TABLE' || t === 'FURN_COFFEE_TABLE' || t === 'FURN_CONFERENCE_TABLE') {
    // Tabletop + 4 legs
    const topThick = 0.06;
    const topMesh = new THREE.Mesh(new THREE.BoxGeometry(w, topThick, d), makeMat(colorHex, 0.35));
    topMesh.position.y = h - topThick / 2;
    topMesh.castShadow = true;
    topMesh.receiveShadow = true;
    group.add(topMesh);

    const legMat = makeMat('#1e293b', 0.4, 0.5);
    const legH = h - topThick;
    const legOffsets = [
      [-w / 2 + 0.07, -d / 2 + 0.07],
      [w / 2 - 0.07, -d / 2 + 0.07],
      [-w / 2 + 0.07, d / 2 - 0.07],
      [w / 2 - 0.07, d / 2 - 0.07],
    ];
    for (const [lx, lz] of legOffsets) {
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.025, legH, 10), legMat);
      leg.position.set(lx, legH / 2, lz);
      leg.castShadow = true;
      group.add(leg);
    }

    if (t === 'FURN_DESK') {
      // Subtle desk pad & keyboard indicator
      const pad = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.015, 0.3), makeMat('#0f172a', 0.6));
      pad.position.set(0.1, h + 0.01, 0.12);
      group.add(pad);
    }
  } else if (t === 'FURN_CHAIR_SWIVEL' || t === 'FURN_CHAIR_ROLLING' || t === 'FURN_CHAIR' || t === 'FURN_STOOL') {
    const seatZ = def.sockets?.find((s) => s.name.startsWith('seat'))?.dz ?? 0.45;
    // Pedestal base
    const base = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.24, seatZ, 12), makeMat('#0f172a', 0.3, 0.6));
    base.position.y = seatZ / 2;
    group.add(base);
    // Seat cushion
    const seat = new THREE.Mesh(new THREE.CylinderGeometry(w * 0.45, w * 0.45, 0.07, 18), makeMat(colorHex, 0.6));
    seat.position.y = seatZ;
    seat.castShadow = true;
    group.add(seat);
    // Backrest (if not stool)
    if (t !== 'FURN_STOOL') {
      const backH = h - seatZ;
      const back = new THREE.Mesh(new THREE.BoxGeometry(w * 0.78, backH, 0.07), makeMat(colorHex, 0.5));
      back.position.set(0, seatZ + backH / 2, -d * 0.38);
      back.castShadow = true;
      group.add(back);
    }
  } else if (t === 'FURN_SOFA_3SEAT') {
    // Base & seat cushions
    const seatMesh = new THREE.Mesh(new THREE.BoxGeometry(w, 0.42, d), makeMat(colorHex, 0.7));
    seatMesh.position.y = 0.21;
    seatMesh.castShadow = true;
    group.add(seatMesh);
    // Backrest
    const backMesh = new THREE.Mesh(new THREE.BoxGeometry(w, h - 0.38, 0.22), makeMat(colorHex, 0.65));
    backMesh.position.set(0, 0.38 + (h - 0.38) / 2, -d / 2 + 0.11);
    backMesh.castShadow = true;
    group.add(backMesh);
    // Left & Right Armrests
    const armGeo = new THREE.BoxGeometry(0.18, 0.24, d);
    const armL = new THREE.Mesh(armGeo, makeMat('#2563eb', 0.65));
    armL.position.set(-w / 2 + 0.09, 0.48, 0);
    const armR = armL.clone();
    armR.position.x = w / 2 - 0.09;
    group.add(armL, armR);
  } else if (t === 'FURN_BED_QUEEN' || t === 'FURN_BED_KING') {
    // Frame + Mattress + Headboard + 2 Pillows
    const frame = new THREE.Mesh(new THREE.BoxGeometry(w, 0.28, d), makeMat('#475569', 0.6));
    frame.position.y = 0.14;
    const mattress = new THREE.Mesh(new THREE.BoxGeometry(w * 0.94, 0.26, d * 0.92), makeMat(colorHex, 0.75));
    mattress.position.set(0, 0.41, 0.04);
    mattress.castShadow = true;
    const headboard = new THREE.Mesh(new THREE.BoxGeometry(w, 1.05, 0.12), makeMat('#312e81', 0.5));
    headboard.position.set(0, 0.525, -d / 2 + 0.06);
    const pillowGeo = new THREE.BoxGeometry(0.52, 0.1, 0.34);
    const pL = new THREE.Mesh(pillowGeo, makeMat('#f8fafc', 0.8));
    pL.position.set(-0.36, 0.58, -d / 2 + 0.34);
    const pR = pL.clone();
    pR.position.x = 0.36;
    group.add(frame, mattress, headboard, pL, pR);
  } else if (t === 'KITCHEN_FRIDGE') {
    // Fridge shell + articulated door
    const shell = new THREE.Mesh(new THREE.BoxGeometry(w, h, d * 0.82), makeMat(colorHex, 0.3, 0.5));
    shell.position.set(0, h / 2, -d * 0.09);
    shell.castShadow = true;
    group.add(shell);

    const doorPivot = new THREE.Group();
    doorPivot.position.set(w / 2 - 0.02, 0, d * 0.32);
    const doorLeaf = new THREE.Mesh(new THREE.BoxGeometry(w * 0.96, h * 0.96, 0.06), makeMat('#cbd5e1', 0.25, 0.55));
    doorLeaf.position.set(-w * 0.48, h / 2, 0.03);
    doorPivot.add(doorLeaf);
    const swingDeg = sticker.articulation?.angleDeg ?? sticker.articulationAngle ?? 0;
    doorPivot.rotation.y = THREE.MathUtils.degToRad(swingDeg);
    group.add(doorPivot);
  } else if (t === 'PLUMBING_TOILET') {
    const bowl = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.18, 0.42, 16), makeMat('#f8fafc', 0.2));
    bowl.position.set(0, 0.21, 0.08);
    const tank = new THREE.Mesh(new THREE.BoxGeometry(0.44, 0.42, 0.22), makeMat('#f1f5f9', 0.2));
    tank.position.set(0, 0.58, -0.2);
    group.add(bowl, tank);
  } else if (t === 'PLUMBING_BATHTUB') {
    const tub = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), makeMat('#e0f2fe', 0.2));
    tub.position.y = h / 2;
    const water = new THREE.Mesh(new THREE.BoxGeometry(w * 0.86, 0.05, d * 0.78), makeMat('#38bdf8', 0.1));
    water.position.y = h - 0.02;
    group.add(tub, water);
  } else if (t === 'TECH_MONITOR_WALL') {
    const bezel = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), makeMat('#0f172a', 0.2, 0.6));
    bezel.position.y = h / 2;
    const screen = new THREE.Mesh(
      new THREE.BoxGeometry(w * 0.94, h * 0.88, 0.02),
      new THREE.MeshBasicMaterial({ color: shadingMode === 'CLAY' ? '#94a3b8' : '#0ea5e9', wireframe: shadingMode === 'WIREFRAME' })
    );
    screen.position.set(0, h / 2, d / 2 + 0.01);
    group.add(bezel, screen);
  } else if (t.startsWith('EXT_TREE')) {
    const trunkH = h * 0.28;
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.16, 0.24, trunkH, 10), makeMat('#78350f', 0.9));
    trunk.position.y = trunkH / 2;
    const canopyGeo =
      def.shape3d === 'cone'
        ? new THREE.ConeGeometry(w * 0.48, h * 0.78, 14)
        : new THREE.SphereGeometry(w * 0.46, 14, 14);
    const canopy = new THREE.Mesh(canopyGeo, makeMat(colorHex, 0.8));
    canopy.position.y = trunkH + (h * 0.72) / 2;
    canopy.castShadow = true;
    group.add(trunk, canopy);
  } else if (t === 'CUSTOM' && sticker.meta?.propRole === 'orchid') {
    // Clay pot, one leaning stem, broad leaves and three pale flowers, two overlapping on one side
    const potH = h * 0.38;
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(w * 0.42, w * 0.32, potH, 18), makeMat('#a0522d', 0.85));
    pot.position.y = potH / 2;
    const stemH = h * 0.6;
    const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.006, 0.008, stemH, 6), makeMat('#4d7c0f', 0.7));
    stem.position.set(w * 0.06, potH + stemH / 2, 0);
    stem.rotation.z = -0.18;
    group.add(pot, stem);
    for (const side of [-1, 1]) {
      const leaf = new THREE.Mesh(new THREE.SphereGeometry(w * 0.42, 10, 6), makeMat('#3f6212', 0.75));
      leaf.scale.set(1, 0.12, 0.38);
      leaf.position.set(side * w * 0.28, potH + 0.02, 0);
      leaf.rotation.z = side * 0.35;
      group.add(leaf);
    }
    [[0.13, 0.02], [0.15, 0.05], [0.04, -0.06]].forEach(([dx, dz], i) => {
      const bloom = new THREE.Mesh(new THREE.SphereGeometry(w * 0.2, 12, 8), makeMat('#f5f3ff', 0.4));
      bloom.scale.set(1, 0.55, 1);
      bloom.position.set(dx, potH + stemH * (0.86 + i * 0.05), dz);
      group.add(bloom);
    });
  } else if (t === 'CUSTOM' && sticker.meta?.propRole === 'go_board') {
    // Kaya board with a grid and a game well advanced: black holds the corners, white the centre
    const board = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), makeMat('#d4a25a', 0.6));
    board.position.y = h / 2;
    group.add(board);
    const lineMat = makeMat('#5b3a1a', 0.9);
    for (let i = 0; i < 19; i++) {
      const o = -0.45 * w + (0.9 * w * i) / 18;
      const a = new THREE.Mesh(new THREE.BoxGeometry(0.9 * w, 0.002, 0.0015), lineMat);
      a.position.set(0, h + 0.001, o);
      const b = new THREE.Mesh(new THREE.BoxGeometry(0.0015, 0.002, 0.9 * d), lineMat);
      b.position.set(o, h + 0.001, 0);
      group.add(a, b);
    }
    const black = makeMat('#111111', 0.3);
    const white = makeMat('#f8fafc', 0.3);
    // Stones keep their true black and white (the studio greys furniture slightly, never these)
    black.userData.keepColor = true;
    white.userData.keepColor = true;
    const stoneGeo = new THREE.SphereGeometry(w * 0.022, 12, 8);
    GO_POSITION.forEach((row, gz) =>
      [...row].forEach((c, gx) => {
        if (c === '.') return;
        const stone = new THREE.Mesh(stoneGeo, c === 'X' ? black : white);
        stone.scale.set(1, 0.45, 1);
        stone.position.set(-0.45 * w + (0.9 * w * gx) / 18, h + 0.004, -0.45 * d + (0.9 * d * gz) / 18);
        group.add(stone);
      })
    );
  } else {
    let geo: THREE.BufferGeometry;
    const shape = primitive;
    if (shape === 'capsule') {
      const radius = Math.min(w, h) / 2;
      geo = new THREE.CapsuleGeometry(radius, Math.max(0.01, h - radius * 2), 6, 16);
    } else if (shape === 'cylinder') {
      geo = new THREE.CylinderGeometry(w / 2, w / 2, h, 18);
    } else if (shape === 'cone') {
      geo = new THREE.ConeGeometry(w / 2, h, 16);
    } else if (shape === 'sphere') {
      geo = new THREE.SphereGeometry(w / 2, 16, 16);
    } else {
      geo = new THREE.BoxGeometry(w, h, d);
    }
    const mesh = new THREE.Mesh(geo, makeMat(colorHex, 0.45));
    mesh.position.y = h / 2;
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
  }

  // Orient according to facing
  const rotMap: Record<string, number> = { S: 0, E: Math.PI / 2, N: Math.PI, W: -Math.PI / 2 };
  group.rotation.y = rotMap[sticker.facing] ?? 0;

  return group;
}

export function buildCameraFrustumGizmo(pin: Pin, isPiloted = false): THREE.Group {
  const group = new THREE.Group();
  const color = isPiloted ? 0x22d3ee : 0x38bdf8;

  // Camera body box
  const body = new THREE.Mesh(
    new THREE.BoxGeometry(0.28, 0.2, 0.38),
    new THREE.MeshStandardMaterial({
      color,
      roughness: 0.3,
      metalness: 0.6,
      emissive: color,
      emissiveIntensity: 0.25,
    })
  );
  group.add(body);

  // Wireframe lens frustum pyramid pointing forward (-Z in local camera coords)
  const frustumGeo = new THREE.ConeGeometry(0.55, 1.35, 4, 1, true);
  frustumGeo.rotateY(Math.PI / 4);
  frustumGeo.rotateX(Math.PI / 2);
  frustumGeo.translate(0, 0, -0.75);
  const frustum = new THREE.Mesh(
    frustumGeo,
    new THREE.MeshBasicMaterial({ color, wireframe: true, transparent: true, opacity: 0.65 })
  );
  group.add(frustum);

  const zHeight = pin.elevationZ ?? pin.z ?? 1.65;
  group.position.set(pin.x, zHeight, pin.y);

  const yawRad = THREE.MathUtils.degToRad(pin.yaw ?? 180);
  const pitchRad = THREE.MathUtils.degToRad(pin.pitch ?? -10);
  group.rotation.order = 'YXZ';
  group.rotation.y = yawRad;
  group.rotation.x = pitchRad;

  group.userData = { dragType: 'pin', id: pin.id };
  return group;
}

export function populateZonePCG(
  zone: ScopeNode['zones'][number],
  frames: Frame[],
  yBase: number,
  shadingMode: 'LIT' | 'CLAY' | 'WIREFRAME' | 'UNLIT'
): THREE.Group {
  const pcgGroup = new THREE.Group();
  const zColor = zone.color || '#38bdf8';

  const isInsideExplicitFrame = (px: number, py: number, margin = 1.2) => {
    return frames.some(
      (f) =>
        px >= f.x - margin &&
        px <= f.x + f.w + margin &&
        py >= f.y - margin &&
        py <= f.y + f.d + margin
    );
  };

  const makeMat = (hex: string) =>
    new THREE.MeshStandardMaterial({
      color: shadingMode === 'CLAY' ? '#94a3b8' : hex,
      roughness: 0.7,
      transparent: true,
      opacity: 0.75,
      wireframe: shadingMode === 'WIREFRAME',
    });

  if (zone.shape === 'circle') {
    const r = zone.r ?? 8;
    const count = 8;
    for (let i = 0; i < count; i++) {
      const ang = (i / count) * Math.PI * 2;
      const dist = r * 0.55;
      const tx = zone.x + Math.cos(ang) * dist;
      const ty = zone.y + Math.sin(ang) * dist;
      if (isInsideExplicitFrame(tx, ty)) continue;

      const tree = new THREE.Mesh(new THREE.ConeGeometry(0.9, 2.8, 8), makeMat('#10b981'));
      tree.position.set(tx, yBase + 1.4, ty);
      pcgGroup.add(tree);
    }
    return pcgGroup;
  }

  const zw = zone.w ?? 10;
  const zd = zone.d ?? 10;

  if (zone.zoneType === 'URBAN_COMMERCIAL_CORE' || zone.zoneType === 'RESIDENTIAL_SUBURB') {
    const stepX = Math.max(4, zw / 3);
    const stepY = Math.max(4, zd / 3);
    for (let gx = zone.x + stepX * 0.5; gx < zone.x + zw - 1; gx += stepX) {
      for (let gy = zone.y + stepY * 0.5; gy < zone.y + zd - 1; gy += stepY) {
        if (isInsideExplicitFrame(gx, gy, 3.0)) continue;
        const bh = 3.0 + ((Math.round(gx * 7 + gy * 13) % 5) * 1.4);
        const box = new THREE.Mesh(
          new THREE.BoxGeometry(stepX * 0.55, bh, stepY * 0.55),
          makeMat('#1e293b')
        );
        box.position.set(gx, yBase + bh / 2, gy);
        pcgGroup.add(box);
      }
    }
  } else if (zone.zoneType === 'TRANSIT_PARKING_LOT') {
    const stalls = Math.max(2, Math.floor(zd / 2.8));
    for (let i = 0; i < stalls; i++) {
      const sy = zone.y + 1.4 + i * 2.6;
      const sx = zone.x + zw * 0.5;
      if (isInsideExplicitFrame(sx, sy)) continue;
      // Stall line
      const line = new THREE.Mesh(
        new THREE.BoxGeometry(zw * 0.7, 0.02, 0.08),
        new THREE.MeshBasicMaterial({ color: '#f8fafc' })
      );
      line.position.set(sx, yBase + 0.02, sy - 1.2);
      pcgGroup.add(line);

      if (i % 2 === 0) {
        const car = new THREE.Mesh(new THREE.BoxGeometry(3.6, 1.2, 1.7), makeMat('#334155'));
        car.position.set(sx, yBase + 0.6, sy);
        pcgGroup.add(car);
      }
    }
  } else if (zone.zoneType === 'AGRICULTURE_FARMLAND') {
    const rows = 6;
    for (let r = 0; r < rows; r++) {
      const ry = zone.y + ((r + 0.5) / rows) * zd;
      const furrow = new THREE.Mesh(
        new THREE.BoxGeometry(zw * 0.9, 0.25, (zd / rows) * 0.55),
        makeMat('#ca8a04')
      );
      furrow.position.set(zone.x + zw / 2, yBase + 0.12, ry);
      pcgGroup.add(furrow);
    }
  } else if (zone.zoneType === 'INTERIOR_CUBICLES') {
    // Only populate if no explicit hero desk already claims the center
    const cx = zone.x + zw * 0.75;
    const cy = zone.y + zd * 0.75;
    if (!isInsideExplicitFrame(cx, cy, 0.1)) {
      const ghostDesk = new THREE.Mesh(
        new THREE.BoxGeometry(1.1, 0.7, 0.6),
        new THREE.MeshBasicMaterial({ color: zColor, wireframe: true, transparent: true, opacity: 0.35 })
      );
      ghostDesk.position.set(cx, yBase + 0.35, cy);
      pcgGroup.add(ghostDesk);
    }
  }

  return pcgGroup;
}
