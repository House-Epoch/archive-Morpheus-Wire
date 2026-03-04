/**
 * Model Manager — Lifecycle & Cache Management
 * ==============================================
 * Handles model warm-up, teardown, cache directory,
 * and progress reporting for the local Qwen 0.5B model.
 *
 * Separates lifecycle concerns from inference logic (local-llm.ts).
 */

import { mkdirSync, existsSync, rmSync } from 'fs';
import { resolve } from 'path';
import {
  initModel,
  disposeModel,
  isModelReady,
  getModelInfo,
} from './local-llm.js';
import type { ModelOptions, ProgressInfo } from './local-llm.js';

/** Re-export DType for callers */
type DType = 'q4' | 'q8' | 'fp16' | 'fp32' | 'auto';

// ─── Types ─────────────────────────────────────────────────

export type ModelStatus = 'not-loaded' | 'loading' | 'ready' | 'error';

export interface WarmUpOptions {
  cacheDir?: string;
  modelId?: string;
  dtype?: DType;
  /** Show download progress in stderr (default true) */
  showProgress?: boolean;
}

export interface WarmUpResult {
  status: ModelStatus;
  loadTimeMs: number;
  modelId: string;
  cachePath: string;
}

// ─── Cache Directory ───────────────────────────────────────

/**
 * Get the resolved cache directory path.
 * Priority: env var > option > default
 */
export function getCacheDir(override?: string): string {
  const dir = override
    || process.env.LUCIDLINES_MODEL_CACHE
    || resolve(process.cwd(), '.cache', 'models');

  return resolve(dir);
}

/**
 * Ensure the cache directory exists.
 */
function ensureCacheDir(cacheDir: string): void {
  if (!existsSync(cacheDir)) {
    mkdirSync(cacheDir, { recursive: true });
  }
}

// ─── Progress Reporting ────────────────────────────────────

/**
 * Create a progress callback that writes to stderr.
 * Shows download progress inline (no newlines until done).
 */
function createProgressCallback(): (progress: ProgressInfo) => void {
  let lastFile = '';
  let downloadCount = 0;

  return (progress: ProgressInfo) => {
    if (progress.status === 'download' && progress.file) {
      if (progress.file !== lastFile) {
        if (lastFile) process.stderr.write(' ✓\n');
        lastFile = progress.file;
        downloadCount++;
        const shortName = progress.file.split('/').pop() ?? progress.file;
        process.stderr.write(`  Downloading [${downloadCount}] ${shortName}...`);
      }
      if (progress.progress !== undefined) {
        const pct = Math.round(progress.progress);
        process.stderr.write(`\r  Downloading [${downloadCount}] ${progress.file.split('/').pop()} ${pct}%`);
      }
    } else if (progress.status === 'done') {
      if (lastFile) process.stderr.write(' ✓\n');
      lastFile = '';
    } else if (progress.status === 'ready') {
      if (lastFile) process.stderr.write(' ✓\n');
    }
  };
}

// ─── Lifecycle Functions ───────────────────────────────────

/**
 * Warm up the model — download (if needed) and load into memory.
 * Call this before any inference work.
 */
export async function warmUp(options: WarmUpOptions = {}): Promise<WarmUpResult> {
  const {
    cacheDir: cacheDirOverride,
    modelId,
    dtype,
    showProgress = true,
  } = options;

  const cacheDir = getCacheDir(cacheDirOverride);
  ensureCacheDir(cacheDir);

  const start = Date.now();

  const initOptions: ModelOptions = {
    cacheDir,
    ...(modelId && { modelId }),
    ...(dtype && { dtype }),
  };

  if (showProgress) {
    initOptions.onProgress = createProgressCallback();
  }

  await initModel(initOptions);

  const loadTimeMs = Date.now() - start;
  const info = getModelInfo();

  return {
    status: info.status as ModelStatus,
    loadTimeMs,
    modelId: info.modelId,
    cachePath: info.cachePath,
  };
}

/**
 * Tear down the model — dispose pipeline and free memory.
 * Call this after inference work is complete.
 */
export async function tearDown(): Promise<void> {
  await disposeModel();
  console.log('  Model unloaded, memory freed.');
}

/**
 * Get the current model status.
 */
export function getModelStatus(): ModelStatus {
  const info = getModelInfo();
  return info.status as ModelStatus;
}

/**
 * Clear the model cache directory.
 * Use with caution — will require re-download on next warm-up.
 */
export async function clearCache(cacheDir?: string): Promise<void> {
  const dir = getCacheDir(cacheDir);

  // Ensure model is unloaded first
  if (isModelReady()) {
    await tearDown();
  }

  if (existsSync(dir)) {
    rmSync(dir, { recursive: true, force: true });
    console.log(`  Cache cleared: ${dir}`);
  } else {
    console.log(`  Cache directory does not exist: ${dir}`);
  }
}
