import fs from 'node:fs';
import path from 'node:path';
import { RigFileSchema, type CameraRig } from './camera_rigs.js';

/** A world's camera rigs live beside its state: <world>/.spatial/cameras.json */
export const rigsPath = (worldDir: string) => path.join(worldDir, '.spatial', 'cameras.json');

/** Load a world's rigs; a missing file is an empty rig list, a malformed one is an error */
export function loadRigs(worldDir: string): CameraRig[] {
  const file = rigsPath(worldDir);
  if (!fs.existsSync(file)) return [];
  const parsed = RigFileSchema.safeParse(JSON.parse(fs.readFileSync(file, 'utf8')));
  if (!parsed.success) throw new Error(`Invalid camera rigs in ${file}: ${parsed.error.issues.map((i) => `${i.path.join('.')} ${i.message}`).join('; ')}`);
  return parsed.data.rigs;
}

/** Validate and write a world's rigs (atomic replace, so a reader never sees half a file) */
export function saveRigs(worldDir: string, rigs: unknown): CameraRig[] {
  const data = RigFileSchema.parse({ version: 1, rigs });
  const ids = new Set<string>();
  for (const r of data.rigs) {
    if (ids.has(r.id)) throw new Error(`Duplicate camera rig id "${r.id}"`);
    ids.add(r.id);
  }
  const file = rigsPath(worldDir);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.${process.pid}.tmp`;
  fs.writeFileSync(tmp, JSON.stringify(data, null, 2));
  fs.renameSync(tmp, file);
  return data.rigs;
}
