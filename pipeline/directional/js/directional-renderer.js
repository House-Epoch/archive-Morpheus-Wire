/**
 * Renderers for the directional engine.
 *
 *   renderSVG(payload)            -> top-down schematic string (pure, no deps).
 *                                    Shown to the Frame Contract Writer for
 *                                    spatial reasoning + saved for debug.
 *                                    NEVER sent to the image model.
 *
 *   renderCapture(payload, out)   -> 3D camera-POV PNG (three.js rendered
 *                                    headless via Puppeteer). The spatial
 *                                    conditioning image for Phase-5 frame gen.
 *
 * `payload` is { env, entities, camera, solve } where `solve` is the output of
 * directional-engine.solveFrame (so the renderer never re-derives geometry).
 */

'use strict';

const fs = require('fs');
const os = require('os');
const path = require('path');
const url = require('url');
const eng = require('./directional-engine');

// ---------------------------------------------------------------------------
// Top-down SVG. Map convention: north = up, east = right.
//   worldToSvg(x, z) with x east(+), z south(+).
// ---------------------------------------------------------------------------
function renderSVG(payload, opts = {}) {
  const env = payload.env || {};
  const solve = payload.solve || eng.solveFrame(env, payload.entities, payload.camera);
  const { width, depth, halfW, halfD } = eng._internal.gridExtent(env);

  const scale = opts.scale || 48; // px per world unit
  const pad = 28;
  const W = width * scale + pad * 2;
  const H = depth * scale + pad * 2;
  const sx = (x) => pad + (x + halfW) * scale;
  const sy = (z) => pad + (z + halfD) * scale;

  const out = [];
  out.push(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" font-family="sans-serif">`);
  out.push(`<rect x="0" y="0" width="${W}" height="${H}" fill="#0e1116"/>`);
  // Floor.
  out.push(`<rect x="${sx(-halfW)}" y="${sy(-halfD)}" width="${width * scale}" height="${depth * scale}" fill="#1b2230" stroke="#3a4660" stroke-width="2"/>`);
  // Compass.
  out.push(`<text x="${W / 2}" y="16" fill="#8fa0c0" font-size="12" text-anchor="middle">N</text>`);
  out.push(`<text x="${W / 2}" y="${H - 6}" fill="#8fa0c0" font-size="12" text-anchor="middle">S</text>`);
  out.push(`<text x="${W - 10}" y="${H / 2}" fill="#8fa0c0" font-size="12" text-anchor="middle">E</text>`);
  out.push(`<text x="10" y="${H / 2}" fill="#8fa0c0" font-size="12" text-anchor="middle">W</text>`);

  // Wall openings — marker differs by SHAPE SIGNATURE: a small filled RECTANGLE
  // for doors (door|arch|passage / floor-level), a smaller outlined/lifted SQUARE
  // for windows. Type label is kept. Additive + fail-safe on missing fields.
  for (const op of eng._internal.wallOpenings(env)) {
    const ox = sx(op.pos.x);
    const oz = sy(op.pos.z);
    const otype = String(op.type || '').toLowerCase();
    const isWindow = otype === 'window';
    if (isWindow) {
      // Outlined square (drawn empty to read as a "lifted" window aperture).
      const s = 9;
      out.push(`<rect x="${ox - s / 2}" y="${oz - s / 2}" width="${s}" height="${s}" fill="none" stroke="#d9a441" stroke-width="2"/>`);
    } else {
      // Filled rectangle for doors/arches/passages (floor-level openings).
      const w = 12, ht = 6;
      out.push(`<rect x="${ox - w / 2}" y="${oz - ht / 2}" width="${w}" height="${ht}" rx="1" fill="#d9a441"/>`);
    }
    out.push(`<text x="${ox}" y="${oz - 9}" fill="#d9a441" font-size="9" text-anchor="middle">${escapeXml(op.type)}</text>`);
  }
  // Structures.
  for (const s of (env.structures || [])) {
    if (!s.pos) continue;
    const w = ((s.size && s.size.w) || 1.4) * scale;
    const d = ((s.size && s.size.d) || 1.0) * scale;
    out.push(`<rect x="${sx(s.pos.x) - w / 2}" y="${sy(s.pos.z) - d / 2}" width="${w}" height="${d}" rx="4" fill="#2c3a52" stroke="#52688f" stroke-width="1.5"/>`);
    out.push(`<text x="${sx(s.pos.x)}" y="${sy(s.pos.z) + 3}" fill="#9fb4d8" font-size="9" text-anchor="middle">${escapeXml(s.id)}</text>`);
  }

  // Entities with facing ticks. Honor the registry color (e.color hex) and the
  // named label (e.label) when stamped; fall back to the kind default color and
  // the bare id so legacy un-stamped solves render exactly as before.
  for (const e of solve.entities) {
    const p = e.world_pos;
    if (!p) continue;
    const color = (typeof e.color === 'string' && e.color)
      ? e.color
      : (e.kind === 'prop' ? '#5fbf8f' : '#e0654f');
    const label = (e.label != null && String(e.label)) ? String(e.label) : e.id;
    const cx = sx(p.x);
    const cy = sy(p.z);
    out.push(`<circle cx="${cx}" cy="${cy}" r="9" fill="${color}" stroke="#fff" stroke-width="1.5"/>`);
    out.push(`<text x="${cx}" y="${cy - 13}" fill="#fff" font-size="9" text-anchor="middle">${escapeXml(label)}</text>`);
    out.push(`<text x="${cx}" y="${cy + 20}" fill="#aab" font-size="8" text-anchor="middle">${escapeXml(e.screen_position)}</text>`);
  }

  // Camera + FOV cone.
  const cam = solve.camera;
  if (cam && cam.pos) {
    const cx = sx(cam.pos.x);
    const cy = sy(cam.pos.z);
    const fwd = cam.forward || { x: 0, z: -1 };
    const half = eng.HALF_FOV_RAD;
    const baseAng = Math.atan2(fwd.z, fwd.x);
    const reach = 3 * scale;
    const lx = cx + Math.cos(baseAng - half) * reach;
    const ly = cy + Math.sin(baseAng - half) * reach;
    const rx = cx + Math.cos(baseAng + half) * reach;
    const ry = cy + Math.sin(baseAng + half) * reach;
    out.push(`<polygon points="${cx},${cy} ${lx},${ly} ${rx},${ry}" fill="#5b8def" fill-opacity="0.18" stroke="#5b8def" stroke-opacity="0.5"/>`);
    out.push(`<circle cx="${cx}" cy="${cy}" r="7" fill="#5b8def" stroke="#fff" stroke-width="1.5"/>`);
    out.push(`<text x="${cx}" y="${cy - 11}" fill="#9cc0ff" font-size="9" text-anchor="middle">cam ${escapeXml(solve.camera_facing)}</text>`);
  }

  out.push('</svg>');
  return out.join('\n');
}

function escapeXml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// ---------------------------------------------------------------------------
// 3D camera-POV capture via three.js rendered in headless Chrome (Puppeteer).
// ---------------------------------------------------------------------------
async function renderCapture(payload, outPath, opts = {}) {
  let puppeteer;
  try {
    puppeteer = require('puppeteer');
  } catch (err) {
    const e = new Error(
      'renderCapture requires the optional "puppeteer" dependency. '
      + 'Install it in pipeline/directional/js (npm install puppeteer), '
      + 'or use the SVG renderer / geometry-only solve.');
    e.code = 'PUPPETEER_UNAVAILABLE';
    throw e;
  }

  const env = payload.env || {};
  const solve = payload.solve || eng.solveFrame(env, payload.entities, payload.camera);
  // three 0.16x ships ESM only and locks down its exports map, so resolve the
  // package main and derive the build dir from it. Load three as a module from
  // a file:// page so we render with a real WebGL context.
  const threeMain = require.resolve('three'); // .../build/three.module.js
  const buildDir = path.dirname(threeMain);
  const minPath = path.join(buildDir, 'three.module.min.js');
  const threePath = fs.existsSync(minPath) ? minPath : threeMain;
  const threeUrl = url.pathToFileURL(threePath).href;
  const w = opts.width || 768;
  const h = opts.height || 512;

  const html = buildCaptureHtml(threeUrl, env, solve, w, h);
  const tmpHtml = path.join(
    os.tmpdir(),
    `directional_capture_${process.pid}_${Date.now()}_${Math.random().toString(36).slice(2, 10)}.html`,
  );
  // The configured temp dir (os.tmpdir() / $TMPDIR) may not exist — e.g. a
  // leaked test env var pointing at a cleaned directory. Ensure it exists so
  // writing the scratch HTML never fails with ENOENT.
  fs.mkdirSync(path.dirname(tmpHtml), { recursive: true });
  fs.writeFileSync(tmpHtml, html, 'utf8');

  const browser = await puppeteer.launch({
    headless: true,
    args: [
      '--no-sandbox', '--disable-setuid-sandbox',
      '--use-gl=angle', '--use-angle=swiftshader',
      '--enable-unsafe-swiftshader', '--allow-file-access-from-files',
    ],
  });
  try {
    const page = await browser.newPage();
    await page.setViewport({ width: w, height: h });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    await page.goto(url.pathToFileURL(tmpHtml).href, { waitUntil: 'load' });
    try {
      await page.waitForFunction('window.__renderReady === true', { timeout: 20000 });
    } catch (e) {
      throw new Error(`3D render did not complete${errors.length ? `: ${errors.join('; ')}` : ''}`);
    }
    const canvas = await page.$('#scene');
    const abs = path.resolve(outPath);
    fs.mkdirSync(path.dirname(abs), { recursive: true });
    await canvas.screenshot({ path: abs });
    return { path: abs, width: w, height: h };
  } finally {
    await browser.close();
    try { fs.unlinkSync(tmpHtml); } catch (_) { /* best effort */ }
  }
}

function buildCaptureHtml(threeUrl, env, solve, w, h) {
  const data = JSON.stringify({ env, solve }).replace(/</g, '\\u003c');
  return `<!doctype html><html><head><meta charset="utf-8"><style>
    html,body{margin:0;padding:0;background:#0e1116;overflow:hidden}
    #scene{display:block}
  </style></head><body>
  <canvas id="scene" width="${w}" height="${h}"></canvas>
  <script type="module">
  import * as THREE from ${JSON.stringify(threeUrl)};
  (function(){
    var DATA = ${data};
    var env = DATA.env, solve = DATA.solve;
    var grid = env.grid || {width:10, depth:10};
    var halfW = (grid.width||10)/2, halfD = (grid.depth||10)/2;
    var canvas = document.getElementById('scene');
    var renderer = new THREE.WebGLRenderer({canvas:canvas, antialias:true});
    renderer.setSize(${w}, ${h}, false);
    var scene = new THREE.Scene();
    scene.background = new THREE.Color(0x0e1116);
    scene.add(new THREE.AmbientLight(0xffffff, 0.65));
    var key = new THREE.DirectionalLight(0xffffff, 0.8); key.position.set(3,8,4); scene.add(key);
    // Fill from the opposite side + a sky/ground hemisphere so NO camera facing
    // renders in shadow — south-/back-facing POVs were coming out near-black with
    // only the labels visible because the single NE key light left them unlit.
    var fill = new THREE.DirectionalLight(0xbfd0e8, 0.5); fill.position.set(-4,5,-4); scene.add(fill);
    var underfill = new THREE.DirectionalLight(0xffffff, 0.3); underfill.position.set(0,3,-6); scene.add(underfill);
    scene.add(new THREE.HemisphereLight(0xdfe8ff, 0x202833, 0.55));

    // Floor.
    var floor = new THREE.Mesh(
      new THREE.PlaneGeometry(grid.width||10, grid.depth||10),
      new THREE.MeshStandardMaterial({color:0x1b2230}));
    floor.rotation.x = -Math.PI/2; scene.add(floor);

    // Walls (thin boxes on each side). Each opening is drawn as a SHAPE
    // SIGNATURE mesh sitting ON the wall plane at its offset (-1..1 along the
    // wall span): doors stand on the floor (a doorway cut-look), windows are a
    // smaller square LIFTED to mid-wall height. Additive + fail-safe.
    // Per-cardinal wall hue: the four walls must be DISTINGUISHABLE in the
    // capture, or the image model cannot bind "which wall is behind/beside"
    // — the world-rotates-around-static-cast artifact. Muted, distinct tints.
    var WALL_TINT={north:0x2c4a72, south:0x6a3a30, east:0x2c6048, west:0x60542c};
    // A canvas-textured plane ON the wall's inner face naming the wall + its
    // authored description, so the cardinal identity is readable in-frame.
    function makeWallText(side, desc, span){
      var c=document.createElement('canvas'); c.width=1024; c.height=192;
      var ctx=c.getContext('2d');
      ctx.fillStyle='rgba(10,14,20,0.35)'; ctx.fillRect(0,0,1024,192);
      ctx.textAlign='center'; ctx.textBaseline='middle';
      ctx.font='bold 84px sans-serif';
      ctx.fillStyle='#e8eefc'; ctx.fillText(side.toUpperCase()+' WALL', 512, 64);
      var d=String(desc||'').slice(0,52);
      if(d){ ctx.font='42px sans-serif'; ctx.fillStyle='#aebcd8'; ctx.fillText(d, 512, 144); }
      var tex=new THREE.CanvasTexture(c);
      // Scale the label plane to the wall it sits on: a fixed 5.4m plane
      // DOMINATES a small stage (a 3.5m-deep balcony reads as wall text with a
      // sliver of room) — cap it at just over half the wall span.
      var lw=Math.min(5.4, Math.max(1.6, (Number(span)||10)*0.55));
      var lh=lw/5.4;
      return new THREE.Mesh(
        new THREE.PlaneGeometry(lw, lh),
        new THREE.MeshBasicMaterial({map:tex, transparent:true}));
    }
    function wall(side, desc, openings){
      var t=0.15, hgt=2.4;
      var m=new THREE.MeshStandardMaterial({color:(WALL_TINT[side]||0x2c3a52)});
      var mesh;
      if(side==='north'||side==='south'){
        mesh=new THREE.Mesh(new THREE.BoxGeometry(grid.width||10, hgt, t), m);
        mesh.position.set(0, hgt/2, side==='north'?-halfD:halfD);
      } else {
        mesh=new THREE.Mesh(new THREE.BoxGeometry(t, hgt, grid.depth||10), m);
        mesh.position.set(side==='east'?halfW:-halfW, hgt/2, 0);
      }
      scene.add(mesh);
      // Inner-face identity text: flush to the wall, facing the room center.
      var label=makeWallText(side, desc,
        (side==='north'||side==='south') ? (grid.width||10) : (grid.depth||10));
      var inset=t/2+0.02;
      if(side==='north'){ label.position.set(0, hgt*0.72, -halfD+inset); }
      else if(side==='south'){ label.position.set(0, hgt*0.72, halfD-inset); label.rotation.y=Math.PI; }
      else if(side==='east'){ label.position.set(halfW-inset, hgt*0.72, 0); label.rotation.y=-Math.PI/2; }
      else { label.position.set(-halfW+inset, hgt*0.72, 0); label.rotation.y=Math.PI/2; }
      scene.add(label);
      // Opening shape signatures on this wall plane.
      (openings||[]).forEach(function(op){
        if(!op) return;
        var otype=String((op&&op.type)||'').toLowerCase();
        var elevation=String((op&&op.elevation)||'').toLowerCase();
        var offset=Number(op&&op.offset); if(!isFinite(offset)) offset=0;
        if(offset>1) offset=1; if(offset<-1) offset=-1;
        // A window is type==='window' OR explicitly lifted off the floor.
        var isWindow=(otype==='window'||elevation==='lifted');
        var ow, oh, oy, oColor, oOpacity;
        if(isWindow){
          // Lighter, slightly translucent SQUARE lifted to ~mid-wall height.
          ow=0.9; oh=0.9; oy=hgt*0.6; oColor=0x9fb4d8; oOpacity=0.55;
        } else {
          // DOOR (door|arch|passage|anything else): darker thin doorway on the
          // FLOOR, ~0.55*hgt tall, ~1.0 wide.
          ow=1.0; oh=hgt*0.55; oy=oh/2; oColor=0x141a24; oOpacity=1.0;
        }
        // Flush to the wall plane: thinner than the wall so it reads as a cut.
        var ot=t*0.6;
        var omat=new THREE.MeshStandardMaterial({
          color:oColor, transparent:oOpacity<1, opacity:oOpacity});
        var omesh;
        if(side==='north'||side==='south'){
          omesh=new THREE.Mesh(new THREE.BoxGeometry(ow, oh, ot), omat);
          omesh.position.set(offset*halfW, oy, side==='north'?-halfD:halfD);
        } else {
          omesh=new THREE.Mesh(new THREE.BoxGeometry(ot, oh, ow), omat);
          omesh.position.set(side==='east'?halfW:-halfW, oy, offset*halfD);
        }
        scene.add(omesh);
      });
    }
    (env.walls||[]).forEach(function(wl){
      wall(String(wl.side||'').toLowerCase(), wl.desc, wl.openings||[]);
    });

    // Floor compass: big flat cardinal letters near each wall edge so any
    // camera angle reads its orientation off the ground plane.
    function floorLetter(ch, x, z){
      var c=document.createElement('canvas'); c.width=128; c.height=128;
      var ctx=c.getContext('2d');
      ctx.font='bold 96px sans-serif'; ctx.textAlign='center'; ctx.textBaseline='middle';
      ctx.lineWidth=8; ctx.strokeStyle='#0e1116'; ctx.strokeText(ch,64,64);
      ctx.fillStyle='#8fa8d0'; ctx.fillText(ch,64,64);
      var mesh=new THREE.Mesh(
        new THREE.PlaneGeometry(1.1, 1.1),
        new THREE.MeshBasicMaterial({map:new THREE.CanvasTexture(c), transparent:true}));
      mesh.rotation.x=-Math.PI/2; mesh.position.set(x, 0.01, z);
      return mesh;
    }
    scene.add(floorLetter('N', 0, -halfD+0.9));
    scene.add(floorLetter('S', 0, halfD-0.9));
    scene.add(floorLetter('E', halfW-0.9, 0));
    scene.add(floorLetter('W', -halfW+0.9, 0));

    // Structures — each rendered as its logical shape (box/low_box/cylinder/
    // pillar/sphere/cone), colored from the identity registry when stamped.
    // Every structure also gets a billboard name label (s.label, fallback s.id)
    // floating just above its height, so the 3D capture labels EVERY item like
    // the top-down SVG does (additive; makeLabelSprite is hoisted below).
    (env.structures||[]).forEach(function(s){
      if(!s.pos) return;
      var sw=((s.size&&s.size.w)||1.4), sd=((s.size&&s.size.d)||1.0), sh=(s.height||0.5);
      var mesh=new THREE.Mesh(shapeGeom(THREE, s.shape, sw, sh, sd),
        new THREE.MeshStandardMaterial({color: hexToInt(s.color, 0x3a4d6e)}));
      mesh.position.set(s.pos.x, shapeYOffset(s.shape, sh, sw, sd), s.pos.z); scene.add(mesh);
      var sLabel=(s.label!=null && String(s.label)) ? String(s.label) : s.id;
      if(sLabel){
        var sLab=makeLabelSprite(sLabel);
        // place just above the structure's full height (top of mesh + margin).
        sLab.position.set(s.pos.x, Math.max(sh, 0.3)+0.45, s.pos.z); scene.add(sLab);
      }
    });

    // Hex string ("#3b82f6") -> 0xRRGGBB int. Fail-safe: bad/absent -> default.
    function hexToInt(hex, fallback){
      if(typeof hex!=='string') return fallback;
      var m=/^#?([0-9a-fA-F]{6})$/.exec(hex.trim());
      return m ? parseInt(m[1],16) : fallback;
    }
    // Logical object-shape -> three.js geometry (the v7 STRUCT_SHAPES vocab:
    // box | low_box | cylinder | pillar | sphere | cone). Lets a prop/structure
    // read as its real form — a Go board is a low flat box, not a person.
    function shapeGeom(THREE, shape, w, h, d){
      switch(String(shape||'box').toLowerCase()){
        case 'cylinder':
        case 'pillar':  return new THREE.CylinderGeometry(Math.min(w,d)/2, Math.min(w,d)/2, h, 16);
        case 'sphere':  return new THREE.SphereGeometry(Math.min(w,d)/2, 16, 12);
        case 'cone':    return new THREE.ConeGeometry(Math.min(w,d)/2, h, 16);
        case 'low_box': return new THREE.BoxGeometry(w, Math.max(0.1, h*0.28), d);
        default:        return new THREE.BoxGeometry(w, h, d);
      }
    }
    function shapeYOffset(shape, h, w, d){
      var s=String(shape||'box').toLowerCase();
      if(s==='sphere') return Math.min(w,d)/2;
      if(s==='low_box') return Math.max(0.1, h*0.28)/2;
      return h/2;
    }
    // Billboard name label: a canvas-textured sprite that always faces camera.
    // depthTest ON + compact scale: the previous depthTest:false giants drew
    // OVER the geometry — close-camera captures became unreadable label walls.
    function makeLabelSprite(text){
      var c=document.createElement('canvas'); c.width=256; c.height=64;
      var ctx=c.getContext('2d');
      ctx.font='bold 30px sans-serif'; ctx.textAlign='center'; ctx.textBaseline='middle';
      ctx.lineWidth=5; ctx.strokeStyle='#0e1116'; ctx.strokeText(String(text),128,32);
      ctx.fillStyle='#ffffff'; ctx.fillText(String(text),128,32);
      var tex=new THREE.CanvasTexture(c);
      var mat=new THREE.SpriteMaterial({map:tex, transparent:true, depthTest:true});
      var spr=new THREE.Sprite(mat); spr.scale.set(1.0,0.25,1); return spr;
    }
    // Entities as capsule-ish markers (cylinder + facing cone). Honor the
    // registry color (e.color hex) when stamped, else the kind default, and add
    // a billboard name label (e.label, fallback e.id) above each capsule.
    (solve.entities||[]).forEach(function(e){
      if(!e.world_pos || e.off_screen===undefined) {}
      var p=e.world_pos||{x:0,z:0};
      var color = hexToInt(e.color, e.kind==='prop'?0x5fbf8f:0xe0654f);
      var labelText=(e.label!=null && String(e.label)) ? String(e.label) : e.id;
      if(e.kind==='prop'){
        // Props render as their logical solid (a Go board is a low flat box),
        // sized by e.size {w,h,d}, NOT a person capsule. Default shape low_box.
        var pw=(e.size&&e.size.w)||0.9, ph=(e.size&&(e.size.h||e.size.height))||0.5, pd=(e.size&&e.size.d)||0.9;
        var sh=e.shape||'low_box';
        var m=new THREE.Mesh(shapeGeom(THREE, sh, pw, ph, pd),
          new THREE.MeshStandardMaterial({color:color}));
        m.position.set(p.x, shapeYOffset(sh, ph, pw, pd), p.z); scene.add(m);
        if(labelText){ var sp=makeLabelSprite(labelText); sp.position.set(p.x, ph+0.5, p.z); scene.add(sp); }
      } else {
        // Cast = person capsule (cylinder body + sphere head), posed by the
        // step2-solved POSTURE and snapped to base_y (surface top / wall plane).
        // Buckets (schema_enums.Posture): FULL (standing/walking/running/leaning/
        // hunched/striking) = today's tall capsule; HALF (sitting/crouching/
        // kneeling) = shorter seated capsule; HORIZONTAL (lying/falling) = body
        // rotated flat along the floor. WALL-CLING (surface is a wall) keeps the
        // body vertical but centered on the lifted base_y, off the floor.
        // Fail-safe: missing posture/surface/base_y -> exactly today's standing
        // capsule on the floor (base 0). Never throws.
        var posture=(typeof e.posture==='string' && e.posture) ? e.posture.toLowerCase() : 'standing';
        var surface=(typeof e.surface==='string' && e.surface) ? e.surface.toLowerCase() : 'floor';
        var baseY=(typeof e.base_y==='number' && isFinite(e.base_y)) ? e.base_y : 0;
        // Is the support a wall? floor / a structure-top read as a horizontal
        // base; a named wall (north/south/east/west or "<side>_wall") is a
        // wall-cling — the figure hangs vertically off the lifted wall plane.
        var isWall=/^(north|south|east|west)(_wall)?$/.test(surface) || /_wall$/.test(surface);
        var HALF={sitting:1,crouching:1,kneeling:1};
        var HORIZ={lying:1,falling:1};
        var bodyMat=new THREE.MeshStandardMaterial({color:color});
        var headMat=new THREE.MeshStandardMaterial({color:color});
        var body, head, labelY;
        if(isWall){
          // Wall-cling (the Spider-Man case): vertical body centered on base_y
          // (the lifted wall plane), head just above. Off the floor.
          body=new THREE.Mesh(new THREE.CylinderGeometry(0.25,0.25,1.6,16), bodyMat);
          body.position.set(p.x, baseY, p.z); scene.add(body);
          head=new THREE.Mesh(new THREE.SphereGeometry(0.28,16,16), headMat);
          head.position.set(p.x, baseY+0.95, p.z); scene.add(head);
          labelY=baseY+1.55;
        } else if(HORIZ[posture]){
          // Lying/falling: cylinder rotated 90° to lie along the floor, low and
          // centered near base_y; head at the head-end (offset along +x).
          body=new THREE.Mesh(new THREE.CylinderGeometry(0.25,0.25,1.6,16), bodyMat);
          body.rotation.z=Math.PI/2;
          body.position.set(p.x, baseY+0.3, p.z); scene.add(body);
          head=new THREE.Mesh(new THREE.SphereGeometry(0.28,16,16), headMat);
          head.position.set(p.x+0.95, baseY+0.3, p.z); scene.add(head);
          labelY=baseY+0.9;
        } else if(HALF[posture]){
          // Sitting/crouching/kneeling: shorter body (h~0.8, center base_y+0.4),
          // head base_y+0.95 — a seated figure on its surface top.
          body=new THREE.Mesh(new THREE.CylinderGeometry(0.25,0.25,0.8,16), bodyMat);
          body.position.set(p.x, baseY+0.4, p.z); scene.add(body);
          head=new THREE.Mesh(new THREE.SphereGeometry(0.28,16,16), headMat);
          head.position.set(p.x, baseY+0.95, p.z); scene.add(head);
          labelY=baseY+1.5;
        } else {
          // FULL (standing/walking/running/leaning/hunched/striking) and any
          // unknown posture: today's tall capsule, base at base_y (0 by default).
          body=new THREE.Mesh(new THREE.CylinderGeometry(0.25,0.25,1.6,16), bodyMat);
          body.position.set(p.x, baseY+0.8, p.z); scene.add(body);
          head=new THREE.Mesh(new THREE.SphereGeometry(0.28,16,16), headMat);
          head.position.set(p.x, baseY+1.75, p.z); scene.add(head);
          labelY=baseY+2.35;
        }
        if(labelText){ var spr=makeLabelSprite(labelText); spr.position.set(p.x, labelY, p.z); scene.add(spr); }
        // FACING GEOMETRY — the whole point of the directional render. A bare
        // cylinder+sphere is rotationally symmetric: the image model cannot
        // tell front from back, so cast default to camera-facing poses and the
        // room appears to rotate around statically-posed figures. Three cues,
        // all driven by the engine-solved world_facing vector:
        //   (1) NOSE CONE on the head pointing where the figure faces;
        //   (2) white FACE PLATE on the head's front hemisphere;
        //   (3) flat FLOOR ARROW under the figure along the facing line.
        var wf=e.world_facing;
        if(wf && (Math.abs(wf.x)>1e-6 || Math.abs(wf.z)>1e-6) && !HORIZ[posture]){
          var yaw=Math.atan2(wf.x, wf.z);
          var headY=(isWall? baseY+0.95 : HALF[posture]? baseY+0.95 : baseY+1.75);
          var fgroup=new THREE.Group();
          fgroup.position.set(p.x, 0, p.z); fgroup.rotation.y=yaw;
          // (1) nose cone: protrudes from the head along local +Z (= facing).
          var nose=new THREE.Mesh(new THREE.ConeGeometry(0.09, 0.3, 12),
            new THREE.MeshStandardMaterial({color:0xffffff}));
          nose.rotation.x=Math.PI/2; nose.position.set(0, headY, 0.36);
          fgroup.add(nose);
          // (2) face plate: bright disc on the front of the head sphere.
          var face=new THREE.Mesh(new THREE.CircleGeometry(0.16, 16),
            new THREE.MeshBasicMaterial({color:0xf2f5fa, side:THREE.DoubleSide}));
          face.position.set(0, headY, 0.26);
          fgroup.add(face);
          // (3) floor arrow: shaft + head lying flat, pointing along facing.
          var shaft=new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.02, 0.55),
            new THREE.MeshBasicMaterial({color:0xffffff}));
          shaft.position.set(0, 0.02, 0.45);
          fgroup.add(shaft);
          var ahead=new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.28, 4),
            new THREE.MeshBasicMaterial({color:0xffffff}));
          ahead.rotation.x=Math.PI/2; ahead.position.set(0, 0.02, 0.85);
          fgroup.add(ahead);
          scene.add(fgroup);
        }
      }
    });

    // Camera from the engine-solved POV.
    var cam = solve.camera || {pos:{x:0,z:6}, forward:{x:0,z:-1}};
    var camElevR = (solve.camera && typeof solve.camera.elevation_m==='number') ? solve.camera.elevation_m : 0;
    var eyeY = (solve.camera_facing==='above'?6.5 : solve.camera_facing==='low'?0.5 : 1.55) + camElevR;
    var camera = new THREE.PerspectiveCamera(60, ${w}/${h}, 0.1, 100);
    var f = cam.forward||{x:0,z:-1};
    // READABILITY CLAMP: when the solved camera sits closer than ~1.6 units to
    // the nearest on-screen figure, the capsule fills the whole frame and the
    // room (the spatial context this render exists to convey) vanishes. Pull
    // the RENDER camera straight back along -forward to a minimum subject
    // distance — facing and composition are preserved, the room stays visible.
    var camX=cam.pos.x, camZ=cam.pos.z, MIN_SUBJ=3.0;
    var nearest=Infinity, nearestBehind=Infinity;
    (solve.entities||[]).forEach(function(e){
      if(!e.world_pos) return;
      var d=Number(e.forward_distance);
      if(!isFinite(d)) return;
      if(d>0 && !e.off_screen && d<nearest) nearest=d;
      // Entities BEHIND the lens bound how far we may pull back — crossing
      // one parks the render camera inside a capsule (a full-frame blob).
      if(d<0 && (-d)<nearestBehind) nearestBehind=(-d);
    });
    if(isFinite(nearest) && nearest<MIN_SUBJ){
      var back=MIN_SUBJ-nearest;
      if(isFinite(nearestBehind)) back=Math.min(back, Math.max(0, nearestBehind-0.6));
      camX-=f.x*back; camZ-=f.z*back;
    }
    // ROOM CLAMP: the pullback above is along -forward and can exit through a
    // wall — the wall (or its label plane) then sits between the lens and the
    // scene and the capture degenerates to a single flat color / giant wall
    // text. Keep the render camera strictly inside the room shell.
    var margX=Math.max(0.1, halfW-0.45), margZ=Math.max(0.1, halfD-0.45);
    if(camX> margX) camX= margX; if(camX<-margX) camX=-margX;
    if(camZ> margZ) camZ= margZ; if(camZ<-margZ) camZ=-margZ;
    camera.position.set(camX, eyeY, camZ);
    var lookY = solve.camera_facing==='above'?0 : solve.camera_facing==='low'?1.6 : 1.4;
    camera.lookAt(camX + f.x*4, lookY, camZ + f.z*4);

    renderer.render(scene, camera);
    // Double render-tick to be safe, then flag ready.
    requestAnimationFrame(function(){ renderer.render(scene, camera); window.__renderReady = true; });
  })();
  </script></body></html>`;
}

module.exports = { renderSVG, renderCapture };
