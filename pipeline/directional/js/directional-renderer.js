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

  // TEXT-FREE by default: the capture conditions the image model, and any
  // baked-in label text bleeds into generations. Labels are opt-in for the
  // observability top-down only.
  const labels = !!opts.labels;
  const html = buildCaptureHtml(threeUrl, env, solve, w, h, labels);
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
    protocolTimeout: 30000,
    args: [
      '--no-sandbox', '--disable-setuid-sandbox',
      '--use-gl=angle', '--use-angle=swiftshader',
      '--enable-unsafe-swiftshader', '--allow-file-access-from-files',
      '--disable-dev-shm-usage',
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
    // HARD teardown: bound browser.close() and force-kill the Chromium process
    // tree if it hangs. Otherwise orphaned SwiftShader GL children accumulate
    // committed memory across the long phase-5 loop until a native allocation
    // faults — the cumulative SIGSEGV / exit-139 that capped runs at ~20-57 frames.
    try {
      await Promise.race([
        browser.close(),
        new Promise((_, rej) => setTimeout(() => rej(new Error('close timeout')), 8000)),
      ]);
    } catch (_) {
      try { const p = browser.process(); if (p) p.kill('SIGKILL'); } catch (__) { /* best effort */ }
    }
    try { fs.unlinkSync(tmpHtml); } catch (_) { /* best effort */ }
  }
}

function buildCaptureHtml(threeUrl, env, solve, w, h, labels) {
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
    var LABELS = ${labels ? 'true' : 'false'};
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
    // Thin BOX (not a plane): a cross-level camera below the stage must see a
    // solid deck edge, not a paper-thin invisible plane.
    var floor = new THREE.Mesh(
      new THREE.BoxGeometry(grid.width||10, 0.25, grid.depth||10),
      new THREE.MeshStandardMaterial({color:0x1b2230}));
    floor.position.y=-0.125; scene.add(floor);
    // CEILING: cap the room so interiors read ENCLOSED (an open-top box looked
    // like an exterior set). A thin dark slab at wall height — added only when
    // the lens sits below the wall line, so crane / above shots are never
    // occluded by their own ceiling.
    (function(){
      var wh=Number(env.wall_height)||2.4;
      var camEyeY=(solve.camera&&typeof solve.camera.eye_y==='number')?solve.camera.eye_y:1.6;
      if(camEyeY < wh-0.15){
        var ceil=new THREE.Mesh(
          new THREE.BoxGeometry(grid.width||10, 0.16, grid.depth||10),
          new THREE.MeshStandardMaterial({color:0x141a24}));
        ceil.position.y=wh+0.08; scene.add(ceil);
      }
    })();

    // ZONES: adjacent stage areas at signed elevations (a lane 7m below a
    // balcony, an upper landing). Each renders as a labeled floor slab with a
    // boundary so cross-level shots have real geometry to aim at, instead of
    // empty void beyond the room shell.
    (env.zones||[]).forEach(function(zn){
      if(!zn) return;
      var zw=Number(zn.width)||6, zd=Number(zn.depth)||6;
      var zx=Number(zn.x)||0, zz=Number(zn.z)||0, zy=Number(zn.elevation_m)||0;
      var slab=new THREE.Mesh(
        new THREE.BoxGeometry(zw, 0.25, zd),
        new THREE.MeshStandardMaterial({color:0x16202c}));
      slab.position.set(zx, zy-0.125, zz); scene.add(slab);
      var edge=new THREE.LineSegments(
        new THREE.EdgesGeometry(new THREE.BoxGeometry(zw, 0.02, zd)),
        new THREE.LineBasicMaterial({color:0x3a4660}));
      edge.position.set(zx, zy+0.01, zz); scene.add(edge);
      if(LABELS){
        var zlab=makeLabelSprite(String(zn.id||'zone')+(zy?(' ('+(zy>0?'+':'')+zy+'m)'):''));
        zlab.position.set(zx, zy+0.6, zz); scene.add(zlab);
      }
    });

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
    function wall(side, desc, openings, kind, perH){
      var t=0.15, hgt=Number(perH)||Number(env.wall_height)||2.4;
      kind=String(kind||'wall');
      if(kind==='open') return;          // pure scope edge: outdoors, nothing built
      if(kind==='barrier') hgt=Math.min(hgt, Number(perH)||1.1);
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
      // (debug/top-down only — text-free captures for the image model)
      if(LABELS){
        var label=makeWallText(side, desc,
          (side==='north'||side==='south') ? (grid.width||10) : (grid.depth||10));
        var inset=t/2+0.02;
        if(side==='north'){ label.position.set(0, hgt*0.72, -halfD+inset); }
        else if(side==='south'){ label.position.set(0, hgt*0.72, halfD-inset); label.rotation.y=Math.PI; }
        else if(side==='east'){ label.position.set(halfW-inset, hgt*0.72, 0); label.rotation.y=-Math.PI/2; }
        else { label.position.set(-halfW+inset, hgt*0.72, 0); label.rotation.y=Math.PI/2; }
        scene.add(label);
      }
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
      wall(String(wl.side||'').toLowerCase(), wl.desc, wl.openings||[], wl.kind, wl.height_m);
    });

    // BUILDINGS: every building mass in scope — solid volume + roof slab +
    // door/window insets on the facade side. Exterior scenes carry several.
    (env.buildings||[]).forEach(function(bd){
      if(!bd||!bd.pos) return;
      var bw=Number(bd.w)||6, bdp=Number(bd.d)||5, bh=Number(bd.h)||4;
      var be=Number(bd.elev)||0;
      var grp=new THREE.Group();
      grp.position.set(bd.pos.x, be, bd.pos.z);
      if(Number(bd.yaw_deg)) grp.rotation.y=Number(bd.yaw_deg)*Math.PI/180;
      var mass=new THREE.Mesh(new THREE.BoxGeometry(bw, bh, bdp),
        new THREE.MeshStandardMaterial({color:0x3b4456}));
      mass.position.y=bh/2; grp.add(mass);
      var roof=new THREE.Mesh(new THREE.BoxGeometry(bw+0.5, 0.18, bdp+0.5),
        new THREE.MeshStandardMaterial({color:0x232a38}));
      roof.position.y=bh+0.09; grp.add(roof);
      // facade insets (doors floor-level, windows lifted) on the named side
      var fc=String(bd.facade||'south');
      (bd.openings||[]).forEach(function(op){
        var otype=String((op&&op.type)||'').toLowerCase();
        var off=Number(op&&op.offset)||0;
        var isWin=(otype==='window');
        var ow=isWin?0.8:1.0, oh=isWin?0.9:2.0, oy=isWin?bh*0.55:1.0;
        var m=new THREE.Mesh(new THREE.BoxGeometry(
            (fc==='east'||fc==='west')?0.12:ow, oh,
            (fc==='east'||fc==='west')?ow:0.12),
          new THREE.MeshStandardMaterial({color:0x11161f}));
        if(fc==='north') m.position.set(off*bw/2, oy, -bdp/2-0.02);
        else if(fc==='south') m.position.set(off*bw/2, oy, bdp/2+0.02);
        else if(fc==='east') m.position.set(bw/2+0.02, oy, off*bdp/2);
        else m.position.set(-bw/2-0.02, oy, off*bdp/2);
        grp.add(m);
      });
      scene.add(grp);
      if(LABELS && bd.label){
        var bl=makeLabelSprite(bd.label); bl.position.set(bd.pos.x, be+bh+0.7, bd.pos.z); scene.add(bl);
      }
    });

    // STAIRS: straight or curved step runs connecting levels — width, rise,
    // and arc bulge authored; each tread is a real box so the run reads from
    // any camera and casts can be staged on landings.
    (env.stairs||[]).forEach(function(st){
      if(!st||!st.p1||!st.p2) return;
      var rise=Number(st.rise)||3.0;
      var base=Number(st.elev)||0;
      var wdt=Number(st.width)||1.2;
      var n=Math.max(3, Math.min(40, Math.round(Math.abs(rise)/0.17)));
      var dx=st.p2.x-st.p1.x, dz=st.p2.z-st.p1.z;
      var L=Math.hypot(dx,dz); if(L<0.1) return;
      var bulge=(Number(st.curve_deg)||0)*Math.PI/180;
      // perpendicular for the arc bow
      var px=-dz/L, pz=dx/L;
      var sag=(Math.abs(bulge)>1e-3)? Math.tan(bulge/4)*L/2 : 0;
      var mat=new THREE.MeshStandardMaterial({color:0x5b6678});
      var tread=L/n*1.25;
      for(var i=0;i<n;i++){
        var t=(i+0.5)/n;
        // quadratic bezier through bowed midpoint
        var mx=(st.p1.x+st.p2.x)/2+px*sag, mz=(st.p1.z+st.p2.z)/2+pz*sag;
        var qx=(1-t)*(1-t)*st.p1.x+2*(1-t)*t*mx+t*t*st.p2.x;
        var qz=(1-t)*(1-t)*st.p1.z+2*(1-t)*t*mz+t*t*st.p2.z;
        // local tangent for step orientation
        var tx=2*(1-t)*(mx-st.p1.x)+2*t*(st.p2.x-mx);
        var tz=2*(1-t)*(mz-st.p1.z)+2*t*(st.p2.z-mz);
        var step=new THREE.Mesh(new THREE.BoxGeometry(tread, 0.12, wdt),
          mat);
        step.position.set(qx, base+t*rise, qz);
        step.rotation.y=-Math.atan2(tz,tx);
        scene.add(step);
      }
    });

    // BARRIERS: railings/fences/blockades/parapets/hedges/beams as line
    // elements from p1 to p2 at tiered heights (beams ride mount_y overhead).
    var BARRIER_TINT={railing:0x8a6d3b, fence:0x6b7280, blockade:0x7f1d1d,
                      parapet:0x52606f, hedge:0x14532d, beam:0x92702e};
    (env.barriers||[]).forEach(function(b){
      if(!b||!b.p1||!b.p2) return;
      var dx=b.p2.x-b.p1.x, dz=b.p2.z-b.p1.z;
      var L=Math.hypot(dx,dz); if(L<0.05) return;
      var h=Number(b.height)||1.1;
      var base=(Number(b.elev)||0)+(Number(b.mount_y)||0);
      var mesh=new THREE.Mesh(new THREE.BoxGeometry(L, h, 0.08),
        new THREE.MeshStandardMaterial({color:BARRIER_TINT[String(b.kind)]||0x8a6d3b}));
      mesh.position.set((b.p1.x+b.p2.x)/2, base+h/2, (b.p1.z+b.p2.z)/2);
      mesh.rotation.y=-Math.atan2(dz,dx);
      scene.add(mesh);
    });

    // PATHS: roads/streets/trails/corridors as flat paving strips.
    var PATH_TINT={road:0x3f3f46, street:0x52525b, trail:0x57534e,
                   corridor:0x44403c, bridge:0x6b5d4f};
    (env.paths||[]).forEach(function(p){
      var pts=p.points||[]; var wdt=Number(p.width)||2.0;
      var pe=(Number(p.elev)||0)+0.02;
      for(var i=0;i+1<pts.length;i++){
        var dx=pts[i+1].x-pts[i].x, dz=pts[i+1].z-pts[i].z;
        var L=Math.hypot(dx,dz); if(L<0.05) continue;
        var seg=new THREE.Mesh(new THREE.BoxGeometry(L+wdt*0.4, 0.04, wdt),
          new THREE.MeshStandardMaterial({color:PATH_TINT[String(p.kind)]||0x52525b}));
        seg.position.set((pts[i].x+pts[i+1].x)/2, pe, (pts[i].z+pts[i+1].z)/2);
        seg.rotation.y=-Math.atan2(dz,dx);
        scene.add(seg);
      }
    });

    // FLOOR PATCHES: distinct ground regions (raised platforms, stone aprons).
    (env.floor_patches||[]).forEach(function(fp){
      if(!fp||!fp.pos) return;
      var ph=Math.max(0.04, Number(fp.height)||0);
      var mesh=new THREE.Mesh(new THREE.BoxGeometry(Number(fp.w)||2, ph, Number(fp.d)||2),
        new THREE.MeshStandardMaterial({color:0x2a3850}));
      mesh.position.set(fp.pos.x, (Number(fp.elev)||0)+ph/2, fp.pos.z);
      scene.add(mesh);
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
    if(LABELS){
      scene.add(floorLetter('N', 0, -halfD+0.9));
      scene.add(floorLetter('S', 0, halfD-0.9));
      scene.add(floorLetter('E', halfW-0.9, 0));
      scene.add(floorLetter('W', -halfW+0.9, 0));
    }

    // Structures — each rendered as its logical shape (box/low_box/cylinder/
    // pillar/sphere/cone), colored from the identity registry when stamped.
    // Every structure also gets a billboard name label (s.label, fallback s.id)
    // floating just above its height, so the 3D capture labels EVERY item like
    // the top-down SVG does (additive; makeLabelSprite is hoisted below).
    (env.structures||[]).forEach(function(s){
      if(!s.pos) return;
      var sw=((s.size&&s.size.w)||1.4), sd=((s.size&&s.size.d)||1.0), sh=(s.height||0.5);
      var sElev=(Number(s.elev)||0)+(Number(s.mount_y)||0); // zone level + wall-mount lift
      var mesh=new THREE.Mesh(shapeGeom(THREE, s.shape, sw, sh, sd),
        new THREE.MeshStandardMaterial({color: hexToInt(s.color, 0x3a4d6e)}));
      mesh.position.set(s.pos.x, sElev+shapeYOffset(s.shape, sh, sw, sd), s.pos.z);
      if(Number(s.yaw_deg)) mesh.rotation.y=Number(s.yaw_deg)*Math.PI/180;
      scene.add(mesh);
      var sLabel=(s.label!=null && String(s.label)) ? String(s.label) : s.id;
      if(LABELS && sLabel){
        var sLab=makeLabelSprite(sLabel);
        // place just above the structure's full height (top of mesh + margin).
        sLab.position.set(s.pos.x, (Number(s.elev)||0)+Math.max(sh, 0.3)+0.45, s.pos.z); scene.add(sLab);
      }
    });

    // CHIRALITY COLOR CODE (universal across every figure): LEFT-side limbs
    // tint toward cyan, RIGHT-side limbs toward orange — so "left arm raised"
    // is unambiguous from any camera angle. Explained by the corner rubric.
    var LEFT_TINT=0x35d0ff, RIGHT_TINT=0xff9335;
    function mixColor(base, tint, t){
      var br=(base>>16)&255, bg=(base>>8)&255, bb=base&255;
      var tr=(tint>>16)&255, tg=(tint>>8)&255, tb=tint&255;
      return (Math.round(br+(tr-br)*t)<<16)|(Math.round(bg+(tg-bg)*t)<<8)|Math.round(bb+(tb-bb)*t);
    }
    // Hex string ("#3b82f6") -> 0xRRGGBB int. Fail-safe: bad/absent -> default.
    function hexToInt(hex, fallback){
      if(typeof hex!=='string') return fallback;
      var m=/^#?([0-9a-fA-F]{6})$/.exec(hex.trim());
      return m ? parseInt(m[1],16) : fallback;
    }
    // NEON cast colors: push the subject's body color to high saturation + a
    // bright lightness band so each figure reads as a vivid, distinct hue (the
    // registry hues were muted and muddy under scene lighting). Props keep their
    // literal color so they don't compete with the cast.
    function neonize(cInt){
      var r=((cInt>>16)&255)/255, g=((cInt>>8)&255)/255, b=(cInt&255)/255;
      var mx=Math.max(r,g,b), mn=Math.min(r,g,b), d=mx-mn, L=(mx+mn)/2, h=0, s=0;
      if(d>1e-6){
        s = L>0.5 ? d/(2-mx-mn) : d/(mx+mn);
        if(mx===r) h=((g-b)/d)%6; else if(mx===g) h=(b-r)/d+2; else h=(r-g)/d+4;
        h/=6; if(h<0) h+=1;
      }
      s = Math.min(1, s*1.4 + 0.5);                 // crank saturation -> neon
      L = Math.min(0.64, Math.max(0.52, L*0.55 + 0.36)); // bright, even band
      function hue(p,q,t){ if(t<0)t+=1; if(t>1)t-=1;
        if(t<1/6)return p+(q-p)*6*t; if(t<1/2)return q;
        if(t<2/3)return p+(q-p)*(2/3-t)*6; return p; }
      var q = L<0.5 ? L*(1+s) : L+s-L*s, p=2*L-q;
      return (Math.round(hue(p,q,h+1/3)*255)<<16)
           | (Math.round(hue(p,q,h)*255)<<8)
           |  Math.round(hue(p,q,h-1/3)*255);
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
        case 'tall_box':return new THREE.BoxGeometry(w, Math.max(h, 1.5), d);
        case 'slab':    return new THREE.BoxGeometry(w, Math.max(0.08, h*0.15), d);
        case 'wedge':   { var g=new THREE.CylinderGeometry(Math.min(w,d)/2, Math.min(w,d)/2, h, 3); return g; }
        case 'arch':    return new THREE.TorusGeometry(Math.min(w,d)/2, Math.min(w,d)/8, 8, 12, Math.PI);
        default:        return new THREE.BoxGeometry(w, h, d);
      }
    }
    function shapeYOffset(shape, h, w, d){
      var s=String(shape||'box').toLowerCase();
      if(s==='sphere') return Math.min(w,d)/2;
      if(s==='low_box') return Math.max(0.1, h*0.28)/2;
      if(s==='slab') return Math.max(0.08, h*0.15)/2;
      if(s==='tall_box') return Math.max(h, 1.5)/2;
      if(s==='arch') return Math.min(w,d)/2;
      return h/2;
    }
    // Billboard name label: a canvas-textured sprite that always faces camera.
    // depthTest ON + compact scale: the previous depthTest:false giants drew
    // OVER the geometry — close-camera captures became unreadable label walls.
    // Label sprite: hi-DPI canvas with the text AUTO-FITTED to the box (long ids
    // shrink to fit instead of overflowing/overlapping), dark outline for
    // legibility on any background. The sprite's WORLD height is small (~0.17m)
    // so perspective keeps far/back labels proportionally smaller; depthScale
    // lets the caller bump distant labels back up to a readable floor (min ~6pt).
    // opts: {height, depthScale, fill, depthTest}. Bare call keeps old callers working.
    function makeLabelSprite(text, opts){
      opts=opts||{};
      var s=String(text==null?'':text);
      var CW=512, CH=128, pad=18;
      var c=document.createElement('canvas'); c.width=CW; c.height=CH;
      var ctx=c.getContext('2d');
      ctx.textAlign='center'; ctx.textBaseline='middle';
      var fs=76;  // fit the longest id within the box; floor keeps it readable
      do { ctx.font='bold '+fs+'px sans-serif'; if(ctx.measureText(s).width<=CW-pad*2) break; fs-=3; } while(fs>24);
      ctx.lineWidth=Math.max(4, fs*0.16); ctx.lineJoin='round';
      ctx.strokeStyle='#0e1116'; ctx.strokeText(s, CW/2, CH/2);
      ctx.fillStyle=(opts.fill||'#ffffff'); ctx.fillText(s, CW/2, CH/2);
      var tex=new THREE.CanvasTexture(c); tex.minFilter=THREE.LinearFilter; tex.needsUpdate=true;
      var spr=new THREE.Sprite(new THREE.SpriteMaterial({map:tex, transparent:true, depthTest:(opts.depthTest!==false)}));
      var h=((typeof opts.height==='number')?opts.height:0.17)*((typeof opts.depthScale==='number')?opts.depthScale:1);
      spr.scale.set(h*(CW/CH), h, 1); return spr;
    }
    // Torso identity plate: the figure's NAME (fitted) + its facing word painted
    // flat onto the chest block. The FRONT plate (chest +z) reads "<name> /
    // front facing"; the BACK plate (chest -z, flipped) reads "<name> / back
    // facing". Unlike a billboard, these are fixed to the body, so identity AND
    // orientation read directly off the torso from whatever side the camera sees.
    function makeTorsoLabel(name, facingWord){
      var CW=384, CH=192;
      var c=document.createElement('canvas'); c.width=CW; c.height=CH;
      var x=c.getContext('2d'); x.textAlign='center'; x.textBaseline='middle';
      // TRANSPARENT — the text is painted directly ONTO the chest mesh (no floating
      // panel): dark glyphs with a light outline so they read on any body colour.
      x.clearRect(0,0,CW,CH);
      var nm=String(name||'');
      if(nm){
        x.font='bold 28px sans-serif'; x.lineWidth=6; x.lineJoin='round';
        x.strokeStyle='rgba(244,248,253,0.92)'; x.strokeText(nm, CW/2, CH*0.26);
        x.fillStyle='#0b1019'; x.fillText(nm, CW/2, CH*0.26);
      }
      var fy=nm?CH*0.64:CH*0.5;
      var fs=92; do{ x.font='900 '+fs+'px sans-serif'; if(x.measureText(String(facingWord)).width<=CW-34) break; fs-=2; }while(fs>30);
      x.lineWidth=Math.max(8,fs*0.2); x.lineJoin='round';
      x.strokeStyle='rgba(244,248,253,0.94)'; x.strokeText(String(facingWord), CW/2, fy);
      x.fillStyle='#0a0f18'; x.fillText(String(facingWord), CW/2, fy);
      var tex=new THREE.CanvasTexture(c); tex.minFilter=THREE.LinearFilter; tex.needsUpdate=true;
      // depthTest ON: the label belongs to the body — FRONT shows only from the
      // front, BACK only from behind (each occluded by the chest otherwise), so it
      // reads as PAINTED ON the mesh, not a floating HUD tag.
      var mat=new THREE.MeshBasicMaterial({map:tex, transparent:true, depthTest:true});
      return new THREE.Mesh(new THREE.PlaneGeometry(0.28, 0.14), mat);
    }
    // Entities as capsule-ish markers (cylinder + facing cone). Honor the
    // registry color (e.color hex) when stamped, else the kind default, and add
    // a billboard name label (e.label, fallback e.id) above each capsule.
    // Assign each CAST a UNIQUE bright color (so they're visually distinguishable)
    // when the pipeline didn't stamp one — deterministic by sorted cast id, so the
    // mannequin (below) and the legend agree and the choice is stable per frame.
    (function(){
      var BRIGHT=['#ff4d4d','#3f9bff','#3ad06a','#ffd23f','#c77dff','#2fe0d0','#ff8c42','#ff5db1','#a6e22e','#7c8cff','#ff6f61','#19c3a6'];
      var used={};
      var cast=(solve.entities||[]).filter(function(e){return e && e.kind!=='prop';})
        .sort(function(a,b){return String(a.id||'').localeCompare(String(b.id||''));});
      cast.forEach(function(e){
        if(typeof e.color==='string' && e.color){ return; }
        // STABLE base hue from the id hash (same cast keeps its colour across the
        // whole film), then linear-probe to the next free slot so two cast in the
        // SAME frame never collide.
        var id=String(e.id||''), h=0; for(var k=0;k<id.length;k++){ h=(h*31+id.charCodeAt(k))>>>0; }
        var idx=h%BRIGHT.length, t=0;
        while(used[idx] && t<BRIGHT.length){ idx=(idx+1)%BRIGHT.length; t++; }
        used[idx]=true; e.color=BRIGHT[idx];
      });
    })();
    (solve.entities||[]).forEach(function(e){
      if(!e.world_pos || e.off_screen===undefined) {}
      var p=e.world_pos||{x:0,z:0};
      var color = (e.kind==='prop')
        ? hexToInt(e.color, 0x5fbf8f)
        : neonize(hexToInt(e.color, 0xe0654f));
      var labelText=(e.label!=null && String(e.label)) ? String(e.label) : e.id;
      if(e.kind==='prop'){
        // Props render as their logical solid (a Go board is a low flat box),
        // sized by e.size {w,h,d}, NOT a person capsule. Default shape low_box.
        var pw=(e.size&&e.size.w)||0.9, ph=(e.size&&(e.size.h||e.size.height))||0.5, pd=(e.size&&e.size.d)||0.9;
        var sh=e.shape||'low_box';
        var m=new THREE.Mesh(shapeGeom(THREE, sh, pw, ph, pd),
          new THREE.MeshStandardMaterial({color:color}));
        // Props honor base_y (surface top / zone elevation) exactly like cast —
        // a pot in the lane 7m below must not float at stage level.
        var pBaseY=(typeof e.base_y==='number'&&isFinite(e.base_y))?e.base_y:0;
        m.position.set(p.x, pBaseY+shapeYOffset(sh, ph, pw, pd), p.z); scene.add(m);
        if(LABELS && labelText){ var sp=makeLabelSprite(labelText); sp.position.set(p.x, pBaseY+ph+0.5, p.z); scene.add(sp); }
      } else {
        // Cast = ARTICULATED BLOCK MANNEQUIN (drawing-figure approach): pelvis,
        // torso, oval head with a bright FACE side, biceps, forearms, triangle
        // hands, thighs, calves, feet — posed by the step2-solved POSTURE via
        // the preset table, refined by optional authored e.pose overrides
        // ({left_arm, right_arm, torso_lean_deg, head_yaw_deg}). The figure
        // yaws to world_facing and stands on base_y (surface top / elevation).
        // Fail-safe: any missing field -> the standing preset. Never throws.
        var posture=(typeof e.posture==='string' && e.posture) ? e.posture.toLowerCase() : 'standing';
        var surface=(typeof e.surface==='string' && e.surface) ? e.surface.toLowerCase() : 'floor';
        var baseY=(typeof e.base_y==='number' && isFinite(e.base_y)) ? e.base_y : 0;
        var isWall=/^(north|south|east|west)(_wall)?$/.test(surface) || /_wall$/.test(surface);
        var wf=e.world_facing;
        var yaw=(wf && (Math.abs(wf.x)>1e-6||Math.abs(wf.z)>1e-6)) ? Math.atan2(wf.x, wf.z) : 0;
        // contact shadow: a soft dark disc under the figure grounds it on
        // its support plane (weight reads even in sparse lane/zone shots).
        if(!isWall){
          var shadow=new THREE.Mesh(new THREE.CircleGeometry(0.42,20),
            new THREE.MeshBasicMaterial({color:0x05070a, transparent:true, opacity:0.55}));
          shadow.rotation.x=-Math.PI/2; shadow.position.set(p.x, baseY+0.012, p.z);
          scene.add(shadow);
        }
        var fig=buildMannequin(color, posture, e.pose||{}, isWall, LABELS?labelText:'');
        fig.group.position.set(p.x, baseY + (fig.flat? 0.18 : isWall? 0.3 : 0), p.z);
        fig.group.rotation.y=yaw;
        scene.add(fig.group);
        // Identity label: a compact over-head BILLBOARD (always camera-facing, so
        // it stays legible at any framing distance/angle) — the torso front/back
        // facing plates (inside buildMannequin) carry orientation up close, but
        // the billboard guarantees the NAME is always readable. Depth-scaled so a
        // far figure's label stays above a ~6pt floor without ballooning up close.
        if(LABELS && labelText){
          var _cp=(solve.camera&&solve.camera.pos)||{x:0,z:0};
          var _dd=Math.hypot(p.x-_cp.x, p.z-_cp.z);
          var _ds=Math.max(0.9, Math.min(2.2, _dd/3.2));
          var _ohl=makeLabelSprite(labelText, {height:0.22, depthScale:_ds});
          // ALWAYS-ON-TOP + dropped to head level (not above the head) so the
          // name can't clip out the top of a tight waist-up / full-body frame.
          if(_ohl.material){ _ohl.material.depthTest=false; _ohl.material.depthWrite=false; }
          _ohl.renderOrder=14;
          _ohl.position.set(p.x, baseY+Math.max(0.95, fig.labelY-0.22), p.z); scene.add(_ohl);
        }
        // FLOOR ARROW along the facing line (kept from the capsule era — the
        // strongest single orientation cue at any distance).
        if(yaw!==0 || (wf&&(Math.abs(wf.x)>1e-6||Math.abs(wf.z)>1e-6))){
          var fgroup=new THREE.Group();
          fgroup.position.set(p.x, baseY, p.z); fgroup.rotation.y=yaw;
          var shaft=new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.02, 0.55),
            new THREE.MeshBasicMaterial({color:0xffffff}));
          shaft.position.set(0, 0.02, 0.45);
          fgroup.add(shaft);
          var ahead=new THREE.Mesh(new THREE.ConeGeometry(0.14, 0.28, 4),
            new THREE.MeshBasicMaterial({color:0xffffff}));
          ahead.rotation.x=Math.PI/2; ahead.position.set(0, 0.02, 0.85);
          fgroup.add(ahead);
          // VIEW / GAZE CONE: a translucent floor wedge fanning out along the
          // facing — the clearest single "which way is this body pointed" cue,
          // and the model reads it as a sightline into the scene.
          var _coneS=new THREE.Shape();
          _coneS.moveTo(0,0); _coneS.lineTo(-0.62,1.7); _coneS.lineTo(0.62,1.7); _coneS.lineTo(0,0);
          var _cone=new THREE.Mesh(new THREE.ShapeGeometry(_coneS),
            new THREE.MeshBasicMaterial({color:0xffd23f, transparent:true, opacity:0.34, side:THREE.DoubleSide, depthWrite:false}));
          _cone.rotation.x=Math.PI/2; _cone.position.y=0.02; fgroup.add(_cone);
          scene.add(fgroup);
          // FRONT-LIT SHADING: a short-range warm light placed in FRONT of the
          // body so its facing side reads brighter than its back — orientation
          // survives as a value gradient even after the FRONT/BACK text is stripped.
          var _flit=new THREE.PointLight(0xfff1d0, 1.9, 2.9, 1.8);
          _flit.position.set(p.x + Math.sin(yaw)*0.7, baseY+1.15, p.z + Math.cos(yaw)*0.7);
          scene.add(_flit);
        }
      }
    });

    // ── Articulated block-figure builder ────────────────────────────────────
    // Proportions for a ~1.7m figure (meters). Joint pivots are THREE.Groups;
    // each mesh hangs off its pivot by half its length, so preset angles read
    // like stick-figure joint rotations. Sign convention: rotation.x positive
    // tips the segment's TOP toward local +Z (the facing direction); limbs
    // hanging down swing FORWARD with negative rotation.x.
    function buildMannequin(color, posture, poseOverride, isWall, labelText){
      var RAD=Math.PI/180;
      // Tables live INSIDE the (hoisted) function so the entity loop above can
      // call it before this point in the script has executed.
      // Arm vocabulary: shoulder forward-swing (fwd), outward abduction (abd),
      // elbow bend — degrees. Negative abd pulls the hand across the body
      // midline (chest/face/clasp gestures).
      var ARM_POSES={
        down:             {fwd:5,   abd:4,  elbow:8},
        raised:           {fwd:170, abd:10, elbow:5},
        extended_forward: {fwd:85,  abd:5,  elbow:5},
        bent_holding:     {fwd:35,  abd:6,  elbow:75},
        on_hip:           {fwd:10,  abd:40, elbow:80},
        crossed:          {fwd:40,  abd:-12, elbow:95},
        swing_back:       {fwd:-20, abd:5,  elbow:15},
        pointing:         {fwd:95,  abd:8,  elbow:2},
        reaching_up:      {fwd:140, abd:15, elbow:10},
        reaching_down:    {fwd:40,  abd:8,  elbow:5},
        out_to_side:      {fwd:10,  abd:85, elbow:5},
        behind_back:      {fwd:-30, abd:8,  elbow:45},
        hand_on_chest:    {fwd:55,  abd:-10, elbow:115},
        hand_to_face:     {fwd:80,  abd:-5, elbow:135},
        covering_face:    {fwd:100, abd:-8, elbow:130},
        waving:           {fwd:150, abd:25, elbow:35},
        carrying_low:     {fwd:25,  abd:4,  elbow:55},
        offering:         {fwd:70,  abd:5,  elbow:25},
        clasped_front:    {fwd:35,  abd:-14, elbow:85},
        saluting:         {fwd:120, abd:30, elbow:120},
        shielding:        {fwd:110, abd:0,  elbow:90},
      };
      // hip: pelvis-pivot height above base; lean: torso forward; thighL/R +
      // kneeL/R in degrees (positive thigh = forward swing); arms by vocab name.
      var POSE_PRESETS={
        standing:  {hip:0.85, lean:0,  thighL:0,  thighR:0,   kneeL:0,   kneeR:0,   armL:'down',            armR:'down',           weight:'both'},
        walking:   {hip:0.83, lean:5,  thighL:25, thighR:-15, kneeL:20,  kneeR:40,  armL:'swing_back',      armR:'bent_holding',   weight:'left'},
        running:   {hip:0.78, lean:18, thighL:45, thighR:-25, kneeL:40,  kneeR:85,  armL:'bent_holding',    armR:'swing_back',     weight:'left'},
        leaning:   {hip:0.84, lean:22, thighL:5,  thighR:5,   kneeL:5,   kneeR:5,   armL:'extended_forward', armR:'down',          weight:'right'},
        hunched:   {hip:0.80, lean:35, thighL:10, thighR:10,  kneeL:15,  kneeR:15,  armL:'down',            armR:'down'},
        striking:  {hip:0.80, lean:12, thighL:35, thighR:-20, kneeL:25,  kneeR:10,  armL:'bent_holding',    armR:'extended_forward', weight:'right'},
        lunging:   {hip:0.72, lean:25, thighL:55, thighR:-30, kneeL:50,  kneeR:15,  armL:'extended_forward', armR:'swing_back',    weight:'left'},
        sitting:   {hip:0.06, lean:2,  thighL:85, thighR:85,  kneeL:80,  kneeR:80,  armL:'bent_holding',    armR:'bent_holding'},
        kneeling:  {hip:0.45, lean:5,  thighL:5,  thighR:5,   kneeL:115, kneeR:115, armL:'down',            armR:'down'},
        crouching: {hip:0.42, lean:28, thighL:95, thighR:95,  kneeL:120, kneeR:120, armL:'bent_holding',    armR:'bent_holding'},
        lying:     {hip:0.85, lean:0,  thighL:0,  thighR:0,   kneeL:0,   kneeR:0,   armL:'down',            armR:'down', flat:true},
        falling:   {hip:0.85, lean:0,  thighL:25, thighR:-15, kneeL:30,  kneeR:20,  armL:'raised',          armR:'raised', flat:true},
      };
      // Leg vocabulary: thigh forward-swing (fwd), knee bend, outward
      // abduction (abd, negative = crossed toward midline), heel raise (ankle
      // pitch) — degrees.
      var LEG_POSES={
        straight:     {fwd:0,  knee:0,   abd:0,   heel:0},
        forward_step: {fwd:25, knee:12,  abd:0,   heel:0},
        back_step:    {fwd:-18,knee:22,  abd:0,   heel:25},
        wide:         {fwd:4,  knee:6,   abd:16,  heel:0},
        raised_knee:  {fwd:80, knee:95,  abd:4,   heel:0},
        kick_forward: {fwd:55, knee:8,   abd:0,   heel:0},
        kneel_down:   {fwd:5,  knee:115, abd:0,   heel:0},
        crossed:      {fwd:10, knee:14,  abd:-13, heel:10},
        heel_raised:  {fwd:8,  knee:20,  abd:0,   heel:30},
        bent_relaxed: {fwd:6,  knee:18,  abd:2,   heel:12},
      };
      var preset=POSE_PRESETS[posture]||POSE_PRESETS.standing;
      var lean=(poseOverride.torso_lean_deg!=null && isFinite(Number(poseOverride.torso_lean_deg)))
        ? Number(poseOverride.torso_lean_deg) : preset.lean;
      var headYaw=(poseOverride.head_yaw_deg!=null && isFinite(Number(poseOverride.head_yaw_deg)))
        ? Number(poseOverride.head_yaw_deg) : 0;
      var headPitch=(poseOverride.head_pitch_deg!=null && isFinite(Number(poseOverride.head_pitch_deg)))
        ? Number(poseOverride.head_pitch_deg) : 0;
      var armLName=String(poseOverride.left_arm||preset.armL||'down').toLowerCase();
      var armRName=String(poseOverride.right_arm||preset.armR||'down').toLowerCase();
      var armL=ARM_POSES[armLName]||ARM_POSES.down;
      var armR=ARM_POSES[armRName]||ARM_POSES.down;
      // Per-leg authored poses (override the preset's numeric thigh/knee).
      var legLName=String(poseOverride.left_leg||'').toLowerCase();
      var legRName=String(poseOverride.right_leg||'').toLowerCase();
      var legL=LEG_POSES[legLName]||{fwd:preset.thighL, knee:preset.kneeL, abd:0, heel:0};
      var legR=LEG_POSES[legRName]||{fwd:preset.thighR, knee:preset.kneeR, abd:0, heel:0};

      // ── WEIGHT / STANCE (contrapposto physics) ──────────────────────────
      // weight_on: 'left'|'right' shifts the hips over the supporting leg,
      // tilts the pelvis (support hip rises), counter-tilts the shoulders and
      // head, angles the support leg under the center of mass, and relaxes
      // the free leg — the body reads as CARRYING WEIGHT, not floating.
      var weight=String(poseOverride.weight_on||preset.weight||'both').toLowerCase();
      var GROUNDED=!preset.flat && !isWall && preset.hip>0.3;
      var wSide=(weight==='left')?-1:(weight==='right')?1:0;
      var hipShiftX=0, pelvisRoll=0, torsoRoll=0, headRoll=0;
      var supportTiltL=0, supportTiltR=0;
      if(wSide!==0 && GROUNDED){
        hipShiftX=wSide*0.05;
        pelvisRoll=-wSide*6;   // support-side hip rises
        torsoRoll=wSide*4.5;   // shoulders counter
        headRoll=-wSide*2;     // head re-levels
        if(wSide===-1){
          supportTiltL=5;      // support leg angles in under the body
          if(!legRName && legR.fwd===0 && legR.knee===0) legR=LEG_POSES.bent_relaxed;
        } else {
          supportTiltR=-5;
          if(!legLName && legL.fwd===0 && legL.knee===0) legL=LEG_POSES.bent_relaxed;
        }
      }

      // Matte-plastic crash-dummy materials: smooth standard shading with a faint
      // sheen so the rounded forms catch light; JOINTS render a darker shade so the
      // articulation points read as distinct ball-joints (the crash-dummy look).
      var mat=new THREE.MeshStandardMaterial({color:color, roughness:0.58, metalness:0.06});
      var jointMat=new THREE.MeshStandardMaterial({color:mixColor(color, 0x0a0d12, 0.45), roughness:0.42, metalness:0.12});
      // chirality tints: LEFT limbs cyan-shifted, RIGHT limbs orange-shifted
      var matL=new THREE.MeshStandardMaterial({color:mixColor(color, LEFT_TINT, 0.55), roughness:0.58, metalness:0.06});
      var matR=new THREE.MeshStandardMaterial({color:mixColor(color, RIGHT_TINT, 0.55), roughness:0.58, metalness:0.06});
      var group=new THREE.Group();

      var hipG=new THREE.Group();
      hipG.position.set(hipShiftX, preset.hip, 0);
      hipG.rotation.z=pelvisRoll*RAD;
      group.add(hipG);
      // rounded ellipsoid pelvis (scaled sphere) — smooth crash-dummy hips.
      var pelvis=new THREE.Mesh(new THREE.SphereGeometry(0.16,18,14), mat);
      pelvis.scale.set(0.98,0.6,0.66); pelvis.position.set(0,0.09,0); hipG.add(pelvis);
      // torso: abdomen wedge + chest box with a visible segmentation gap,
      // pivot at the pelvis top so lean + counter-roll articulate the waist.
      var torsoG=new THREE.Group(); torsoG.position.set(0,0.18,0);
      torsoG.rotation.x=lean*RAD;
      torsoG.rotation.z=torsoRoll*RAD;
      hipG.add(torsoG);
      // rounded ellipsoid abdomen + barrel chest (scaled spheres) — the smooth
      // ribcage/waist taper of an artist mannequin, not stacked boxes.
      var abdomen=new THREE.Mesh(new THREE.SphereGeometry(0.13,18,14), mat);
      abdomen.scale.set(0.96,0.5,0.74); abdomen.position.set(0,0.07,0); torsoG.add(abdomen);
      var chest=new THREE.Mesh(new THREE.SphereGeometry(0.19,20,16), mat);
      chest.scale.set(0.98,0.92,0.62); chest.position.set(0,0.25,0); torsoG.add(chest);
      // Orientation plates ON the chest, ALWAYS rendered (not gated by labels) so
      // the text-free previs that nano-banana edits still states each body's facing:
      // FRONT (+z) reads "FRONT", BACK (-z, flipped) reads "BACK"; the name rides
      // small above the word only on the labelled observability render.
      var frontPlate=makeTorsoLabel(labelText, 'FRONT');
      frontPlate.position.set(0,0.25,0.121); torsoG.add(frontPlate);
      var backPlate=makeTorsoLabel(labelText, 'BACK');
      backPlate.position.set(0,0.25,-0.121); backPlate.rotation.y=Math.PI; torsoG.add(backPlate);
      // shoulder joint spheres (the drawing-figure ball joints)
      [-1,1].forEach(function(s){
        var ball=new THREE.Mesh(new THREE.SphereGeometry(0.06,12,10), jointMat);
        ball.position.set(s*0.21,0.38,0); torsoG.add(ball);
      });
      // head: BOX (reference style) with bright FACE disc + nose on the facing side
      var headG=new THREE.Group(); headG.position.set(0,0.46,0);
      headG.rotation.y=headYaw*RAD;
      headG.rotation.z=headRoll*RAD;
      headG.rotation.x=-headPitch*RAD; // + = looking UP (matches the LLM's natural pitch prior)
      torsoG.add(headG);
      var neck=new THREE.Mesh(new THREE.CylinderGeometry(0.045,0.05,0.08,8), mat);
      neck.position.set(0,0.03,0); headG.add(neck);
      // rounded ovoid head (scaled sphere) — a smooth skull, slightly elongated
      // for a more realistic head proportion.
      var head=new THREE.Mesh(new THREE.SphereGeometry(0.115,26,22), mat);
      head.scale.set(0.84,1.06,0.9); head.position.set(0,0.17,0); headG.add(head);
      // ── SCULPTED FACE: eye-socket impressions, a brow ridge, and the artist
      // "T" guideline (vertical centre line + horizontal eye line) — reads as a
      // real head instead of a blank disc, and the T states the facing.
      var faceDark=new THREE.MeshStandardMaterial({color:mixColor(color,0x05070b,0.8), roughness:0.78});
      var faceLine=new THREE.MeshBasicMaterial({color:0x0b111b});
      // brow ridge — a raised body-colour bar just above the eye line
      var brow=new THREE.Mesh(new THREE.BoxGeometry(0.135,0.018,0.03), mat);
      brow.position.set(0,0.226,0.088); headG.add(brow);
      // eye-socket impressions — two recessed dark ellipsoid hollows
      [-1,1].forEach(function(s){
        var sock=new THREE.Mesh(new THREE.SphereGeometry(0.032,16,12), faceDark);
        sock.scale.set(1.15,0.82,0.6); sock.position.set(s*0.046,0.198,0.092); headG.add(sock);
      });
      // The "T" guideline — vertical centre (brow→chin, over the nose) + the
      // horizontal eye line; the artist/mannequin face guide that also reads facing.
      var tVert=new THREE.Mesh(new THREE.BoxGeometry(0.009,0.17,0.01), faceLine);
      tVert.position.set(0,0.16,0.106); headG.add(tVert);
      var tHorz=new THREE.Mesh(new THREE.BoxGeometry(0.135,0.009,0.01), faceLine);
      tHorz.position.set(0,0.206,0.106); headG.add(tHorz);
      // nose ridge — a small body-colour wedge on the centre line (subtle,
      // realistic; facing is carried by the "T" guide + eye sockets, not a beak)
      var nose=new THREE.Mesh(new THREE.ConeGeometry(0.022,0.055,4), mat);
      nose.rotation.x=Math.PI/2; nose.position.set(0,0.165,0.108); headG.add(nose);
      // mouth line — a short horizontal impression below the nose
      var mouth=new THREE.Mesh(new THREE.BoxGeometry(0.05,0.008,0.01), faceLine);
      mouth.position.set(0,0.104,0.103); headG.add(mouth);

      // Limb segments as SMOOTH ROUNDED CAPSULES — rounded ends blend seamlessly
      // into the ball-joints for the higher-fidelity, smooth crash-dummy read
      // (total height stays len, so the joint positions are unchanged).
      function prism(rTop,rBot,len,useMat){
        var r=(rTop+rBot)/2;
        return new THREE.Mesh(new THREE.CapsuleGeometry(r, Math.max(0.02,len-2*r), 8, 20), useMat||mat);
      }
      function arm(sideSign, pose){ // sideSign: -1 left, +1 right
        var sideMat=(sideSign<0)?matL:matR;
        var shoulderG=new THREE.Group();
        shoulderG.position.set(sideSign*0.21, 0.38, 0);
        shoulderG.rotation.x=-pose.fwd*RAD;
        shoulderG.rotation.z=sideSign*pose.abd*RAD;
        var bicep=prism(0.05,0.042,0.28,sideMat);
        bicep.position.set(0,-0.14,0); shoulderG.add(bicep);
        var elbowBall=new THREE.Mesh(new THREE.SphereGeometry(0.045,10,8), jointMat);
        elbowBall.position.set(0,-0.28,0); shoulderG.add(elbowBall);
        var elbowG=new THREE.Group(); elbowG.position.set(0,-0.28,0);
        elbowG.rotation.x=-pose.elbow*RAD; shoulderG.add(elbowG);
        var forearm=prism(0.042,0.034,0.26,sideMat);
        forearm.position.set(0,-0.13,0); elbowG.add(forearm);
        // wrist joint + rounded mitt hand (flattened ellipsoid paddle).
        var wristBall=new THREE.Mesh(new THREE.SphereGeometry(0.032,12,10), jointMat);
        wristBall.position.set(0,-0.26,0); elbowG.add(wristBall);
        var hand=new THREE.Mesh(new THREE.SphereGeometry(0.05,14,12), sideMat);
        hand.scale.set(0.78,1.5,0.5); hand.position.set(0,-0.33,0); elbowG.add(hand);
        return shoulderG;
      }
      torsoG.add(arm(-1, armL));
      torsoG.add(arm(1, armR));

      function leg(sideSign, spec, underTilt){
        var sideMat=(sideSign<0)?matL:matR;
        var thighG=new THREE.Group();
        thighG.position.set(sideSign*0.09, 0, 0);
        thighG.rotation.x=-spec.fwd*RAD;
        thighG.rotation.z=(sideSign*spec.abd+underTilt)*RAD;
        var thigh=prism(0.075,0.058,0.38,sideMat);
        thigh.position.set(0,-0.20,0); thighG.add(thigh);
        var kneeBall=new THREE.Mesh(new THREE.SphereGeometry(0.055,12,10), jointMat);
        kneeBall.position.set(0,-0.40,0); thighG.add(kneeBall);
        var kneeG=new THREE.Group(); kneeG.position.set(0,-0.40,0);
        kneeG.rotation.x=spec.knee*RAD; thighG.add(kneeG);
        var calf=prism(0.052,0.04,0.38,sideMat);
        calf.position.set(0,-0.20,0); kneeG.add(calf);
        // ankle joint + pivot so a raised heel pitches the foot onto its toe
        var ankleBall=new THREE.Mesh(new THREE.SphereGeometry(0.04,12,10), jointMat);
        ankleBall.position.set(0,-0.41,0); kneeG.add(ankleBall);
        var ankleG=new THREE.Group(); ankleG.position.set(0,-0.41,0);
        ankleG.rotation.x=(spec.heel||0)*RAD; kneeG.add(ankleG);
        // rounded foot: a stretched ellipsoid (toe forward) instead of a box.
        var foot=new THREE.Mesh(new THREE.SphereGeometry(0.06,14,10), sideMat);
        foot.scale.set(0.72,0.5,1.85); foot.position.set(0,-0.03,0.06); ankleG.add(foot);
        return thighG;
      }
      hipG.add(leg(-1, legL, supportTiltL));
      hipG.add(leg(1, legR, supportTiltR));

      var labelY, flat=false;
      if(preset.flat && !isWall){
        // lying/falling: the whole figure rotates flat, resting near base_y
        // (the caller adds the 0.18 lift so position.set doesn't erase it).
        group.rotation.x=-Math.PI/2;
        flat=true;
        labelY=0.6;
      } else {
        // label floats above the head: hip + torso pivot + head + margin
        labelY=preset.hip+0.18+0.46*Math.cos(lean*RAD)+0.2;  // sit just above the head, not floating
      }
      return {group:group, labelY:labelY, flat:flat};
    }

    // Camera from the engine-solved POV. eye_y is the engine's vertical truth
    // (elevation + eye height or an explicit height_m rig); the legacy
    // above/low buckets only apply when no explicit height was authored.
    var cam = solve.camera || {pos:{x:0,z:6}, forward:{x:0,z:-1}};
    var camElevR = (cam && typeof cam.elevation_m==='number') ? cam.elevation_m : 0;
    // Prefer the engine's solved eye height (deterministic shot framing or an
    // explicit height_m rig). Only fall back to the legacy above/low/level
    // buckets when the engine did not provide a finite height.
    var solvedEyeY = (cam && typeof cam.eye_y==='number' && isFinite(cam.eye_y)) ? cam.eye_y : null;
    var eyeY;
    if (solvedEyeY!=null){
      eyeY = solvedEyeY;
    } else {
      eyeY = (solve.camera_facing==='above'?6.5 : solve.camera_facing==='low'?0.5 : 1.55) + camElevR;
    }
    var camera = new THREE.PerspectiveCamera(60, ${w}/${h}, 0.1, 100);
    var f = cam.forward||{x:0,z:-1};
    // READABILITY CLAMP: when the solved camera sits closer than ~1.6 units to
    // the nearest on-screen figure, the capsule fills the whole frame and the
    // room (the spatial context this render exists to convey) vanishes. Pull
    // the RENDER camera straight back along -forward to a minimum subject
    // distance — facing and composition are preserved, the room stays visible.
    // An OTS shot INTENDS a tight foreground shoulder — keep it close.
    var camX=cam.pos.x, camZ=cam.pos.z, MIN_SUBJ=cam.ots?0.7:3.0;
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
    // lane/upper rigs + SELECTED/AUTO rig positions live OUTSIDE the shell
    var crossLevel=Math.abs(camElevR)>1.5 || cam.rig===true;
    if(!crossLevel){
      if(camX> margX) camX= margX; if(camX<-margX) camX=-margX;
      if(camZ> margZ) camZ= margZ; if(camZ<-margZ) camZ=-margZ;
    }
    // WALL-GRAZE GUARD (anti-break): a camera standing close to a wall and
    // FACING it fills the frame with that wall regardless of clamping. Cast
    // the forward ray to the wall planes; when the wall ahead is closer than
    // ~1.4m, back the camera away along -forward as far as the shell allows.
    function wallAhead(px,pz,fx,fz){
      var t=Infinity;
      if(fx> 1e-6) t=Math.min(t,( halfW-px)/fx);
      if(fx<-1e-6) t=Math.min(t,(-halfW-px)/fx);
      if(fz> 1e-6) t=Math.min(t,( halfD-pz)/fz);
      if(fz<-1e-6) t=Math.min(t,(-halfD-pz)/fz);
      return t;
    }
    var MIN_WALL=1.4;
    var ahead=wallAhead(camX,camZ,f.x,f.z);
    if(!crossLevel && isFinite(ahead) && ahead<MIN_WALL){
      var need=MIN_WALL-ahead;
      // available retreat before the OPPOSITE shell boundary
      var room=wallAhead(camX,camZ,-f.x,-f.z)-0.5;
      var back2=Math.max(0, Math.min(need, room));
      camX-=f.x*back2; camZ-=f.z*back2;
      if(camX> margX) camX= margX; if(camX<-margX) camX=-margX;
      if(camZ> margZ) camZ= margZ; if(camZ<-margZ) camZ=-margZ;
    }
    camera.position.set(camX, eyeY, camZ);
    // TARGET LOCK: aim at the engine's exact aim point (and its height) when
    // present — a camera above/below its subject tilts to it instead of
    // staring level into space. Legacy forward-ray look otherwise.
    if (cam.aim && typeof cam.aim.x==='number' && typeof cam.aim.z==='number'){
      var aimY = (typeof cam.aim_y==='number') ? cam.aim_y : 1.4;
      camera.lookAt(cam.aim.x, aimY, cam.aim.z);
    } else {
      var lookY = solve.camera_facing==='above'?0 : solve.camera_facing==='low'?1.6 : 1.4;
      camera.lookAt(camX + f.x*4, lookY, camZ + f.z*4);
    }

    // ── COLOR-CODE RUBRIC (top-right corner, camera-locked) ────────────────
    // The one place structured text is allowed: a compact legend mapping every
    // color in the schematic — per-subject body colors, the universal LEFT/
    // RIGHT limb tints, and the cardinal wall hues — so the image model reads
    // the color system instead of guessing. Attached as a child of the camera
    // so it pins to the frame corner at any rig position.
    (function(){
      var rows=[];
      var seen={};
      // ONLY cast + props — a clean, low-noise key. Walls, L/R limb tints, and
      // structure tags are removed so the colour system the image model reads is
      // just the SUBJECTS and OBJECTS, with bigger swatches + text.
      (solve.entities||[]).forEach(function(e){
        var nm=(e.label!=null&&String(e.label))?String(e.label):String(e.id||'');
        var hx=(typeof e.color==='string')?e.color:(e.kind==='prop'?'#5fbf8f':'#e0654f');
        if(nm && !seen[nm]){ seen[nm]=1; rows.push([hx, nm]); }
      });
      if(!rows.length){ rows.push(['#5fbf8f','(no cast / props in view)']); }
      var rh=44, pad=16, sw=32, cw=420, ch=pad*2+44+rows.length*rh;
      var c=document.createElement('canvas'); c.width=cw; c.height=ch;
      var x=c.getContext('2d');
      x.fillStyle='rgba(8,11,16,0.86)'; x.fillRect(0,0,cw,ch);
      x.strokeStyle='#4a5a78'; x.lineWidth=2; x.strokeRect(1,1,cw-2,ch-2);
      x.font='bold 32px sans-serif'; x.fillStyle='#dfe8ff';
      x.textBaseline='middle'; x.textAlign='left';
      x.fillText('COLOR KEY', pad, pad+20);
      rows.forEach(function(r,i){
        var y=pad+44+i*rh+rh/2;
        x.fillStyle=r[0]; x.fillRect(pad, y-sw/2, sw, sw);
        x.strokeStyle='#cfd8ea'; x.lineWidth=1.5; x.strokeRect(pad, y-sw/2, sw, sw);
        x.font='bold 26px sans-serif'; x.fillStyle='#f0f4fc'; x.fillText(r[1], pad+sw+14, y);
      });
      var tex=new THREE.CanvasTexture(c);
      var spr=new THREE.Sprite(new THREE.SpriteMaterial({map:tex, transparent:true, depthTest:false}));
      // size in camera space at z=-1: full frame height = 2*tan(vfov/2)
      var dist=1.0;
      var frameH=2*Math.tan((camera.fov*Math.PI/180)/2)*dist;
      var frameW=frameH*camera.aspect;
      var sprH=frameH*0.4*(ch/420);
      var sprW=sprH*(cw/ch);
      spr.scale.set(sprW, sprH, 1);
      spr.position.set(frameW/2 - sprW/2 - frameH*0.02, frameH/2 - sprH/2 - frameH*0.02, -dist);
      scene.add(camera);
      camera.add(spr);
    })();

    renderer.render(scene, camera);
    // Double render-tick to be safe, then flag ready.
    requestAnimationFrame(function(){ renderer.render(scene, camera); window.__renderReady = true; });
  })();
  </script></body></html>`;
}

module.exports = { renderSVG, renderCapture };
