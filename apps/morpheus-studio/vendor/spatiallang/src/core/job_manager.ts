import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import crypto from 'node:crypto';
import { SpatialRuntime } from './runtime.js';
import type { ScopeNode, ScopePrompt } from './schema.js';
import type { CameraRig } from './camera_rigs.js';
import { loadRigs, saveRigs } from './camera_rigs_store.js';

export interface WorldBundle {
  version: 1;
  activeScopeId: string;
  scopeStack: string[];
  scopes: Record<string, ScopeNode>;
  scopePrompts: ScopePrompt[];
  scenes: Record<string, string>;
  cameraRigs: CameraRig[];
}

export interface JobRecord {
  jobId: string;
  dir: string;
  runtime: SpatialRuntime;
  createdAt: number;
  updatedAt: number;
  expiresAt: number;
}

export interface JobSummary {
  jobId: string;
  activeScopeId: string;
  scopeCount: number;
  sceneCount: number;
  cameraRigCount: number;
  createdAt: string;
  updatedAt: string;
  expiresAt: string;
}

export interface JobFile {
  path: string;
  size: number;
  mimeType: string;
}

const JOB_FILE_TYPES: Record<string, string> = {
  '.mp4': 'video/mp4',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.json': 'application/json',
  '.txt': 'text/plain; charset=utf-8',
  '.md': 'text/markdown; charset=utf-8',
};

function jobFileMimeType(name: string): string {
  return JOB_FILE_TYPES[path.extname(name).toLowerCase()] || 'application/octet-stream';
}

const SAFE_JOB_ID = /^[A-Za-z0-9_-]{1,64}$/;

export function sanitizeJobId(raw?: string): string {
  if (!raw) {
    return `job_${Date.now().toString(36)}_${crypto.randomBytes(4).toString('hex')}`;
  }
  const trimmed = raw.trim();
  if (!SAFE_JOB_ID.test(trimmed)) {
    throw new Error(`Invalid jobId "${raw}". Use 1-64 alphanumeric, underscore, or hyphen characters.`);
  }
  return trimmed;
}

/**
 * Export a complete, self-contained WorldBundle from a SpatialRuntime instance so a client
 * app or device can persist the entire world state (scopes, scenes, camera rigs, prompts) locally.
 */
export function exportWorldBundle(runtime: SpatialRuntime): WorldBundle {
  let cameraRigs: CameraRig[] = [];
  try {
    cameraRigs = loadRigs(runtime.projectDir);
  } catch {
    cameraRigs = [];
  }
  return {
    version: 1,
    activeScopeId: runtime.activeScopeId,
    scopeStack: [...runtime.scopeStack],
    scopes: structuredClone(runtime.scopes),
    scopePrompts: structuredClone(runtime.scopePrompts || []),
    scenes: { ...runtime.scenes },
    cameraRigs,
  };
}

/**
 * Import a client-supplied WorldBundle into a SpatialRuntime instance and persist to its workspace directory.
 */
export function importWorldBundle(runtime: SpatialRuntime, bundle: Partial<WorldBundle>): WorldBundle {
  if (bundle.scopes && typeof bundle.scopes === 'object' && Object.keys(bundle.scopes).length > 0) {
    runtime.scopes = structuredClone(bundle.scopes);
  }
  const scopeKeys = Object.keys(runtime.scopes);
  const fallbackScope = scopeKeys.includes('/world') ? '/world' : scopeKeys[0] || '/world';
  runtime.activeScopeId =
    bundle.activeScopeId && runtime.scopes[bundle.activeScopeId] ? bundle.activeScopeId : fallbackScope;
  runtime.scopeStack =
    Array.isArray(bundle.scopeStack) &&
    bundle.scopeStack.length > 0 &&
    bundle.scopeStack.every((s) => Boolean(runtime.scopes[s]))
      ? [...bundle.scopeStack]
      : [runtime.activeScopeId];

  if (Array.isArray(bundle.scopePrompts)) {
    runtime.scopePrompts = structuredClone(bundle.scopePrompts);
  }

  runtime.saveToDisk();

  if (bundle.scenes && typeof bundle.scenes === 'object') {
    const scenesDir = path.join(runtime.spatialDir, 'scenes');
    if (fs.existsSync(scenesDir)) {
      fs.rmSync(scenesDir, { recursive: true, force: true });
    }
    fs.mkdirSync(scenesDir, { recursive: true });
    runtime.scenes = {};
    for (const [id, jsx] of Object.entries(bundle.scenes)) {
      if (typeof jsx !== 'string' || !jsx.trim()) continue;
      try {
        runtime.saveScenes(jsx);
      } catch {
        const safeId = id.replace(/[^A-Za-z0-9_-]/g, '_');
        fs.writeFileSync(path.join(scenesDir, `${safeId}.scene.jsx`), jsx.trim() + '\n', 'utf8');
        runtime.scenes[safeId] = jsx.trim();
      }
    }
  }

  if (Array.isArray(bundle.cameraRigs)) {
    saveRigs(runtime.projectDir, bundle.cameraRigs);
  }

  return exportWorldBundle(runtime);
}

/**
 * Manages concurrent isolated ephemeral workspaces for stateless multi-user / multi-job execution on Railway.
 */
export class JobManager {
  private readonly baseDir: string;
  private readonly defaultTtlMs: number;
  private readonly jobs = new Map<string, JobRecord>();

  constructor(options: { baseDir?: string; defaultTtlMs?: number } = {}) {
    this.baseDir = path.resolve(options.baseDir || path.join(os.tmpdir(), 'spatiallang-jobs'));
    this.defaultTtlMs = options.defaultTtlMs ?? 60 * 60 * 1000;
    fs.mkdirSync(this.baseDir, { recursive: true });
  }

  public pruneExpiredJobs(now = Date.now()): number {
    let removed = 0;
    for (const [id, job] of this.jobs.entries()) {
      if (job.expiresAt <= now) {
        this.deleteJob(id);
        removed++;
      }
    }
    return removed;
  }

  public createJob(options: {
    jobId?: string;
    bundle?: Partial<WorldBundle>;
    ttlMs?: number;
    initDefaults?: boolean;
  } = {}): JobRecord {
    this.pruneExpiredJobs();
    const jobId = sanitizeJobId(options.jobId);
    const dir = path.join(this.baseDir, jobId);
    if (fs.existsSync(dir)) {
      fs.rmSync(dir, { recursive: true, force: true });
    }
    fs.mkdirSync(dir, { recursive: true });

    const hasBundleScopes =
      Boolean(options.bundle?.scopes) && Object.keys(options.bundle!.scopes!).length > 0;
    const runtime = new SpatialRuntime(dir, {
      initDefaults: hasBundleScopes ? false : options.initDefaults ?? true,
    });

    if (options.bundle) {
      importWorldBundle(runtime, options.bundle);
    }

    const now = Date.now();
    const ttl = options.ttlMs ?? this.defaultTtlMs;
    const record: JobRecord = {
      jobId,
      dir,
      runtime,
      createdAt: now,
      updatedAt: now,
      expiresAt: now + ttl,
    };
    this.jobs.set(jobId, record);
    return record;
  }

  public getJob(jobId: string): JobRecord | null {
    this.pruneExpiredJobs();
    const cleanId = sanitizeJobId(jobId);
    const existing = this.jobs.get(cleanId);
    if (!existing) {
      const diskDir = path.join(this.baseDir, cleanId);
      if (fs.existsSync(path.join(diskDir, '.spatial', 'state.json'))) {
        const now = Date.now();
        const runtime = new SpatialRuntime(diskDir, { initDefaults: false });
        const restored: JobRecord = {
          jobId: cleanId,
          dir: diskDir,
          runtime,
          createdAt: now,
          updatedAt: now,
          expiresAt: now + this.defaultTtlMs,
        };
        this.jobs.set(cleanId, restored);
        return restored;
      }
      return null;
    }
    existing.updatedAt = Date.now();
    existing.expiresAt = existing.updatedAt + this.defaultTtlMs;
    return existing;
  }

  public getOrCreateJob(jobId?: string, bundle?: Partial<WorldBundle>): JobRecord {
    if (jobId) {
      const existing = this.getJob(jobId);
      if (existing) {
        if (bundle) {
          importWorldBundle(existing.runtime, bundle);
          existing.updatedAt = Date.now();
        }
        return existing;
      }
    }
    return this.createJob({ jobId, bundle });
  }

  /** Everything a job has rendered, as paths relative to its shots folder. Render tokens stay private. */
  public listJobFiles(jobId: string, prefix = ''): JobFile[] | null {
    const job = this.getJob(jobId);
    if (!job) return null;
    const root = path.join(job.dir, '.spatial', 'shots');
    const out: JobFile[] = [];
    const walk = (dir: string, rel: string) => {
      if (!fs.existsSync(dir)) return;
      for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
        if (entry.name.startsWith('.')) continue;
        const childRel = rel ? `${rel}/${entry.name}` : entry.name;
        if (entry.isDirectory()) walk(path.join(dir, entry.name), childRel);
        else if (entry.isFile() && childRel.startsWith(prefix)) {
          out.push({ path: childRel, size: fs.statSync(path.join(dir, entry.name)).size, mimeType: jobFileMimeType(entry.name) });
        }
      }
    };
    walk(root, '');
    return out.sort((a, b) => a.path.localeCompare(b.path));
  }

  /** The file on disk for a listed path, or null when it is not one of this job's rendered files. */
  public resolveJobFile(jobId: string, rel: string): { file: string; size: number; mimeType: string } | null {
    const job = this.getJob(jobId);
    if (!job) return null;
    const root = path.resolve(job.dir, '.spatial', 'shots');
    const file = path.resolve(root, rel);
    if (!file.startsWith(root + path.sep)) return null;
    if (path.relative(root, file).split(path.sep).some((part) => part.startsWith('.'))) return null;
    if (!fs.existsSync(file) || !fs.statSync(file).isFile()) return null;
    return { file, size: fs.statSync(file).size, mimeType: jobFileMimeType(file) };
  }

  public exportJob(jobId: string): WorldBundle {
    const job = this.getJob(jobId);
    if (!job) throw new Error(`Job "${jobId}" not found or expired.`);
    return exportWorldBundle(job.runtime);
  }

  public deleteJob(jobId: string): boolean {
    const cleanId = sanitizeJobId(jobId);
    const existing = this.jobs.get(cleanId);
    this.jobs.delete(cleanId);
    const dir = existing?.dir ?? path.join(this.baseDir, cleanId);
    if (fs.existsSync(dir)) {
      try {
        fs.rmSync(dir, { recursive: true, force: true });
      } catch {
        // Ignore best-effort cleanup error on Windows file locks
      }
      return true;
    }
    return Boolean(existing);
  }

  public listJobs(): JobSummary[] {
    this.pruneExpiredJobs();
    const out: JobSummary[] = [];
    for (const job of this.jobs.values()) {
      let rigCount = 0;
      try {
        rigCount = loadRigs(job.dir).length;
      } catch {
        rigCount = 0;
      }
      out.push({
        jobId: job.jobId,
        activeScopeId: job.runtime.activeScopeId,
        scopeCount: Object.keys(job.runtime.scopes).length,
        sceneCount: Object.keys(job.runtime.scenes).length,
        cameraRigCount: rigCount,
        createdAt: new Date(job.createdAt).toISOString(),
        updatedAt: new Date(job.updatedAt).toISOString(),
        expiresAt: new Date(job.expiresAt).toISOString(),
      });
    }
    return out;
  }

  /**
   * Run a stateless operation over an uploaded WorldBundle in a one-shot ephemeral workspace,
   * returning both the callback result and the mutated WorldBundle while cleaning up disk immediately.
   */
  public async withStatelessBundle<T>(
    bundle: Partial<WorldBundle>,
    fn: (runtime: SpatialRuntime, jobId: string) => Promise<T> | T
  ): Promise<{ result: T; bundle: WorldBundle }> {
    const record = this.createJob({ bundle });
    try {
      const result = await fn(record.runtime, record.jobId);
      const updatedBundle = exportWorldBundle(record.runtime);
      return { result, bundle: updatedBundle };
    } finally {
      this.deleteJob(record.jobId);
    }
  }
}

export const globalJobManager = new JobManager();
