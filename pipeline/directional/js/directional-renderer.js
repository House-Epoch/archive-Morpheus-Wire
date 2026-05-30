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

  // Wall openings.
  for (const op of eng._internal.wallOpenings(env)) {
    out.push(`<circle cx="${sx(op.pos.x)}" cy="${sy(op.pos.z)}" r="6" fill="#d9a441"/>`);
    out.push(`<text x="${sx(op.pos.x)}" y="${sy(op.pos.z) - 9}" fill="#d9a441" font-size="9" text-anchor="middle">${escapeXml(op.type)}</text>`);
  }
  // Structures.
  for (const s of (env.structures || [])) {
    if (!s.pos) continue;
    const w = ((s.size && s.size.w) || 1.4) * scale;
    const d = ((s.size && s.size.d) || 1.0) * scale;
    out.push(`<rect x="${sx(s.pos.x) - w / 2}" y="${sy(s.pos.z) - d / 2}" width="${w}" height="${d}" rx="4" fill="#2c3a52" stroke="#52688f" stroke-width="1.5"/>`);
    out.push(`<text x="${sx(s.pos.x)}" y="${sy(s.pos.z) + 3}" fill="#9fb4d8" font-size="9" text-anchor="middle">${escapeXml(s.id)}</text>`);
  }

  // Entities with facing ticks.
  for (const e of solve.entities) {
    const p = e.world_pos;
    if (!p) continue;
    const color = e.kind === 'prop' ? '#5fbf8f' : '#e0654f';
    const cx = sx(p.x);
    const cy = sy(p.z);
    out.push(`<circle cx="${cx}" cy="${cy}" r="9" fill="${color}" stroke="#fff" stroke-width="1.5"/>`);
    out.push(`<text x="${cx}" y="${cy - 13}" fill="#fff" font-size="9" text-anchor="middle">${escapeXml(e.id)}</text>`);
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
  const tmpHtml = path.join(os.tmpdir(), `directional_capture_${process.pid}_${Date.now()}.html`);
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

    // Floor.
    var floor = new THREE.Mesh(
      new THREE.PlaneGeometry(grid.width||10, grid.depth||10),
      new THREE.MeshStandardMaterial({color:0x1b2230}));
    floor.rotation.x = -Math.PI/2; scene.add(floor);

    // Walls (thin boxes on each side).
    function wall(side, desc){
      var t=0.15, hgt=2.4, g, m=new THREE.MeshStandardMaterial({color:0x2c3a52});
      var mesh;
      if(side==='north'||side==='south'){
        mesh=new THREE.Mesh(new THREE.BoxGeometry(grid.width||10, hgt, t), m);
        mesh.position.set(0, hgt/2, side==='north'?-halfD:halfD);
      } else {
        mesh=new THREE.Mesh(new THREE.BoxGeometry(t, hgt, grid.depth||10), m);
        mesh.position.set(side==='east'?halfW:-halfW, hgt/2, 0);
      }
      scene.add(mesh);
    }
    (env.walls||[]).forEach(function(wl){ wall(String(wl.side||'').toLowerCase(), wl.desc); });

    // Structures.
    (env.structures||[]).forEach(function(s){
      if(!s.pos) return;
      var sw=((s.size&&s.size.w)||1.4), sd=((s.size&&s.size.d)||1.0), sh=(s.height||0.5);
      var mesh=new THREE.Mesh(new THREE.BoxGeometry(sw, sh, sd),
        new THREE.MeshStandardMaterial({color:0x3a4d6e}));
      mesh.position.set(s.pos.x, sh/2, s.pos.z); scene.add(mesh);
    });

    // Entities as capsule-ish markers (cylinder + facing cone).
    (solve.entities||[]).forEach(function(e){
      if(!e.world_pos || e.off_screen===undefined) {}
      var p=e.world_pos||{x:0,z:0};
      var color = e.kind==='prop'?0x5fbf8f:0xe0654f;
      var body=new THREE.Mesh(new THREE.CylinderGeometry(0.25,0.25,1.6,16),
        new THREE.MeshStandardMaterial({color:color}));
      body.position.set(p.x, 0.8, p.z); scene.add(body);
      var head=new THREE.Mesh(new THREE.SphereGeometry(0.28,16,16),
        new THREE.MeshStandardMaterial({color:color}));
      head.position.set(p.x, 1.75, p.z); scene.add(head);
    });

    // Camera from the engine-solved POV.
    var cam = solve.camera || {pos:{x:0,z:6}, forward:{x:0,z:-1}};
    var eyeY = solve.camera_facing==='above'?6.5 : solve.camera_facing==='low'?0.5 : 1.55;
    var camera = new THREE.PerspectiveCamera(60, ${w}/${h}, 0.1, 100);
    camera.position.set(cam.pos.x, eyeY, cam.pos.z);
    var f = cam.forward||{x:0,z:-1};
    var lookY = solve.camera_facing==='above'?0 : solve.camera_facing==='low'?1.6 : 1.4;
    camera.lookAt(cam.pos.x + f.x*4, lookY, cam.pos.z + f.z*4);

    renderer.render(scene, camera);
    // Double render-tick to be safe, then flag ready.
    requestAnimationFrame(function(){ renderer.render(scene, camera); window.__renderReady = true; });
  })();
  </script></body></html>`;
}

module.exports = { renderSVG, renderCapture };
