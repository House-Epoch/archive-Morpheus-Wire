#!/usr/bin/env node
import fs from 'node:fs';
import { Command } from 'commander';
import { SpatialRuntime, type PerceptionBundle } from './core/runtime.js';
import { createWorld, listWorlds, resolveWorldDir, useWorld } from './core/worlds.js';
import type { LayerId } from './core/registry.js';
import { renderHeadless, type HeadlessRenderResult } from './core/headless_render.js';
import { loadRigs, saveRigs } from './core/camera_rigs_store.js';
import { applyRigAction, formatRigs } from './core/camera_rigs.js';
import { buildStoryboard } from './core/storyboard.js';
import { checkShots } from './core/shot_check.js';
import { parseSceneJSX } from './web/scenes/jsx.js';
import { bakeScene } from './web/scenes/bake.js';
import { ensureRig, formatAnimationIndex, generateClips, loadAnimationIndex, searchLibrary, type ClipRequest } from './core/animation_library.js';

export function formatTerminalBundle(bundle: PerceptionBundle): string {
  const lines: string[] = [];
  lines.push(
    `[SPX OK] Scope: ${bundle.active_scope} | Stack: [${bundle.scope_stack.join(' -> ')}] | Verbosity: ${bundle.verbosity}`
  );
  if (bundle.snapshot_path) {
    lines.push(`[SNAPSHOT] Saved Clean-Pixel 2D PNG -> ${bundle.snapshot_path}`);
  }
  lines.push(`\n=== 1. PIXEL-TEXTUAL SHORTHAND GRID ===`);
  lines.push(bundle.ascii_grid);
  lines.push(`\n=== 2. SCOPED JSX STATE ===`);
  lines.push(bundle.scoped_jsx);
  lines.push(`\n=== 3. SPATIAL LINTER & COMPLETION LEDGER ===`);
  lines.push(
    `• Lint Status: ${bundle.manifest.lint.errors} Errors, ${bundle.manifest.lint.warnings} Warnings | Can Close: ${
      bundle.manifest.lint.can_close ? 'YES ✅' : 'NO ❌'
    }`
  );
  for (const iss of bundle.manifest.lint.issues) {
    lines.push(`  [${iss.severity}:${iss.code}] ${iss.target} — ${iss.msg}`);
  }
  lines.push(
    `• Telemetry: Area ${bundle.manifest.telemetry.area_sq_m} m² (${bundle.manifest.telemetry.occupied_by_stickers_pct}% occupied) | Open Sockets: ${bundle.manifest.telemetry.open_sockets.length}`
  );
  lines.push(
    `• Queued Scope Prompts: ${bundle.manifest.completion_ledger.pending_scope_prompts.length} pending | Ready for Final Hydrate: ${bundle.manifest.completion_ledger.ready_for_final_hydrate}`
  );
  return lines.join('\n');
}

export function buildCliProgram(defaultProjectDir: string = process.cwd()): Command {
  const program = new Command();
  program
    .name('spx')
    .description('SpatialLang (spx) — Full 2D-to-3D JSX Map Engine CLI with 1:1 MCP Parity')
    .version('0.2.0')
    .option('-d, --dir <path>', 'World folder containing .spatial/ (default: the current world)', defaultProjectDir)
    .option('-w, --world <id>', 'World to work in (see spx world list)')
    .option('--json', 'Output machine-readable JSON Perception Bundle', false)
    .option('--active-layer <layer>', 'Solo active layer (L0..L6)')
    .option('--context-layers <layers>', 'Comma-separated context layers (e.g. L2,L3)');

  // An explicit --dir wins, then --world, then the current world from worlds.json
  const worldDir = () => {
    const opts = program.opts();
    if (program.getOptionValueSource('dir') !== 'default') return opts.dir;
    return resolveWorldDir(defaultProjectDir, opts.world);
  };
  const getRuntime = () => new SpatialRuntime(worldDir());

  const outputBundle = (bundle: PerceptionBundle) => {
    const opts = program.opts();
    if (opts.json) {
      const { png_base64: _omitBase64, svg_markup: _omitSvg, ...compact } = bundle;
      console.log(JSON.stringify(compact, null, 2));
    } else {
      console.log(formatTerminalBundle(bundle));
    }
  };

  const getLayerOpts = () => {
    const opts = program.opts();
    const activeLayer = opts.activeLayer as LayerId | undefined;
    const contextLayers = opts.contextLayers
      ? (String(opts.contextLayers).split(',').map((s) => s.trim()) as LayerId[])
      : undefined;
    return { activeLayer, contextLayers };
  };

  program
    .command('scope [target]')
    .alias('open')
    .description('Push or switch to a target scope path (e.g. /world/plaza_hotel/f1) and return Perception Bundle')
    .action((target?: string) => {
      const rt = getRuntime();
      const bundle = rt.openScope(target || rt.activeScopeId, getLayerOpts());
      outputBundle(bundle);
    });

  program
    .command('next')
    .description('Open the next unfinished scope or pending Scope Prompt in the work queue')
    .action(() => {
      const rt = getRuntime();
      outputBundle(rt.nextScope());
    });

  program
    .command('apply [target]')
    .description('Apply Spatial JSX snippet or file into the target scope (merge or replace)')
    .option('-c, --jsx <code...>', 'Inline JSX string')
    .option('-f, --file <path>', 'Path to JSX file')
    .option('--mode <mode>', 'merge or replace', 'merge')
    .action((target: string | undefined, cmdOpts: { jsx?: string[]; file?: string; mode?: 'merge' | 'replace' }) => {
      const rt = getRuntime();
      let jsxText = '';
      if (cmdOpts.file) {
        jsxText = fs.readFileSync(cmdOpts.file, 'utf8');
      } else if (cmdOpts.jsx) {
        jsxText = Array.isArray(cmdOpts.jsx) ? cmdOpts.jsx.join(' ') : String(cmdOpts.jsx);
      } else {
        throw new Error('Must provide --jsx <snippet> (-c) or --file <path> (-f)');
      }
      const bundle = rt.applyJSX(jsxText, {
        scopeId: target || rt.activeScopeId,
        mode: cmdOpts.mode || 'merge',
        ...getLayerOpts(),
      });
      outputBundle(bundle);
    });

  program
    .command('batch')
    .description('Apply a multi-scope <Batch> JSX block in a single atomic transaction')
    .option('-c, --jsx <code...>', 'Inline <Batch> JSX string')
    .option('-f, --file <path>', 'Path to JSX file')
    .action((cmdOpts: { jsx?: string[]; file?: string }) => {
      const rt = getRuntime();
      const jsxText = cmdOpts.file
        ? fs.readFileSync(cmdOpts.file, 'utf8')
        : Array.isArray(cmdOpts.jsx)
        ? cmdOpts.jsx.join(' ')
        : String(cmdOpts.jsx || '');
      if (!jsxText) throw new Error('Must provide --jsx (-c) or --file (-f) for batch operation');
      const res = rt.batchApplyJSX(jsxText);
      outputBundle(res.bundle);
    });

  program
    .command('stamp <type>')
    .description('Stamp a Sticker or Actor into the active scope')
    .option('--scope <path>', 'Target scope path')
    .option('--id <id>', 'Element ID')
    .option('-x, --x <number>', 'X coordinate in meters', '2.0')
    .option('-y, --y <number>', 'Y coordinate in meters', '2.0')
    .option('--facing <dir>', 'N, S, E, or W', 'S')
    .option('--dock <socket>', 'Affordance socket reference (e.g. chair_1#seat_0)')
    .option('--pose <poseBase>', 'Base pose for actor')
    .action((type: string, cmdOpts: any) => {
      const rt = getRuntime();
      const bundle = rt.stampSticker({
        scopeId: cmdOpts.scope,
        id: cmdOpts.id,
        type,
        x: parseFloat(cmdOpts.x),
        y: parseFloat(cmdOpts.y),
        facing: cmdOpts.facing,
        dockedTo: cmdOpts.dock,
        poseBase: cmdOpts.pose,
      });
      outputBundle(bundle);
    });

  program
    .command('rm <ids...>')
    .description('Remove one or more element IDs from the scope')
    .option('--scope <path>', 'Target scope path')
    .action((ids: string[], cmdOpts: { scope?: string }) => {
      const rt = getRuntime();
      outputBundle(rt.removeNodes(ids, cmdOpts.scope));
    });

  program
    .command('edge <from> <to>')
    .description('Declare a <WorldEdge> relationship between two macro regions')
    .option('--access <mode>', 'ACCESSIBLE, INACCESSIBLE, or CHOKEPOINT', 'ACCESSIBLE')
    .option('--barrier <type>', 'Barrier enum (e.g. MOUNTAIN_RANGE, DEEP_CANYON)')
    .option('--corridor <type>', 'Corridor enum (e.g. PAVED_HIGHWAY, SUSPENSION_BRIDGE)')
    .option('--scope <path>', 'World scope path', '/world')
    .action((from: string, to: string, cmdOpts: any) => {
      const rt = getRuntime();
      outputBundle(
        rt.setWorldEdge({
          scopeId: cmdOpts.scope,
          from,
          to,
          access: cmdOpts.access,
          barrier: cmdOpts.barrier,
          corridor: cmdOpts.corridor,
        })
      );
    });

  program
    .command('autofill [scopePath]')
    .description('Automatically synthesize natural <WorldEdge> transitions for all undeclared region borders')
    .action((scopePath = '/world') => {
      const rt = getRuntime();
      const res = rt.autofillWorldEdges(scopePath);
      console.log(`[SPX AUTOFILL] Synthesized ${res.synthesizedEdges} WorldEdge border transition(s).`);
      outputBundle(res.bundle);
    });

  program
    .command('scaffold <scopePath>')
    .alias('home')
    .description('Scaffold a multi-level home or multiplex building with connected floors and stairs')
    .option('--type <kind>', 'home or multiplex', 'multiplex')
    .option('--floors <list>', 'Comma-separated floor numbers', '1,2')
    .option('--footprint <dims>', 'Width,Depth in meters', '16,12')
    .option('--rooms <list>', 'Comma-separated room names', 'lobby,kitchen,office')
    .action((scopePath: string, cmdOpts: any) => {
      const rt = getRuntime();
      const floors = String(cmdOpts.floors)
        .split(',')
        .map((n) => parseInt(n.trim(), 10));
      const [w, d] = String(cmdOpts.footprint)
        .split(',')
        .map((n) => parseFloat(n.trim()));
      const rooms = String(cmdOpts.rooms)
        .split(',')
        .map((s) => s.trim());

      outputBundle(
        rt.scaffoldBuilding({
          scopePath,
          type: cmdOpts.type,
          floors,
          footprint: [w || 16, d || 12],
          rooms,
        })
      );
    });

  program
    .command('prefab <action> [src]')
    .description('Manage reusable <UsePrefab> templates (list | stamp | save)')
    .option('--scope <path>', 'Target scope path')
    .option('--id <id>', 'Instance or prefab ID')
    .option('-x, --x <number>', 'X offset in meters', '0')
    .option('-y, --y <number>', 'Y offset in meters', '0')
    .option('--mirror <axis>', 'NONE, X, Y, or XY', 'NONE')
    .action((action: 'list' | 'stamp' | 'save', src: string | undefined, cmdOpts: any) => {
      const rt = getRuntime();
      const res = rt.managePrefab({
        action,
        scopeId: cmdOpts.scope,
        src,
        id: cmdOpts.id,
        x: parseFloat(cmdOpts.x || '0'),
        y: parseFloat(cmdOpts.y || '0'),
        mirror: cmdOpts.mirror || 'NONE',
      });
      if (action === 'list') {
        console.log(JSON.stringify(res.prefabs, null, 2));
      } else if (res.bundle) {
        outputBundle(res.bundle);
      }
    });

  program
    .command('level <action>')
    .description('Manage vertical floors inside a building (list | add | clone)')
    .option('--building <path>', 'Building scope path')
    .option('--from <level>', 'Source floor number for clone', '1')
    .option('--to <level>', 'Target floor number to create/clone')
    .action((action: 'list' | 'add' | 'clone', cmdOpts: any) => {
      const rt = getRuntime();
      const res = rt.manageLevels({
        buildingScopeId: cmdOpts.building,
        action,
        fromLevel: cmdOpts.from ? parseInt(cmdOpts.from, 10) : 1,
        toLevel: cmdOpts.to ? parseInt(cmdOpts.to, 10) : undefined,
      });
      if (action === 'list') {
        console.log(JSON.stringify({ levels: res.levels }, null, 2));
      } else {
        outputBundle(res.bundle);
      }
    });

  program
    .command('pathing <from> <to>')
    .alias('path')
    .description('Compute 2D/3D A* pathfinding across scopes, portals, and stairs (PREFER_ROUTES | STRICT_ROUTE | OFF_ROUTE_DIRECT)')
    .option('--mode <mode>', 'PREFER_ROUTES, STRICT_ROUTE, or OFF_ROUTE_DIRECT', 'PREFER_ROUTES')
    .option('--actor <id>', 'Optional Actor ID to bind computed waypoints onto')
    .option('--scope <path>', 'Starting scope context')
    .action((from: string, to: string, cmdOpts: any) => {
      const rt = getRuntime();
      const res = rt.computePathing({
        from,
        to,
        mode: cmdOpts.mode,
        actorId: cmdOpts.actor,
        scopeId: cmdOpts.scope,
      });
      console.log(JSON.stringify(res.pathResult, null, 2));
    });

  program
    .command('calc [target]')
    .description('Calculate exact Bill of Materials (BOM): floor m², wall linear m, sticker counts & lights')
    .option('--scope <path>', 'Target scope path')
    .action((target: string | undefined, cmdOpts: { scope?: string }) => {
      const rt = getRuntime();
      const bom = rt.calculateBOM(target || cmdOpts.scope);
      console.log(JSON.stringify(bom, null, 2));
    });

  program
    .command('hydrate [target]')
    .description('Compile 2D scope to 3D Hydration Package and export (.hydrate.json, .gltf, .usda, or .svg)')
    .option('--scope <path>', 'Target scope path')
    .option('--format <fmt>', 'threejs_json | gltf | usd | usda | svg_blueprint', 'threejs_json')
    .action((target: string | undefined, cmdOpts: { scope?: string; format?: 'threejs_json' | 'gltf' | 'usd' | 'usda' | 'svg_blueprint' }) => {
      const rt = getRuntime();
      const res = rt.hydrateScopeTo3D({
        scopeId: target || cmdOpts.scope || rt.activeScopeId,
        format: cmdOpts.format || 'threejs_json',
      });
      console.log(
        `[SPX 3D HYDRATE] Format: ${res.format} | Saved -> ${res.exportPath} | Walls: ${res.hydrationPackage.deduplicatedWalls.length} | Meshes: ${res.hydrationPackage.meshes.length} | Actors: ${res.hydrationPackage.actors.length}`
      );
      if (program.opts().json) {
        console.log(JSON.stringify(res, null, 2));
      }
    });

  const printRender = (res: HeadlessRenderResult) => {
    if (program.opts().json) return console.log(JSON.stringify(res, null, 2));
    console.log(`✔ Rendered ${res.folders.length} folder(s) from the studio viewport -> ${res.outputDir}`);
    for (const f of res.folders) {
      console.log(`  • ${f.folder}: ${f.files.filter((x) => /\.(png|jpg)$/.test(x)).length} frames`);
      if (f.contactSheet) console.log(`    Contact sheet: ${f.contactSheet}`);
      console.log(`    Manifest: ${f.manifest}`);
    }
  };

  program
    .command('shots [scope]')
    .alias('camera-shots')
    .description('Render ten real views (front, sides, back, overhead, close-up) of actors or props from the studio 3D viewport')
    .requiredOption('-t, --targets <ids...>', 'Actor or prop ids to render (e.g. librarian patron_seeker)')
    .option('-v, --views <views...>', 'Subset of views (Front, "Front right", Right, "Back right", Chase, "Back left", Left, "Front left", Overhead, Close-up)')
    .option('-s, --scene <id>', 'Scene whose cast and poses to use (default: the first scene in the place)')
    .option('--at <seconds>', 'Scene time to pose the cast at', parseFloat)
    .option('--size <WxH>', 'Frame size', '2560x1440')
    .option('--url <url>', 'Studio dev server (default SPATIAL_URL or http://localhost:3000)')
    .action(async (scope, cmdOpts) => {
      const [width, height] = String(cmdOpts.size).split('x').map(Number);
      printRender(
        await renderHeadless({
          root: defaultProjectDir,
          worldDir: worldDir(),
          world: program.opts().world,
          target: `subject:${cmdOpts.targets.join(',')}`,
          scope,
          scene: cmdOpts.scene,
          t: cmdOpts.at,
          views: cmdOpts.views,
          width,
          height,
          url: cmdOpts.url,
        })
      );
    });

  program
    .command('render [target]')
    .description('Render camera rigs from the studio 3D viewport: rigs (default), rig:<id>, or subject:<id>')
    .option('--scope <path>', 'Place the rigs are in (default: the rig\'s own scope)')
    .option('-s, --scene <id>', 'Scene to play')
    .option('--between <n>', 'In-between frames per key pair', (v) => parseInt(v, 10))
    .option('--size <WxH>', 'Frame size', '2560x1440')
    .option('--url <url>', 'Studio dev server (default SPATIAL_URL or http://localhost:3000)')
    .action(async (target = 'rigs', cmdOpts) => {
      const [width, height] = String(cmdOpts.size).split('x').map(Number);
      printRender(
        await renderHeadless({
          root: defaultProjectDir,
          worldDir: worldDir(),
          world: program.opts().world,
          target,
          scope: cmdOpts.scope,
          scene: cmdOpts.scene,
          between: cmdOpts.between,
          width,
          height,
          url: cmdOpts.url,
        })
      );
    });

  program
    .command('video <scene>')
    .description("Render a scene's director's cut from the studio 3D viewport as an MP4 (frame-stepped, plus a contact sheet and manifest)")
    .option('--scope <path>', "Place to play it in (default: the scene's own at= scope)")
    .option('--fps <n>', 'Frame rate', (v) => parseInt(v, 10), 24)
    .option('--iso', 'Also render every camera rig the scene cuts to as its own clip (one MP4 per angle)')
    .option('--size <WxH>', 'Frame size', '2560x1440')
    .option('--url <url>', 'Studio dev server (default SPATIAL_URL or http://localhost:3000)')
    .action(async (scene, cmdOpts) => {
      const jsx = getRuntime().scenes[scene];
      if (!jsx) throw new Error(`No scene "${scene}". Run spx scene list.`);
      const [width, height] = String(cmdOpts.size).split('x').map(Number);
      const req = {
        root: defaultProjectDir,
        worldDir: worldDir(),
        world: program.opts().world,
        target: 'video',
        scope: cmdOpts.scope ?? (jsx.match(/<Scene\b[^>]*\bat="([^"]+)"/) || [])[1],
        scene,
        fps: cmdOpts.fps,
        width,
        height,
        url: cmdOpts.url,
      };
      const res = await renderHeadless(req);
      printRender(res);
      for (const f of res.folders) if (f.video) console.log(`    Video: ${f.video}`);
      // The finished cut gets the same check as a preview: subjects on screen, no jumps
      const check = checkShots(res.folders[0].dir);
      for (const w of check.warnings) console.log(`[SPX WARN] ${w}`);
      console.log(`${check.warnings.length ? '[SPX FIX]' : '[SPX OK]'} ${check.warnings.length} shot warnings`);
      if (!cmdOpts.iso) return;
      const rigIds = [...new Set([...jsx.matchAll(/<Shot\b[^>]*\brig="([^"]+)"/g)].map((m) => m[1]))];
      if (!rigIds.length) return console.log('    (no camera rigs in this scene to render as ISO clips)');
      const iso = await renderHeadless({ ...req, target: `video:${rigIds.join(',')}` });
      printRender(iso);
      for (const f of iso.folders) if (f.video) console.log(`    Video: ${f.video}`);
    });

  program
    .command('preview <scene>')
    .description('Fast scene check: scene errors, a quick low-res tagged pass, and every cut whose subjects are not on screen')
    .option('--fps <n>', 'Frame rate of the check', (v) => parseInt(v, 10), 4)
    .option('--size <WxH>', 'Frame size of the check', '960x540')
    .option('--url <url>', 'Studio dev server (default SPATIAL_URL or http://localhost:3000)')
    .action(async (scene, o) => {
      const rt = getRuntime();
      const jsx = rt.scenes[scene];
      if (!jsx) throw new Error(`No scene "${scene}". Run spx scene list.`);
      const scopes = JSON.parse(fs.readFileSync(`${worldDir()}/.spatial/state.json`, 'utf8')).scopes;
      const library = Object.fromEntries(Object.values(rt.scenes).flatMap((j) => parseSceneJSX(j)).map((s) => [s.id, s]));
      const issues = bakeScene(scopes, library[scene], library).issues.filter((i) => i.severity === 'ERROR');
      for (const i of issues) console.log(`[SPX ERROR] ${i.code} ${i.target}: ${i.msg}`);
      const [width, height] = String(o.size).split('x').map(Number);
      const res = await renderHeadless({ root: defaultProjectDir, worldDir: worldDir(), world: program.opts().world, target: 'video', scope: (jsx.match(/<Scene\b[^>]*\bat="([^"]+)"/) || [])[1], scene, fps: o.fps, width, height, url: o.url });
      const dir = res.folders[0].dir;
      const check = checkShots(dir);
      for (const c of check.cuts) console.log(`  cut ${c.n} ${c.t.toFixed(1)} s  ${c.label}: ${c.subjects.map((s) => `${s.spec} ${Math.round(s.onScreen * 100)} %`).join(', ') || 'no subjects named'}`);
      for (const w of check.warnings) console.log(`[SPX WARN] ${w}`);
      console.log(`${issues.length || check.warnings.length ? '[SPX FIX]' : '[SPX OK]'} ${issues.length} errors, ${check.warnings.length} shot warnings. Contact sheet: ${dir}/contact_sheet.png`);
      if (!check.jumpsChecked) console.log('    Jumps are checked at full frame rate by spx video.');
    });

  program
    .command('storyboard <scenes...>')
    .description('Storyboard from rendered scenes (run spx video first): a tagged panel per key moment, a board image and a prompt per panel')
    .action((scenes: string[]) => {
      const rt = getRuntime();
      for (const id of scenes) {
        if (!rt.scenes[id]) throw new Error(`No scene "${id}". Run spx scene list.`);
        const r = buildStoryboard(worldDir(), id, rt.scenes[id]);
        console.log(`[SPX OK] ${id}: ${r.panels.length} panels -> ${r.dir}`);
        console.log(`    Board: ${r.sheet}`);
        console.log(`    Prompts: ${r.markdown}`);
      }
    });

  program
    .command('anim <action> [ids...]')
    .description('Animation library (Meshy, needs MESHY_API_KEY): list | search [query] | rig | add <ID> (--action <n> | --prompt "<move>" --duration <s>) | batch -f <clips.json>')
    .option('--action <n>', 'Meshy preset action id (see spx anim search)', (v) => parseInt(v, 10))
    .option('--prompt <text>', 'Text to Motion move for clips the presets lack')
    .option('--duration <s>', 'Prompted clip length, 2 to 10 s', parseFloat)
    .option('--loop', 'Plays on repeat (idles, dances); otherwise plays once and holds')
    .option('--label <text>', 'Display name')
    .option('--category <name>', 'Search filter: WalkAndRun | BodyMovements | DailyActions | Fighting | Dancing')
    .option('-f, --file <path>', 'JSON array of {id, actionId | prompt + duration, loop?, label?} for batch')
    .action(async (action: string, ids: string[], o) => {
      const root = defaultProjectDir;
      if (action === 'list') return console.log(formatAnimationIndex(loadAnimationIndex(root)));
      if (action === 'search') {
        const hits = await searchLibrary(ids.join(' ') || undefined, o.category);
        return console.log(hits.map((a) => `${String(a.action_id).padStart(4)}  ${a.name.padEnd(36)} ${a.category}${a.sub_category ? ` / ${a.sub_category}` : ''}`).join('\n') || 'No matching actions.');
      }
      if (action === 'rig') return console.log(`[SPX OK] Mannequin rig ${await ensureRig(root, { force: true })}`);
      const reqs: ClipRequest[] =
        action === 'batch'
          ? JSON.parse(fs.readFileSync(o.file, 'utf8'))
          : action === 'add'
          ? [{ id: ids[0], actionId: o.action, prompt: o.prompt, duration: o.duration, loop: Boolean(o.loop), label: o.label }]
          : [];
      if (!reqs.length) throw new Error(`Unknown anim action "${action}". Use list, search, rig, add or batch.`);
      const { done, failed } = await generateClips(root, reqs);
      for (const c of done) console.log(`[SPX OK] ${c.id} -> public/${c.file}`);
      for (const f of failed) console.log(`[SPX ERROR] ${f.id}: ${f.error}`);
      if (failed.length) process.exitCode = 1;
    });

  program
    .command('rig <action> [id]')
    .description('Camera rigs: list | add | key | type | rm | rm-key (keys: --at t --pos x,y,z --yaw --pitch --fov)')
    .option('--type <type>', 'tripod | dolly | fly', 'dolly')
    .option('--scope <path>', 'Scope the pose is in (default: active scope)')
    .option('-s, --scene <id>', 'Scene whose clock drives the keys')
    .option('--label <text>', 'Display name')
    .option('--at <seconds>', 'Key time', parseFloat, 0)
    .option('--pos <x,y,z>', 'Camera position: plan x, plan y, height above floor')
    .option('--yaw <deg>', 'Heading: 0 looks north (-y), +90 looks west', parseFloat, 0)
    .option('--pitch <deg>', 'Tilt: below 0 looks down', parseFloat, 0)
    .option('--fov <deg>', 'Vertical field of view (35mm ≈ 37.8)', parseFloat, 37.8)
    .option('--aim <target>', 'Key aims at a body part or thing instead of yaw/pitch: mei:face, lin:hands, min_ju:head, #go_board')
    .option('--rig-aim <target>', 'Default aim for every key of a new rig (add)')
    .action((action, id, o) => {
      const dir = worldDir();
      const pos = o.pos ? String(o.pos).split(',').map(Number) : undefined;
      const key = pos ? { t: o.at, x: pos[0], y: pos[1], z: pos[2], yaw: o.yaw, pitch: o.pitch, fov: o.fov, aim: o.aim } : undefined;
      const rigs = applyRigAction(loadRigs(dir), {
        action,
        id,
        type: o.type,
        scope: o.scope ?? getRuntime().activeScopeId,
        scene: o.scene,
        label: o.label,
        aim: o.rigAim,
        key,
        at: o.at,
      });
      if (action !== 'list') saveRigs(dir, rigs);
      console.log(program.opts().json ? JSON.stringify(rigs, null, 2) : formatRigs(rigs));
    });

  program
    .command('preview-anim [target]')
    .description('Render a 2x2 4-Beat Animation Contact Sheet PNG (t=0%, 33%, 66%, 100%)')
    .option('--scope <path>', 'Target scope path')
    .option('--timeline <id>', 'Optional Timeline ID')
    .action((target: string | undefined, cmdOpts: { scope?: string; timeline?: string }) => {
      const rt = getRuntime();
      const res = rt.previewAnimationContactSheet(target || cmdOpts.scope, cmdOpts.timeline);
      console.log(`[SPX ANIM PREVIEW] Saved 4-Beat Contact Sheet PNG -> ${res.contactSheetPath}`);
    });

  program
    .command('variant <action> [variantId]')
    .description('Manage <LayerVariant> furnishing/story states on top of shared L3 architecture (list | save | switch)')
    .option('--scope <path>', 'Target scope path')
    .action((action: 'list' | 'save' | 'switch', variantId: string | undefined, cmdOpts: { scope?: string }) => {
      const rt = getRuntime();
      const res = rt.manageVariant({
        scopeId: cmdOpts.scope,
        action,
        variantId,
      });
      if (action === 'list') {
        console.log(
          JSON.stringify({ activeVariant: res.activeVariant, availableVariants: res.availableVariants }, null, 2)
        );
      } else {
        outputBundle(res.bundle);
      }
    });

  program
    .command('close')
    .alias('pop')
    .description('Validate 0 lint errors, mark current scope COMMITTED, and pop back to parent scope')
    .action(() => {
      const rt = getRuntime();
      outputBundle(rt.closeScope());
    });

  program
    .command('status')
    .alias('check')
    .description('Run 5-pass + 4D temporal spatial linter and print completion ledger')
    .action(() => {
      const rt = getRuntime();
      outputBundle(rt.getPerceptionBundle(getLayerOpts()));
    });

  program
    .command('snapshot [label]')
    .description('Create an instant revision checkpoint')
    .action((label?: string) => {
      const rt = getRuntime();
      const res = rt.createSnapshot(label);
      console.log(JSON.stringify(res, null, 2));
    });

  program
    .command('rollback [revisionId]')
    .description('Roll back to the latest or specified revision snapshot')
    .action((revisionId?: string) => {
      const rt = getRuntime();
      outputBundle(rt.rollbackSnapshot(revisionId));
    });

  program
    .command('fit [scopePath]')
    .description('Make a nested scope inherit its parent slot geometry (or --to scope to resize the slot instead)')
    .option('--to <side>', 'slot (scope inherits slot size, content refitted) | scope (slot resized to scope)', 'slot')
    .action((scopePath: string | undefined, cmdOpts: { to?: string }) => {
      const rt = getRuntime();
      outputBundle(rt.fitScope(scopePath, { to: cmdOpts.to === 'scope' ? 'scope' : 'slot' }));
    });

  program
    .command('world <action> [name...]')
    .description('Worlds (projects): list | create <name> | use <id> | path [id]')
    .action((action: string, rest: string[] = []) => {
      const arg = rest.join(' ').trim();
      if (action === 'list') {
        for (const w of listWorlds(defaultProjectDir)) {
          console.log(`${w.current ? '*' : ' '} ${w.id.padEnd(28)} ${w.title}  (${w.places} places, ${w.scenes} scenes)  ${w.dir}`);
        }
      } else if (action === 'create') {
        const w = createWorld(defaultProjectDir, arg);
        console.log(`[SPX OK] Created world ${w.id} in ${w.dir} and made it current.`);
      } else if (action === 'use') {
        const w = useWorld(defaultProjectDir, arg);
        console.log(`[SPX OK] Current world is now ${w.id} (${w.dir}).`);
      } else if (action === 'path') {
        console.log(resolveWorldDir(defaultProjectDir, arg || undefined));
      } else {
        throw new Error(`Unknown world action "${action}". Use list, create, use or path.`);
      }
    });

  program
    .command('scene <action> [id]')
    .description('Scenes over the frozen world: list | apply (-f file | -c jsx) | show <id> | rm <id>')
    .option('-f, --file <path>', 'JSX file with one or more <Scene> blocks')
    .option('-c, --jsx <code...>', 'Inline <Scene> JSX')
    .action((action: string, id: string | undefined, cmdOpts: { file?: string; jsx?: string[] }) => {
      const rt = getRuntime();
      if (action === 'list') {
        const ids = Object.keys(rt.scenes);
        console.log(ids.length ? ids.map((s) => `${s}  ${(rt.scenes[s].match(/title="([^"]*)"/) || [])[1] ?? ''}`).join('\n') : 'No scenes yet.');
      } else if (action === 'apply') {
        const jsx = cmdOpts.file ? fs.readFileSync(cmdOpts.file, 'utf8') : (cmdOpts.jsx || []).join(' ');
        console.log(`[SPX OK] Saved scene(s): ${rt.saveScenes(jsx).join(', ')}`);
      } else if (action === 'show') {
        if (!id || !rt.scenes[id]) throw new Error(`No scene "${id}". Run spx scene list.`);
        console.log(rt.scenes[id]);
      } else if (action === 'rm') {
        if (!id) throw new Error('spx scene rm <id>');
        console.log(rt.removeScene(id) ? `[SPX OK] Removed scene ${id}` : `No scene "${id}".`);
      } else {
        throw new Error(`Unknown scene action "${action}". Use list, apply, show or rm.`);
      }
    });

  program
    .command('lock <targetId>')
    .description('Lock or unlock a scope, frame, or sticker (Touch-to-Freeze)')
    .option('--unlock', 'Unlock instead of lock', false)
    .action((targetId: string, cmdOpts: { unlock?: boolean }) => {
      const rt = getRuntime();
      outputBundle(rt.setLock(targetId, !cmdOpts.unlock));
    });

  program
    .command('queue [action] [id]')
    .description('Manage the Scope Prompts Check-In Queue (list | fulfill | add)')
    .option('--scope <path>', 'Target scope for new prompt')
    .option('--bounds <x,y,w,d>', 'Highlighted 2D region bounds', '2,2,4,3')
    .option('--prompt <text>', 'Prompt instructions for the highlighted region')
    .action((action = 'list', id?: string, cmdOpts?: any) => {
      const rt = getRuntime();
      if (action === 'add') {
        const [x, y, w, d] = String(cmdOpts?.bounds || '2,2,4,3')
          .split(',')
          .map((n) => parseFloat(n.trim()));
        const item = rt.addScopePrompt({
          scopeId: cmdOpts?.scope || rt.activeScopeId,
          bounds: { x: x || 2, y: y || 2, w: w || 4, d: d || 3 },
          prompt: cmdOpts?.prompt || 'Furnish highlighted zone',
        });
        console.log(JSON.stringify(item, null, 2));
      } else if (action === 'fulfill' || action === 'resolve') {
        if (id) {
          const res = rt.fulfillScopePrompt(id);
          outputBundle(res.bundle);
        } else {
          const res = rt.fulfillAllPendingPrompts();
          outputBundle(res.bundle);
        }
      } else {
        console.log(JSON.stringify(rt.scopePrompts, null, 2));
      }
    });

  program
    .command('guide [topic]')
    .description('Print the Declarative Agent Operating Manual & Schema Reference (all | jsx | stickers | materials | loop | tools | scenes)')
    .action((topic: any = 'all') => {
      const rt = getRuntime();
      console.log(rt.getGuide(topic));
    });

  program
    .command('reset')
    .alias('clear')
    .description('Reset the workspace to a clean empty /world scope and clear the prompt queue')
    .action(() => {
      const rt = getRuntime();
      outputBundle(rt.resetWorkspace());
    });

  return program;
}

const isMain =
  process.argv[1] &&
  (process.argv[1].endsWith('cli.ts') || process.argv[1].endsWith('cli.js') || process.argv[1].endsWith('spx'));

if (isMain) {
  const prog = buildCliProgram();
  prog.parseAsync(process.argv).catch((err) => {
    console.error(`[SPX ERROR] ${err.message || err}`);
    process.exit(1);
  });
}
