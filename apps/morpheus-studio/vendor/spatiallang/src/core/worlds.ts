import fs from 'node:fs';
import path from 'node:path';
import { SpatialRuntime } from './runtime.js';

/**
 * Worlds (projects). Each world is a folder with its own `.spatial/` (scopes, scenes, snapshots).
 * `worlds.json` at the project root names the worlds and the folders to scan for more; new worlds
 * are created under `worlds/<id>/`. The current world (kept in the git-ignored `.spatial-current`)
 * is the default for the CLI, MCP and studio, so switching never dirties the tracked config.
 */

export interface WorldEntry {
  id: string;
  name: string;
  /** Folder holding `.spatial/`, relative to the project root */
  dir: string;
}

export interface WorldsConfig {
  current?: string;
  worlds: WorldEntry[];
  /** Folders whose sub-folders are worlds when they hold `.spatial/state.json` */
  scan: string[];
}

export interface WorldSummary extends WorldEntry {
  title: string;
  places: number;
  scenes: number;
  updatedAt: string | null;
  /** Relative path of a plan snapshot, when the engine has rendered one */
  snapshot: string | null;
  current: boolean;
}

const CONFIG = 'worlds.json';
const CURRENT = '.spatial-current';
const DEFAULT_CONFIG: WorldsConfig = { worlds: [{ id: 'main', name: 'Main world', dir: '.' }], scan: ['worlds'] };

export const slugify = (name: string) =>
  name
    .toLowerCase()
    .normalize('NFKD')
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 48) || 'world';

const isWorldDir = (dir: string) => fs.existsSync(path.join(dir, '.spatial', 'state.json'));

export function readWorldsConfig(root: string): WorldsConfig {
  const file = path.join(root, CONFIG);
  const raw = fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {};
  const local = path.join(root, CURRENT);
  const current = fs.existsSync(local) ? fs.readFileSync(local, 'utf8').trim() || undefined : raw.current;
  return { worlds: raw.worlds ?? DEFAULT_CONFIG.worlds, scan: raw.scan ?? DEFAULT_CONFIG.scan, current };
}

function writeWorldsConfig(root: string, cfg: WorldsConfig) {
  const { current: _current, ...tracked } = cfg;
  fs.writeFileSync(path.join(root, CONFIG), JSON.stringify(tracked, null, 2) + '\n', 'utf8');
}

function writeCurrent(root: string, id: string) {
  fs.writeFileSync(path.join(root, CURRENT), id + '\n', 'utf8');
}

/** Named worlds first, then every world folder found under the scan folders */
export function listWorldEntries(root: string): WorldEntry[] {
  const cfg = readWorldsConfig(root);
  const out = cfg.worlds.filter((w) => isWorldDir(path.join(root, w.dir)));
  const seen = new Set(out.map((w) => path.resolve(root, w.dir)));
  for (const scan of cfg.scan) {
    const base = path.join(root, scan);
    if (!fs.existsSync(base)) continue;
    for (const name of fs.readdirSync(base).sort()) {
      const dir = path.join(base, name);
      if (seen.has(path.resolve(dir)) || !isWorldDir(dir)) continue;
      seen.add(path.resolve(dir));
      let id = slugify(name);
      while (out.some((w) => w.id === id)) id = `${id}-2`;
      out.push({ id, name: name.replace(/^world-\d+-/, '').replace(/[-_]+/g, ' ').replace(/^./, (c) => c.toUpperCase()), dir: path.relative(root, dir).replace(/\\/g, '/') });
    }
  }
  return out;
}

export function currentWorldId(root: string): string {
  const cfg = readWorldsConfig(root);
  const entries = listWorldEntries(root);
  return entries.find((w) => w.id === cfg.current)?.id ?? entries[0]?.id ?? 'main';
}

export function listWorlds(root: string): WorldSummary[] {
  const current = currentWorldId(root);
  return listWorldEntries(root).map((w) => {
    const spatial = path.join(root, w.dir, '.spatial');
    let title = w.name;
    let places = 0;
    let updatedAt: string | null = null;
    try {
      const state = JSON.parse(fs.readFileSync(path.join(spatial, 'state.json'), 'utf8'));
      places = Object.keys(state.scopes ?? {}).length;
      title = state.scopes?.['/world']?.title && state.scopes['/world'].title !== 'Root World Scope' ? state.scopes['/world'].title : w.name;
      updatedAt = state.updatedAt ?? fs.statSync(path.join(spatial, 'state.json')).mtime.toISOString();
    } catch {
      // An unreadable world still lists, so it can be fixed or removed
    }
    const scenesDir = path.join(spatial, 'scenes');
    const scenes = fs.existsSync(scenesDir) ? fs.readdirSync(scenesDir).filter((f) => f.endsWith('.scene.jsx')).length : 0;
    const snap = path.join(spatial, 'snapshots', 'world.png');
    return { ...w, title, places, scenes, updatedAt, snapshot: fs.existsSync(snap) ? path.relative(root, snap).replace(/\\/g, '/') : null, current: w.id === current };
  });
}

/** Folder of a world by id (or the current world when no id is given) */
export function resolveWorldDir(root: string, id?: string): string {
  const entries = listWorldEntries(root);
  const want = id ?? currentWorldId(root);
  const hit = entries.find((w) => w.id === want);
  if (hit) return path.resolve(root, hit.dir);
  const cfg = readWorldsConfig(root);
  const cfgHit = cfg.worlds.find((w) => w.id === want) || (!id ? cfg.worlds[0] : undefined);
  if (cfgHit) return path.resolve(root, cfgHit.dir);
  if (!id || want === 'main' || want === 'custom') return path.resolve(root);
  throw new Error(`No world "${want}". Known worlds: ${entries.map((w) => w.id).join(', ') || 'none'}.`);
}

/** Create an empty world under worlds/<id>/ and make it current */
export function createWorld(root: string, name: string): WorldEntry {
  const trimmed = name.trim();
  if (!trimmed) throw new Error('A new world needs a name.');
  const cfg = readWorldsConfig(root);
  let id = slugify(trimmed);
  const taken = new Set(listWorldEntries(root).map((w) => w.id));
  for (let n = 2; taken.has(id); n++) id = `${slugify(trimmed)}-${n}`;
  const rel = `worlds/${id}`;
  const dir = path.join(root, rel);
  fs.mkdirSync(dir, { recursive: true });
  const rt = new SpatialRuntime(dir, { initDefaults: false });
  rt.resetWorkspace();
  rt.scopes['/world'].title = trimmed;
  rt.saveToDisk();
  const entry = { id, name: trimmed, dir: rel };
  cfg.worlds = [...cfg.worlds.filter((w) => w.id !== id), entry];
  if (!cfg.scan.includes('worlds')) cfg.scan.push('worlds');
  writeWorldsConfig(root, cfg);
  writeCurrent(root, id);
  return entry;
}

/** Make a world the default for the CLI, MCP and studio */
export function useWorld(root: string, id: string): WorldEntry {
  const hit = listWorldEntries(root).find((w) => w.id === id);
  if (!hit) throw new Error(`No world "${id}". Run spx world list.`);
  writeCurrent(root, id);
  return hit;
}
