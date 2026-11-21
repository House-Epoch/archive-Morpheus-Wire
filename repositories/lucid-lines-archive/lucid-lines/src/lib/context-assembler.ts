import { readdir, readFile, writeFile, mkdir } from 'node:fs/promises';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { dirname } from 'node:path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

const CONTEXT_DIR = resolve(__dirname, '../../.mq/context');

export interface ContextFile {
  filename: string;
  content: string;
}

export interface ContextPayload {
  shelf: string;
  files: ContextFile[];
}

// Simple TTL cache
interface CacheEntry {
  data: ContextPayload[];
  expiresAt: number;
}

let cache: CacheEntry | null = null;
const CACHE_TTL_MS = 5000;

function isCacheValid(): boolean {
  return cache !== null && Date.now() < cache.expiresAt;
}

/** Read all shelves in numeric order, returns structured payloads */
export async function assembleAllContext(): Promise<ContextPayload[]> {
  if (isCacheValid()) return cache!.data;

  const data = await readShelves();
  cache = { data, expiresAt: Date.now() + CACHE_TTL_MS };
  return data;
}

/** Read specific shelves by their prefix numbers (e.g. ['00', '10', '30']) */
export async function assembleShelvesById(shelfPrefixes: string[]): Promise<ContextPayload[]> {
  const all = await assembleAllContext();
  return all.filter((p) => shelfPrefixes.some((prefix) => p.shelf.startsWith(prefix)));
}

/** Read a single shelf by exact name (e.g. '00_ALWAYS') */
export async function assembleShelf(shelfName: string): Promise<ContextPayload | null> {
  const shelfPath = join(CONTEXT_DIR, shelfName);
  try {
    const payload = await readShelf(shelfPath, shelfName);
    return payload;
  } catch {
    return null;
  }
}

/** Write (create or overwrite) a file within a shelf */
export async function writeContextFile(shelfName: string, filename: string, content: string): Promise<void> {
  const shelfPath = join(CONTEXT_DIR, shelfName);
  await mkdir(shelfPath, { recursive: true });
  await writeFile(join(shelfPath, filename), content, 'utf8');
  // Invalidate cache
  cache = null;
}

/** Search across all context files for a keyword (case-insensitive) */
export interface SearchResult {
  shelf: string;
  filename: string;
  matchCount: number;
  excerpt: string;
}

export async function searchContext(keyword: string): Promise<SearchResult[]> {
  const all = await assembleAllContext();
  const results: SearchResult[] = [];
  const lower = keyword.toLowerCase();

  for (const payload of all) {
    for (const file of payload.files) {
      const lowerContent = file.content.toLowerCase();
      if (!lowerContent.includes(lower)) continue;

      const matchCount = lowerContent.split(lower).length - 1;

      // Find first match and extract a short excerpt
      const idx = lowerContent.indexOf(lower);
      const start = Math.max(0, idx - 60);
      const end = Math.min(file.content.length, idx + keyword.length + 60);
      const excerpt = (start > 0 ? '...' : '') + file.content.slice(start, end) + (end < file.content.length ? '...' : '');

      results.push({ shelf: payload.shelf, filename: file.filename, matchCount, excerpt });
    }
  }

  return results;
}

// --- Internals ---

async function readShelves(): Promise<ContextPayload[]> {
  let entries: string[];
  try {
    entries = await readdir(CONTEXT_DIR);
  } catch {
    return [];
  }

  // Sort numerically by the leading digits
  const shelves = entries
    .filter((e) => /^\d+_/.test(e))
    .sort((a, b) => {
      const aNum = parseInt(a.split('_')[0], 10);
      const bNum = parseInt(b.split('_')[0], 10);
      return aNum - bNum;
    });

  const payloads: ContextPayload[] = [];
  for (const shelf of shelves) {
    const shelfPath = join(CONTEXT_DIR, shelf);
    payloads.push(await readShelf(shelfPath, shelf));
  }
  return payloads;
}

async function readShelf(shelfPath: string, shelfName: string): Promise<ContextPayload> {
  let filenames: string[];
  try {
    filenames = await readdir(shelfPath);
  } catch {
    return { shelf: shelfName, files: [] };
  }

  const files: ContextFile[] = [];
  for (const filename of filenames.sort()) {
    try {
      const content = await readFile(join(shelfPath, filename), 'utf8');
      files.push({ filename, content });
    } catch {
      // skip unreadable files
    }
  }

  return { shelf: shelfName, files };
}
