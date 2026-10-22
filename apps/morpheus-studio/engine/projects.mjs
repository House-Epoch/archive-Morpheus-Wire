// Project folders. A project is a folder on disk; everything about it lives inside it:
//   <project>/.morpheus/project.json   name, kind, created/opened times, Story Atom project id, source files
//   <project>/.morpheus/storyatom/     Story Atom local store       <project>/.morpheus/morpheus/  Morpheus Wire db + media
//   <project>/.morpheus/chat|tasks|user/  the project chat (cli-route)   <project>/source/  the files the user added
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export const PROJECTS_ROOT = path.resolve(process.env.MORPHEUS_PROJECTS_DIR || path.join(os.homedir(), 'Documents', 'Morpheus Wire Projects'));
const META = dir => path.join(dir, '.morpheus', 'project.json');
const slug = s => String(s || 'untitled').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 60) || 'untitled';

export function readMeta(dir) { try { return JSON.parse(fs.readFileSync(META(dir), 'utf8')); } catch { return null; } }
export function writeMeta(dir, meta) {
  fs.mkdirSync(path.join(dir, '.morpheus'), { recursive: true });
  const tmp = META(dir) + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(meta, null, 2));
  fs.renameSync(tmp, META(dir));
  return meta;
}

export function listProjects(root = PROJECTS_ROOT) {
  fs.mkdirSync(root, { recursive: true });
  return fs.readdirSync(root, { withFileTypes: true }).filter(d => d.isDirectory())
    .map(d => { const dir = path.join(root, d.name); const m = readMeta(dir); return m ? { ...m, id: d.name, dir } : null; })
    .filter(Boolean)
    .sort((a, b) => String(b.opened_at || b.created_at).localeCompare(String(a.opened_at || a.created_at)));
}

export function projectDir(id, root = PROJECTS_ROOT) {
  const dir = path.join(root, String(id));
  if (path.dirname(dir) !== root || !readMeta(dir)) throw Object.assign(new Error('NO_SUCH_PROJECT'), { status: 404 });
  return dir;
}

export function createProject({ name, kind = 'film' }, root = PROJECTS_ROOT) {
  fs.mkdirSync(root, { recursive: true });
  let id = slug(name), n = 1;
  while (fs.existsSync(path.join(root, id))) id = `${slug(name)}-${++n}`;
  const dir = path.join(root, id);
  fs.mkdirSync(path.join(dir, 'source'), { recursive: true });
  writeMeta(dir, { name: String(name || 'Untitled').slice(0, 120), kind, created_at: new Date().toISOString(), opened_at: null, sa_project_id: null, sources: [] });
  return { ...readMeta(dir), id, dir };
}

/** Copy a user's file into <project>/source (originals stay where they were). */
export function addSourceFile(dir, fileName, bytes) {
  const safe = path.basename(String(fileName || 'source.txt')).replace(/[^\w.\- ()]+/g, '_');
  let target = path.join(dir, 'source', safe), n = 1;
  while (fs.existsSync(target)) target = path.join(dir, 'source', safe.replace(/(\.[^.]+)?$/, `-${++n}$1`));
  fs.writeFileSync(target, bytes);
  return target;
}
