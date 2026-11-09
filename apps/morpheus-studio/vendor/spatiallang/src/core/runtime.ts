import fs from 'node:fs';
import path from 'node:path';
import { STICKER_REGISTRY, PREFAB_REGISTRY, type LayerId } from './registry.js';
import {
  snapToGrid,
  type ScopeNode,
  type ScopePrompt,
  type Sticker,
  type Frame,
  type Actor,
  type Pin,
} from './schema.js';
import { parseJSXSnippet, applyParsedElementsToScope, serializeScopeToJSX } from './parser.js';
import {
  runSpatialLinter,
  calculateScopeBOM,
  computeMultiScopePath,
  type LinterReport,
  type BillOfMaterials,
  type MultiScopePathResult,
} from './linter.js';
import { generateAsciiGrid, renderScopeToSVG } from './renderer.js';
import { renderScopeToPNG, renderTimelineContactSheetPNG } from './png.js';
import {
  compileScopeTo3D,
  exportSceneToGLTF,
  exportSceneToUSDA,
  type HydratedScenePackage,
} from './compiler3d.js';
import { getAgentMasterGuide, type GuideTopic } from './guide.js';
import {
  extractCameraShots,
  type CameraShotOptions,
  type CameraShotResult,
} from './camera_shots.js';
import { findSlotsFor, inheritedSize, isNestingSlot, refitScopeContent, resolvePlacement } from './nesting.js';
import { isSeatingProp } from './navigation.js';

/** A locked scope, or one holding locked frames/stickers, is never refitted (Touch-to-Freeze) */
const isFrozen = (scope: ScopeNode): boolean =>
  Boolean(scope.locked || scope.frames?.some((f) => f.locked) || scope.stickers?.some((s) => s.locked));

function humanizeSegment(seg: string): string {
  return seg
    .replace(/[_-]+/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .trim();
}

export function humanizeScopeTitle(scopeId: string): string {
  const parts = scopeId.split('/').filter(Boolean);
  if (parts.length === 0 || scopeId === '/world') return 'World';
  const last = parts[parts.length - 1];
  const floorMatch = /^f(-?\d+)$/i.exec(last);
  if (floorMatch && parts.length >= 2) {
    const parentName = humanizeSegment(parts[parts.length - 2]);
    return `${parentName} — Floor ${floorMatch[1]}`;
  }
  return humanizeSegment(last);
}

function isGenericScopeTitle(title: string | undefined, scopeId: string): boolean {
  if (!title) return true;
  const trimmed = title.trim();
  if (!trimmed || trimmed === scopeId) return true;
  if (trimmed.startsWith('Scope /')) return true;
  if (/^Scaffolded\s+(home|multiplex):/i.test(trimmed)) return true;
  return false;
}
import { DEFAULT_SCOPES, DEFAULT_SCOPE_PROMPTS } from './defaultScopes.js';

export interface PerceptionBundle {
  protocol: 'SPX_MCP_PERCEPTION_BUNDLE_V1';
  timestamp: string;
  verbosity: 'full' | 'delta';
  active_scope: string;
  scope_stack: string[];
  scoped_jsx: string;
  ascii_grid: string;
  svg_markup?: string;
  png_base64?: string;
  snapshot_path?: string;
  manifest: {
    current_scope: string;
    scope_stack: string[];
    available_components_at_this_zoom: string[];
    available_stickers_in_context: string[];
    entities_in_view: Array<{ id: string; type: string; layer: string; bounds: [number, number, number, number] }>;
    telemetry: LinterReport['telemetry'];
    lint: {
      errors: number;
      warnings: number;
      can_close: boolean;
      issues: LinterReport['issues'];
      checks: LinterReport['checks'];
    };
    completion_ledger: {
      active_scope: string;
      scope_stack: string[];
      can_close: boolean;
      lint_errors: number;
      coverage_pct: number;
      completed_scopes: string[];
      pending_empty_scopes: string[];
      pending_scope_prompts: ScopePrompt[];
      unresolved_world_edges: LinterReport['telemetry']['unresolved_borders'];
      broken_portals_or_stairs: string[];
      ready_for_final_hydrate: boolean;
    };
  };
}

export interface RevisionSnapshot {
  id: string;
  label: string;
  timestamp: string;
  activeScopeId: string;
  scopeStack: string[];
  scopes: Record<string, ScopeNode>;
  scopePrompts: ScopePrompt[];
}

export class SpatialRuntime {
  public projectDir: string;
  public spatialDir: string;
  public snapshotsDir: string;
  public scopes: Record<string, ScopeNode>;
  public activeScopeId: string;
  public scopeStack: string[];
  public scopePrompts: ScopePrompt[];
  public revisions: RevisionSnapshot[] = [];
  /**
   * Scenes: recorded sequences (cast, beats, shots, overrides) that play over the frozen world.
   * Kept beside the world as `.spatial/scenes/<id>.scene.jsx`, never inside a scope.
   */
  public scenes: Record<string, string> = {};

  constructor(projectDir: string = process.cwd(), options: { initDefaults?: boolean } = {}) {
    this.projectDir = path.resolve(projectDir);
    this.spatialDir = path.join(this.projectDir, '.spatial');
    this.snapshotsDir = path.join(this.spatialDir, 'snapshots');
    this.scopes = {};
    this.activeScopeId = '/world';
    this.scopeStack = ['/world'];
    this.scopePrompts = [];

    this.loadOrInit(options.initDefaults ?? true);
  }

  private scopeIdToFilename(scopeId: string): string {
    const clean = scopeId.replace(/^\/+/, '').replace(/\//g, '__') || 'world';
    return `${clean}.spatial.jsx`;
  }

  public loadOrInit(initDefaults = true): void {
    const stateFile = path.join(this.spatialDir, 'state.json');
    const queueFile = path.join(this.spatialDir, 'queue.json');

    if (fs.existsSync(stateFile)) {
      try {
        const raw = JSON.parse(fs.readFileSync(stateFile, 'utf8'));
        if (raw.scopes && typeof raw.scopes === 'object') {
          this.scopes = raw.scopes;
        }
        this.activeScopeId = raw.activeScopeId && this.scopes[raw.activeScopeId] ? raw.activeScopeId : '/world';
        this.scopeStack =
          Array.isArray(raw.scopeStack) && raw.scopeStack.every((s: string) => this.scopes[s])
            ? raw.scopeStack
            : [this.activeScopeId];
      } catch {
        // Fallback to clean /world if corrupted
      }
    }

    if (Object.keys(this.scopes).length === 0 && initDefaults) {
      this.scopes = structuredClone(DEFAULT_SCOPES);
      this.activeScopeId = '/world';
      this.scopeStack = ['/world'];
      this.scopePrompts = structuredClone(DEFAULT_SCOPE_PROMPTS);
      this.saveToDisk();
    } else if (fs.existsSync(queueFile)) {
      try {
        this.scopePrompts = JSON.parse(fs.readFileSync(queueFile, 'utf8'));
      } catch {
        this.scopePrompts = [];
      }
    }
    this.loadScenes();
  }

  private get scenesDir(): string {
    return path.join(this.spatialDir, 'scenes');
  }

  private loadScenes(): void {
    this.scenes = {};
    if (!fs.existsSync(this.scenesDir)) return;
    for (const file of fs.readdirSync(this.scenesDir).filter((f) => f.endsWith('.scene.jsx')).sort()) {
      const text = fs.readFileSync(path.join(this.scenesDir, file), 'utf8').trim();
      this.scenes[sceneIdOf(text) ?? file.replace(/\.scene\.jsx$/, '')] = text;
    }
  }

  /** Save every <Scene> in the JSX, one file each, replacing any scene with the same id */
  public saveScenes(jsx: string): string[] {
    const blocks = sceneBlocks(jsx);
    if (!blocks.length) throw new Error('No <Scene> found. A scene starts with <Scene id="..." at="/world/..." duration={...}>.');
    fs.mkdirSync(this.scenesDir, { recursive: true });
    const ids: string[] = [];
    for (const block of blocks) {
      const id = sceneIdOf(block);
      if (!id) throw new Error('Every <Scene> needs an id="...".');
      if (!/^[A-Za-z0-9_-]+$/.test(id)) throw new Error(`Scene id "${id}" may only use letters, digits, _ and -.`);
      fs.writeFileSync(path.join(this.scenesDir, `${id}.scene.jsx`), block.trim() + '\n', 'utf8');
      this.scenes[id] = block.trim();
      ids.push(id);
    }
    return ids;
  }

  public removeScene(id: string): boolean {
    if (!/^[A-Za-z0-9_-]+$/.test(id)) throw new Error(`Scene id "${id}" may only use letters, digits, _ and -.`);
    const file = path.join(this.scenesDir, `${id}.scene.jsx`);
    const had = Boolean(this.scenes[id]) || fs.existsSync(file);
    if (fs.existsSync(file)) fs.rmSync(file);
    delete this.scenes[id];
    return had;
  }

  public resetWorkspace(): PerceptionBundle {
    if (fs.existsSync(this.spatialDir)) {
      fs.rmSync(this.spatialDir, { recursive: true, force: true });
    }
    this.scopes = structuredClone(DEFAULT_SCOPES);
    this.activeScopeId = '/world';
    this.scopeStack = ['/world'];
    this.scopePrompts = [];
    this.revisions = [];
    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: '/world', verbosity: 'full' });
  }

  public saveToDisk(): void {
    fs.mkdirSync(this.spatialDir, { recursive: true });
    fs.mkdirSync(this.snapshotsDir, { recursive: true });

    // Write each scope as a git-diffable .spatial.jsx page file
    for (const [id, scopeNode] of Object.entries(this.scopes)) {
      const jsxContent = serializeScopeToJSX(scopeNode);
      const filePath = path.join(this.spatialDir, this.scopeIdToFilename(id));
      fs.writeFileSync(filePath, jsxContent + '\n', 'utf8');
    }

    // Write state.json
    const statePayload = {
      activeScopeId: this.activeScopeId,
      scopeStack: this.scopeStack,
      scopes: this.scopes,
      updatedAt: new Date().toISOString(),
    };
    fs.writeFileSync(path.join(this.spatialDir, 'state.json'), JSON.stringify(statePayload, null, 2), 'utf8');

    // Write queue.json (Scope Prompts & Sketch Queue)
    fs.writeFileSync(path.join(this.spatialDir, 'queue.json'), JSON.stringify(this.scopePrompts, null, 2), 'utf8');
  }

  public getActiveScope(): ScopeNode {
    if (!this.scopes[this.activeScopeId]) {
      const firstKey = Object.keys(this.scopes)[0] || '/world';
      this.activeScopeId = firstKey;
    }
    return this.scopes[this.activeScopeId];
  }

  private pushRevision(label: string): string {
    const revId = `rev_${String(this.revisions.length + 1).padStart(2, '0')}`;
    this.revisions.push({
      id: revId,
      label,
      timestamp: new Date().toISOString(),
      activeScopeId: this.activeScopeId,
      scopeStack: [...this.scopeStack],
      scopes: structuredClone(this.scopes),
      scopePrompts: structuredClone(this.scopePrompts),
    });
    if (this.revisions.length > 25) {
      this.revisions.shift();
    }
    return revId;
  }

  /**
   * Projects VerticalLanding onto target floor whenever a VerticalConnector is added/updated,
   * and prunes orphaned VerticalLandings whose source stair was deleted or replaced.
   */
  public syncVerticalConnectors(scopeId: string): void {
    const scope = this.scopes[scopeId];
    if (!scope) return;

    // Collect all active non-landing VerticalConnector IDs across all scopes so orphaned landings are pruned
    const globalActiveConnectors = new Set<string>();
    const localActiveConnectors = new Set<string>();
    for (const sc of Object.values(this.scopes)) {
      for (const f of sc.frames || []) {
        if (f.isVerticalConnector && !f.isLanding) {
          globalActiveConnectors.add(f.id);
          if (sc.id === scopeId) {
            localActiveConnectors.add(f.id);
          }
        }
      }
    }

    // Prune any orphaned landing frames across all scopes
    for (const sc of Object.values(this.scopes)) {
      if (!sc.frames?.length) continue;
      sc.frames = sc.frames.filter((tf) => {
        if (!tf.isLanding) return true;
        const inferredSourceId = tf.sourceId || (tf.id.endsWith('_landing') ? tf.id.slice(0, -'_landing'.length) : undefined);
        if (tf.childScope === scopeId && inferredSourceId && !localActiveConnectors.has(inferredSourceId)) {
          return false;
        }
        if (inferredSourceId && !globalActiveConnectors.has(inferredSourceId)) {
          return false;
        }
        return true;
      });
    }

    for (const f of scope.frames || []) {
      if (f.isVerticalConnector && !f.isLanding && f.toLevel !== undefined) {
        const parentPrefix = scope.parent || scopeId.split('/').slice(0, -1).join('/') || '/world';
        const targetScopeId = f.childScope || `${parentPrefix}/f${f.toLevel}`;
        if (!this.scopes[targetScopeId]) {
          this.scopes[targetScopeId] = {
            id: targetScopeId,
            tag: 'Floor',
            title: humanizeScopeTitle(targetScopeId),
            parent: parentPrefix,
            ghostScope: scopeId,
            level: f.toLevel,
            w: scope.w,
            d: scope.d,
            heightZ: scope.heightZ || 3.2,
            unit: scope.unit || '1m',
            baseBiome: 'INTERIOR_SLAB',
            status: 'ACTIVE',
            regions: [],
            worldEdges: [],
            zones: [],
            routes: [],
            frames: [],
            stickers: [],
            actors: [],
            lights: [],
          };
        }
        const targetScope = this.scopes[targetScopeId];
        if (targetScope) {
          const landingId = `${f.id}_landing`;
          const existingIdx = targetScope.frames.findIndex((tf) => tf.id === landingId || tf.sourceId === f.id);
          const landingFrame: Frame = {
            id: landingId,
            sourceId: f.id,
            x: f.x,
            y: f.y,
            w: f.w,
            d: f.d,
            heightZ: 1.1,
            fill: 'ceiling_cutout_void',
            stroke: 'railing_glass',
            color: '#0284c7',
            enclosure: 'indoor',
            foundation: 'flatten_terrace',
            isVerticalConnector: true,
            isLanding: true,
            fromLevel: f.fromLevel ?? 1,
            toLevel: f.toLevel,
            locked: true,
            childScope: scopeId,
            label: `Landing <- Level ${f.fromLevel ?? 1} (${f.id})`,
          };
          if (existingIdx >= 0) {
            targetScope.frames[existingIdx] = landingFrame;
          } else {
            targetScope.frames.push(landingFrame);
          }
        }
      }
    }
  }

  /**
   * Ensures `targetScopeId` and its ancestor chain exist in `this.scopes` without
   * mutating `this.activeScopeId` or borrowing another scope's root.
   */
  public ensureScope(targetScopeId: string): ScopeNode {
    let resolvedId = (targetScopeId || this.activeScopeId || '/world').trim();
    if (!resolvedId.startsWith('/')) {
      resolvedId = `${this.activeScopeId === '/world' ? '/world' : this.activeScopeId}/${resolvedId}`;
    }

    const parts = resolvedId.split('/').filter(Boolean);
    let currentPath = '';
    for (let i = 0; i < parts.length; i++) {
      const seg = parts[i];
      const prevPath = currentPath || null;
      currentPath = `${currentPath}/${seg}`;
      if (!this.scopes[currentPath]) {
        const floorMatch = /^f(-?\d+)$/i.exec(seg);
        const levelNum = floorMatch ? parseInt(floorMatch[1], 10) : undefined;
        const tag = i === 0 ? 'World' : levelNum !== undefined ? 'Floor' : i === 1 ? 'Building' : 'Scope';

        // Check if a slot in an ancestor scope already defines footprint / label for currentPath
        const existingSlot = findSlotsFor(this.scopes, currentPath)[0]?.frame;
        const parentScope = prevPath ? this.scopes[prevPath] : undefined;
        const siblingShell =
          levelNum !== undefined && parentScope
            ? (parentScope.frames || []).find(
                (f) =>
                  isNestingSlot(f) &&
                  (f.childScope === `${parentScope.id}/f1` ||
                    (Boolean(f.childScope) &&
                      f.childScope!.startsWith(`${parentScope.id}/`) &&
                      /^.+\/f(-?\d+)$/i.test(f.childScope!)))
              )
            : undefined;

        const defaultW = existingSlot
          ? existingSlot.w
          : siblingShell
          ? siblingShell.w
          : levelNum !== undefined && parentScope
          ? parentScope.w
          : i === 0
          ? 100
          : i === 1
          ? 30
          : 20;
        const defaultD = existingSlot
          ? existingSlot.d
          : siblingShell
          ? siblingShell.d
          : levelNum !== undefined && parentScope
          ? parentScope.d
          : i === 0
          ? 100
          : i === 1
          ? 24
          : 15;

        this.scopes[currentPath] = {
          id: currentPath,
          tag,
          title: existingSlot?.label || humanizeScopeTitle(currentPath),
          parent: prevPath,
          level: levelNum,
          w: defaultW,
          d: defaultD,
          heightZ: i === 0 ? 30.0 : 3.2,
          unit: '1m',
          baseBiome: i === 0 ? 'TEMPERATE_GRASSLAND' : 'INTERIOR_SLAB',
          status: 'ACTIVE',
          regions: [],
          worldEdges: [],
          zones: [],
          routes: [],
          frames: [],
          stickers: [],
          actors: [],
          lights: [],
        };
      }
    }
    return this.scopes[resolvedId];
  }

  /**
   * Prunes unused, unlinked empty `/f1` scopes left over when a single-level building
   * is populated directly in its parent scope rather than using multi-floor sub-scopes.
   */
  public pruneOrphanedEmptyFloors(): void {
    for (const [sid, sc] of Object.entries(this.scopes)) {
      const m = /^(.+)\/f1$/i.exec(sid);
      if (!m) continue;
      const parentId = m[1];
      const parentSc = this.scopes[parentId];
      if (!parentSc) continue;

      const isUnfurnishedFloor =
        (sc.regions?.length || 0) +
          (sc.stickers?.length || 0) +
          (sc.actors?.length || 0) +
          (sc.zones?.length || 0) +
          (sc.routes?.length || 0) ===
          0 && (sc.frames || []).every((f) => f.id.startsWith('room_') || f.isLanding);
      if (!isUnfurnishedFloor) continue;

      const slots = findSlotsFor(this.scopes, sid);
      if (slots.length > 0) continue;

      const hasSiblingFloors = Object.keys(this.scopes).some(
        (otherId) => otherId !== sid && otherId.startsWith(`${parentId}/f`) && /^.+\/f(-?\d+)$/i.test(otherId)
      );
      if (hasSiblingFloors) continue;

      const parentHasDirectContent =
        (parentSc.frames?.length || 0) +
          (parentSc.stickers?.length || 0) +
          (parentSc.actors?.length || 0) +
          (parentSc.zones?.length || 0) >
        0;
      if (parentHasDirectContent) {
        delete this.scopes[sid];
        const filePath = path.join(this.spatialDir, this.scopeIdToFilename(sid));
        if (fs.existsSync(filePath)) {
          try {
            fs.rmSync(filePath);
          } catch {
            // ignore
          }
        }
        if (Array.isArray(parentSc.levels) && parentSc.levels.length === 1 && parentSc.levels[0] === 1) {
          parentSc.levels = undefined;
        }
        if (this.activeScopeId === sid) {
          this.activeScopeId = parentId;
        }
      }
    }
  }

  /**
   * Builds and returns the 4-Part Universal Perception Bundle
   */
  public getPerceptionBundle(options: {
    scopeId?: string;
    verbosity?: 'full' | 'delta';
    activeLayer?: LayerId;
    contextLayers?: LayerId[];
    includePng?: boolean;
  } = {}): PerceptionBundle {
    const targetId = options.scopeId || this.activeScopeId;
    const scope = this.scopes[targetId] || this.getActiveScope();
    const ghostScope = scope.ghostScope ? this.scopes[scope.ghostScope] : null;
    const verbosity = options.verbosity || 'full';

    const scoped_jsx = serializeScopeToJSX(scope, {
      activeLayer: options.activeLayer,
      contextLayers: options.contextLayers,
    });
    const ascii_grid = generateAsciiGrid(scope, this.scopePrompts);
    const lintReport = runSpatialLinter(scope, this.scopes);

    const svg_markup = renderScopeToSVG(scope, {
      activeLayer: options.activeLayer,
      contextLayers: options.contextLayers,
      ghostScope,
      scopePrompts: this.scopePrompts,
    });

    let png_base64: string | undefined;
    let snapshot_path: string | undefined;

    if (options.includePng !== false) {
      try {
        const pngBuf = renderScopeToPNG(scope, {
          activeLayer: options.activeLayer,
          contextLayers: options.contextLayers,
          ghostScope,
          scopePrompts: this.scopePrompts,
        });
        png_base64 = pngBuf.toString('base64');
        fs.mkdirSync(this.snapshotsDir, { recursive: true });
        const snapName = `${targetId.replace(/^\/+/, '').replace(/\//g, '_') || 'world'}.png`;
        snapshot_path = path.join(this.snapshotsDir, snapName);
        fs.writeFileSync(snapshot_path, pngBuf);
      } catch {
        // Fallback if headless font/resvg unavailable in environment
      }
    }

    const completed_scopes: string[] = [];
    const pending_empty_scopes: string[] = [];

    for (const [sid, sc] of Object.entries(this.scopes)) {
      const hasContent =
        (sc.regions?.length || 0) +
          (sc.frames?.length || 0) +
          (sc.stickers?.length || 0) +
          (sc.zones?.length || 0) >
        0;
      if (sc.status === 'COMMITTED' && hasContent) {
        completed_scopes.push(sid);
      } else if (!hasContent) {
        pending_empty_scopes.push(`${sid} (empty scope)`);
      } else if (sc.status !== 'COMMITTED') {
        pending_empty_scopes.push(`${sid} (active, uncommitted)`);
      }
    }

    const pending_scope_prompts = this.scopePrompts.filter((p) => p.status !== 'RESOLVED');

    const entities_in_view = [
      ...(scope.frames || []).map((f) => ({
        id: f.id,
        type: f.isVerticalConnector ? 'VerticalConnector' : 'Frame',
        layer: 'L3',
        bounds: [f.x, f.y, f.w, f.d] as [number, number, number, number],
      })),
      ...(scope.zones || []).map((z) => ({
        id: z.id,
        type: 'Zone',
        layer: 'L1',
        bounds: [z.x, z.y, z.w ?? (z.r ? z.r * 2 : 10), z.d ?? (z.r ? z.r * 2 : 10)] as [number, number, number, number],
      })),
      ...(scope.stickers || []).map((s) => {
        const def = STICKER_REGISTRY[s.type] || STICKER_REGISTRY.CUSTOM;
        return {
          id: s.id,
          type: `Sticker:${s.type}`,
          layer: 'L4',
          bounds: [s.x, s.y, s.w ?? def.w, s.d ?? def.d] as [number, number, number, number],
        };
      }),
      ...(scope.actors || []).map((a) => ({
        id: a.id,
        type: `Actor:${a.type}`,
        layer: 'L5',
        bounds: [a.x, a.y, 0.6, 0.6] as [number, number, number, number],
      })),
    ];

    const ready_for_final_hydrate =
      lintReport.errors === 0 &&
      pending_empty_scopes.length === 0 &&
      pending_scope_prompts.length === 0 &&
      lintReport.telemetry.unresolved_borders.length === 0 &&
      lintReport.telemetry.broken_portals_or_stairs.length === 0;

    return {
      protocol: 'SPX_MCP_PERCEPTION_BUNDLE_V1',
      timestamp: new Date().toISOString(),
      verbosity,
      active_scope: targetId,
      scope_stack: [...this.scopeStack],
      scoped_jsx,
      ascii_grid,
      svg_markup,
      png_base64,
      snapshot_path,
      manifest: {
        current_scope: targetId,
        scope_stack: [...this.scopeStack],
        available_components_at_this_zoom:
          targetId === '/world'
            ? ['<Region>', '<WorldEdge>', '<Zone>', '<Route>', '<Building>', '<Frame>', '<Sticker>', '<Pin>']
            : ['<Frame>', '<Portal>', '<VerticalConnector>', '<Route>', '<Zone>', '<Sticker>', '<Actor>', '<Pose>', '<Pathing>', '<Pin>'],
        available_stickers_in_context: Object.keys(STICKER_REGISTRY),
        entities_in_view,
        telemetry: lintReport.telemetry,
        lint: {
          errors: lintReport.errors,
          warnings: lintReport.warnings,
          can_close: lintReport.canClose,
          issues: lintReport.issues,
          checks: lintReport.checks,
        },
        completion_ledger: {
          active_scope: targetId,
          scope_stack: [...this.scopeStack],
          can_close: lintReport.canClose,
          lint_errors: lintReport.errors,
          coverage_pct: 100.0,
          completed_scopes,
          pending_empty_scopes,
          pending_scope_prompts,
          unresolved_world_edges: lintReport.telemetry.unresolved_borders,
          broken_portals_or_stairs: lintReport.telemetry.broken_portals_or_stairs,
          ready_for_final_hydrate,
        },
      },
    };
  }

  // =========================================================================
  // Core 1:1 Commands (CLI & MCP Parity)
  // =========================================================================

  public openScope(targetScopeId: string, options: { activeLayer?: LayerId; contextLayers?: LayerId[] } = {}): PerceptionBundle {
    let resolvedId = targetScopeId.trim();
    if (resolvedId === '..') {
      const curr = this.scopes[this.activeScopeId];
      resolvedId = curr?.parent || '/world';
    } else if (resolvedId.startsWith('#')) {
      const frameId = resolvedId.slice(1);
      const curr = this.scopes[this.activeScopeId];
      const f = curr?.frames?.find((fr) => fr.id === frameId);
      resolvedId = f?.childScope || `${this.activeScopeId === '/world' ? '/world' : this.activeScopeId}/${frameId}`;
    } else if (!resolvedId.startsWith('/')) {
      resolvedId = `${this.activeScopeId === '/world' ? '/world' : this.activeScopeId}/${resolvedId}`;
    }

    this.ensureScope(resolvedId);

    this.activeScopeId = resolvedId;
    const chain: string[] = [];
    let curr: ScopeNode | undefined = this.scopes[resolvedId];
    while (curr) {
      chain.unshift(curr.id);
      curr = curr.parent ? this.scopes[curr.parent] : undefined;
    }
    this.scopeStack = chain;
    this.saveToDisk();

    return this.getPerceptionBundle({
      scopeId: resolvedId,
      verbosity: 'full',
      activeLayer: options.activeLayer,
      contextLayers: options.contextLayers,
    });
  }

  public nextScope(): PerceptionBundle {
    // First check if there is a pending ScopePrompt in the queue
    const nextPrompt = this.scopePrompts.find((p) => p.status === 'PENDING');
    if (nextPrompt && this.scopes[nextPrompt.scopeId]) {
      return this.openScope(nextPrompt.scopeId);
    }

    // Otherwise open the next non-committed scope
    for (const [sid, sc] of Object.entries(this.scopes)) {
      if (sc.status !== 'COMMITTED') {
        return this.openScope(sid);
      }
    }
    return this.openScope(this.activeScopeId);
  }

  public applyJSX(
    jsxString: string,
    options: {
      scopeId?: string;
      mode?: 'merge' | 'replace';
      activeLayer?: LayerId;
      contextLayers?: LayerId[];
    } = {}
  ): PerceptionBundle {
    const parsedElements = parseJSXSnippet(jsxString);
    const rootIdProp =
      !options.scopeId &&
      parsedElements.length === 1 &&
      typeof parsedElements[0]?.props?.id === 'string' &&
      String(parsedElements[0].props.id).startsWith('/')
        ? String(parsedElements[0].props.id)
        : undefined;

    const targetId = options.scopeId || rootIdProp || this.activeScopeId;
    // Never fall back to this.getActiveScope() when targetId does not exist yet!
    const current = this.ensureScope(targetId);
    if (current.locked) {
      throw new Error(`Scope "${targetId}" is locked (Touch-to-Freeze active). Unlock before applying structural edits.`);
    }

    this.pushRevision(`apply on ${targetId}`);
    const updated = applyParsedElementsToScope(current, parsedElements, options.mode || 'merge');
    updated.id = targetId;

    if (isGenericScopeTitle(updated.title, targetId)) {
      const slot = findSlotsFor(this.scopes, targetId)[0]?.frame;
      updated.title = slot?.label || humanizeScopeTitle(targetId);
    }

    this.scopes[targetId] = updated;
    this.syncVerticalConnectors(targetId);
    this.syncNestedSlots(targetId, current);

    // Propagate slot labels to child scope titles if the child still has a generic default title
    for (const f of updated.frames || []) {
      if (f.childScope && f.label && this.scopes[f.childScope]) {
        const childSc = this.scopes[f.childScope];
        if (isGenericScopeTitle(childSc.title, childSc.id)) {
          childSc.title = f.label;
        }
      }
    }

    this.pruneOrphanedEmptyFloors();
    this.saveToDisk();

    return this.getPerceptionBundle({
      scopeId: targetId,
      verbosity: 'delta',
      activeLayer: options.activeLayer,
      contextLayers: options.contextLayers,
    });
  }

  public stampSticker(params: {
    scopeId?: string;
    id?: string;
    type: string;
    x: number;
    y: number;
    facing?: 'N' | 'S' | 'E' | 'W';
    dockedTo?: string;
    poseBase?: string;
  }): PerceptionBundle {
    const targetId = params.scopeId || this.activeScopeId;
    const scope = this.ensureScope(targetId);
    if (scope.locked) {
      throw new Error(`Scope "${targetId}" is locked.`);
    }

    this.pushRevision(`stamp ${params.type} on ${targetId}`);
    const sx = snapToGrid(params.x, 0.25);
    const sy = snapToGrid(params.y, 0.25);

    if (params.type.startsWith('ACTOR_')) {
      const actorId = params.id || `actor_${Date.now().toString().slice(-3)}`;
      let dockedTo = params.dockedTo;
      let poseBase = params.poseBase;
      let finalX = sx;
      let finalY = sy;
      let facing = params.facing || 'S';
      if (!dockedTo) {
        const seatSticker = (scope.stickers || []).find(
          (st) => isSeatingProp(st) && Math.hypot(st.x - sx, st.y - sy) <= 0.45
        );
        if (seatSticker) {
          dockedTo = seatSticker.id;
          if (!poseBase || poseBase === 'IDLE_STAND') poseBase = 'SIT';
          finalX = seatSticker.x;
          finalY = seatSticker.y;
          if (seatSticker.facing) facing = seatSticker.facing;
        }
      }
      const newActor: Actor = {
        id: actorId,
        name: actorId,
        type: params.type,
        x: finalX,
        y: finalY,
        z: dockedTo ? 0.45 : 0,
        facing,
        poseBase: poseBase || (dockedTo ? 'SIT' : 'IDLE_STAND'),
        dockedTo,
        pathingMode: 'PREFER_ROUTES',
        waypoints: [[finalX, finalY]],
      };
      const idx = scope.actors.findIndex((a) => a.id === actorId);
      if (idx >= 0) scope.actors[idx] = newActor;
      else scope.actors.push(newActor);
    } else {
      const stickerId = params.id || `${params.type.toLowerCase().slice(0, 8)}_${Date.now().toString().slice(-3)}`;
      const def = STICKER_REGISTRY[params.type] || STICKER_REGISTRY.CUSTOM;
      const newSticker: Sticker = {
        id: stickerId,
        type: params.type,
        x: sx,
        y: sy,
        w: def.w,
        d: def.d,
        h: def.h,
        facing: params.facing || 'S',
        layer: 'L4',
      };
      const idx = scope.stickers.findIndex((s) => s.id === stickerId);
      if (idx >= 0) scope.stickers[idx] = newSticker;
      else scope.stickers.push(newSticker);
    }

    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: targetId, verbosity: 'delta' });
  }

  public removeNodes(ids: string[], scopeId?: string): PerceptionBundle {
    const targetId = scopeId || this.activeScopeId;
    const scope = this.ensureScope(targetId);
    if (scope.locked) {
      throw new Error(`Scope "${targetId}" is locked.`);
    }

    this.pushRevision(`rm ${ids.join(',')} on ${targetId}`);
    const idSet = new Set(ids);

    // Track removed vertical connector stairs so their landings in other floors are also removed
    const removedConnectorIds = new Set<string>();
    for (const f of scope.frames || []) {
      if (idSet.has(f.id) && f.isVerticalConnector && !f.isLanding && !f.locked) {
        removedConnectorIds.add(f.id);
      }
    }

    scope.regions = (scope.regions || []).filter((r) => !idSet.has(r.id));
    scope.worldEdges = (scope.worldEdges || []).filter((e) => !idSet.has(e.id || ''));
    scope.zones = (scope.zones || []).filter((z) => !idSet.has(z.id));
    scope.routes = (scope.routes || []).filter((rt) => !idSet.has(rt.id));
    // Allow explicit deletion of isLanding frames even when locked: true
    scope.frames = (scope.frames || []).filter((f) => {
      if (f.isLanding && (idSet.has(f.id) || (f.sourceId && idSet.has(f.sourceId)))) {
        return false;
      }
      return !idSet.has(f.id) || f.locked;
    });
    scope.stickers = (scope.stickers || []).filter((s) => !idSet.has(s.id) || s.locked);
    scope.actors = (scope.actors || []).filter((a) => !idSet.has(a.id) || a.locked);
    scope.lights = (scope.lights || []).filter((l) => !idSet.has(l.id));

    // Also remove any landing frames across all scopes matching removedConnectorIds or idSet
    for (const sc of Object.values(this.scopes)) {
      if (!sc.frames?.length) continue;
      sc.frames = sc.frames.filter((tf) => {
        if (!tf.isLanding) return true;
        if (idSet.has(tf.id)) return false;
        const srcId = tf.sourceId || (tf.id.endsWith('_landing') ? tf.id.slice(0, -'_landing'.length) : undefined);
        if (srcId && (removedConnectorIds.has(srcId) || idSet.has(srcId))) return false;
        return true;
      });
    }

    // Allow removing an entire non-root scope path if passed in `ids`
    for (const rawId of ids) {
      if (rawId.startsWith('/') && rawId !== '/world' && this.scopes[rawId] && !this.scopes[rawId].locked) {
        delete this.scopes[rawId];
        const filePath = path.join(this.spatialDir, this.scopeIdToFilename(rawId));
        if (fs.existsSync(filePath)) {
          try {
            fs.rmSync(filePath);
          } catch {
            // ignore
          }
        }
        if (this.activeScopeId === rawId) {
          this.activeScopeId = scope.id && this.scopes[scope.id] ? scope.id : '/world';
        }
      }
    }

    this.syncVerticalConnectors(targetId);
    this.pruneOrphanedEmptyFloors();
    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: this.scopes[targetId] ? targetId : this.activeScopeId, verbosity: 'delta' });
  }

  public setWorldEdge(params: {
    scopeId?: string;
    from: string;
    to: string;
    access: 'ACCESSIBLE' | 'INACCESSIBLE' | 'CHOKEPOINT';
    barrier?: string;
    corridor?: string;
  }): PerceptionBundle {
    const targetId = params.scopeId || '/world';
    const scope = this.ensureScope(targetId);
    this.pushRevision(`edge ${params.from}->${params.to}`);

    const existingIdx = scope.worldEdges.findIndex(
      (e) =>
        (e.from === params.from && e.to === params.to) ||
        (e.from === params.to && e.to === params.from)
    );
    const edgeObj = {
      id: `edge_${params.from}_${params.to}`,
      from: params.from,
      to: params.to,
      access: params.access,
      barrier: params.barrier,
      corridor: params.corridor,
    };

    if (existingIdx >= 0) {
      scope.worldEdges[existingIdx] = edgeObj;
    } else {
      scope.worldEdges.push(edgeObj);
    }

    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: targetId, verbosity: 'delta' });
  }

  public scaffoldBuilding(params: {
    scopePath: string;
    title?: string;
    type?: 'home' | 'multiplex';
    floors?: number[];
    footprint?: [number, number];
    rooms?: string[];
  }): PerceptionBundle {
    this.pushRevision(`scaffold ${params.scopePath}`);
    const [w, d] = params.footprint || [16, 12];
    const floors = params.floors || [1, 2];
    const rooms = params.rooms || ['lobby', 'kitchen', 'office'];
    const parentId = params.scopePath.split('/').slice(0, -1).join('/') || '/world';
    const baseName = params.scopePath.split('/').pop() || 'building';
    const cleanTitle = params.title || humanizeScopeTitle(params.scopePath);

    // Create a slot frame for EVERY floor in the building shell so upper floors bind to the shell (w x d), not the lot!
    const shellFrames: Frame[] = floors.map((lvl, idx) => ({
      id: idx === 0 ? `${baseName}_shell` : `${baseName}_shell_f${lvl}`,
      x: 4,
      y: 4,
      w,
      d,
      heightZ: idx === 0 ? floors.length * 3.2 : 3.2,
      elevationZ: +(idx * 3.2).toFixed(2),
      fill: 'concrete_pad',
      stroke: 'wall_brick_exterior',
      enclosure: 'indoor',
      foundation: 'flatten_terrace',
      childScope: `${params.scopePath}/f${lvl}`,
      portals:
        idx === 0
          ? [
              {
                id: 'main_entry',
                stitchId: 'main_entry',
                edge: 'S',
                offset: w / 2,
                width: 2.0,
                type: 'DOOR_DOUBLE_GLASS',
                stitchTo: `${params.scopePath}/f${lvl}#main_entry`,
              },
            ]
          : [],
    }));

    // Create building shell scope
    this.scopes[params.scopePath] = {
      id: params.scopePath,
      tag: 'Building',
      title: cleanTitle,
      parent: parentId,
      levels: floors,
      w: w + 8,
      d: d + 8,
      heightZ: floors.length * 3.2,
      unit: '1m',
      baseBiome: 'TEMPERATE_GRASSLAND',
      status: 'COMMITTED',
      regions: [],
      worldEdges: [],
      zones: [],
      routes: [],
      frames: shellFrames,
      stickers: [],
      actors: [],
      lights: [],
    };

    // Create floor scopes and link stairs
    floors.forEach((lvl, idx) => {
      const floorScopeId = `${params.scopePath}/f${lvl}`;
      const prevFloorId = idx > 0 ? `${params.scopePath}/f${floors[idx - 1]}` : undefined;
      const nextLvl = idx < floors.length - 1 ? floors[idx + 1] : undefined;

      const roomW = +(w / Math.max(1, rooms.length)).toFixed(2);
      const floorFrames: Frame[] = rooms.map((rmName, rIdx) => ({
        id: `room_${rmName}_${lvl}`,
        x: +(rIdx * roomW).toFixed(2),
        y: 0,
        w: roomW,
        d,
        heightZ: 3.0,
        fill: rmName.includes('bath') ? 'tile_hex_white' : rmName.includes('kitchen') ? 'tile_ceramic' : 'hardwood_oak',
        stroke: 'wall_drywall',
        enclosure: 'indoor',
        foundation: 'flatten_terrace',
        portals: [
          rIdx === 0 && idx === 0
            ? { id: 'main_entry', stitchId: 'main_entry', edge: 'S', offset: +(roomW / 2).toFixed(2), width: 2.0, type: 'DOOR_DOUBLE_GLASS', stitchTo: `${params.scopePath}#main_entry` }
            : { id: `door_${rmName}_${lvl}`, edge: 'S', offset: +(roomW / 2).toFixed(2), width: 1.0, type: 'DOOR_HINGED' },
        ],
      }));

      if (nextLvl !== undefined) {
        floorFrames.push({
          id: `stairs_f${lvl}_to_f${nextLvl}`,
          x: 1,
          y: 1,
          w: 2.0,
          d: 4.0,
          heightZ: 3.0,
          fill: 'stair_treads',
          stroke: 'railing_steel',
          enclosure: 'indoor',
          foundation: 'flatten_terrace',
          isVerticalConnector: true,
          connectorType: 'STAIRS_STRAIGHT',
          fromLevel: lvl,
          toLevel: nextLvl,
          childScope: `${params.scopePath}/f${nextLvl}`,
        });
      }

      this.scopes[floorScopeId] = {
        id: floorScopeId,
        tag: 'Floor',
        level: lvl,
        title: `${cleanTitle} — Floor ${lvl}`,
        parent: params.scopePath,
        ghostScope: prevFloorId,
        w,
        d,
        heightZ: 3.0,
        unit: '1m',
        baseBiome: 'INTERIOR_SLAB',
        status: 'ACTIVE',
        regions: [],
        worldEdges: [],
        zones: [],
        routes: [],
        frames: floorFrames,
        stickers: [],
        actors: [],
        lights: [],
      };
    });

    for (const lvl of floors) {
      this.syncVerticalConnectors(`${params.scopePath}/f${lvl}`);
    }

    return this.openScope(`${params.scopePath}/f${floors[0]}`);
  }

  public closeScope(): PerceptionBundle {
    const current = this.getActiveScope();
    const lint = runSpatialLinter(current, this.scopes);
    if (!lint.canClose) {
      throw new Error(
        `Cannot close scope "${current.id}": ${lint.errors} active lint error(s): ${lint.issues
          .map((i) => `[${i.code}] ${i.msg}`)
          .join('; ')}`
      );
    }

    current.status = 'COMMITTED';
    if (current.parent && this.scopes[current.parent]) {
      this.activeScopeId = current.parent;
      this.scopeStack.pop();
    }
    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: this.activeScopeId, verbosity: 'full' });
  }

  public createSnapshot(label = 'manual_checkpoint'): { revisionId: string; totalRevisions: number } {
    const revId = this.pushRevision(label);
    return { revisionId: revId, totalRevisions: this.revisions.length };
  }

  public rollbackSnapshot(revisionId?: string): PerceptionBundle {
    if (this.revisions.length === 0) {
      throw new Error('No snapshots available to roll back.');
    }
    const target = revisionId
      ? this.revisions.find((r) => r.id === revisionId)
      : this.revisions[this.revisions.length - 1];
    if (!target) {
      throw new Error(`Snapshot "${revisionId}" not found.`);
    }

    this.scopes = structuredClone(target.scopes);
    this.activeScopeId = target.activeScopeId;
    this.scopeStack = [...target.scopeStack];
    this.scopePrompts = structuredClone(target.scopePrompts);
    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: this.activeScopeId, verbosity: 'full' });
  }

  /**
   * Children bound to slots in this scope inherit the slot geometry: when an edit moves, resizes
   * or turns a slot (or adds one), its child is refitted to match. Slots the edit left alone are
   * untouched, so an open size mismatch stays for the linter and `spx fit` to resolve. Frozen
   * children are never refitted.
   */
  public syncNestedSlots(scopeId: string, before?: ScopeNode): string[] {
    const scope = this.scopes[scopeId];
    if (!scope) return [];
    const was = new Map((before?.frames || []).map((f) => [f.id, f]));
    const reshaped = (f: Frame) => {
      const p = was.get(f.id);
      return !p || p.childScope !== f.childScope || p.x !== f.x || p.y !== f.y || p.w !== f.w || p.d !== f.d || (p.rotation ?? 0) !== (f.rotation ?? 0);
    };
    const refitted: string[] = [];
    for (const f of scope.frames || []) {
      if (!isNestingSlot(f) || !f.childScope || (before && !reshaped(f))) continue;
      const child = this.scopes[f.childScope];
      const placement = child && !isFrozen(child) ? resolvePlacement(this.scopes, child.id) : null;
      if (!placement || placement.parentId !== scopeId || placement.slotId !== f.id) continue;
      const want = inheritedSize(placement);
      if (Math.abs(want.w - child.w) > 0.05 || Math.abs(want.d - child.d) > 0.05) {
        this.scopes[child.id] = refitScopeContent(child, want.w, want.d);
        refitted.push(child.id);
      }
    }
    return refitted;
  }

  /**
   * spx fit: make a scope and its slot agree.
   *  - to 'slot' (default): the scope inherits its slot's geometry and its content is refitted.
   *  - to 'scope': the slot is resized around its center to the scope's current size.
   */
  public fitScope(scopeId?: string, options: { to?: 'slot' | 'scope' } = {}): PerceptionBundle {
    const id = scopeId || this.activeScopeId;
    const child = this.scopes[id];
    if (!child) throw new Error(`Unknown scope "${id}".`);
    const placement = resolvePlacement(this.scopes, id);
    if (!placement) throw new Error(`Scope "${id}" is not bound to a parent slot; add scopeLink="${id}" to the Frame it occupies.`);

    this.pushRevision(`fit ${id}`);
    if (options.to === 'scope') {
      if (!placement.slotId) throw new Error(`Scope "${id}" fills its parent footprint; resize the parent instead.`);
      const parent = this.scopes[placement.parentId];
      const slot = parent.frames.find((f) => f.id === placement.slotId)!;
      if (parent.locked || slot.locked) {
        throw new Error(`Slot "${slot.id}" in ${parent.id} is locked (Touch-to-Freeze).`);
      }
      const quarter = placement.rotation === 90 || placement.rotation === 270;
      const w = quarter ? child.d : child.w;
      const d = quarter ? child.w : child.d;
      slot.x = +(slot.x + (slot.w - w) / 2).toFixed(3);
      slot.y = +(slot.y + (slot.d - d) / 2).toFixed(3);
      slot.w = w;
      slot.d = d;
    } else {
      if (isFrozen(child)) throw new Error(`Scope "${id}" or some of its content is locked (Touch-to-Freeze); unlock before refitting.`);
      const want = inheritedSize(placement);
      this.scopes[id] = refitScopeContent(child, want.w, want.d);
    }
    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: id, verbosity: 'delta' });
  }

  public setLock(targetId: string, locked = true): PerceptionBundle {
    if (this.scopes[targetId]) {
      this.scopes[targetId].locked = locked;
    } else {
      const scope = this.getActiveScope();
      const frame = scope.frames.find((f) => f.id === targetId);
      if (frame) frame.locked = locked;
      const sticker = scope.stickers.find((s) => s.id === targetId);
      if (sticker) sticker.locked = locked;
    }
    this.saveToDisk();
    return this.getPerceptionBundle({ scopeId: this.activeScopeId, verbosity: 'delta' });
  }

  // =========================================================================
  // Scope Prompts & Sketch Check-In Queue Operations
  // =========================================================================

  public addScopePrompt(promptInput: {
    scopeId?: string;
    bounds: { x: number; y: number; w: number; d: number };
    shape?: 'box' | 'circle' | 'freehand';
    prompt: string;
    sourcePanel?: '2D' | '3D';
    layer?: string;
    materialHint?: string;
    sketchPoints?: Array<[number, number]>;
    cameraBookmark?: { pos: [number, number, number]; yaw: number; pitch: number; fov: number };
  }): ScopePrompt {
    const newItem: ScopePrompt = {
      id: `sp_${Date.now().toString().slice(-5)}`,
      scopeId: promptInput.scopeId || this.activeScopeId,
      bounds: {
        x: +promptInput.bounds.x.toFixed(2),
        y: +promptInput.bounds.y.toFixed(2),
        w: +Math.max(0.5, promptInput.bounds.w).toFixed(2),
        d: +Math.max(0.5, promptInput.bounds.d).toFixed(2),
      },
      shape: promptInput.shape || 'box',
      prompt: promptInput.prompt,
      status: 'PENDING',
      sourcePanel: promptInput.sourcePanel || '2D',
      layer: promptInput.layer || 'L4',
      materialHint: promptInput.materialHint,
      sketchPoints: promptInput.sketchPoints,
      cameraBookmark: promptInput.cameraBookmark,
      createdAt: new Date().toISOString(),
    };
    this.scopePrompts.push(newItem);
    this.saveToDisk();
    return newItem;
  }

  public fulfillScopePrompt(promptId: string): { prompt: ScopePrompt; bundle: PerceptionBundle } {
    const item = this.scopePrompts.find((p) => p.id === promptId);
    if (!item) {
      throw new Error(`ScopePrompt "${promptId}" not found in queue.`);
    }

    const scope = this.scopes[item.scopeId] || this.getActiveScope();
    this.pushRevision(`fulfill ${promptId}`);

    const text = item.prompt.toLowerCase();
    const { x, y, w, d } = item.bounds;
    const cx = +(x + w / 2).toFixed(2);
    const cy = +(y + d / 2).toFixed(2);
    const uid = Date.now().toString().slice(-3);
    const summaryParts: string[] = [];

    // 1. If the prompt contains direct JSX tags (<Frame ...>, <Sticker ...>, <UsePrefab ...>, etc.), parse & apply directly
    if (item.prompt.includes('<') && item.prompt.includes('>')) {
      const parsed = parseJSXSnippet(item.prompt);
      if (parsed.length > 0) {
        this.scopes[scope.id] = applyParsedElementsToScope(scope, parsed, 'merge');
        this.syncVerticalConnectors(scope.id);
        summaryParts.push(`Applied ${parsed.length} JSX element(s)`);
      }
    }

    // 2. Check if prompt references a built-in Prefab from PREFAB_REGISTRY
    for (const prefabKey of Object.keys(PREFAB_REGISTRY)) {
      if (text.includes(prefabKey.toLowerCase()) || text.includes(prefabKey.replace(/_/g, ' ').toLowerCase())) {
        this.managePrefab({
          action: 'stamp',
          scopeId: scope.id,
          src: prefabKey,
          id: `${prefabKey}_${uid}`,
          x,
          y,
        });
        summaryParts.push(`<UsePrefab src="${prefabKey}" x={${x}} y={${y}} />`);
      }
    }

    // 3. Check if prompt explicitly names any STICKER_REGISTRY enum (e.g., FURN_DESK_EXEC, PLUMBING_SHOWER_GLASS)
    for (const stKey of Object.keys(STICKER_REGISTRY)) {
      if (stKey !== 'CUSTOM' && item.prompt.toUpperCase().includes(stKey)) {
        const stId = `${stKey.toLowerCase()}_${uid}`;
        scope.stickers.push({
          id: stId,
          type: stKey,
          x: cx,
          y: cy,
          facing: 'S',
          layer: 'L4',
        });
        summaryParts.push(`<Sticker id="${stId}" type="${stKey}" x={${cx}} y={${cy}} />`);
      }
    }

    // Check if user requested a room / frame or floor material
    if (
      text.includes('room') ||
      text.includes('bath') ||
      text.includes('kitchen') ||
      text.includes('office') ||
      text.includes('patio') ||
      text.includes('deck') ||
      item.materialHint
    ) {
      const fillMat =
        item.materialHint ||
        (text.includes('bath') || text.includes('hex')
          ? 'tile_hex_white'
          : text.includes('marble')
          ? 'marble_white'
          : text.includes('carpet')
          ? 'carpet_plush'
          : text.includes('grass')
          ? 'grass_lawn'
          : text.includes('patio') || text.includes('stone')
          ? 'stone_flagstone'
          : 'hardwood_oak');
      const isOutdoor = text.includes('patio') || text.includes('deck') || text.includes('lawn');
      const frameId = `frame_${uid}`;
      scope.frames.push({
        id: frameId,
        x,
        y,
        w: Math.max(2, w),
        d: Math.max(2, d),
        heightZ: isOutdoor ? 1.1 : 3.0,
        fill: fillMat,
        stroke: isOutdoor ? 'railing_glass' : 'wall_drywall',
        enclosure: isOutdoor ? 'outdoor_deck' : 'indoor',
        foundation: 'flatten_terrace',
        portals: isOutdoor ? [] : [{ id: `door_${uid}`, edge: 'S', offset: +(w / 2).toFixed(2), width: 1.0, type: 'DOOR_HINGED' }],
      });
      summaryParts.push(`<Frame id="${frameId}" fill="${fillMat}" />`);
    }

    // Check for PCG Zone requests
    if (text.includes('zone') || text.includes('parking') || text.includes('suburb') || text.includes('farm') || text.includes('cubicle')) {
      const zType = text.includes('parking')
        ? 'TRANSIT_PARKING_LOT'
        : text.includes('farm')
        ? 'AGRICULTURE_FARMLAND'
        : text.includes('cubicle')
        ? 'INTERIOR_CUBICLES'
        : 'URBAN_COMMERCIAL_CORE';
      const zId = `zone_${uid}`;
      scope.zones.push({
        id: zId,
        shape: 'box',
        x,
        y,
        w: Math.max(2, w),
        d: Math.max(2, d),
        zoneType: zType,
        color: '#38bdf8',
        pcgDensity: 0.85,
      });
      summaryParts.push(`<Zone id="${zId}" zoneType="${zType}" />`);
    }

    // Check for furniture / stickers / actors in the prompt
    if (text.includes('sofa') || text.includes('lounge') || text.includes('couch')) {
      const sId = `sofa_${uid}`;
      scope.stickers.push({ id: sId, type: 'FURN_SOFA_3SEAT', x: cx, y: +(cy + 0.4).toFixed(2), facing: 'N', layer: 'L4' });
      summaryParts.push(`<Sticker id="${sId}" type="FURN_SOFA_3SEAT" />`);
    }
    if (text.includes('coffee table') || text.includes('table')) {
      const tId = `table_${uid}`;
      const tType = text.includes('dining') ? 'FURN_DINING_TABLE' : 'FURN_COFFEE_TABLE';
      scope.stickers.push({ id: tId, type: tType, x: cx, y: +(cy - 0.5).toFixed(2), facing: 'S', layer: 'L4' });
      summaryParts.push(`<Sticker id="${tId}" type="${tType}" />`);
    }
    if (text.includes('desk') || text.includes('workstation')) {
      const dId = `desk_${uid}`;
      const cId = `chair_${uid}`;
      scope.stickers.push({ id: dId, type: 'FURN_DESK', x: cx, y: cy, facing: 'S', layer: 'L4' });
      scope.stickers.push({ id: cId, type: 'FURN_CHAIR_SWIVEL', x: cx, y: +(cy - 0.65).toFixed(2), facing: 'S', layer: 'L4', tuckedUnder: dId });
      summaryParts.push(`<Sticker id="${dId}" type="FURN_DESK" /> + <Sticker id="${cId}" />`);
    }
    if (text.includes('bed') || text.includes('suite')) {
      const bId = `bed_${uid}`;
      scope.stickers.push({ id: bId, type: 'FURN_BED_QUEEN', x: cx, y: cy, facing: 'S', layer: 'L4' });
      summaryParts.push(`<Sticker id="${bId}" type="FURN_BED_QUEEN" />`);
    }
    if (text.includes('toilet') || text.includes('bath')) {
      const tlId = `toilet_${uid}`;
      const tbId = `tub_${uid}`;
      scope.stickers.push({ id: tlId, type: 'PLUMBING_TOILET', x: +(x + 0.8).toFixed(2), y: +(y + 0.7).toFixed(2), facing: 'S', layer: 'L4' });
      scope.stickers.push({ id: tbId, type: 'PLUMBING_BATHTUB', x: +(x + w - 1.1).toFixed(2), y: +(y + 0.8).toFixed(2), facing: 'S', layer: 'L4' });
      summaryParts.push(`<Sticker id="${tlId}" /> + <Sticker id="${tbId}" />`);
    }
    if (text.includes('fridge') || text.includes('kitchen')) {
      const frId = `fridge_${uid}`;
      const ctId = `counter_${uid}`;
      scope.stickers.push({ id: frId, type: 'KITCHEN_FRIDGE', x: +(x + 0.7).toFixed(2), y: cy, facing: 'S', layer: 'L4' });
      scope.stickers.push({ id: ctId, type: 'KITCHEN_COUNTER', x: cx, y: cy, facing: 'N', layer: 'L4' });
      summaryParts.push(`<Sticker id="${frId}" /> + <Sticker id="${ctId}" />`);
    }
    if (text.includes('tree') || text.includes('pine') || text.includes('plant') || text.includes('oak')) {
      const trId = `tree_${uid}`;
      const trType = text.includes('oak') ? 'EXT_TREE_OAK' : 'EXT_TREE_PINE';
      scope.stickers.push({ id: trId, type: trType, x: +(x + 0.8).toFixed(2), y: +(y + 0.8).toFixed(2), facing: 'S', layer: 'L4' });
      summaryParts.push(`<Sticker id="${trId}" type="${trType}" />`);
    }
    if (text.includes('chair') && !text.includes('desk')) {
      const chId = `chair_${uid}`;
      scope.stickers.push({ id: chId, type: 'FURN_CHAIR_SWIVEL', x: +(cx + 0.6).toFixed(2), y: cy, facing: 'N', layer: 'L4' });
      summaryParts.push(`<Sticker id="${chId}" type="FURN_CHAIR_SWIVEL" />`);
    }
    if (text.includes('person') || text.includes('actor') || text.includes('collaborator') || text.includes('guard') || text.includes('seated')) {
      const actId = `npc_${uid}`;
      const nearSofa = scope.stickers.find((s) => s.type.startsWith('FURN_SOFA') || s.type.startsWith('FURN_CHAIR'));
      const dockSocket = nearSofa
        ? nearSofa.type === 'FURN_SOFA_3SEAT'
          ? `${nearSofa.id}#seat_right`
          : `${nearSofa.id}#seat_0`
        : undefined;
      scope.actors.push({
        id: actId,
        name: `Agent NPC (${actId})`,
        type: 'ACTOR_PERSON',
        x: nearSofa ? +(nearSofa.x + 0.65).toFixed(2) : cx,
        y: nearSofa ? nearSofa.y : cy,
        z: dockSocket ? 0.45 : 0,
        facing: 'N',
        poseBase: dockSocket ? 'SIT_RELAXED' : 'IDLE_STAND',
        dockedTo: dockSocket,
        pathingMode: 'PREFER_ROUTES',
        waypoints: [[cx, cy]],
      });
      summaryParts.push(`<Actor id="${actId}" pose="${dockSocket ? 'SIT_RELAXED' : 'IDLE_STAND'}" />`);
    }

    // Fallback if prompt is general
    if (summaryParts.length === 0) {
      const stId = `custom_${uid}`;
      scope.stickers.push({
        id: stId,
        type: 'FURN_DESK',
        x: cx,
        y: cy,
        facing: 'S',
        layer: 'L4',
        meta: { assetPrompt: item.prompt, shape3d: 'cube', scale3d: [Math.min(2.0, w), Math.min(1.2, d), 0.8] },
      });
      summaryParts.push(`<Sticker id="${stId}" assetPrompt="${item.prompt}" />`);
    }

    // If prompt came with a 3D cameraBookmark, also ensure a <Pin type="CAMERA_VIEW"> exists
    if (item.cameraBookmark) {
      const camPin: Pin = {
        id: `cam_${item.id}`,
        type: 'CAMERA_VIEW',
        x: +item.cameraBookmark.pos[0].toFixed(2),
        y: +item.cameraBookmark.pos[2].toFixed(2),
        z: +item.cameraBookmark.pos[1].toFixed(2),
        elevationZ: +item.cameraBookmark.pos[1].toFixed(2),
        yaw: Math.round(item.cameraBookmark.yaw),
        pitch: Math.round(item.cameraBookmark.pitch),
        fov: Math.round(item.cameraBookmark.fov),
        label: `Cam (${item.id})`,
      };
      scope.lights.push(camPin);
    }

    item.status = 'RESOLVED';
    item.resolvedAt = new Date().toISOString();
    item.resolutionSummary = `Agent Check-In fulfilled in ${item.scopeId}: mounted ${summaryParts.join(', ')}`;
    this.saveToDisk();

    return {
      prompt: item,
      bundle: this.getPerceptionBundle({ scopeId: item.scopeId, verbosity: 'delta' }),
    };
  }

  public fulfillAllPendingPrompts(): { resolvedCount: number; summaries: string[]; bundle: PerceptionBundle } {
    const pending = this.scopePrompts.filter((p) => p.status !== 'RESOLVED');
    const summaries: string[] = [];
    for (const p of pending) {
      const res = this.fulfillScopePrompt(p.id);
      if (res.prompt.resolutionSummary) summaries.push(res.prompt.resolutionSummary);
    }
    return {
      resolvedCount: pending.length,
      summaries,
      bundle: this.getPerceptionBundle({ scopeId: this.activeScopeId, verbosity: 'full' }),
    };
  }

  // =========================================================================
  // Extended Full-Operation Backend Methods (Master Plan §1–§15)
  // =========================================================================

  public getScope(scopeId: string): ScopeNode | undefined {
    return this.scopes[scopeId];
  }

  /**
   * Batch apply JSX across multiple scopes in a single atomic transaction (§10.Part2.1)
   */
  public batchApplyJSX(jsxString: string): { updatedScopes: string[]; bundle: PerceptionBundle } {
    this.pushRevision('batch apply');
    const elements = parseJSXSnippet(jsxString);
    const updatedScopes: string[] = [];

    const isScopeContainerTag = (tag: string) =>
      tag === 'Scope' ||
      tag === 'World' ||
      tag === 'Floor' ||
      tag === 'Building' ||
      tag === 'Place' ||
      tag === 'Room' ||
      tag === 'Lot' ||
      tag === 'Interior';

    const applyElementList = (els: typeof elements) => {
      for (const el of els) {
        if (el.tag === 'Batch') {
          applyElementList(el.children);
        } else if (isScopeContainerTag(el.tag) && el.props.id && String(el.props.id).startsWith('/')) {
          const sid = String(el.props.id);
          const targetScope = this.ensureScope(sid);
          if (targetScope.locked) {
            throw new Error(`Scope "${sid}" is locked (Touch-to-Freeze).`);
          }
          const scopeMode = el.props.mode === 'replace' ? 'replace' : 'merge';
          const updated = applyParsedElementsToScope(targetScope, [el], scopeMode);
          updated.id = sid;
          if (isGenericScopeTitle(updated.title, sid)) {
            const slot = findSlotsFor(this.scopes, sid)[0]?.frame;
            updated.title = slot?.label || humanizeScopeTitle(sid);
          }
          this.scopes[sid] = updated;
          this.syncVerticalConnectors(sid);
          this.syncNestedSlots(sid, targetScope);
          if (!updatedScopes.includes(sid)) updatedScopes.push(sid);
        } else {
          const curr = this.getActiveScope();
          const updated = applyParsedElementsToScope(curr, [el], 'merge');
          updated.id = curr.id;
          this.scopes[curr.id] = updated;
          this.syncVerticalConnectors(curr.id);
          this.syncNestedSlots(curr.id, curr);
          if (!updatedScopes.includes(curr.id)) updatedScopes.push(curr.id);
        }
      }
    };

    applyElementList(elements);
    this.pruneOrphanedEmptyFloors();
    this.saveToDisk();
    return {
      updatedScopes,
      bundle: this.getPerceptionBundle({ scopeId: updatedScopes[0] || this.activeScopeId, verbosity: 'delta' }),
    };
  }

  /**
   * Automatically synthesizes natural <WorldEdge> relationships for undeclared adjacent Voronoi regions (§6.4.3)
   */
  public autofillWorldEdges(scopeId = '/world'): { synthesizedEdges: number; bundle: PerceptionBundle } {
    const scope = this.scopes[scopeId] || this.getActiveScope();
    this.pushRevision(`autofill edges on ${scope.id}`);
    const regions = scope.regions || [];
    let count = 0;

    for (let i = 0; i < regions.length; i++) {
      for (let j = i + 1; j < regions.length; j++) {
        const rA = regions[i];
        const rB = regions[j];
        const exists = (scope.worldEdges || []).some(
          (e) =>
            ((e.from === rA.id && e.to === rB.id) || (e.from === rB.id && e.to === rA.id)) &&
            e.access !== 'UNDECLARED'
        );
        if (!exists) {
          const isMountain = rA.biome.includes('ALPINE') || rB.biome.includes('ALPINE');
          const isOcean = rA.biome.includes('OCEAN') || rB.biome.includes('OCEAN');
          scope.worldEdges.push({
            id: `edge_${rA.id}_${rB.id}`,
            from: rA.id,
            to: rB.id,
            access: isMountain ? 'CHOKEPOINT' : isOcean ? 'INACCESSIBLE' : 'ACCESSIBLE',
            barrier: isMountain ? 'CLIFF_ESCARPMENT' : isOcean ? 'OCEAN_STRAIT' : undefined,
            corridor: isMountain ? 'MOUNTAIN_TUNNEL' : isOcean ? undefined : 'DIRT_TRAIL',
          });
          count++;
        }
      }
    }

    this.saveToDisk();
    return {
      synthesizedEdges: count,
      bundle: this.getPerceptionBundle({ scopeId: scope.id, verbosity: 'delta' }),
    };
  }

  /**
   * Stamps or saves a reusable <UsePrefab> template (§1.3 & §13.4)
   */
  public managePrefab(params: {
    action: 'list' | 'stamp' | 'save';
    scopeId?: string;
    src?: string;
    id?: string;
    x?: number;
    y?: number;
    mirror?: 'NONE' | 'X' | 'Y' | 'XY';
    overrides?: Record<string, any>;
  }): { prefabs: typeof PREFAB_REGISTRY; bundle?: PerceptionBundle } {
    if (params.action === 'list') {
      return { prefabs: PREFAB_REGISTRY };
    }

    const targetId = params.scopeId || this.activeScopeId;
    const scope = this.scopes[targetId] || this.getActiveScope();

    if (params.action === 'save') {
      const prefabId = params.id || params.src || `custom_${scope.id.split('/').pop()}`;
      PREFAB_REGISTRY[prefabId] = {
        id: prefabId,
        label: `Custom Prefab: ${prefabId}`,
        description: `Saved from ${scope.id}`,
        w: scope.w,
        d: scope.d,
        jsx: serializeScopeToJSX(scope),
      };
      return { prefabs: PREFAB_REGISTRY, bundle: this.getPerceptionBundle({ scopeId: targetId, verbosity: 'delta' }) };
    }

    const src = params.src || 'standard_hotel_suite';
    const instId = params.id || `${src}_${Date.now().toString().slice(-3)}`;
    const jsx = `<UsePrefab id="${instId}" src="${src}" x={${params.x ?? 0}} y={${params.y ?? 0}} mirror="${params.mirror || 'NONE'}"${
      params.overrides ? ` overrides={${JSON.stringify(params.overrides)}}` : ''
    } />`;
    const bundle = this.applyJSX(jsx, { scopeId: targetId, mode: 'merge' });
    return { prefabs: PREFAB_REGISTRY, bundle };
  }

  /**
   * Manages vertical building levels: list, add, or clone floors (§1.3 manage_levels)
   */
  public manageLevels(params: {
    buildingScopeId?: string;
    action: 'list' | 'add' | 'clone';
    level?: number;
    fromLevel?: number;
    toLevel?: number;
  }): { levels: number[]; createdScopeId?: string; bundle: PerceptionBundle } {
    const bldgId =
      params.buildingScopeId ||
      (this.scopes[this.activeScopeId]?.tag === 'Building'
        ? this.activeScopeId
        : this.scopes[this.activeScopeId]?.parent || '/world/plaza_hotel');
    const bldg = this.scopes[bldgId] || this.getActiveScope();

    if (!bldg.levels) bldg.levels = [1, 2];

    if (params.action === 'list') {
      return {
        levels: bldg.levels,
        bundle: this.getPerceptionBundle({ scopeId: bldg.id, verbosity: 'delta' }),
      };
    }

    this.pushRevision(`level ${params.action} on ${bldg.id}`);
    const targetLvl = params.toLevel ?? params.level ?? Math.max(...bldg.levels) + 1;
    const newScopeId = `${bldg.id}/f${targetLvl}`;
    const baseName = bldg.id.split('/').pop() || 'building';
    const baseShell = (bldg.frames || []).find(
      (f) =>
        isNestingSlot(f) &&
        (f.childScope === `${bldg.id}/f1` ||
          (Boolean(f.childScope) && f.childScope!.startsWith(`${bldg.id}/f`)))
    );
    const shellW = baseShell ? baseShell.w : bldg.w;
    const shellD = baseShell ? baseShell.d : bldg.d;

    if (params.action === 'clone') {
      const srcLvl = params.fromLevel ?? 1;
      const srcScope = this.scopes[`${bldg.id}/f${srcLvl}`] || this.getActiveScope();
      const cloned = structuredClone(srcScope);
      cloned.id = newScopeId;
      cloned.tag = 'Floor';
      cloned.level = targetLvl;
      cloned.title = `${humanizeScopeTitle(bldg.id)} — Floor ${targetLvl}`;
      cloned.ghostScope = `${bldg.id}/f${srcLvl}`;
      cloned.status = 'ACTIVE';
      this.scopes[newScopeId] = cloned;
    } else {
      this.scopes[newScopeId] = {
        id: newScopeId,
        tag: 'Floor',
        level: targetLvl,
        title: `${humanizeScopeTitle(bldg.id)} — Floor ${targetLvl}`,
        parent: bldg.id,
        ghostScope: `${bldg.id}/f${targetLvl - 1}`,
        w: shellW,
        d: shellD,
        heightZ: 3.0,
        unit: '1m',
        baseBiome: 'INTERIOR_SLAB',
        status: 'ACTIVE',
        regions: [],
        worldEdges: [],
        zones: [],
        brushRegions: [],
        routes: [],
        frames: [],
        stickers: [],
        prefabs: [],
        actors: [],
        lights: [],
        timelines: [],
      };
    }

    // Ensure the building has an upper-floor slot frame matching the shell footprint
    if (baseShell && !(bldg.frames || []).some((f) => f.childScope === newScopeId)) {
      bldg.frames.push({
        id: `${baseName}_shell_f${targetLvl}`,
        x: baseShell.x,
        y: baseShell.y,
        w: shellW,
        d: shellD,
        heightZ: 3.2,
        elevationZ: +((targetLvl - 1) * 3.2).toFixed(2),
        fill: baseShell.fill || 'concrete_pad',
        stroke: baseShell.stroke || 'wall_brick_exterior',
        enclosure: baseShell.enclosure || 'indoor',
        foundation: baseShell.foundation || 'flatten_terrace',
        childScope: newScopeId,
        portals: [],
      });
    }

    if (!bldg.levels.includes(targetLvl)) {
      bldg.levels.push(targetLvl);
      bldg.levels.sort((a, b) => a - b);
    }

    for (const lvl of bldg.levels) {
      this.syncVerticalConnectors(`${bldg.id}/f${lvl}`);
    }

    const bundle = this.openScope(newScopeId);
    return { levels: bldg.levels, createdScopeId: newScopeId, bundle };
  }

  /**
   * Computes 2D/3D A* pathfinding across scopes/floors and optionally mounts <Pathing> onto an actor (§5.4 & §11)
   */
  public computePathing(params: {
    from: string | [number, number];
    to: string | [number, number];
    mode?: 'PREFER_ROUTES' | 'STRICT_ROUTE' | 'OFF_ROUTE_DIRECT';
    actorId?: string;
    scopeId?: string;
  }): { pathResult: MultiScopePathResult; bundle: PerceptionBundle } {
    const targetScopeId = params.scopeId || this.activeScopeId;
    const pathResult = computeMultiScopePath(
      this.scopes,
      targetScopeId,
      params.from,
      params.to,
      params.mode || 'PREFER_ROUTES'
    );

    if (params.actorId && pathResult.reachable && pathResult.segments.length > 0) {
      const seg = pathResult.segments.find((s) => s.scopeId === targetScopeId) || pathResult.segments[0];
      const sc = this.scopes[seg.scopeId];
      const act = sc?.actors?.find((a) => a.id === params.actorId);
      if (act) {
        act.pathingMode = params.mode || 'PREFER_ROUTES';
        act.waypoints = seg.waypoints;
        this.saveToDisk();
      }
    }

    return {
      pathResult,
      bundle: this.getPerceptionBundle({ scopeId: targetScopeId, verbosity: 'delta' }),
    };
  }

  /**
   * Calculates the Bill of Materials (BOM) for the target scope (§4.4)
   */
  public calculateBOM(scopeId?: string): BillOfMaterials {
    const scope = this.scopes[scopeId || this.activeScopeId] || this.getActiveScope();
    return calculateScopeBOM(scope);
  }

  /**
   * Compiles the 2D scope into a 3D Hydration Package and exports glTF (.gltf), OpenUSD (.usda), or JSON (§2.4 & §9.2)
   */
  public hydrateScopeTo3D(
    paramsOrScopeId:
      | {
          scopeId?: string;
          format?: 'threejs_json' | 'gltf' | 'usd' | 'usda' | 'svg_blueprint';
        }
      | string = {},
    formatArg?: 'threejs_json' | 'gltf' | 'usd' | 'usda' | 'svg_blueprint'
  ): {
    format: string;
    exportPath: string;
    hydrationPackage: HydratedScenePackage;
    scene: HydratedScenePackage;
  } {
    const params =
      typeof paramsOrScopeId === 'string'
        ? { scopeId: paramsOrScopeId, format: formatArg }
        : paramsOrScopeId;
    const targetId = params.scopeId || this.activeScopeId;
    const scope = this.scopes[targetId] || this.getActiveScope();
    const format = params.format || 'threejs_json';
    const pkg = compileScopeTo3D(scope);

    const exportsDir = path.join(this.spatialDir, 'exports');
    fs.mkdirSync(exportsDir, { recursive: true });
    const baseSlug = targetId.replace(/^\/+/, '').replace(/\//g, '_') || 'world';

    let exportPath: string;
    if (format === 'gltf') {
      exportPath = path.join(exportsDir, `${baseSlug}.gltf`);
      fs.writeFileSync(exportPath, exportSceneToGLTF(pkg), 'utf8');
    } else if (format === 'usd' || format === 'usda') {
      exportPath = path.join(exportsDir, `${baseSlug}.usda`);
      fs.writeFileSync(exportPath, exportSceneToUSDA(pkg), 'utf8');
    } else if (format === 'svg_blueprint') {
      exportPath = path.join(exportsDir, `${baseSlug}.svg`);
      fs.writeFileSync(exportPath, renderScopeToSVG(scope), 'utf8');
    } else {
      exportPath = path.join(exportsDir, `${baseSlug}.hydrate.json`);
      fs.writeFileSync(exportPath, JSON.stringify(pkg, null, 2), 'utf8');
    }

    return {
      format,
      exportPath,
      hydrationPackage: pkg,
      scene: pkg,
    };
  }

  /**
   * Renders a 2x2 4-Beat Animation Contact Sheet PNG for Timeline previewing (§10.Part1.2.2)
   */
  /**
   * Extracts multi-angle camera shots comprising all canonical rig angles for selected targets.
   * Creates a dedicated folder per focused item with all shots, a contact sheet, and manifest JSON.
   */
  public extractCameraShots(options: CameraShotOptions = {}): CameraShotResult {
    const targetId = options.scopeId || this.activeScopeId;
    return extractCameraShots(this.scopes, targetId, {
      ...options,
      outputDir: options.outputDir || path.join(this.spatialDir, 'shots'),
    });
  }

  public previewAnimationContactSheet(scopeId?: string, timelineId?: string): {
    scopeId: string;
    timelineId: string;
    beats: number[];
    contactSheetPath: string;
    pngPath: string;
    pngBase64: string;
  } {
    const targetId = scopeId || this.activeScopeId;
    const scope = this.scopes[targetId] || this.getActiveScope();
    const tl = (scope.timelines || []).find((t) => !timelineId || t.id === timelineId) || (scope.timelines || [])[0];
    const dur = tl?.duration ?? 4.0;
    const pngBuf = renderTimelineContactSheetPNG(scope, timelineId);
    fs.mkdirSync(this.snapshotsDir, { recursive: true });
    const slug = targetId.replace(/^\/+/, '').replace(/\//g, '_') || 'world';
    const contactSheetPath = path.join(this.snapshotsDir, `${slug}_anim_contact_sheet.png`);
    fs.writeFileSync(contactSheetPath, pngBuf);

    return {
      scopeId: targetId,
      timelineId: tl?.id || timelineId || 'default',
      beats: [0, +(dur / 3).toFixed(2), +((2 * dur) / 3).toFixed(2), +dur.toFixed(2)],
      contactSheetPath,
      pngPath: contactSheetPath,
      pngBase64: pngBuf.toString('base64'),
    };
  }

  /**
   * Manages named <LayerVariant> furnishing/story states on top of shared L3 architecture (§15.2 Seam 4)
   */
  public manageVariant(params: {
    scopeId?: string;
    action: 'list' | 'save' | 'switch';
    variantId?: string;
  }): { activeVariant?: string; availableVariants: string[]; bundle: PerceptionBundle } {
    const targetId = params.scopeId || this.activeScopeId;
    const scope = this.scopes[targetId] || this.getActiveScope();
    if (!scope.variants) scope.variants = {};

    if (params.action === 'save' && params.variantId) {
      scope.variants[params.variantId] = {
        id: params.variantId,
        label: params.variantId,
        stickers: structuredClone(scope.stickers || []),
        actors: structuredClone(scope.actors || []),
        timelines: structuredClone(scope.timelines || []),
      };
      scope.activeVariant = params.variantId;
      this.saveToDisk();
    } else if (params.action === 'switch' && params.variantId) {
      const targetVar = scope.variants[params.variantId];
      if (!targetVar) {
        throw new Error(`LayerVariant "${params.variantId}" does not exist on scope "${targetId}".`);
      }
      this.pushRevision(`switch variant ${params.variantId} on ${targetId}`);
      scope.stickers = structuredClone(targetVar.stickers);
      scope.actors = structuredClone(targetVar.actors);
      scope.timelines = structuredClone(targetVar.timelines || []);
      scope.activeVariant = params.variantId;
      this.saveToDisk();
    }

    return {
      activeVariant: scope.activeVariant,
      availableVariants: Object.keys(scope.variants),
      bundle: this.getPerceptionBundle({ scopeId: targetId, verbosity: 'delta' }),
    };
  }

  /**
   * Returns the Declarative Agent Operating Manual & Schema Guide
   */
  public getGuide(topic: GuideTopic = 'all'): string {
    return getAgentMasterGuide(topic);
  }

  /**
   * Executes a real CLI (`spx ...`) or JSX (`<Frame ... />`) command against the runtime and returns the real result
   */
  public executeCommand(rawInput: string): {
    message: string;
    data?: any;
    bundle: PerceptionBundle;
  } {
    const trimmed = rawInput.trim();
    if (!trimmed) {
      return { message: 'No command provided.', bundle: this.getPerceptionBundle({ verbosity: 'delta' }) };
    }

    // Direct JSX input
    if (trimmed.startsWith('<')) {
      const bundle = this.applyJSX(trimmed);
      return {
        message: `Applied JSX to ${bundle.active_scope} (${bundle.manifest.lint.errors} lint errors, ${bundle.manifest.lint.warnings} warnings)`,
        bundle,
      };
    }

    const cleanCmd = trimmed.replace(/^spx\s+/i, '').trim();
    const parts = cleanCmd.split(/\s+/);
    const verb = (parts[0] || '').toLowerCase();

    const getFlag = (flag: string): string | undefined => {
      const idx = parts.indexOf(flag);
      return idx !== -1 && parts[idx + 1] ? parts[idx + 1] : undefined;
    };

    switch (verb) {
      case 'scope':
      case 'open': {
        const target = parts[1] || '/world';
        const bundle = this.openScope(target);
        return { message: `Opened scope ${bundle.active_scope}`, bundle };
      }
      case 'fit': {
        const target = parts[1] && !parts[1].startsWith('--') ? parts[1] : undefined;
        const to = getFlag('--to') === 'scope' ? 'scope' : 'slot';
        const bundle = this.fitScope(target, { to });
        return { message: `Fitted ${target || this.activeScopeId} to its ${to === 'scope' ? 'own size (slot resized)' : 'slot geometry'}`, bundle };
      }
      case 'next': {
        const bundle = this.nextScope();
        return { message: `Advanced to scope ${bundle.active_scope}`, bundle };
      }
      case 'close': {
        const bundle = this.closeScope();
        return { message: `Closed scope — now at ${bundle.active_scope}`, bundle };
      }
      case 'reset':
      case 'clear': {
        const bundle = this.resetWorkspace();
        return { message: 'Workspace reset to clean empty /world scope.', bundle };
      }
      case 'apply':
      case 'batch': {
        const jsxStart = cleanCmd.indexOf('<');
        if (jsxStart === -1) {
          throw new Error('spx apply requires a <JSX /> payload.');
        }
        const jsx = cleanCmd.slice(jsxStart).replace(/^['"]|['"]$/g, '');
        const mode = getFlag('--mode') === 'replace' ? 'replace' : 'merge';
        const bundle = this.applyJSX(jsx, { mode });
        return {
          message: `Applied JSX (${mode}) to ${bundle.active_scope} — ${bundle.manifest.lint.errors} errors`,
          bundle,
        };
      }
      case 'stamp': {
        const type = parts[1] || 'FURN_DESK';
        const atStr = getFlag('--at');
        const xVal = atStr ? parseFloat(atStr.split(',')[0]) : parseFloat(getFlag('--x') || '5');
        const yVal = atStr ? parseFloat(atStr.split(',')[1]) : parseFloat(getFlag('--y') || '5');
        const facing = (getFlag('--facing') as any) || 'S';
        const id = getFlag('--id');
        const bundle = this.stampSticker({ type, x: xVal, y: yVal, facing, id });
        return { message: `Stamped ${type} at (${xVal}, ${yVal}) in ${bundle.active_scope}`, bundle };
      }
      case 'rm': {
        const ids = parts.slice(1).filter((p) => !p.startsWith('--'));
        if (ids.length === 0) throw new Error('spx rm requires at least one entity <id>.');
        const bundle = this.removeNodes(ids);
        return { message: `Removed [${ids.join(', ')}] from ${bundle.active_scope}`, bundle };
      }
      case 'edge': {
        const from = parts[1];
        const to = parts[2];
        if (!from || !to) throw new Error('spx edge requires <fromRegion> <toRegion>.');
        const access = (getFlag('--access') as any) || 'ACCESSIBLE';
        const barrier = getFlag('--barrier');
        const corridor = getFlag('--corridor');
        const bundle = this.setWorldEdge({ from, to, access, barrier, corridor });
        return { message: `Declared WorldEdge ${from} -> ${to} (${access})`, bundle };
      }
      case 'autofill': {
        const res = this.autofillWorldEdges();
        return { message: `Auto-filled ${res.synthesizedEdges} undeclared WorldEdge(s)`, data: res, bundle: res.bundle };
      }
      case 'scaffold': {
        const rawPath = parts[1] || '/world/building_1';
        const scopePath = rawPath.startsWith('/') ? rawPath : `/world/${rawPath}`;
        const floorCount = parseInt(getFlag('--floors') || '2', 10);
        const floors = Array.from({ length: Math.max(1, floorCount) }, (_, i) => i + 1);
        const w = parseFloat(getFlag('--w') || '20');
        const d = parseFloat(getFlag('--d') || '15');
        const bundle = this.scaffoldBuilding({ scopePath, floors, footprint: [w, d] });
        return { message: `Scaffolded building "${scopePath}" with ${floors.length} floor(s)`, bundle };
      }
      case 'prefab': {
        const action = (parts[1] as any) || 'list';
        if (action === 'list') {
          const res = this.managePrefab({ action: 'list' });
          return {
            message: `Available Prefabs: ${Object.keys(res.prefabs).join(', ')}`,
            data: res.prefabs,
            bundle: this.getPerceptionBundle({ verbosity: 'delta' }),
          };
        }
        const prefabId = parts[2] || 'standard_hotel_suite';
        const atStr = getFlag('--at');
        const x = atStr ? parseFloat(atStr.split(',')[0]) : parseFloat(getFlag('--x') || '0');
        const y = atStr ? parseFloat(atStr.split(',')[1]) : parseFloat(getFlag('--y') || '0');
        const mirror = (getFlag('--mirror') as any) || 'NONE';
        const res = this.managePrefab({ action: 'stamp', src: prefabId, x, y, mirror });
        return {
          message: `Stamped prefab "${prefabId}" at (${x}, ${y}) [mirror=${mirror}]`,
          bundle: res.bundle!,
        };
      }
      case 'level': {
        const action = (parts[1] as any) || 'list';
        const fromLevel = parseInt(getFlag('--from') || '1', 10);
        const toLevel = getFlag('--to') ? parseInt(getFlag('--to')!, 10) : undefined;
        const res = this.manageLevels({ action, fromLevel, toLevel });
        return {
          message: `Level ${action}: floors [${res.levels.join(', ')}]`,
          data: res,
          bundle: res.bundle || this.getPerceptionBundle({ verbosity: 'delta' }),
        };
      }
      case 'pathing':
      case 'path': {
        const from = parts[1] || '2,2';
        const to = parts[2] || '10,10';
        const mode = (getFlag('--mode') as any) || 'PREFER_ROUTES';
        const actorId = getFlag('--actor');
        const res = this.computePathing({ from, to, mode, actorId });
        return {
          message: `Path (${from} -> ${to}): reachable=${res.pathResult.reachable}, dist=${res.pathResult.totalDistanceM}m`,
          data: res.pathResult,
          bundle: res.bundle,
        };
      }
      case 'calc': {
        const target = parts[1] && !parts[1].startsWith('--') ? parts[1] : getFlag('--scope');
        const bom = this.calculateBOM(target);
        return {
          message: `BOM for ${bom.scopeId}: ${bom.totalCanvasAreaSqM}m² canvas, ${bom.totalEntities} entities`,
          data: bom,
          bundle: this.getPerceptionBundle({ scopeId: bom.scopeId, verbosity: 'delta' }),
        };
      }
      case 'hydrate': {
        const target = parts[1] && !parts[1].startsWith('--') ? parts[1] : getFlag('--scope');
        const format = (getFlag('--format') as any) || 'threejs_json';
        const res = this.hydrateScopeTo3D({ scopeId: target, format });
        return {
          message: `Hydrated 3D (${res.format}) -> ${res.exportPath} (${res.hydrationPackage.deduplicatedWalls.length} walls, ${res.hydrationPackage.meshes.length} meshes)`,
          data: res,
          bundle: this.getPerceptionBundle({ scopeId: target, verbosity: 'delta' }),
        };
      }
      case 'shots':
      case 'camera-shots': {
        const target = parts[1] && !parts[1].startsWith('--') ? parts[1] : getFlag('--scope');
        const targetItems = getFlag('--targets')?.split(',').map((s) => s.trim());
        const res = this.extractCameraShots({
          scopeId: target,
          targets: targetItems,
        });
        return {
          message: `Extracted ${res.totalShots} camera shots across ${res.totalTargets} items -> ${res.outputBaseDir}`,
          data: res,
          bundle: this.getPerceptionBundle({ scopeId: target, verbosity: 'delta' }),
        };
      }
      case 'preview-anim': {
        const target = parts[1] && !parts[1].startsWith('--') ? parts[1] : getFlag('--scope');
        const res = this.previewAnimationContactSheet(target, getFlag('--timeline'));
        return {
          message: `Rendered 4-Beat Contact Sheet PNG -> ${res.contactSheetPath}`,
          data: res,
          bundle: this.getPerceptionBundle({ scopeId: res.scopeId, verbosity: 'delta' }),
        };
      }
      case 'variant': {
        const action = (parts[1] as any) || 'list';
        const variantId = parts[2];
        const res = this.manageVariant({ action, variantId });
        return {
          message: `Variant (${action}): active=${res.activeVariant || 'default'}, available=[${res.availableVariants.join(', ')}]`,
          data: res,
          bundle: res.bundle,
        };
      }
      case 'queue': {
        const action = parts[1] || 'list';
        if (action === 'fulfill') {
          const id = parts[2];
          if (id) {
            const res = this.fulfillScopePrompt(id);
            return { message: res.prompt.resolutionSummary || `Fulfilled ${id}`, bundle: res.bundle };
          }
          const res = this.fulfillAllPendingPrompts();
          return { message: `Fulfilled ${res.resolvedCount} pending Scope Prompt(s)`, bundle: res.bundle };
        }
        return {
          message: `Scope Queue has ${this.scopePrompts.filter((p) => p.status !== 'RESOLVED').length} pending prompt(s)`,
          data: this.scopePrompts,
          bundle: this.getPerceptionBundle({ verbosity: 'delta' }),
        };
      }
      case 'status': {
        const bundle = this.getPerceptionBundle({ verbosity: 'delta' });
        const pendingPrompts = this.scopePrompts.filter((p) => p.status !== 'RESOLVED');
        return {
          message: `Active: ${this.activeScopeId} | Scopes: ${Object.keys(this.scopes).length} | Pending Prompts: ${pendingPrompts.length}`,
          data: bundle.manifest.completion_ledger,
          bundle,
        };
      }
      case 'snapshot': {
        const snap = this.createSnapshot(parts[1] || 'manual_snapshot');
        return {
          message: `Created snapshot ${snap.revisionId} (${snap.totalRevisions} total)`,
          data: snap,
          bundle: this.getPerceptionBundle({ verbosity: 'delta' }),
        };
      }
      case 'rollback': {
        const bundle = this.rollbackSnapshot(parts[1]);
        return { message: `Rolled back to revision ${parts[1] || 'previous'}`, bundle };
      }
      case 'guide': {
        const topic = (parts[1] as any) || 'all';
        const guide = this.getGuide(topic);
        return {
          message: `Loaded SpatialLang Agent Guide (topic=${topic})`,
          data: { guide },
          bundle: this.getPerceptionBundle({ verbosity: 'delta' }),
        };
      }
      default:
        throw new Error(
          `Unknown spx command "${verb}". Valid commands: scope, next, apply, batch, stamp, rm, edge, autofill, scaffold, prefab, level, pathing, calc, hydrate, preview-anim, variant, close, status, snapshot, rollback, queue, reset, guide.`
        );
    }
  }
}

/** Every whole <Scene> element in a JSX text: self-closing, or up to its own </Scene> */
export function sceneBlocks(jsx: string): string[] {
  const out: string[] = [];
  const open = /<Scene\b[^>]*>/g;
  for (let m = open.exec(jsx); m; m = open.exec(jsx)) {
    if (m[0].endsWith('/>')) {
      out.push(m[0]);
      continue;
    }
    const close = jsx.indexOf('</Scene>', open.lastIndex);
    if (close < 0) throw new Error('A <Scene> is missing its </Scene>.');
    out.push(jsx.slice(m.index, close + '</Scene>'.length));
    open.lastIndex = close + '</Scene>'.length;
  }
  return out;
}

/** The id of the first <Scene> in a JSX block */
export function sceneIdOf(jsx: string): string | undefined {
  return jsx.match(/<Scene\b[^>]*?\bid="([^"]+)"/)?.[1];
}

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
