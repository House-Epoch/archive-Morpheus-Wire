// Local media as real files: <root>\<project name>\<kind>\<readable-name>.<ext>, root = %USERPROFILE%\Morpheus Studio unless
// MORPHEUS_STUDIO_MEDIA is set. The db (sqlite-db.mjs) keeps only the metadata and the path relative to root.
//   createMediaStore({ root, projectName }) -> { root, write, read, remove, resolve }
//     write({ projectId, kind, name, contentType, bytes }) -> { rel_path, size }   kind: sources|cover|cast|locations|props|storyboard|video|exports
//     read(rel_path) -> Buffer (throws media_missing when the file is gone)
//     remove(rel_path) -> void (a missing file is not an error)
// Writes are atomic: a temp file in the target folder, then rename. A name is never overwritten: a taken name gets -2, -3, ...
// Every relative path goes through resolve(), which refuses anything that is absolute, has a drive, a NUL, or a '..' segment.
import { randomBytes } from 'node:crypto';
import { access, mkdir, readFile, rename, rm, unlink, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

export const MEDIA_KINDS = Object.freeze(['sources', 'cover', 'cast', 'locations', 'props', 'storyboard', 'video', 'exports']);
const DEFAULT_KIND = 'sources';
const MAX_FOLDER = 80;
const MAX_STEM = 60;
const MAX_NAME_TRIES = 10000;
const DIR_MODE = 0o700;
const FILE_MODE = 0o600;
const WINDOWS_RESERVED = /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i;

// Content type -> extension. Anything not listed falls back to the label's own extension, then '.bin'.
const EXT_BY_TYPE = {
  'image/png': '.png', 'image/jpeg': '.jpg', 'image/webp': '.webp', 'image/gif': '.gif',
  'video/mp4': '.mp4', 'video/quicktime': '.mov', 'video/webm': '.webm',
  'audio/mpeg': '.mp3', 'audio/wav': '.wav', 'audio/x-wav': '.wav', 'audio/mp4': '.m4a',
  'application/pdf': '.pdf', 'application/zip': '.zip', 'application/json': '.json',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document': '.docx',
  'text/plain': '.txt', 'text/markdown': '.md', 'text/csv': '.csv',
};

const fail = (code, status = 500) => Object.assign(new Error('media_' + code), { code, status });

/** %USERPROFILE%\Morpheus Studio (os.homedir), or MORPHEUS_STUDIO_MEDIA. Evaluated when called; nothing is created here. */
export function localMediaRoot(env = process.env) {
  return env.MORPHEUS_STUDIO_MEDIA || path.join(os.homedir(), 'Morpheus Studio');
}

/**
 * A folder name that is safe on Windows and cannot leave its parent: path separators, reserved characters and control characters
 * become '-', every '..' run goes, leading dots/dashes/spaces and trailing dots/dashes/spaces go, capped at 80 characters.
 * Returns '' when nothing is left. Windows device names (CON, NUL, COM1 ...) get a leading '_'.
 */
export function sanitizeFolderName(name) {
  let s = String(name ?? '').normalize('NFC')
    .replace(/[<>:"/\\|?*\u0000-\u001f\u007f]/g, '-')
    .replace(/\.{2,}/g, '-')
    .replace(/^[.\s-]+/, '')
    .replace(/[.\s-]+$/, '');
  s = Array.from(s).slice(0, MAX_FOLDER).join('').replace(/[.\s-]+$/, '');
  if (s && WINDOWS_RESERVED.test(s.split('.')[0])) s = '_' + s;
  return s;
}

/**
 * The readable stem of a file name: its own extension dropped, Latin accents folded (Julie with an accent becomes julie), letters of
 * any script and digits kept (the kana dakuten too), every other run becomes '-'.
 */
export function slugify(label) {
  const stem = String(label ?? '').replace(/\.[A-Za-z0-9]{1,8}$/, '');
  const slug = stem.normalize('NFD').replace(/(\p{Script=Latin})\p{M}+/gu, '$1').normalize('NFC').toLowerCase()
    .replace(/[^\p{L}\p{N}\p{M}]+/gu, '-').replace(/^-+|-+$/g, '');
  const cut = Array.from(slug).slice(0, MAX_STEM).join('').replace(/-+$/, '');
  return cut || 'file';
}

/** The extension for a content type; for an unknown type, the label's own extension; else '.bin'. */
export function extensionFor(contentType, label) {
  const type = String(contentType ?? '').split(';')[0].trim().toLowerCase();
  if (EXT_BY_TYPE[type]) return EXT_BY_TYPE[type];
  const own = /\.([A-Za-z0-9]{1,8})$/.exec(String(label ?? ''));
  return own ? '.' + own[1].toLowerCase() : '.bin';
}

const exists = file => access(file).then(() => true, error => { if (error.code === 'ENOENT') return false; throw error; });

export function createMediaStore({ root = localMediaRoot(), projectName = async () => null } = {}) {
  const base = path.resolve(root);
  const reserved = new Set(); // names being written by this process right now (the check and the claim do not interleave)

  /** The absolute path of a relative path under base, or a coded refusal. */
  const resolve = rel => {
    if (typeof rel !== 'string' || !rel || rel.includes('\0') || path.isAbsolute(rel) || /^[A-Za-z]:/.test(rel)) throw fail('bad_path', 400);
    const parts = rel.split(/[\\/]/);   // one separator per split: an empty segment ('a//b') is refused, not collapsed
    if (parts.some(part => part === '' || part === '.' || part === '..')) throw fail('bad_path', 400);
    const abs = path.resolve(base, ...parts);
    if (!abs.startsWith(base + path.sep)) throw fail('bad_path', 400);
    return abs;
  };

  const folderOf = async projectId => {
    const folder = sanitizeFolderName(await projectName(projectId)) || sanitizeFolderName(projectId);
    if (!folder) throw fail('bad_project', 400);
    return folder;
  };

  // The first free name in dir: stem.ext, then stem-2.ext, stem-3.ext ... The name is claimed before the disk is checked.
  const claimName = async (dir, stem, ext) => {
    for (let n = 1; n <= MAX_NAME_TRIES; n++) {
      const file = path.join(dir, (n === 1 ? stem : stem + '-' + n) + ext);
      if (reserved.has(file)) continue;
      reserved.add(file);
      if (await exists(file)) { reserved.delete(file); continue; }
      return file;
    }
    throw fail('name_exhausted', 409);
  };

  async function write({ projectId, kind = DEFAULT_KIND, name, contentType = null, bytes }) {
    if (!MEDIA_KINDS.includes(kind)) throw fail('bad_kind', 400);
    if (!(bytes instanceof Uint8Array)) throw fail('bad_bytes', 400);
    const folder = await folderOf(projectId);
    const dir = resolve(folder + '/' + kind);
    await mkdir(dir, { recursive: true, mode: DIR_MODE });
    const file = await claimName(dir, slugify(name), extensionFor(contentType, name));
    const tmp = path.join(dir, '.' + path.basename(file) + '.' + randomBytes(6).toString('hex') + '.tmp');
    try {
      await writeFile(tmp, bytes, { flag: 'wx', mode: FILE_MODE });
      await rename(tmp, file);
    } catch (error) {
      await unlink(tmp).catch(cleanup => { if (cleanup.code !== 'ENOENT') throw cleanup; });
      throw error;
    } finally {
      reserved.delete(file);
    }
    return { rel_path: path.relative(base, file).split(path.sep).join('/'), size: bytes.length };
  }

  async function read(rel) {
    try {
      return await readFile(resolve(rel));
    } catch (error) {
      if (error.code === 'ENOENT') throw fail('missing', 500);
      throw error;
    }
  }

  async function remove(rel) {
    await rm(resolve(rel), { force: true });
  }

  return { root: base, write, read, remove, resolve };
}
